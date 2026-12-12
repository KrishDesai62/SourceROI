"""Trusted local callback for Equity Research Copilot's extractive filing Q&A."""
from pathlib import Path
import json
import sys
import time

from sourceroi.live.adapter import callback_for
from sourceroi.live.data_ci import digest
from sourceroi.live.experiment import sha


def connect_copilot(root):
    root = Path(root).resolve()
    if not (root/'src/agents/qa_agent.py').is_file():
        raise ValueError('Copilot checkout is missing the registered QA entry point')
    sys.dont_write_bytecode = True
    if str(root) not in sys.path:
        sys.path.insert(0,str(root))
    from src.agents import qa_agent
    from src.rag import local_index
    for module in (qa_agent,local_index):
        if not Path(module.__file__).resolve().is_relative_to(root):
            raise ValueError('Copilot import resolved outside the authorized checkout')
    return qa_agent.answer_question, local_index


def registered_id(row):
    source=row['ticker'].lower()
    return f'{source}::{sha(row["chunk_id"].encode())[:32]}.txt'


def load_receipt(root):
    receipt=json.loads((root/'receipt.json').read_text())
    rows_file=root/'rows.jsonl'
    index=root/'filings.sqlite'
    rows_bytes=rows_file.read_bytes()
    if sha(rows_bytes)!=receipt['rows_sha256'] or sha(index.read_bytes())!=receipt['index_sha256']:
        raise ValueError('Filing rows or FTS index differ from the frozen receipt')
    rows=[json.loads(line) for line in rows_bytes.decode().splitlines()]
    manifest={registered_id(row):sha(row['text'].encode()) for row in rows}
    if manifest!=receipt['registered_manifest'] or len(manifest)!=len(rows):
        raise ValueError('Frozen filing registry does not match the indexed input')
    return receipt,{row['chunk_id']:row for row in rows},manifest


def create_bridge(copilot, root, task_context, *, max_citations=3, immutable=None):
    answer,index_module=connect_copilot(copilot)
    root=Path(root).resolve()
    receipt,known,observed_manifest=load_receipt(root)
    local=index_module.LocalIndex(root/'filings.sqlite')
    actual_retrieve=immutable.bind_read_method(local.retrieve,local.path) if immutable else local.retrieve
    version=digest(observed_manifest) if immutable else None
    trace_metadata={key:{'native_id':key,'passage_id':registered_id(row)+'#chunk0',
                         'accession_number':row['accession_number'],'ticker':row['ticker'],
                         'filing_date':row['filing_date'],'source_url':row['source_url'],
                         'source_fingerprint':sha(row['text'].encode()),
                         'document_sha256':row.get('document_sha256')}
                    for key,row in known.items()} if immutable else {}
    traces={}

    def capture(rows):
        result=[]
        for item in rows:
            source=item['metadata']
            key=source['chunk_id']
            if source!=known.get(key) or item['text']!=source['text']:
                raise ValueError('Copilot returned a passage outside its frozen index receipt')
            result.append(dict(trace_metadata[key]) if immutable else {'native_id':key,'passage_id':registered_id(source)+'#chunk0',
                           'accession_number':source['accession_number'],'ticker':source['ticker'],
                           'filing_date':source['filing_date'],'source_url':source['source_url'],
                           'source_fingerprint':sha(source['text'].encode()),
                           'document_sha256':source.get('document_sha256')})
        return result

    def answer_local(*, question, task_id, snapshot_root, knowledge_manifest, scope, contracts):
        if Path(snapshot_root).resolve()!=root or knowledge_manifest!=observed_manifest:
            raise ValueError('Callback input and loaded index belong to different snapshots')
        scope=task_context[task_id]
        captured=[]
        retrieval_time=0.0

        def retrieve(query, **filters):
            nonlocal retrieval_time
            if filters.get('ticker')!=scope['ticker'] or filters.get('date_range',())[-1:]!=(scope['as_of'],):
                raise ValueError('Copilot request departed from the frozen ticker or date scope')
            started=time.perf_counter()
            hits=actual_retrieve(query,**filters)
            retrieval_time+=time.perf_counter()-started
            captured.extend(capture(hits))
            return hits

        started=time.perf_counter()
        result=answer(question,scope['ticker'],as_of=scope['as_of'],k=max_citations,retriever=retrieve)
        elapsed=time.perf_counter()-started
        if any(hit['ticker']!=scope['ticker'] or hit['filing_date']>scope['as_of'] for hit in captured):
            raise ValueError('Point-in-time or ticker isolation violation in Copilot retrieval')
        by_id={hit['native_id']:hit for hit in captured}
        cited=[]
        for citation in result['citations']:
            hit=by_id.get(citation['chunk_id'])
            if (not hit or any(hit[k]!=citation[k] for k in ('filing_date','source_url','accession_number'))
                    or citation['excerpt']!=known[citation['chunk_id']]['text']):
                raise ValueError('Copilot citation does not bind to a retrieved frozen passage')
            cited.append(hit['passage_id'])
        traces[task_id]={'retrieved':captured,'application_seconds':elapsed,
                         'index_seconds':retrieval_time,'status':result['status']}
        return {'answer':result['answer'],'citations':cited,
                'retrieved_chunk_ids':[v['passage_id'] for v in captured],
                'knowledge_manifest':observed_manifest.copy() if immutable else observed_manifest,'knowledge_version':version or digest(observed_manifest),
                'response_complete':True,'execution_identity':receipt['execution_identity'],
                'application_status':result['status'],'native_citations':result['citations']}

    return callback_for(answer_local,immutable=immutable),traces
