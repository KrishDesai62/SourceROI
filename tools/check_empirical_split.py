"""Supplement: expose label-dependent pruning failure outside registered tasks.

This is an exposed historical split, not independent heldout validation. Freeze
this supplement before computing its removal sets or measuring new variants.
"""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_empirical import write, sha, side, measure, availability_ablation, loss
from sourceroi.live.config import read_config
from sourceroi.live.ingest import load_benchmark


def check(benchmark, output):
    cfg=read_config(benchmark/'corpus');s,_=side(cfg);tasks=load_benchmark(cfg)
    development=[t for t in tasks if t['split']=='development'];heldout=[t for t in tasks if t['split']=='heldout']
    base=json.loads((benchmark/'run/baseline.json').read_text())['rows']
    output.mkdir(exist_ok=False)
    write(output/'protocol.json',{'parent_protocol_hash':json.loads((benchmark/'protocol.json').read_text())['hash'],
          'code_sha256':sha(__file__),'rule':'Remove every individually availability-safe entity using DEVELOPMENT reference annotations only; test joint removal on both splits. No parameter search.',
          'development_ids':[t['id'] for t in development],'previously_exposed_heldout_ids':[t['id'] for t in heldout],
          'levels':['document','passage'],'criterion':'No relative quote coverage loss on heldout tasks. Failure prohibits a generalization claim.',
          'classification':'Post-primary-protocol leakage sensitivity supplement, frozen before these measurements; historical split already exposed; not a new independent heldout study.',
          'generation_calls':0})
    result=[]
    for level,key in [('document','exclude_documents'),('passage','exclude_passages')]:
        available,_=availability_ablation(s,development,level)
        rows=measure(s,tasks,{key:available['safe_entities']})
        splits={}
        for name,ts in [('development',development),('heldout',heldout)]:
            ids={t['id'] for t in ts};before=[r for r in base if r['task_id'] in ids];after=[r for r in rows if r['task_id'] in ids]
            splits[name]={'tasks':len(ts),'baseline_fully_covered':sum(r['reference_coverage']==1 for r in before),
                         'candidate_fully_covered':sum(r['reference_coverage']==1 for r in after),'relative_losses':loss(before,after)}
        result.append({'level':level,'removed':available['individual_potentially_redundant'],'eligible':available['eligible'],
                       'removed_ids':available['safe_entities'],'splits':splits,'rows':rows})
    write(output/'results.json',result)
    print(json.dumps([{k:v for k,v in r.items() if k not in ('rows','removed_ids')} for r in result],indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--benchmark',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();check(a.benchmark.resolve(),a.output.resolve())
