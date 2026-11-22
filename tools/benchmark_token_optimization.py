"""Frozen, offline, question-only context-selection evaluation; no generation."""
import argparse
from copy import deepcopy
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import random
import resource
import statistics
import sys
import time
import traceback

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sourceroi.live.config import read_config
from sourceroi.live.ingest import load_benchmark,scan_sources
from sourceroi.live.data_ci import freeze,digest
from sourceroi.live.analysis_boundary import call,public
from sourceroi.live.knowledge_decision import Alternative
from sourceroi.live import parser_boundary

BASELINES={
 'original':None,'top1':{'name':'top_k','k':1},'top3':{'name':'top_k','k':3},
 'top4':{'name':'top_k','k':4},'top10':{'name':'top_k','k':10},'top20':{'name':'top_k','k':20},
 'threshold':{'name':'threshold','ratio':0.5,'k':5},
 'passage_coverage':{'name':'passage_coverage','k':5},
 'evidence_aware_fallback':{'name':'evidence_aware','k':5,'fallback':True}}
CANDIDATES={f'guarded{k}':{'name':'guarded_coverage','k':5,'min_keep':k} for k in (2,3,4)}
MODULES=['sourceroi/live/policies.py','sourceroi/live/evidence.py','sourceroi/live/engine.py',
         'sourceroi/live/knowledge_decision.py','tools/benchmark_token_optimization.py']


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read(path):return json.loads(Path(path).read_text())
def save(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x') as f:json.dump(value,f,indent=2);f.write('\n')
def clear():
    with parser_boundary._CACHE_LOCK:parser_boundary._CACHE.clear();parser_boundary._CACHE_SIZES.clear()
def cpu():return sum(resource.getrusage(w).ru_utime+resource.getrusage(w).ru_stime for w in (resource.RUSAGE_SELF,resource.RUSAGE_CHILDREN))
def side(cfg):
    docs,chunks=scan_sources(cfg)
    return {'cfg':{'sources':public(cfg)['sources'],'settings':cfg.get('settings',{})},'chunks':chunks,
            'manifest':{d['id']:d['fingerprint'] for d in docs}}


def observations(s,tasks,policy):
    clear();started=time.perf_counter();started_cpu=cpu();rows=[];errors=[];calls=[]
    alternative=Alternative(name='measurement',corpus='baseline',policy=policy).model_dump()
    for index in range(0,len(tasks),4):
        group=tasks[index:index+4];t=time.perf_counter()
        try:
            result=call('knowledge_measure',baseline=s,candidate=s,tasks=group,alternatives=[alternative],measure_timings=True)[0]['tasks']
            assert [r['task_id'] for r in result]==[t['id'] for t in group]
            known={c['id']:c for c in s['chunks']}
            for row in result:
                assert all(i in known for i in row['retrieved_chunk_ids'])
                assert row['context_characters']==sum(len(known[i]['text']) for i in row['retrieved_chunk_ids'])
            rows+=result
        except Exception as exc:errors.append({'task_ids':[t['id'] for t in group],'error':str(exc)})
        calls.append({'task_ids':[t['id'] for t in group],'wall_ms':1000*(time.perf_counter()-t)})
    return {'rows':rows,'errors':errors,'complete':not errors and len(rows)==len(tasks),
            'wall_ms':1000*(time.perf_counter()-started),'cpu_seconds':cpu()-started_cpu,
            'selection_wall_ms':sum(r['selection_wall_ms'] for r in rows),
            'selection_cpu_ms':sum(r['selection_cpu_ms'] for r in rows),'worker_calls':calls,
            'actual_context_tokens':None,'provider_prompt_tokens':None,'provider_completion_tokens':None,
            'provider_total_tokens':None,'answer_accuracy':None}


def quality(result,baseline,tasks):
    before={r['task_id']:r for r in baseline['rows']};after={r['task_id']:r for r in result['rows']}
    missing=sorted(set(before)-set(after));loss=[];conflict_loss=[]
    for tid in sorted(set(before)&set(after)):
        a,b=before[tid],after[tid]
        if a['reference_coverage'] is not None and b['reference_coverage'] is not None and b['reference_coverage']<a['reference_coverage']:loss.append(tid)
        if a['potential_conflicts'] and not b['potential_conflicts']:conflict_loss.append(tid)
    unknown=[r['task_id'] for r in result['rows'] if r['reference_coverage'] is None]
    multi={t['id'] for t in tasks if len({e['document_id'] for e in t.get('evidence',[])})>1}
    return {'tasks':len(tasks),'complete':result['complete'],'missing_tasks':missing,'unknown_references':unknown,
            'lost_tasks':loss,'lost_conflict_signals':conflict_loss,
            'fully_covered':sum(r['reference_coverage']==1 for r in result['rows']),
            'mean_reference_coverage':statistics.mean(r['reference_coverage'] for r in result['rows'] if r['reference_coverage'] is not None) if result['rows'] and not unknown else None,
            'multi_document_tasks':len(multi),'multi_document_fully_covered':sum(r['task_id'] in multi and r['reference_coverage']==1 for r in result['rows']),
            'multi_document_regressions':sorted(set(loss)&multi),
            'characters':sum(r['context_characters'] for r in result['rows']) if result['complete'] else None,
            'estimated_tokens':sum(r['estimated_context_tokens'] for r in result['rows']) if result['complete'] else None,
            'selected_passages':sum(len(r['retrieved_chunk_ids']) for r in result['rows']),
            'absolute_quality_pass':result['complete'] and not unknown and all(r['reference_coverage']==1 for r in result['rows']),
            'relative_quality_pass':result['complete'] and not missing and not unknown and not loss and not conflict_loss}


def robustness():
    def chunk(i,text,**extra):return {'id':f's::{i}#0','document_id':f's::{i}','source_id':'s','title':'Return policy','text':text,**extra}
    def task(question,refs):return {'id':'probe','question':question,'expected':'UNMEASURED','evidence':refs}
    ref=lambda doc,quote:{'document_id':'s::'+doc,'quote':quote}
    ordinary=[chunk('returns','Return policy period is 30 days.'),chunk('warranty','Warranty duration is 365 days.')]
    cases=[]
    def add(name,chunks,t,expected):
        cases.append({'name':name,'side':{'cfg':{'sources':[{'id':'s'}],'settings':{'max_chunks':5}},'chunks':chunks,
                    'manifest':{c['document_id']:'current-v1' for c in chunks}},'task':t,'expected':expected})
    add('multi_document',ordinary,task('What are the return policy period and warranty duration?',
         [ref('returns','30 days'),ref('warranty','365 days')]),'coverage1')
    add('contradiction',ordinary+[chunk('conflict','Return policy period is 14 days.')],
        task('What is the return policy period?',[ref('returns','30 days')]),'conflict')
    add('redundant_distinct_document',ordinary+[chunk('copy','Return policy period is 30 days.')],
        task('What is the return policy period?',[ref('returns','30 days')]),'coverage1')
    add('updated_fact',[chunk('returns','Return policy period is 14 days.')],
        task('What is the return policy period?',[ref('returns','30 days')]),'coverage0')
    pinned=task('What is the return policy period?',[{**ref('returns','30 days'),'document_version':'old-v0'}])
    add('pinned_old_version',ordinary,pinned,'coverage0')
    scoped=task('What is the return policy period?',[ref('new','14 days')]);scoped['scope']={'as_of':'2026-11-15'}
    add('superseded_version',[chunk('old','Return policy period is 30 days.',effective_to='2020-01-01'),
         chunk('new','Return policy period is 14 days.',effective_from='2025-01-01')],scoped,'coverage1')
    add('unsupported_question',ordinary,task('What is the lunar insurance amount?',[]),'unknown')
    # An individual-passage safety observation cannot establish joint safety.
    add('complementary_quotes_same_document',[chunk('a','Return policy period is 30 days.'),chunk('b','Warranty duration is 365 days.')],
        task('What are the return policy period and warranty duration?',[ref('a','30 days'),ref('b','365 days')]),'coverage1')
    return cases


def freeze_protocol(out):
    out.mkdir(parents=True,exist_ok=False)
    old=ROOT/'benchmarks/empirical/sprint-v3';original=read(old/'run/baseline.json')['rows'];raw=read(old/'run/E-context.json')
    actual={'original':sum(r['estimated_context_tokens'] for r in original)}
    for value in raw:actual[value['policy']['name']]=sum(r['estimated_context_tokens'] for r in value['rows'])
    assert actual=={'original':64915,'top_k':14121,'passage_coverage':30348}
    assert [len(v['lost_tasks']) for v in raw]==[29,13]
    cfg=read_config(old/'corpus');freeze(cfg,out/'corpus');cfg=read_config(out/'corpus');s=side(cfg);tasks=load_benchmark(cfg)
    protocol={'version':1,'seed':1729,'classification':'EXPOSED_DEVELOPMENT_ONLY_NO_INDEPENDENT_CONFIRMATION',
       'independence':'All 96 questions/corpus previously exposed. The named heldout half is confirmation within an exposed dataset only. No independently administered new labels/tasks supplied; no generalization or independent quality claim.',
       'dataset':{'manifest':s['manifest'],'passage_hash':digest(s['chunks']),'task_hash':digest(tasks),'tasks':tasks,
                  'source_count':2,'document_count':len(s['manifest']),'passage_count':len(s['chunks'])},
       'baseline_policies':BASELINES,'candidate_policies':CANDIDATES,
       'selection_inputs':'Question, passage text/title/identity, source metadata and explicit applicability scope only. Labels/reference quotes/task IDs/ablation answers never enter the selector.',
       'accounting':'Sum ceil(passage body characters/4) per selected passage; same definition as historical 64,915. No tokenizer packages installed; no tokenizer server/model started. Actual/provider categories null.',
       'quality':{'relative':'No task coverage decrease, no missing/unknown outcomes, no baseline conflict signal lost.',
                  'absolute':'Complete registered quote coverage on EVERY task. Baseline incomplete quality is reported, never promoted to absolute success.'},
       'winner_rule':'Evaluate all fixed candidates on existing 48 development tasks. Among relatively qualified guarded candidates with fewer estimated tokens than original, choose minimum tokens then name. Freeze winner before the other 48. No alternative candidate promotion after confirmation failure. Separately report absolute eligibility and cheapest qualified conventional baseline.',
       'timing':'Three cyclic-order matched repetitions on all 96, winner and all fixed baselines; analytical caches cleared each method, warm OS caches. Same four-task batches. Selection CPU/wall measured in bounded worker; total wall/CPU includes supervision, transfer and grading. Empty-worker startup+protocol probe separately, not pure fork time.',
       'budget':{'candidate_configurations':3,'baseline_configurations':9,'development_tasks':48,'confirmation_tasks':48,
                 'timing_repeats':3,'max_task_policy_executions':4000,'generation_calls':0,'external_spend_usd':0},
       'failures':'Preserve every exception/missing task; failed batches are INCONCLUSIVE, never counted as savings or quality passes. No hidden retries or fallback to a different candidate.',
       'robustness_cases':robustness(),'code_sha256':{m:sha(ROOT/m) for m in MODULES},
       'historical_raw_check':actual,'historical_52_6_percent':'Exploratory total usage, only 1/3 supported correct in both arms; not quality-preserving savings.',
       'reproduce':['workspace/design-partner/venv/bin/python tools/benchmark_token_optimization.py freeze --output NEW_DIR',
                    'workspace/design-partner/venv/bin/python tools/benchmark_token_optimization.py run --output NEW_DIR']}
    protocol['hash']=digest(protocol);save(out/'protocol.json',protocol)
    protected=list(ROOT.glob('*.md'))+list(ROOT.glob('SOURCEROI_*'))+[q for q in old.rglob('*') if q.is_file() and '.sourceroi' not in q.parts and 'changes' not in q.relative_to(old).parts]
    save(out/'historical-hashes.json',{str(p.relative_to(ROOT)):sha(p) for p in sorted(set(protected))})
    save(out/'audit.json',{'historical_raw_verified':actual,'historical_losses':[29,13],'corpus_sha256':digest(s['manifest']),
        'local_tokenizer_libraries':{name:bool(importlib.util.find_spec(name)) for name in ['tokenizers','tiktoken','sentencepiece','llama_cpp']},
        'baseline_failure_mechanism':'Top1 drops 28 Hotpot and 1 SQuAD task; greedy query coverage stops after lexical coverage, which does not guarantee the second hop or supporting quote. Existing utility retokenizes all candidate passages per utility comparison; caching preserves that algorithm.',
        'previous_pruning_leakage':'The previous 376-document pruning used all labels. It is NOT an input or a lookup table for this selector. Entire original corpus retained.',
        'native_generation':'Disabled; existing model/runtime files never launched.'})
    print(json.dumps({'protocol_hash':protocol['hash'],'tasks':len(tasks),'documents':len(s['manifest']),'passages':len(s['chunks'])}),flush=True)


def run(out):
    p=read(out/'protocol.json');assert p['hash']==digest({k:v for k,v in p.items() if k!='hash'})
    assert all(sha(ROOT/m)==h for m,h in p['code_sha256'].items()),'Frozen source changed'
    rd=out/'run';rd.mkdir(exist_ok=False);started=time.perf_counter()
    cfg=read_config(out/'corpus');s=side(cfg);tasks=load_benchmark(cfg)
    assert s['manifest']==p['dataset']['manifest'] and digest(tasks)==p['dataset']['task_hash']
    dev=[t for t in tasks if t['split']=='development'];other=[t for t in tasks if t['split']=='heldout']
    methods={**BASELINES,**CANDIDATES};development={};qualities={}
    for name,policy in methods.items():
        value=observations(s,dev,policy);development[name]=value
        qualities[name]=quality(value,development['original'],dev)
        save(rd/('development-'+name+'.json'),{'policy':policy,'measurements':value,'quality':qualities[name]})
        print('development',name,qualities[name]['estimated_tokens'],'losses',len(qualities[name]['lost_tasks']),flush=True)
    eligible=[name for name in CANDIDATES if qualities[name]['relative_quality_pass'] and qualities[name]['estimated_tokens']<qualities['original']['estimated_tokens']]
    winner=min(eligible,key=lambda name:(qualities[name]['estimated_tokens'],name)) if eligible else None
    frozen={'winner':winner,'policy':methods[winner] if winner else None,'development_quality':qualities,
            'selected_before_confirmation':True,'rule':p['winner_rule'],'source_protocol_hash':p['hash']}
    save(out/'winner-freeze.json',frozen)
    selected={**BASELINES,**({winner:methods[winner]} if winner else {})}
    all_results={};confirmation={}
    for name,policy in selected.items():
        value=observations(s,other,policy);confirmation[name]=value
        all_results[name]={'rows':development[name]['rows']+value['rows'],
            'complete':development[name]['complete'] and value['complete'],'errors':development[name]['errors']+value['errors']}
        save(rd/('confirmation-'+name+'.json'),{'policy':policy,'measurements':value,
             'quality':quality(value,confirmation['original'],other)})
    all_quality={name:quality(value,all_results['original'],tasks) for name,value in all_results.items()}
    timing=[]
    for repeat in range(3):
        names=list(selected);names=names[repeat:]+names[:repeat]
        for name in names:
            value=observations(s,tasks,selected[name]);q=quality(value,all_results['original'],tasks)
            canonical={r['task_id']:r['retrieved_chunk_ids'] for r in all_results[name]['rows']}
            assert all(canonical[r['task_id']]==r['retrieved_chunk_ids'] for r in value['rows'])
            save(rd/f'timing-{repeat}-{name}.json',value)
            timing.append({'repeat':repeat,'method':name,**{k:v for k,v in value.items() if k not in ('rows','worker_calls')},'quality':q})
        print('timing repetition',repeat,'complete',flush=True)
    probes=[]
    for _ in range(3):
        clear();t=time.perf_counter();call('knowledge_measure',baseline=s,candidate=s,tasks=[],alternatives=[Alternative(name='empty',corpus='baseline').model_dump()])
        probes.append(1000*(time.perf_counter()-t))
    checks=[]
    for case in p['robustness_cases']:
        for name,policy in {'original':None,'conventional_top4':BASELINES['top4'],'guarded_selected':methods.get(winner,CANDIDATES['guarded4'])}.items():
            value=observations(case['side'],[case['task']],policy)
            row=value['rows'][0] if value['rows'] else None;expected=case['expected']
            passed=row is not None and (row['reference_coverage']==1 if expected=='coverage1' else row['reference_coverage']==0 if expected=='coverage0' else row['reference_coverage'] is None if expected=='unknown' else bool(row['potential_conflicts']))
            checks.append({'case':case['name'],'method':name,'expected':expected,'passed':passed,'result':value})
    save(rd/'robustness.json',checks);save(rd/'timing-summary.json',timing)
    # Cached conventional algorithm must reproduce exact earlier selections.
    historical=read(ROOT/'benchmarks/empirical/sprint-v3/run/E-passage_coverage.json')['rows']
    old_ids={r['task_id']:r['retrieved_chunk_ids'] for r in historical};new_ids={r['task_id']:r['retrieved_chunk_ids'] for r in all_results['passage_coverage']['rows']}
    parity=old_ids==new_ids
    save(rd/'passage-coverage-equivalence.json',{'tasks':96,'exact_selected_ids_match':parity,'mismatched_tasks':[k for k in old_ids if old_ids[k]!=new_ids.get(k)]})
    qualified_baselines=[name for name in BASELINES if all_quality[name]['relative_quality_pass']]
    cheapest=min(qualified_baselines,key=lambda name:(all_quality[name]['estimated_tokens'],name)) if qualified_baselines else None
    result={'protocol_hash':p['hash'],'winner':winner,'quality':all_quality,'development_quality':qualities,
        'confirmation_quality':{name:quality(value,confirmation['original'],other) for name,value in confirmation.items()},
        'cheapest_relative_qualified_conventional':cheapest,
        'exceeds_conventional_context_tokens':bool(winner and cheapest and all_quality[winner]['relative_quality_pass'] and all_quality[winner]['estimated_tokens']<all_quality[cheapest]['estimated_tokens']),
        'passage_coverage_equivalence':parity,'empty_worker_startup_protocol_ms':probes,
        'runtime':{name:{'wall_ms_mean':statistics.mean(r['wall_ms'] for r in timing if r['method']==name),
                         'cpu_seconds_mean':statistics.mean(r['cpu_seconds'] for r in timing if r['method']==name),
                         'selection_wall_ms_mean':statistics.mean(r['selection_wall_ms'] for r in timing if r['method']==name),
                         'selection_cpu_ms_mean':statistics.mean(r['selection_cpu_ms'] for r in timing if r['method']==name),
                         'worker_calls_per_pass':24,'failed_batches':sum(len(r['errors']) for r in timing if r['method']==name)} for name in selected},
        'robustness_passes':sum(r['passed'] for r in checks),'robustness_checks':len(checks),
        'total_wall_seconds':time.perf_counter()-started,'actual_context_tokens':None,'provider_tokens':None,
        'real_generations':0,'external_spend_usd':0,'independent_heldout':'UNAVAILABLE / UNVERIFIED','generated_answer_accuracy':'UNKNOWN / BLOCKED'}
    save(out/'summary.json',result)
    historic=read(out/'historical-hashes.json');save(out/'historical-integrity.json',{'checked':len(historic),'mismatches':[path for path,h in historic.items() if sha(ROOT/path)!=h]})
    render(out);print(json.dumps(result,indent=2),flush=True)


def render(out):
    s=read(out/'summary.json');p=read(out/'protocol.json');q=s['quality'];winner=s['winner'];base=q['original'];candidate=q.get(winner);rows=[];table=[];failures=[]
    for name,value in q.items():
        runtime=s['runtime'][name];reduction=100*(base['estimated_tokens']-value['estimated_tokens'])/base['estimated_tokens'] if value['estimated_tokens'] is not None else None
        rows.append({'dataset_hash':digest(p['dataset']['manifest']),'task_hash':p['dataset']['task_hash'],'configuration':name,
             'policy':json.dumps(({**BASELINES,**CANDIDATES})[name]),'tasks':96,'baseline_estimated_tokens':base['estimated_tokens'],
             'candidate_estimated_tokens':value['estimated_tokens'],'reduction_percent':reduction,'context_characters':value['characters'],
             'selected_passages':value['selected_passages'],'fully_covered_tasks':value['fully_covered'],'registered_tasks':96,
             'mean_reference_coverage':value['mean_reference_coverage'],'regression_count':len(value['lost_tasks']),
             'multi_document_fully_covered':value['multi_document_fully_covered'],'multi_document_tasks':value['multi_document_tasks'],
             'relative_quality_pass':value['relative_quality_pass'],'absolute_quality_pass':value['absolute_quality_pass'],
             'actual_context_tokens':None,'provider_total_tokens':None,'answer_accuracy':None,
             **runtime,'independence':'Previously exposed development only','evidence':str(out/'run'/('confirmation-'+name+'.json'))})
        table.append(f"| {name} | {value['characters']} | {value['estimated_tokens']} | {value['fully_covered']}/96 | {len(value['lost_tasks'])} | {value['multi_document_fully_covered']}/{value['multi_document_tasks']} | {runtime['wall_ms_mean']/1000:.3f} | {runtime['selection_wall_ms_mean']/1000:.3f} |")
        if value['lost_tasks'] or not value['complete']:failures.append(f"- **{name}**: relative losses {value['lost_tasks']}; missing {value['missing_tasks']}. Relative constraint FAILED.")
    with (ROOT/'TOKEN_OPTIMIZATION_COMPARISON.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    baseline_conventional=s['cheapest_relative_qualified_conventional']
    relative=bool(candidate and candidate['relative_quality_pass'] and candidate['estimated_tokens']<base['estimated_tokens'])
    absolute=bool(candidate and candidate['absolute_quality_pass'])
    reduction=100*(base['estimated_tokens']-candidate['estimated_tokens'])/base['estimated_tokens'] if candidate else None
    reduction_label=f'{reduction:.3f}%' if reduction is not None else 'UNDEFINED (no qualified candidate)'
    result=f'''# SourceROI token optimization results

**Development-only retrieval evidence; generated-answer accuracy UNKNOWN.** Actual tokenizer, provider prompt/completion/total tokens and model cost savings are unmeasured. New generations 0, external spend $0. Native/model execution and release gates remain unchanged.

## Outcome

Development-selected guarded candidate: **{winner}**. Relative registered-evidence constraint: **{'PASS' if relative else 'FAIL / NO QUALIFIED SAVING'}**. Absolute complete-reference constraint: **{'PASS' if absolute else 'FAIL'}**. Independent heldout confirmation: **UNAVAILABLE / UNVERIFIED**. Existing 48/48 split is previously exposed; it is not new independent validation.

Original: **{base['estimated_tokens']} estimated context tokens**, {base['characters']} characters, full registered evidence {base['fully_covered']}/96 tasks. Candidate: **{candidate['estimated_tokens'] if candidate else 'none'} estimated tokens**, {candidate['characters'] if candidate else 'none'} characters, full registered evidence {candidate['fully_covered'] if candidate else 'none'}/96. Reduction: **{reduction_label} of the original {base['estimated_tokens']}** when a candidate exists; this is an estimated retrieved-body count, not actual LLM usage. Candidate lost tasks: {candidate['lost_tasks'] if candidate else 'not evaluated'}. A relative pass preserves an incomplete baseline; it is not absolute task sufficiency or generated-answer correctness.

Cheapest conventional method meeting the relative constraint over all 96: **{baseline_conventional}**, {q[baseline_conventional]['estimated_tokens'] if baseline_conventional else 'unknown'} estimated tokens. Candidate beats its context count: **{s['exceeds_conventional_context_tokens']}**. No superiority is inferred from beating top1/coverage methods that fail their quality constraint. Conventional policies were fixed in the original protocol, not weakened after seeing outcomes. This conventional minimum is descriptive over the exposed final dataset; it is not an independently selected production champion.

## Comparison

All methods use the full unchanged corpus: **496 documents, 549 passages, 96 annotated questions**, with identical routing, applicability and frozen task definitions. Original means full configured BM25 top-five retrieval, not all-corpus or all-ranked context. Top10/top20 provide competent larger retrieval alternatives. No prior label-informed document pruning is used. Multiple references or repeated timing runs are not independent samples.

| Method | Characters | Estimated tokens | Full quote coverage | Tasks losing coverage | Multi-document full coverage | Total seconds | Selector seconds |
|---|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(table)}

Runtime means are three matched cyclic-order passes of all 96 tasks, with cold analytical caches and warm OS caches. Every pass uses 24 bounded four-task operations. Total wall and reaped-child CPU include supervision, transfer, routing, grading and startup. Selector wall/CPU is measured inside the worker around selection including BM25, excluding routing and post-selection grading. Individual timing rows, CPU totals and failures are preserved in `run/timing-*.json`. Empty fixed-worker startup plus payload/protocol overhead (not pure fork cost): {s['empty_worker_startup_protocol_ms']} ms. Whole sprint run: {s['total_wall_seconds']:.3f} seconds. No developer time or model inference cost was measured. Context savings alone do not establish lower net operational cost; model savings cannot be balanced against selector CPU without authorized inference measurements.

## Implementation and quality

`guarded_coverage` is opt-in. It retains top-k for possible multi-hop/role relations, temporal/explicit scope, uncertain evidence screens, absent direct top-document title anchors, or incomplete lexical query coverage. Otherwise it keeps a fixed protected prefix of 2/3/4 passages. This is a lexical heuristic, not semantic assurance. Exact same-document, same-metadata contained passages may be removed; cross-document duplicates and conflicting quantities retain their identities. Original passage text is never rewritten. Tight character budgets fail closed rather than silently discarding guarded evidence. The default retrieval policy is unchanged.

The existing greedy passage coverage algorithm now caches token signatures and per-query term frequencies instead of recomputing them in every candidate comparison. Exact historical selected-ID equivalence across all 96 questions: **{s['passage_coverage_equivalence']}**. This verifies policy preservation, not old-versus-new matched speedup. Historical 113.5-second timing used different conditions and is not claimed as a controlled speed improvement.

Policies and thresholds were frozen before this sprint's comparisons. All three fixed candidate variants were evaluated on the 48 development questions; the least estimated-token candidate passing every relative constraint was frozen before evaluating the other 48. Unselected candidate validation outcomes are not used to replace a failed winner. Frozen development outcomes are in `winner-freeze.json`. The previously exposed split and audit knowledge limit generalization; no independently authored new benchmark questions or externally administered source-owner review was obtained. Published original QA annotations retain their original attribution; they do not independently validate this sprint's selected policy.

Authored robustness checks: **{s['robustness_passes']}/{s['robustness_checks']}**, covering multi-document dependencies, redundant distinct documents, contradictory numeric statements, updated facts, pinned old versions, superseded source scope and unsupported questions. Raw expectations were frozen before execution in the protocol. Missing references are unknown, not successful support; contradictions remain uncertainty, not truth resolution. These tests are synthetic policy-conformance checks, not independent semantic accuracy. See `run/robustness.json` for every outcome.

## Accounting, evidence and reproduction

Estimated tokens sum ceil(passage-body characters/4). Actual offline tokenizer libraries were unavailable; no model/tokenizer server was started and no package or dataset was downloaded. Actual context tokens, prompt scaffolding/output tokens, independent answer correctness and monetary savings remain UNKNOWN. Historical exploratory 52.6% total-token reduction remains historical and did not establish sufficient answer quality. Historical files are checked in `historical-integrity.json`; corpus/task identities and all source-code hashes are in `protocol.json` (hash `{p['hash']}`). Raw exceptions and unsuccessful configurations remain preserved. Phase 3 hard-memory/independent-security and semantic authority blockers remain.

```sh
workspace/design-partner/venv/bin/python tools/benchmark_token_optimization.py freeze --output NEW_DIRECTORY
workspace/design-partner/venv/bin/python tools/benchmark_token_optimization.py run --output NEW_DIRECTORY
workspace/design-partner/venv/bin/python -m pytest -q
```

Use fresh output directories. The input corpus is bundled by the prior empirical sprint; use `tools/restore_empirical_inputs.py --benchmark benchmarks/empirical/sprint-v3` if needed. The supported analytical supervisor requires process visibility; never disable it. A real-answer follow-up must freeze independently prepared tasks/judgments and usage accounting, complete the separate security review, and obtain fresh explicit model/budget authorization. That stage is **BLOCKED**, not simulated with fixtures.
'''
    (ROOT/'TOKEN_OPTIMIZATION_RESULTS.md').write_text(result)
    robustness_fail=[r for r in read(out/'run/robustness.json') if not r['passed']]
    (ROOT/'TOKEN_OPTIMIZATION_FAILURES.md').write_text('# Token optimization failures and limits\n\n'+'\n'.join(failures)+
      f"\n\nAbsolute-quality failures: {[(name,value['fully_covered']) for name,value in q.items() if not value['absolute_quality_pass']]}. Unknown/missing outputs are not qualified savings.\n\nRobustness failures: {[(r['case'],r['method']) for r in robustness_fail]}.\n\nPrior development-only document pruning lost coverage on 46/48 exposed heldout tasks; no document/quote label lookup is used here. All 496 original documents and 96 reference tasks remain unchanged.\n\nNo genuinely independent final-task evaluation or generated-answer correctness is established. Historical 52.6% usage reduction, current smaller-context losses, and baseline absolute insufficiency remain explicit failures/limitations.\n")
    bullet=(f'Reduced estimated retrieved-context tokens by {reduction:.1f}% ({base["estimated_tokens"]:,} to {candidate["estimated_tokens"]:,}) with zero baseline-reference regressions across 96 development QA tasks; full coverage remained {candidate["fully_covered"]}/96.' if relative else None)
    (ROOT/'TOKEN_OPTIMIZATION_RESUME_CLAIMS.md').write_text(f'''# Token optimization resume claims

Relative retrieval-only measurement supported: **{relative}**. Absolute full-evidence success: **{absolute}**. Independent final validation: **unverified**. Generated-answer accuracy and actual LLM usage/cost savings: **unknown / blocked**.

{'Scoped development-only bullet (retain the baseline-coverage qualification):' if bullet else 'No quantified optimization resume bullet is supported.'}

{('- '+bullet) if bullet else 'The selected candidate failed the frozen protected constraint or offered no qualified context reduction.'}

Evidence: `{out}/protocol.json`, `winner-freeze.json`, `summary.json`, per-task development/confirmation rows and timing repetitions. Candidate versus original: {candidate['estimated_tokens'] if candidate else None}/{base['estimated_tokens']} estimated tokens; conventional qualified context: {q[baseline_conventional]['estimated_tokens'] if baseline_conventional else None}. Competitive superiority: {s['exceeds_conventional_context_tokens']}. The corpus and all 96 tasks were exposed development material, not independent heldout validation. The relative result does not establish that every task has sufficient evidence; full coverage is explicitly reported above.

Do not claim quality-preserving total LLM-token savings, maintained answer accuracy, customer cost/ROI, independent generalization, or production acceptance. Any stronger claim requires external review and the separately authorized real-answer study. Keep estimated context categories distinct from actual tokenizer/provider categories.
''')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['freeze','run','render']);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args();out=args.output.resolve()
    try:
        if args.action=='freeze':freeze_protocol(out)
        elif args.action=='run':run(out)
        else:render(out)
    except Exception:
        if out.exists():
            with (out/f'failure-{time.time_ns()}.txt').open('x') as f:traceback.print_exc(file=f)
        raise

if __name__=='__main__':main()
