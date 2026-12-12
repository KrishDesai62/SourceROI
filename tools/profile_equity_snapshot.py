"""Matched cold/warm and stage-level measurements for Copilot callback registration."""
import argparse
import cProfile
from io import StringIO
import json
from pathlib import Path
import pstats
import resource
import statistics
import sys
import time
import tracemalloc

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from examples.equity_copilot.bridge import connect_copilot, create_bridge, load_receipt
from sourceroi.live.config import read_config
from sourceroi.live.experiment import sha, write_once
from sourceroi.live.immutable_snapshot import ImmutableSnapshot
from tools.benchmark_equity_copilot import score


def profile(repo,run,out):
    started=time.perf_counter()
    protocol=json.loads((run/'protocol.json').read_text())
    if any(sha((repo/name).read_bytes())!=expected for name,expected in protocol['application_hashes'].items()):
        raise ValueError('Application code differs from the registered benchmark')
    qa,mod=connect_copilot(repo)
    imports=time.perf_counter()-started
    root=run/'baseline'
    tasks=protocol['tasks']
    supplied=[{'id':t['id'],'question':t['question']} for t in tasks]
    scope={t['id']:t for t in tasks}
    cfg=read_config(root)
    index=mod.LocalIndex(root/'filings.sqlite')
    def plain():
        rows=[]
        for task in tasks:
            start=time.perf_counter()
            row=qa(task['question'],task['ticker'],as_of=task['as_of'],k=3,retriever=index.retrieve)
            rows.append({**row,'elapsed_ms':(time.perf_counter()-start)*1000})
        return rows
    t=time.perf_counter()
    receipt,known,manifest=load_receipt(root)
    loaded=time.perf_counter()-t
    t=time.perf_counter()
    immutable=ImmutableSnapshot(cfg,(root/'filings.sqlite').read_bytes(),receipt['index_sha256'],manifest)
    registered=time.perf_counter()-t
    try:
        t=time.perf_counter()
        immutable.validate_payloads(known)
        indexed=time.perf_counter()-t
        t=time.perf_counter()
        fast,trace=create_bridge(repo,root,scope,immutable=immutable)
        init_fast=time.perf_counter()-t
        t=time.perf_counter()
        original,_=create_bridge(repo,root,scope)
        init_original=time.perf_counter()-t
        arms={'plain':plain,'original':lambda:original(cfg,supplied),'optimized':lambda:fast(cfg,supplied)}
        timing={name:[] for name in arms}
        task_times={name:[] for name in arms}
        for i in range(5):
            outputs={}
            order=list(arms)
            for name in order[i%len(arms):]+order[:i%len(arms)]:
                t=time.perf_counter()
                value=arms[name]()
                timing[name].append(time.perf_counter()-t)
                if name=='plain':
                    outputs[name]=[(r['answer'],r['citations']) for r in value]
                    task_times[name].extend(r['elapsed_ms'] for r in value)
                else:
                    outputs[name]=[(r['actual'],r['raw_response']['native_citations']) for r in value['tasks']]
                    task_times[name].extend(r['end_to_end_latency_ms'] for r in value['tasks'])
            if len({repr(v) for v in outputs.values()})!=1:
                raise ValueError('Matched output parity failed')
        profiled=cProfile.Profile()
        received=profiled.runcall(arms['original'])
        summary=StringIO()
        pstats.Stats(profiled,stream=summary).strip_dirs().sort_stats('cumulative').print_stats(25)
        t=time.perf_counter()
        rows=[score(task,row,trace[task['id']]) for task,row in zip(tasks,received['tasks'],strict=True)]
        scoring=time.perf_counter()-t
        t=time.perf_counter()
        serialized=json.dumps(rows)
        serialization=time.perf_counter()-t
        memory={}
        for name in arms:
            tracemalloc.start()
            arms[name]()
            _,memory[name]=tracemalloc.get_traced_memory()
            tracemalloc.stop()
        write_once(out,{'tasks_per_batch':len(tasks),'warm_seconds':timing,
            'median_warm_seconds':{name:statistics.median(samples) for name,samples in timing.items()},
            'tail_batch_seconds_max_of_five':{name:max(samples) for name,samples in timing.items()},
            'task_median_ms':{name:statistics.median(samples) for name,samples in task_times.items()},
            'task_p95_ms':{name:sorted(samples)[int(.95*(len(samples)-1))] for name,samples in task_times.items()},
            'cold_breakdown':{'import_and_protocol_seconds':imports,'receipt_and_hash_seconds':loaded,
                 'immutable_registration_seconds':registered,'indexed_payload_validation_seconds':indexed,
                 'optimized_bridge_init_seconds':init_fast,'original_bridge_init_seconds':init_original},
            'scoring_seconds':scoring,'serialization_seconds':serialization,'serialized_bytes':len(serialized.encode()),
            'python_peak_bytes_separate_warm_traced_pass':memory,
            'all_answers_and_citations_identical':True,'original_profile':summary.getvalue(),
            'release_authorized':False})
    finally:
        immutable.close()


def cold_profile(repo,run,out,arm):
    started=time.perf_counter()
    protocol=json.loads((run/'protocol.json').read_text())
    if any(sha((repo/name).read_bytes())!=expected for name,expected in protocol['application_hashes'].items()):
        raise ValueError('Application code differs from the registered benchmark')
    qa,mod=connect_copilot(repo)
    root=run/'baseline'
    tasks=protocol['tasks']
    cfg=read_config(root)
    frozen=None
    try:
        if arm=='plain':
            index=mod.LocalIndex(root/'filings.sqlite')
            for t in tasks:
                qa(t['question'],t['ticker'],as_of=t['as_of'],k=3,retriever=index.retrieve)
        else:
            if arm=='optimized':
                receipt,payloads,manifest=load_receipt(root)
                frozen=ImmutableSnapshot(cfg,(root/'filings.sqlite').read_bytes(),receipt['index_sha256'],manifest)
                frozen.validate_payloads(payloads)
            callback,_=create_bridge(repo,root,{t['id']:t for t in tasks},immutable=frozen)
            callback(cfg,[{'id':t['id'],'question':t['question']} for t in tasks])
        result={'arm':arm,'tasks':len(tasks),'cold_wall_seconds':time.perf_counter()-started,
                'peak_rss_bytes_macos':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
        write_once(out,result)
    finally:
        if frozen:
            frozen.close()


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ('copilot','run','output'):ap.add_argument(key,type=Path)
    ap.add_argument('--cold-arm',choices=('plain','original','optimized'))
    args=ap.parse_args()
    roots=(args.copilot.resolve(),args.run.resolve(),args.output.resolve())
    if args.cold_arm:
        cold_profile(*roots,args.cold_arm)
    else:
        profile(*roots)
