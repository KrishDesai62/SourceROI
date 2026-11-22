"""Finish E and summaries after preserving completed A-D and resource failures."""
import argparse
import json
from pathlib import Path
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_empirical import ROOT, write, sha, side, measure, loss, interval, confusion
from sourceroi.live.config import read_config
from sourceroi.live.ingest import load_benchmark
from sourceroi.live.analysis_boundary import call
from sourceroi.live.knowledge_decision import Alternative


def finish(out):
    protocol=json.loads((out/'protocol.json').read_text());rd=out/'run'
    write(out/'completion-protocol.json',{'original_protocol_hash':protocol['hash'],'code_sha256':sha(__file__),
          'reason':'A-D completed; E 12-task policy batch terminated under existing worker bounds. Preserve failure and retry unchanged E policies with one task per bounded operation. No gates/labels/policies changed.',
          'generation_calls':0,'spend_usd':0,'batch_size':1,'success':'Complete all 96 tasks; preserve errors and partial outputs if any, without reporting successful savings.'})
    cfg=read_config(out/'corpus');s,_=side(cfg);tasks=load_benchmark(cfg);ids=[t['id'] for t in tasks]
    base=json.loads((rd/'baseline.json').read_text())['rows'];e=[]
    for policy in protocol['E']['candidates']:
        rows=[];start=time.perf_counter();errors=[]
        alt=Alternative(name='measured',corpus='baseline',policy=policy).model_dump()
        for task in tasks:
            try:rows+=call('knowledge_measure',baseline=s,candidate=s,tasks=[task],alternatives=[alt])[0]['tasks']
            except Exception as exc:errors.append({'task_id':task['id'],'error':str(exc)})
        complete=not errors and len(rows)==len(tasks)
        result={'policy':policy,'rows':rows,'errors':errors,'complete':complete,'wall_ms':1000*(time.perf_counter()-start),
                'lost_tasks':loss(base,rows) if complete else None,
                'context_characters':sum(r['context_characters'] for r in rows) if complete else None,
                'estimated_context_tokens':sum(r['estimated_context_tokens'] for r in rows) if complete else None,
                'paired_character_delta_mean_ci95':interval([r['context_characters']-b['context_characters'] for r,b in zip(rows,base)]) if complete else None,
                'answer_quality':None,'provider_total_tokens':None}
        e.append(result);write(rd/('E-'+policy['name']+'.json'),result)
        print('E completed',policy,len(rows),'errors',len(errors),flush=True)
    write(rd/'E-context.json',e)
    from tools.benchmark_knowledge_decision import main as fixture_main
    original=sys.argv
    try:sys.argv=[original[0],'--output',str(out/'decision-fixtures')];fixture_main()
    finally:sys.argv=original
    before=read_config(ROOT/'workspace/irs-e2e/accepted');after=read_config(ROOT/'workspace/irs-e2e/candidate')
    ts=load_benchmark(before);bs,_=side(before);cs,_=side(after);b=measure(bs,ts);c=measure(cs,ts)
    write(rd/'IRS-real-version.json',{'baseline_manifest':bs['manifest'],'candidate_manifest':cs['manifest'],'tasks':ts,
          'baseline':b,'candidate':c,'lost_reference_tasks':loss(b,c),
          'qualification':'Authentic annual editions; old exposed annotations; literal losses are not independent semantic regressions.'})
    changes=[json.loads((rd/(ch['id']+'.json')).read_text()) for ch in protocol['changes']]
    efficiency=json.loads((rd/'D-efficiency.json').read_text());timing={}
    for method in ['full','sourceroi','conventional_targeted']:
        rs=[r for r in efficiency if r['method']==method];one=[r for r in rs if r['repeat']==0]
        timing[method]={'fallback_attempts':sum(r['full_suite_fallback'] for r in rs),'evaluations':sum(r['evaluations'] for r in one),
             'possible':len(tasks)*len(changes),'missed_regressions':sum(len(r['missed_regressions']) for r in one),
             'detected_regression_task_changes':sum(len(r['detected_regressions']) for r in one),
             'mean_total_ms_per_suite':sum(r['wall_ms'] for r in rs)/3,'mean_cpu_seconds_per_suite':sum(r['cpu_seconds_including_children'] for r in rs)/3,
             'mean_worker_executions_per_suite':sum(r['worker_executions'] for r in rs)/3,
             'mean_planning_ms_per_suite':sum(r['planning_ms'] for r in rs)/3,
             'per_repeat_total_ms':[sum(r['wall_ms'] for r in rs if r['repeat']==i) for i in range(3)],
             'per_repeat_task_evaluations':[sum(r['evaluations'] for r in rs if r['repeat']==i) for i in range(3)]}
    def metrics(cs):
        d={k:sum(c['impact_metrics'][k] for c in cs) for k in ['tp','fp','fn','tn']};tp,fp,fn=d['tp'],d['fp'],d['fn']
        d.update(precision=tp/(tp+fp) if tp+fp else None,recall=tp/(tp+fn) if tp+fn else None,f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None)
        return d
    deltas=[]
    for change in changes:
        cid=change['change']['id']
        deltas.append((sum(r['wall_ms'] for r in efficiency if r['change_id']==cid and r['method']=='sourceroi')-sum(r['wall_ms'] for r in efficiency if r['change_id']==cid and r['method']=='full'))/3)
    summary={'protocol_hash':protocol['hash'],'A':[{k:v for k,v in json.loads((rd/f'A-{level}-retrieval.json').read_text()).items() if k not in ('interventions','availability_safe_joint_rows','retrieval_safe_subset_joint_rows')} for level in ['source','document','passage']],
             'B':metrics(changes),'B_engine_only':metrics([c for c in changes if not c['initial_plan_error']]),
             'B_unknown_initial_plans':[c['change']['id'] for c in changes if c['initial_plan_error']],
             'D':timing,'D_paired_change_mean_ms_delta_ci95':interval(deltas),
             'C':{'changes':len(changes),'relative_regression_changes':sum(bool(c['relative_reference_losses']) for c in changes),
                  'relative_regression_task_changes':sum(len(c['relative_reference_losses']) for c in changes),
                  'blocked':sum(c['gate']['verdict']=='BLOCK' for c in changes),
                  'detection_ties':sum(c['gate']['verdict']==c['conventional_verdict'] for c in changes),
                  'nonregression_blocked':sum(not c['relative_reference_losses'] and c['gate']['verdict']=='BLOCK' for c in changes)},
             'baseline':{'fully_covered_tasks':sum(r['reference_coverage']==1 for r in base),'tasks':96,
                         'context_characters':sum(r['context_characters'] for r in base),'estimated_context_tokens':sum(r['estimated_context_tokens'] for r in base)},
             'E':[{k:v for k,v in v.items() if k!='rows'} for v in e],'real_generations':0,'external_spend_usd':0,
             'answer_quality_study':'BLOCKED: no fresh generation gate/authorization or independent semantic review'}
    write(out/'summary.json',summary)
    hashes=json.loads((out/'historical-hashes.json').read_text())
    write(out/'historical-integrity.json',{'checked':len(hashes),'mismatches':[p for p,h in hashes.items() if sha(ROOT/p)!=h]})
    print('Final summary saved',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--benchmark',type=Path,required=True);a=p.parse_args();finish(a.benchmark.resolve())
