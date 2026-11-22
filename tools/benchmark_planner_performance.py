"""Matched before/after planner profile and end-to-end offline comparisons."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import resource
import shutil
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import ROOT,read,save,sha,side,observations,quality,clear
from tools.benchmark_empirical import strong_select
from sourceroi.live.config import read_config
from sourceroi.live.ingest import load_benchmark
from sourceroi.live.data_ci import freeze,digest
from sourceroi.live import assurance
from sourceroi.live.analysis_boundary import plan


def cpu():return sum(resource.getrusage(w).ru_utime+resource.getrusage(w).ru_stime for w in (resource.RUSAGE_SELF,resource.RUSAGE_CHILDREN))
def conventional_diff(old,new):
    a,_=assurance.inventory(old);b,_=assurance.inventory(new);result=[]
    for did in sorted(set(a)|set(b)):
        before,after=a.get(did),b.get(did)
        if before==after:continue
        left=before['passages'] if before else [];right=after['passages'] if after else []
        result.append({'document_id':did,'removed_passages':[s for s in left if s not in set(right)],'added_passages':[s for s in right if s not in set(left)]})
    return {'changes':result}


def prepare(out):
    out.mkdir(parents=True,exist_ok=False);old=ROOT/'benchmarks/empirical/sprint-v3';cases=['0-updated_fact','0-new_information','0-unrelated']
    shutil.copytree(old/'corpus',out/'baseline',ignore=shutil.ignore_patterns('.sourceroi'))
    for name in cases:shutil.copytree(old/'changes'/name,out/'candidates'/name,ignore=shutil.ignore_patterns('.sourceroi'))
    cfg=read_config(out/'baseline');tasks=load_benchmark(cfg)
    source=out/'profile-source';shutil.copytree(out/'baseline',source,ignore=shutil.ignore_patterns('.sourceroi'))
    (source/'benchmark.jsonl').write_text(''.join(json.dumps(t)+'\n' for t in tasks[:12]));(source/'snapshot.json').unlink()
    freeze(read_config(source),out/'profile-baseline')
    shutil.copytree(source,out/'profile-candidate',ignore=shutil.ignore_patterns('.sourceroi'))
    (out/'profile-candidate/sources/hotpot/profile-unrelated.txt').write_text('Unrelated profiling appendix zqxv 1741.\n')
    p={'cases':cases,'tasks':96,'repeats':3,'selection':'Three predeclared first-anchor scenarios: changed evidence, new information, unrelated. Not all 14 historical scenarios; no extrapolation.',
       'baseline_observations':'Original retrieval cached once and shared by every method. Candidate retrieval executes only selected tasks, or all on planning error.',
       'methods':['full','sourceroi','conventional_targeted'],'quality':'Compare selected tasks against exhaustive relative reference losses. Missing semantic quality stays unknown.',
       'cache':'Clear analytical caches before each method; warm OS caches. Cyclic method order. Same four-task retrieval batches.',
       'authority':'Conventional receives identical registered dependencies and source diffs; no history in either targeted method.',
       'failures':'Record planning error and full-suite benchmark-only fallback, including failed time/CPU. No hidden retry, limit increase or production fallback.',
       'profile':'Separate 12-task/496-document control, cProfile inside existing bounded worker; profile output cannot grant authority. Profiling times excluded from primary timing.',
       'before_source_sha256':{m:sha(ROOT/m) for m in ['sourceroi/live/assurance.py','sourceroi/live/maintenance_evidence.py','sourceroi/live/analysis_boundary.py']},
       'benchmark_code_sha256':sha(__file__),'generations':0,'external_spend_usd':0}
    p['hash']=digest(p);save(out/'protocol.json',p);print(json.dumps({'protocol_hash':p['hash'],'cases':cases}))


def execute(out,phase):
    p=read(out/'protocol.json');assert p['hash']==digest({k:v for k,v in p.items() if k!='hash'})
    assert p['benchmark_code_sha256']==sha(__file__)
    rd=out/phase;rd.mkdir(exist_ok=False)
    save(rd/'source-hashes.json',{m:sha(ROOT/m) for m in p['before_source_sha256']})
    old=read_config(out/'baseline');tasks=load_benchmark(old);allids=[t['id'] for t in tasks]
    clear();baseline=observations(side(old),tasks,None);save(rd/'baseline-retrieval.json',baseline)
    truth={};fullcanon={}
    for name in p['cases']:
        cfg=read_config(out/'candidates'/name);v=observations(side(cfg),tasks,None);fullcanon[name]=v
        truth[name]=quality(v,baseline,tasks)['lost_tasks'];save(rd/(name+'-exhaustive.json'),v)
    records=[]
    for repeat in range(3):
        methods=list(p['methods']);methods=methods[repeat:]+methods[:repeat]
        for name in p['cases']:
            new=read_config(out/'candidates'/name)
            for method in methods:
                clear();started=time.perf_counter();started_cpu=cpu();error=None;spec=None
                if method=='full':selected=allids
                elif method=='sourceroi':
                    try:
                        spec=assurance.propose(old,new);selected=[r['task_id'] for r in spec['impact'] if r['potentially_affected']]
                    except Exception as exc:error=str(exc);selected=allids
                else:
                    spec=conventional_diff(old,new);selected=strong_select(tasks,spec)
                plan_ms=1000*(time.perf_counter()-started)
                pool=side(new)
                # Do not clear caches here: ingestion/planning cache state belongs
                # to that method's measured complete workflow, never shared across methods.
                from sourceroi.live.knowledge_decision import Alternative
                from sourceroi.live.analysis_boundary import call
                actual=[];retrieval_errors=[]
                subset=[t for t in tasks if t['id'] in set(selected)]
                for i in range(0,len(subset),4):
                    group=subset[i:i+4]
                    try:actual+=call('knowledge_measure',baseline=pool,candidate=pool,tasks=group,alternatives=[Alternative(name='eval',corpus='baseline').model_dump()])[0]['tasks']
                    except Exception as exc:retrieval_errors.append({'task_ids':[t['id'] for t in group],'error':str(exc)})
                evaluated={r['task_id'] for r in actual}
                row={'phase':phase,'repeat':repeat,'case':name,'method':method,'wall_ms':1000*(time.perf_counter()-started),
                    'cpu_seconds':cpu()-started_cpu,'planning_ms':plan_ms,'selected_tasks':len(selected),'evaluated_tasks':len(actual),
                    'planning_error':error,'benchmark_full_fallback':error is not None,'retrieval_errors':retrieval_errors,
                    'missed_defined_regressions':sorted(set(truth[name])-evaluated),'truth_losses':truth[name],
                    'specification':spec,'rows':actual}
                records.append(row);save(rd/f'{repeat}-{name}-{method}.json',row)
            print(phase,repeat,name,'complete',flush=True)
    clear();profile_started=time.perf_counter()
    try:
        result=plan(read_config(out/'profile-baseline'),read_config(out/'profile-candidate'),None,None,profile=True)
        profile={'result':result,'wall_ms':1000*(time.perf_counter()-profile_started),'error':None}
    except Exception as exc:profile={'error':str(exc),'wall_ms':1000*(time.perf_counter()-profile_started)}
    save(rd/'worker-profile.json',profile)
    summary={method:{'mean_wall_ms_per_3_case_pass':sum(r['wall_ms'] for r in records if r['method']==method)/3,
                    'mean_cpu_seconds_per_pass':sum(r['cpu_seconds'] for r in records if r['method']==method)/3,
                    'mean_planning_ms_per_pass':sum(r['planning_ms'] for r in records if r['method']==method)/3,
                    'task_evaluations_per_repeat':[sum(r['evaluated_tasks'] for r in records if r['method']==method and r['repeat']==i) for i in range(3)],
                    'planning_errors':sum(r['planning_error'] is not None for r in records if r['method']==method),
                    'missed_regressions':sum(len(r['missed_defined_regressions']) for r in records if r['method']==method),
                    'retrieval_failed_batches':sum(len(r['retrieval_errors']) for r in records if r['method']==method)} for method in p['methods']}
    save(rd/'summary.json',summary);print(json.dumps(summary,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['freeze','before','after']);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();out=args.output.resolve()
    try:prepare(out) if args.action=='freeze' else execute(out,args.action)
    except Exception:
        import traceback
        if out.exists():
            with (out/f'failure-{time.time_ns()}.txt').open('x') as f:traceback.print_exc(file=f)
        raise
