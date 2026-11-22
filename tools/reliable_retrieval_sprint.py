"""Reliable retrieval sprint: development, frozen evaluation and offline replay. No generation."""
import argparse
import json
from pathlib import Path
import shutil
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import ROOT,read,save,sha,side,observations,quality
from tools.retrieval_quality_sprint import BASELINES,MODULES,time_cohort,revalidate_decisions
from sourceroi.live.config import read_config
from sourceroi.live.ingest import load_benchmark
from sourceroi.live.data_ci import digest
POLICY={'name':'title_bridge','mode':'protected','k':5,'base_k':5,'growth':.25}
LEGACY={'name':'title_bridge','mode':'replace','k':5,'base_k':5,'growth':.25}
METHODS={**BASELINES,'linked5':LEGACY,'protected5':POLICY}
OLD=ROOT/'benchmarks/retrieval-quality/sprint-v1'

def checked(out):
    p=read(out/'protocol.json')
    assert p['hash']==digest({k:v for k,v in p.items() if k!='hash'})
    assert all(sha(ROOT/n)==h for n,h in p['source_sha256'].items()),'Frozen code changed'
    return p

def develop(out):
    for name,relative in [('exposed96','development-corpus'),('exposed35','new-evaluation/corpus')]:
        cfg=read_config(OLD/relative);tasks=load_benchmark(cfg);pool=side(cfg);values={}
        for method,policy in [('original',None),('linked5',LEGACY),('protected5',POLICY)]:
            value=observations(pool,tasks,policy);values[method]=value
            q=quality(value,values['original'],tasks)
            save(out/f'development/{name}-{method}.json',{'measurements':value,'quality':q})
            print(name,method,q['fully_covered'],q['estimated_tokens'],'losses',q['lost_tasks'],flush=True)
    save(out/'development-selection.json',{'candidate':'protected5','policy':POLICY,'candidate_count':1,
        'rationale':'Smallest guard: retain original tail if it is already a title anchor or linked hop. Both prior cohorts are exposed development. No labels enter selection.',
        'selected_before_new_acquisition':True})

def freeze(out):
    # Freeze acquisition before any request for new QA rows.
    p={'version':1,'selected_policy':POLICY,'methods':METHODS,'source_sha256':{n:sha(ROOT/n) for n in MODULES+['tools/reliable_retrieval_sprint.py','tools/acquire_reliable_qa.py']},
       'selection':'One mechanism-based candidate, chosen on both EXPOSED cohorts only. No substitution after new results, including failures.',
       'acceptance':{'no_relative_reference_losses':True,'no_conflict_losses':True,'primary_max_passages':5,'max_token_ratio':1.05,'min_full_coverage_gain':1,'competitive':'Greater full coverage than every equal-five baseline with tokens <=1.05x original. Runtime overhead reported, no cutoff hidden.'},
       'new_data':{'hotpot':{'dataset':'hotpotqa/hotpot_qa','config':'distractor','split':'validation','offsets':[1000,1200,1400,1600,1800,2000],'length':100,'max_tasks':100},
        'squad':{'dataset':'rajpurkar/squad_v2','config':'squad_v2','split':'train','offsets':[80000,90000,100000,110000],'length':100,'max_answerable':30,'max_unanswerable':10},
        'selection':'First eligible row order; Hotpot all ten context articles disjoint from prior exposure and other selected families; SQuAD maximum two answerable and one unanswerable per article, disjoint prior titles, source bytes and question strings/IDs. Exclude every cached/downloaded prior row, not just prior selected questions. No selection by retrieval or chunk coverage. Same benchmark families remain a limitation.',
        'license_urls':['https://hotpotqa.github.io/','https://huggingface.co/datasets/rajpurkar/squad_v2/blob/main/README.md']},
       'timing':'Three cyclic-order passes; four-task bounded worker batches; identical pool/settings; clear analytical caches, warm OS cache; total wall/CPU incl supervision and selector overhead.',
       'cost':'Sum ceil(passage body characters/4). Actual tokenizer/provider tokens unknown unless existing approved tokenizer is available. No model launched.',
       'quality':'Literal registered-reference coverage, mean recall annotated only, multidocument full coverage; unknown references excluded from quality denominator but kept in context/time. Not generated-answer correctness or exhaustive relevance precision.',
       'boundaries':{'generations':0,'spend_usd':0,'automatic_changes':False,'release_authorization':False,'push':False},
       'failure_rule':'All errors retained, incomplete methods inconclusive; never change resource limits or tune policy on new outcomes.'}
    p['hash']=digest(p);save(out/'protocol.json',p)
    print('frozen',p['hash'],flush=True)

def evaluate(out):
    p=checked(out);cfg=read_config(out/'new-evaluation/corpus');pool=side(cfg);tasks=load_benchmark(cfg)
    expected=read(out/'new-evaluation/evaluation-freeze.json')
    assert pool['manifest']==expected['manifest'] and digest(tasks)==expected['task_hash']
    time_cohort(out,'new-public',pool,tasks,METHODS)
    checked(out)

def decisions(out):
    checked(out);cfg=read_config(out/'new-evaluation/corpus')
    revalidate_decisions(out,side(cfg),load_benchmark(cfg),{'policy':POLICY})

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('action',choices=['develop','freeze','evaluate','decisions']);ap.add_argument('--output',type=Path,required=True)
    a=ap.parse_args();out=a.output.resolve()
    try:globals()[a.action](out)
    except Exception:
        import traceback,time
        save(out/f'failure-{time.time_ns()}.json',{'traceback':traceback.format_exc()});raise
