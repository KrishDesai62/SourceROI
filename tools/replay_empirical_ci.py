"""Run real Data CI control flow on frozen retrieval observations; zero inference.

Adapter placeholders are explicitly NOT answer measurements. Only coverage/verdict
fields qualify as evidence. Native/provider APIs are blocked for the entire run.
"""
import argparse
from copy import deepcopy
import json
import shutil
from pathlib import Path
import sys
import time
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sourceroi.live.config import read_config
from sourceroi.live.data_ci import run_data_ci, freeze
from sourceroi.live import db
from tools.benchmark_empirical import write, sha


def replay(benchmark, output):
    protocol=json.loads((benchmark/'protocol.json').read_text())
    baseline=json.loads((benchmark/'run/baseline.json').read_text())['rows']
    output.mkdir(parents=True,exist_ok=False)
    write(output/'replay-protocol.json',{'code_sha256':sha(__file__),'parent_protocol_hash':protocol['hash'],
          'cases':[c['id'] for c in protocol['changes']], 'threshold':'max_evidence_drop=0',
          'execution':'Existing run_data_ci, exact frozen retrieval observations at evaluate_variant boundary.',
          'answer_fields':'Adapter sentinels only; false correct/zero accuracy mean UNMEASURED, never actual answer failures.',
          'authority':'No generation, semantic review, ACCEPT or spending authority.'})
    staging=output/'baseline-source'
    shutil.copytree(benchmark/'corpus',staging,ignore=shutil.ignore_patterns('.sourceroi'))
    public=json.loads((staging/'project.json').read_text())
    public['model'].update(local_only=True,name='DISABLED_RETRIEVAL_REPLAY',base_url='http://127.0.0.1:1/v1')
    (staging/'project.json').write_text(json.dumps(public,indent=2))
    freeze(read_config(staging),output/'accepted')
    write(output/'adapter-model-config.json',{'model':public['model'],'reason':'New offline replay fixture identity, local-only disabled endpoint; original public corpus/task/selection settings unchanged. Provider transport patched to reject calls.'})
    summaries=[]
    for change in protocol['changes']:
        before=read_config(output/'accepted');after=read_config(benchmark/'changes'/change['id'])
        after['model']=deepcopy(before['model'])
        observed=json.loads((benchmark/'run'/(change['id']+'.json')).read_text())
        new=observed['rows']
        def adapter(cfg,tasks,chunks,excluded):
            if excluded:raise ValueError('Only full recorded corpus configurations permitted')
            rows=baseline if cfg['_root']==before['_root'] else new
            if {r['task_id'] for r in rows}!={t['id'] for t in tasks}:raise ValueError('Replay task mismatch')
            return {'excluded_sources':[], 'metrics':{'accuracy':0,'mean_latency_ms':0,'total_cost_usd':None},
                'tasks':[{'id':r['task_id'],'actual':'UNMEASURED_RETRIEVAL_REPLAY','answer':'UNMEASURED_RETRIEVAL_REPLAY',
                          'correct':False,'retrieved_chunk_ids':r['retrieved_chunk_ids'],
                          'prompt_tokens':None,'completion_tokens':None,'model_cost_usd':None,'data_cost_usd':None,
                          'end_to_end_latency_ms':0} for r in rows]}
        start=time.perf_counter()
        with patch('sourceroi.live.data_ci.evaluate_variant',side_effect=adapter),patch('sourceroi.live.provider._post',side_effect=RuntimeError('Offline replay forbids provider calls')):
            report=run_data_ci(before,after,max_tasks=96)
        report['execution_origin']='Retrieval-only replay, no generated answers. All answer accuracy and latency fields in variants/comparison are adapter sentinels, not measurements.'
        report['new_model_calls']=0;report['generated_answer_quality']=None;report['release_authorized']=False
        db.finish(after,report['run_id'],report)
        detected=report['simple_check_comparison']['reference_coverage_failures']
        summaries.append({'change_id':change['id'],'verdict':report['verdict'],
                          'detected':detected,'expected_relative_losses':observed['relative_reference_losses'],
                          'matches':set(detected)==set(observed['relative_reference_losses']),
                          'wall_ms':1000*(time.perf_counter()-start),'new_model_calls':0})
        write(output/(change['id']+'.json'),report)
        print(change['id'],report['verdict'],len(detected),flush=True)
    write(output/'summary.json',{'cases':summaries,'new_generations':0,'answer_quality':None})

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--benchmark',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();replay(a.benchmark.resolve(),a.output.resolve())
