"""Actual candidate preflights and targeted QA against existing frozen Copilot runs."""
import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from examples.equity_copilot.bridge import connect_copilot, load_receipt
from sourceroi.live.data_ci import digest
from sourceroi.live.experiment import sha, write_once
from tools.benchmark_equity_copilot import evaluate


def read(path):
    return json.loads(path.read_text())


def ordered_payload_digest(rows):
    """Compare ordered Copilot input rows, ignoring the BM25 score unused by the pinned reranker."""
    return digest([row['metadata'] for row in rows])


def preflight(copilot, run, out):
    protocol=read(run/'protocol.json')
    if protocol['id']!=digest({key:value for key,value in protocol.items() if key!='id'}):
        raise ValueError('Frozen protocol identity differs')
    if any(sha((copilot/f).read_bytes())!=value for f,value in protocol['application_hashes'].items()):
        raise ValueError('Copilot code differs from the exhaustive run')
    tasks=protocol['tasks']
    _,index_module=connect_copilot(copilot)
    from src.rag.query_relevance import expanded_query
    stages=[
        ('add-aapl','baseline','baseline-results.json'),
        ('remove-amzn','snapshot-add-aapl','add-aapl-exhaustive.json'),
        ('add-unrelated','snapshot-remove-amzn','remove-amzn-exhaustive.json'),
    ]
    out.mkdir(parents=True,exist_ok=False)
    write_once(out/'protocol.json',{'source_protocol':protocol['id'],'max_citations':3,'stages':stages,
        'rule':'rerun fixed top-20 FTS query before selection, compare ordered full metadata payloads to previous observed inputs',
        'excluded_rank_field':'BM25 score is unused by the pinned Q&A reranker',
        'scope':'posthoc local determinism investigation; outcomes are withheld from the selector'})
    summary={}
    for name,prior_root,prior_result in stages:
        started=time.perf_counter()
        old_receipt,old,_=load_receipt(run/prior_root)
        candidate_root=run/('snapshot-'+name)
        new_receipt,new,_=load_receipt(candidate_root)
        if old_receipt['execution_identity']!=new_receipt['execution_identity']:
            raise ValueError('Preflight cannot reuse results across an execution config change')
        previous={row['id']:row for row in read(run/prior_result)['rows']}
        index=index_module.LocalIndex(candidate_root/'filings.sqlite')
        checks=[]
        for task in tasks:
            prior=previous[task['id']]
            old_ids=[row['native_id'] for row in prior['retrieved']]
            rows=index.retrieve(expanded_query(task['question']),ticker=task['ticker'],
                                date_range=('1900-01-01',task['as_of']),k=20)
            if any(row['metadata']!=new.get(row['metadata']['chunk_id']) for row in rows):
                raise ValueError('Preflight observed data outside candidate snapshot')
            before=digest([old[key] for key in old_ids])
            after=ordered_payload_digest(rows)
            checks.append({'id':task['id'],'old_payload_sha256':before,'new_payload_sha256':after,
                           'selected':before!=after,'reason':'ordered retrieval payload changed' if before!=after
                           else 'identical registered inputs to deterministic Q&A'})
        selected={row['id'] for row in checks if row['selected']}
        write_once(out/(name+'-selection.json'),checks)
        preflight_seconds=time.perf_counter()-started
        targeted=evaluate(copilot,candidate_root,[t for t in tasks if t['id'] in selected],3,
                          out/(name+'-targeted.json')) if selected else {'rows':[],'wall_seconds':0}
        end=time.perf_counter()-started
        observed={row['id']:row for row in targeted['rows']}
        actual={row['id']:row for row in read(run/(name+'-exhaustive.json'))['rows']}
        failures=[]
        for task in tasks:
            key=task['id']
            replay=observed.get(key,previous[key])
            if any(replay[field]!=actual[key][field] for field in ('answer','citations','pass')):
                failures.append(key)
        summary[name]={'probes':len(tasks),'selected_qa_calls':len(selected),
                       'reused_qa_outcomes':len(tasks)-len(selected),'outcome_disagreements':failures,
                       'preflight_wall_seconds':preflight_seconds,'targeted_callback_wall_seconds':targeted['wall_seconds'],
                       'combined_wall_seconds':end,
                       'reference_exhaustive_wall_seconds':read(run/(name+'-exhaustive.json'))['wall_seconds']}
    write_once(out/'summary.json',summary)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('copilot',type=Path)
    ap.add_argument('run',type=Path)
    ap.add_argument('output',type=Path)
    a=ap.parse_args()
    preflight(a.copilot.resolve(),a.run.resolve(),a.output.resolve())
