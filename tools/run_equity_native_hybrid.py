"""Run Copilot's original offline hybrid retriever using Copilot's own Python."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import statistics
import sys
import time


def load(path):
    return json.loads(path.read_text())


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def write(path,value):
    with path.open('x') as f:
        json.dump(value,f,indent=2)


def execute(repo, source, output):
    sys.dont_write_bytecode=True
    sys.path.insert(0,str(repo))
    from src.agents.qa_agent import answer_question
    from src.rag.local_index import LocalIndex
    from src.rag.hybrid import wrap
    import numpy, sklearn
    output.mkdir(parents=True)
    files=['src/agents/qa_agent.py','src/rag/local_index.py','src/rag/hybrid.py','src/rag/query_relevance.py']
    stages=[
        ('baseline','baseline',False,20,3),
        ('add-apple','snapshot-add-aapl',False,20,3),
        ('remove-amazon','snapshot-remove-amzn',False,20,3),
        ('add-target','snapshot-add-unrelated',False,20,3),
        ('hybrid','snapshot-add-unrelated',True,20,3),
        ('shallower','snapshot-add-unrelated',True,10,3),
        ('citation-cap','snapshot-add-unrelated',True,10,1),
    ]
    tasks=load(source/'protocol.json')['tasks']
    index_hashes={name:load(source/name/'receipt.json')['index_sha256'] for _,name,*_ in stages}
    write(output/'protocol.json',{'stages':stages,'index_hashes':index_hashes,'tasks':tasks,
          'code':{name:checksum(repo/name) for name in files},'sklearn':sklearn.__version__,
          'numpy':numpy.__version__,'reference_policy':'same frozen issuer, dates and accession passage IDs',
          'release_authorized':False})
    previous={}
    summaries={}
    for stage,name,hybrid,depth,cap in stages:
        started=time.perf_counter()
        src=source/name/'filings.sqlite'
        if checksum(src)!=index_hashes[name]:
            raise ValueError('Historical source index changed')
        work=output/(stage+'.sqlite')
        shutil.copyfile(src,work)
        index=LocalIndex(work)
        retrieve_fn=wrap(index.retrieve) if hybrid else index.retrieve
        rows=[]
        for task in tasks:
            observed=[]
            def capture(query,**filters):
                results=retrieve_fn(query,**{**filters,'k':depth})
                observed.extend(results)
                return results
            tick=time.perf_counter()
            result=answer_question(task['question'],task['ticker'],as_of=task['as_of'],k=cap,retriever=capture)
            elapsed=time.perf_counter()-tick
            hits=[p['metadata']['chunk_id'] for p in observed]
            if any(r['ticker']!=task['ticker'] or r['filing_date']>task['as_of'] for r in observed):
                raise ValueError('Observed cross-issuer or future evidence')
            cited=[p['chunk_id'] for p in result['citations']]
            required={r['native_id'] for r in task['reference']}
            passed=required<=set(cited) if required else result['status']=='unavailable' and not cited
            rows.append({'id':task['id'],'answer':result['answer'],'citations':result['citations'],
                         'retrieved':hits,'has_reference':bool(required),
                         'all_retrieved':bool(required) and required<=set(hits),'pass':passed,'seconds':elapsed})
        by_id={r['id']:r for r in rows}
        if checksum(work)!=index_hashes[name]:
            raise ValueError('The local hybrid run changed its index')
        summaries[stage]={'passes':sum(r['pass'] for r in rows),'full_reference_retrieval':sum(r['all_retrieved'] for r in rows),
            'regressions':[k for k,v in previous.items() if v['pass'] and not by_id[k]['pass']],
            'gains':[k for k,v in previous.items() if not v['pass'] and by_id[k]['pass']],
            'changed_answers':sum(v['answer']!=by_id[k]['answer'] for k,v in previous.items()),
            'median_seconds':statistics.median(r['seconds'] for r in rows),
            'p95_seconds':sorted(r['seconds'] for r in rows)[63],
            'wall_seconds':time.perf_counter()-started}
        write(output/(stage+'.json'),rows)
        previous=by_id
        print(stage,summaries[stage]['passes'],flush=True)
    write(output/'summary.json',summaries)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('copilot','source','output'):
        p.add_argument(key,type=Path)
    a=p.parse_args()
    execute(a.copilot.resolve(),a.source.resolve(),a.output.resolve())
