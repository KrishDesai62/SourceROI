"""Frozen retrieval quality evaluation and recommendation revalidation. No inference."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import ROOT,read,save,sha,side,observations,quality
from sourceroi.live.config import read_config
from sourceroi.live.ingest import load_benchmark
from sourceroi.live.data_ci import freeze,digest

BASELINES={'original':None,'top6':{'name':'top_k','k':6},'top7':{'name':'top_k','k':7},'top10':{'name':'top_k','k':10},
    'mmr5':{'name':'mmr','k':5,'base_k':5,'growth':.25,'relevance_weight':.7},
    'title_rerank5':{'name':'title_bridge','mode':'anchor','k':5,'base_k':5,'growth':.25},
    'ranked_budget7':{'name':'ranked_budget','k':7,'base_k':5,'growth':.25},
    'prf_budget7':{'name':'prf_budget','k':7,'base_k':5,'growth':.25}}
CANDIDATES={'linked5':{'name':'title_bridge','mode':'replace','k':5,'base_k':5,'growth':.25},
    'linked6':{'name':'title_bridge','k':6,'base_k':5,'growth':.25},
    'linked7':{'name':'title_bridge','k':7,'base_k':5,'growth':.25}}
MODULES=['sourceroi/live/'+name+'.py' for name in ['policies','linked_retrieval','assurance','maintenance_evidence','analysis_boundary','engine','knowledge_decision','retrieve']]


def assert_frozen(out):
    p=read(out/'protocol.json');assert p['hash']==digest({k:v for k,v in p.items() if k!='hash'})
    assert all(sha(ROOT/name)==value for name,value in p['source_sha256'].items()),'Frozen implementation changed'
    return p


def prepare(out):
    out.mkdir(parents=True,exist_ok=False)
    old=ROOT/'benchmarks/token-optimization/sprint-v2';freeze(read_config(old/'corpus'),out/'development-corpus')
    cfg=read_config(out/'development-corpus');pool=side(cfg);tasks=load_benchmark(cfg)
    p={'version':1,'classification':'Old 96 tasks are exposed development. New public records acquired only after the selected policy is frozen.',
       'dataset':{'manifest':pool['manifest'],'passage_hash':digest(pool['chunks']),'task_hash':digest(tasks),'tasks':tasks},
       'baselines':BASELINES,'candidates':CANDIDATES,
       'failure_diagnosis':read(ROOT/'benchmarks/retrieval-quality/diagnosis-v1/summary.json'),
       'winner_rule':'On the old 48 development tasks require no relative reference losses, no missing/unknown results, and estimated tokens <=1.26x original (25% body-character budget plus rounding). Prefer greatest full-reference count, then lowest estimated tokens, then name. Prefer improvement, but preserve a tie/negative result if no improvement. No candidate substitution after final evaluation.',
       'policy_inputs':'Question + eligible source passages/titles/metadata only. No expected answers, reference quotes, task IDs or benchmark outcomes enter ranking/expansion.',
       'budgets':{'candidate_count':3,'baseline_count':8,'timing_repeats':3,'max_task_policy_executions':6500,'generations':0,'external_spend_usd':0},
       'new_data':{'hotpot':{'dataset':'hotpotqa/hotpot_qa','config':'distractor','split':'validation','offsets':[100],'length':100,'max_tasks':24},
                   'squad':{'dataset':'rajpurkar/squad_v2','config':'squad_v2','split':'train','offsets':[0,20000,40000,60000],'length':100,'max_answerable':8,'max_unanswerable':4},
                   'selection':'Original row order, at most two answerable and one unanswerable per SQuAD article; first disjoint Hotpot families. Exclude prior title/task IDs/exact source hashes, including previous caches and new-public supplement. Never filter for retrieval outcomes or chunk quote coverage.',
                   'license':'CC BY-SA 4.0','license_urls':['https://hotpotqa.github.io/','https://huggingface.co/datasets/rajpurkar/squad_v2/blob/main/README.md'],
                   'unknown':'SQuAD impossible labels apply to supplied paragraph, not necessarily whole mixed corpus. Include as missing-reference/uncertainty cases; no answer-rejection accuracy without generation.'},
       'quality':'Full quote coverage and mean reference recall on annotated tasks; unknown reference cases separate. Report every lost/gained task and multi-document coverage. No answer accuracy claim.',
       'cost':'Estimated body tokens=sum ceil(chars/4); actual tokenizer/provider tokens unavailable without supported active tokenizer. Never relabel estimates.',
       'timing':'Three cyclic-order matched passes per cohort. Clear analytical caches, warm OS caches, four-task batches. Selector/total wall/CPU and all failures retained.',
       'recommendations':'Freeze query-history-only intervention candidates before seeing their ablation outcomes; exact version-bound existing decision engine and equally maintained conventional constraints, no apply/approval.',
       'source_sha256':{name:sha(ROOT/name) for name in MODULES+['tools/retrieval_quality_sprint.py']}}
    p['hash']=digest(p);save(out/'protocol.json',p)
    prior=read(old/'evidence-manifest.json')
    preserved={name:sha(ROOT/name) for name in prior if not name.startswith('sourceroi/') and name!='README.md'}
    for path in ROOT.glob('*.md'):
        if path.name!='README.md':preserved[str(path.relative_to(ROOT))]=sha(path)
    save(out/'historical-hashes.json',preserved)
    print(json.dumps({'protocol_hash':p['hash'],'methods':len(BASELINES)+len(CANDIDATES),'development_tasks':len(tasks)}),flush=True)


def develop(out):
    p=assert_frozen(out);folder=out/'development';folder.mkdir(exist_ok=False)
    cfg=read_config(out/'development-corpus');pool=side(cfg);tasks=load_benchmark(cfg)
    dev=[t for t in tasks if t['split']=='development'];other=[t for t in tasks if t['split']=='heldout']
    results={};metrics={}
    for name,policy in {**BASELINES,**CANDIDATES}.items():
        value=observations(pool,dev,policy);results[name]=value;metrics[name]=quality(value,results['original'],dev)
        save(folder/(name+'.json'),{'policy':policy,'measurements':value,'quality':metrics[name]})
        print(name,'coverage',metrics[name]['fully_covered'],'/',len(dev),'tokens',metrics[name]['estimated_tokens'],'losses',len(metrics[name]['lost_tasks']),flush=True)
    eligible=[name for name in CANDIDATES if metrics[name]['relative_quality_pass'] and metrics[name]['estimated_tokens']<=1.26*metrics['original']['estimated_tokens']]
    winner=min(eligible,key=lambda name:(-metrics[name]['fully_covered'],metrics[name]['estimated_tokens'],name)) if eligible else None
    save(out/'winner-freeze.json',{'winner':winner,'policy':CANDIDATES.get(winner),'quality':metrics,'protocol_hash':p['hash'],
        'selected_before_new_data_acquisition':True,'implementation_sha256':p['source_sha256']})
    selected={**BASELINES,**({winner:CANDIDATES[winner]} if winner else {})};whole={};confirmation={}
    for name,policy in selected.items():
        value=observations(pool,other,policy);confirmation[name]=value
        whole[name]={'rows':results[name]['rows']+value['rows'],'complete':results[name]['complete'] and value['complete'],
                     'errors':results[name]['errors']+value['errors']}
        save(folder/('exposed-confirmation-'+name+'.json'),{'measurements':value,'quality':quality(value,confirmation['original'],other)})
    save(out/'development-summary.json',{'winner':winner,'tasks':len(tasks),'quality':{name:quality(value,whole['original'],tasks) for name,value in whole.items()},
        'classification':'Previously exposed development, including the historically named heldout half.'})
    time_cohort(out,'exposed',pool,tasks,selected)


def time_cohort(out,name,pool,tasks,methods):
    folder=out/(name+'-timing');folder.mkdir(exist_ok=False);rows=[]
    for repeat in range(3):
        names=list(methods);names=names[repeat:]+names[:repeat]
        baseline=None;measured={}
        for method in names:
            value=observations(pool,tasks,methods[method]);measured[method]=value
            save(folder/f'{repeat}-{method}.json',value)
        baseline=measured['original']
        for method,value in measured.items():
            rows.append({'repeat':repeat,'method':method,'quality':quality(value,baseline,tasks),
               **{key:value[key] for key in ['complete','errors','wall_ms','cpu_seconds','selection_wall_ms','selection_cpu_ms']}})
        print(name,'timing repetition',repeat,'complete',flush=True)
    save(folder/'summary.json',rows)
    return rows


def validate_new(out):
    p=assert_frozen(out);winner=read(out/'winner-freeze.json');cfg=read_config(out/'new-evaluation/corpus')
    pool=side(cfg);tasks=load_benchmark(cfg)
    expected=read(out/'new-evaluation/evaluation-freeze.json')
    assert pool['manifest']==expected['manifest'] and digest(tasks)==expected['task_hash']
    methods={**BASELINES,**({winner['winner']:winner['policy']} if winner['winner'] else {})}
    timing=time_cohort(out,'new-public',pool,tasks,methods)
    quality_map={r['method']:r['quality'] for r in timing if r['repeat']==0}
    save(out/'new-public-summary.json',{'tasks':len(tasks),'annotated_tasks':sum(bool(t['evidence']) for t in tasks),
         'unknown_reference_tasks':sum(not t['evidence'] for t in tasks),'quality':quality_map,
         'policy_frozen_before_download':True,'independence':'Newly acquired publisher-authored public QA, title/task/hash exclusions; policy frozen before acquisition. Not independent customer/semantic/release review.'})
    revalidate_decisions(out,pool,tasks,winner)


def revalidate_decisions(out,pool,tasks,winner):
    from tools.benchmark_knowledge_decision import workspace
    from sourceroi.live.knowledge_decision import run
    rd=out/'decisions';rd.mkdir(exist_ok=False);summaries=[]
    for policy_name,policy in [('original',None),('improved',winner['policy'])]:
        for case,opts in [('redundant',{}),('changed',{'changed':True}),('conflicting',{'conflict':True}),('missing_labels',{'unsupported':True})]:
            # Bootstrap existing fixtures unchanged, then freeze a fresh actual policy identity.
            root=rd/(policy_name+'-'+case);_,cfg,_=workspace(root,unsupported=opts.get('unsupported',False))
            public=read(root/'project.json')
            if policy is not None:public['settings']['retrieval_policy']=policy
            (root/'project.json').write_text(json.dumps(public,indent=2))
            cfg=read_config(root);snapshot='b'*32;frozen=root/'.sourceroi/snapshots'/snapshot;freeze(cfg,frozen)
            if opts.get('changed'):
                (root/'sources/policy/returns.txt').write_text('Returns period is 14 days.\n')
                (root/'sources/duplicate/returns-copy.txt').write_text('Returns period is 14 days.\n')
            if opts.get('conflict'):(root/'sources/conflict/disagreement.txt').write_text('Returns period is 99 days.\n')
            request={'snapshot_id':snapshot,'alternatives':[{'name':'without_duplicate','corpus':'baseline','exclude_sources':['duplicate']},
                {'name':'without_policy','corpus':'baseline','exclude_sources':['policy']},
                {'name':'without_warranty','corpus':'baseline','exclude_sources':['warranty']},
                {'name':'joint','corpus':'baseline','exclude_sources':['policy','warranty']},
                {'name':'updated','corpus':'candidate'}]}
            expectations={'policy':'KEEP','warranty':'KEEP','duplicate':'UPDATE' if opts.get('changed') else 'REVIEW' if opts.get('conflict') or opts.get('unsupported') else 'REMOVE','conflict':'REVIEW'}
            save(root/'revalidation-protocol.json',{'request':request,'expected_actions':expectations,'origin':'Existing authored fixture expectations, frozen before this engine run; not independent accuracy.'})
            result=run(read_config(frozen),read_config(root),request)
            save(root/'result.json',result)
            recommendations={r['id']:r['recommendation'] for r in result['recommendations'] if r['level']=='source'}
            summaries.append({'policy':policy_name,'case':case,'actions':recommendations,'expected_actions':expectations,
                 'action_matches':sum(recommendations.get(key)==value for key,value in expectations.items()),
                 'verdict_ties':sum(e['verdict']==e['conventional']['verdict'] for e in result['experiments']),
                 'experiments':len(result['experiments']),'overhead':result['overhead'],'release_authorized':result['release_authorized']})
    save(rd/'fixture-summary.json',summaries)
    # Question-only observation frequency chooses interventions BEFORE reading their losses.
    supported=[t for t in tasks if t['evidence']]
    if not supported or len(supported)>50:return
    root=rd/'new-public';shutil.copytree(out/'new-evaluation/corpus',root,ignore=shutil.ignore_patterns('.sourceroi'))
    public=read(root/'project.json');public['settings']['retrieval_policy']=winner['policy'] or {'name':'original'}
    (root/'project.json').write_text(json.dumps(public,indent=2))
    (root/'benchmark.jsonl').write_text(''.join(json.dumps(t)+'\n' for t in supported));(root/'snapshot.json').unlink(missing_ok=True)
    cfg=read_config(root);snapshot='c'*32;frozen=root/'.sourceroi/snapshots'/snapshot;freeze(cfg,frozen)
    observed=observations(side(cfg),supported,winner['policy']);counts={did:0 for did in pool['manifest']}
    for row in observed['rows']:
        for cid in row['retrieved_chunk_ids']:counts[cid.split('#chunk')[0]]+=1
    low=sorted(counts,key=lambda did:(counts[did],did))[:2];high=max(counts,key=lambda did:(counts[did],did))
    request={'snapshot_id':snapshot,'alternatives':[{'name':'remove_low1','corpus':'baseline','exclude_documents':low[:1]},
        {'name':'remove_low2','corpus':'baseline','exclude_documents':low[1:2]},
        {'name':'joint_low','corpus':'baseline','exclude_documents':low},
        {'name':'remove_high','corpus':'baseline','exclude_documents':[high]},
        {'name':'current_version','corpus':'candidate'}]}
    save(root/'intervention-protocol.json',{'selection':'Query-only retrieval frequency, no expected answers/reference quotes used to choose low/high documents.',
        'scope':'New externally annotated supported-task subset only; unsupported cases remain in full retrieval evaluation. Still workload-conditioned redundancy, not safety beyond these tasks.',
        'tasks':[t['id'] for t in supported],'counts':counts,'request':request})
    # Controlled data version; never presented as a genuine published fact update.
    target=root/('sources/'+low[0].split('::')[0]+'/'+low[0].split('::')[1]);target.write_text(target.read_text()+'\nControlled unrelated appendix zqxv 1741.\n')
    result=run(read_config(frozen),read_config(root),request);save(root/'result.json',result)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['freeze','develop','validate']);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();out=args.output.resolve()
    try:
        if args.action=='freeze':prepare(out)
        elif args.action=='develop':develop(out)
        else:validate_new(out)
    except Exception:
        import traceback
        if out.exists():
            with (out/f'failure-{time.time_ns()}.txt').open('x') as f:traceback.print_exc(file=f)
        raise
