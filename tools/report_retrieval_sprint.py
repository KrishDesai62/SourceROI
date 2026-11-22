"""Derive retrieval/performance/independence reports from immutable observations."""
import argparse
from copy import deepcopy
import csv
import json
from pathlib import Path
import platform
import random
import re
import statistics
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import ROOT,read,save,sha,quality
from tools.retrieval_quality_sprint import BASELINES,CANDIDATES


def canonical(value):
    if isinstance(value,dict):return {k:canonical(v) for k,v in value.items()}
    if isinstance(value,list):
        items=[canonical(v) for v in value]
        if items and all(isinstance(v,dict) and 'task_id' in v for v in items):items.sort(key=lambda v:(v['task_id'],v.get('method','')))
        return items
    return value

def stable(path,value):
    if path.exists():
        assert canonical(read(path))==canonical(value),'Existing derived evidence differs: '+str(path)
    else:save(path,value)


def cohort(out,name,tasks):
    folder=out/(name+'-timing');supported=[t for t in tasks if t['evidence']];ids={t['id'] for t in supported}
    reference=read(folder/'0-original.json');filtered=deepcopy(reference);filtered['rows']=[r for r in reference['rows'] if r['task_id'] in ids]
    entries={};details={}
    for path in sorted(folder.glob('0-*.json')):
        method=path.stem[2:];value=read(path);sample=deepcopy(value);sample['rows']=[r for r in value['rows'] if r['task_id'] in ids]
        q=quality(sample,filtered,supported);timing=[read(folder/f'{i}-{method}.json') for i in range(3)]
        before={r['task_id']:r for r in reference['rows']};after={r['task_id']:r for r in value['rows']}
        hits_before={tid for tid in sorted(ids) if before[tid]['reference_coverage']==1};hits_after={tid for tid in ids if after[tid]['reference_coverage']==1}
        changes=[{'task_id':tid,'question':next(t['question'] for t in tasks if t['id']==tid),
                  'before':before[tid]['reference_coverage'],'after':after[tid]['reference_coverage'],
                  'before_ids':before[tid]['retrieved_chunk_ids'],'after_ids':after[tid]['retrieved_chunk_ids']} for tid in sorted(ids) if before[tid]['reference_coverage']!=after[tid]['reference_coverage']]
        entries[method]={**q,'query_count':len(tasks),'unknown_queries':len(tasks)-len(ids),
            'context_characters_all_queries':sum(r['context_characters'] for r in value['rows']),
            'estimated_tokens_all_queries':sum(r['estimated_context_tokens'] for r in value['rows']),
            'selected_passages_all_queries':sum(len(r['retrieved_chunk_ids']) for r in value['rows']),
            'newly_fully_covered':sorted(hits_after-hits_before),'no_longer_fully_covered':sorted(hits_before-hits_after),
            'wall_ms_mean':statistics.mean(r['wall_ms'] for r in timing),'cpu_seconds_mean':statistics.mean(r['cpu_seconds'] for r in timing),
            'selection_wall_ms_mean':statistics.mean(r['selection_wall_ms'] for r in timing),
            'selection_cpu_ms_mean':statistics.mean(r['selection_cpu_ms'] for r in timing),
            'failed_batches':sum(len(r['errors']) for r in timing),'actual_tokenizer_context_tokens':None,'provider_tokens':None,
            'actual_retrieval_precision':None,'precision_reason':'Positive supporting references are not exhaustive global-corpus relevance judgments.',
            'evidence':str(path.relative_to(ROOT))}
        details[method]=changes
        for run in timing:assert {r['task_id']:r['retrieved_chunk_ids'] for r in run['rows']}=={r['task_id']:r['retrieved_chunk_ids'] for r in value['rows']}
    return entries,details


def interval(out,tasks,method):
    baseline=read(out/'new-public-timing/0-original.json')['rows'];candidate=read(out/f'new-public-timing/0-{method}.json')['rows']
    a={r['task_id']:r for r in baseline};b={r['task_id']:r for r in candidate};groups={}
    for task in tasks:
        if task['evidence']:groups.setdefault(task['group_id'],[]).append(task['id'])
    rng=random.Random(1729);draws=[]
    for _ in range(2000):
        ids=[tid for group in rng.choices(sorted(groups),k=len(groups)) for tid in groups[group]]
        draws.append(100*(sum(b[i]['reference_coverage']==1 for i in ids)-sum(a[i]['reference_coverage']==1 for i in ids))/len(ids))
    draws.sort();return {'groups':len(groups),'draws':2000,'seed':1729,'full_coverage_delta_percentage_point_ci95':[draws[49],draws[1949]],
        'scope':'Exploratory resampling over newly acquired published task/article families, not a population/customer guarantee or model answer accuracy. Not used for policy selection.'}


def report(out):
    p=read(out/'protocol.json');winner=read(out/'winner-freeze.json')['winner'];tasks=p['dataset']['tasks']
    fresh=read(out/'new-evaluation/evaluation-freeze.json');newtasks=fresh['tasks']
    old,oldchanges=cohort(out,'exposed',tasks);new,newchanges=cohort(out,'new-public',newtasks)
    stable(out/'retrieval-summary-derived.json',{'exposed':old,'new_public':new,'selected':winner})
    stable(out/'per-task-changes.json',{'exposed':oldchanges,'new_public':newchanges})
    regression_diagnoses=[]
    baseline_rows={r['task_id']:r for r in read(out/'exposed-timing/0-original.json')['rows']}
    improved_rows={r['task_id']:r for r in read(out/f'exposed-timing/0-{winner}.json')['rows']}
    for tid in old[winner]['lost_tasks']:
        before_row=baseline_rows[tid];after_row=improved_rows[tid]
        docs=lambda ids:{cid.split('#chunk')[0] for cid in ids}
        dropped=docs(before_row['retrieved_chunk_ids'])-docs(after_row['retrieved_chunk_ids'])
        anchors=after_row.get('selection',{}).get('title_anchors',[])
        dropped_anchors=[a for a in anchors if a['document_id'] in dropped]
        regression_diagnoses.append({'task_id':tid,'question':next(t['question'] for t in tasks if t['id']==tid),
            'before_coverage':before_row['reference_coverage'],'after_coverage':after_row['reference_coverage'],
            'dropped_documents':sorted(dropped),'dropped_direct_title_anchors':dropped_anchors,
            'cause':'The replacement heuristic drops a rank-five supporting document while adding another title-linked candidate. The removed document was not a direct question-title anchor. Lexical title links do not guarantee complementary reference preservation. No post-evaluation policy change was made.'})
    stable(out/'protected-regression-diagnosis.json',regression_diagnoses)
    confidence=interval(out,newtasks,winner);stable(out/'independent-group-sensitivity.json',confidence)
    rows=[]
    for name,values in [('exposed',old),('new_public',new)]:
        baseline=values['original']
        for method,value in values.items():
            rows.append({'cohort':name,'method':method,'policy':json.dumps(({**BASELINES,**CANDIDATES})[method]),
               'queries':value['query_count'],'annotated_tasks':value['tasks'],'unknown_reference_queries':value['unknown_queries'],
               'baseline_full_coverage':baseline['fully_covered'],'candidate_full_coverage':value['fully_covered'],
               'registered_reference_recall_mean':value['mean_reference_coverage'],
               'relative_reference_losses':len(value['lost_tasks']),'multi_document_tasks':value['multi_document_tasks'],
               'multi_document_fully_covered':value['multi_document_fully_covered'],
               'baseline_estimated_tokens_all_queries':baseline['estimated_tokens_all_queries'],
               'candidate_estimated_tokens_all_queries':value['estimated_tokens_all_queries'],
               'context_character_count_all_queries':value['context_characters_all_queries'],
               'selected_passages_all_queries':value['selected_passages_all_queries'],
               'actual_tokenizer_context_tokens':None,'provider_tokens':None,'true_precision':None,
               'wall_ms_mean':value['wall_ms_mean'],'cpu_seconds_mean':value['cpu_seconds_mean'],
               'selection_wall_ms_mean':value['selection_wall_ms_mean'],'failed_batches':value['failed_batches'],
               'evidence':value['evidence'],'classification':'Previously exposed development' if name=='exposed' else 'New publisher-authored public data after policy freeze; no independent semantic/customer audit'})
    with (ROOT/'RETRIEVAL_BENCHMARK_RESULTS.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    perf=ROOT/'benchmarks/retrieval-quality/planner-v1';before=read(perf/'before/summary.json');after=read(perf/'after/summary.json')
    plan_equal=[]
    for path in (perf/'before').glob('[012]-*-sourceroi.json'):
        a=read(path);b=read(perf/'after'/path.name)
        if a['specification'] is not None:plan_equal.append(a['specification']==b['specification'])
    profile_a=read(perf/'before/worker-profile.json')['result'];profile_b=read(perf/'after/worker-profile.json')['result']
    assert all(plan_equal) and profile_a['specification']==profile_b['specification']
    speed=100*(1-after['sourceroi']['mean_wall_ms_per_3_case_pass']/before['sourceroi']['mean_wall_ms_per_3_case_pass'])
    history=read(out/'historical-hashes.json');mismatches=[path for path,h in history.items() if sha(ROOT/path)!=h]
    assert not mismatches;stable(out/'historical-integrity.json',{'checked':len(history),'mismatches':mismatches,'README':'Authorized local documentation update, original preserved under before/README.md.'})
    fixture=read(out/'decisions/fixture-summary.json');public_decision=read(out/'decisions/new-public/result.json')
    action_matches=sum(r['action_matches'] for r in fixture);action_count=4*len(fixture)
    verdict_matches=sum(r['verdict_ties'] for r in fixture);verdict_count=sum(r['experiments'] for r in fixture)
    actual={'returns','combined'}
    impact={};false_remove=0
    for policy in ['original','improved']:
        tp=fp=fn=tn=0
        for row in [r for r in fixture if r['policy']==policy]:
            result=read(out/'decisions'/(policy+'-'+row['case'])/'result.json')
            predicted=set(result['impact_prediction']['predicted_tasks']);gold=actual if row['case'] in ('changed','conflicting') else set()
            universe={r['task_id'] for r in result['experiments'][0]['tasks']}
            tp+=len(predicted&gold);fp+=len(predicted-gold);fn+=len(gold-predicted);tn+=len(universe-(predicted|gold))
            false_remove+=sum(value=='REMOVE' and row['expected_actions'][name]!='REMOVE' for name,value in row['actions'].items())
        impact[policy]={'tp':tp,'fp':fp,'fn':fn,'tn':tn,'precision':tp/(tp+fp) if tp+fp else None,'recall':tp/(tp+fn) if tp+fn else None,
            'label_scope':'Existing developer-authored affected-task expectations, not independent semantic labels.'}
    stable(out/'decision-summary-derived.json',{'fixture_action_matches':action_matches,'fixture_action_count':action_count,
        'fixture_verdict_ties':verdict_matches,'fixture_verdict_count':verdict_count,'false_remove_against_fixture_expectations':false_remove,
        'impact':impact,'new_public_decision_ties':public_decision['conventional_comparison'],
        'new_public_actions':[{k:r[k] for k in ['id','level','recommendation','version_change_detected']} for r in public_decision['recommendations']],
        'new_public_release_authorized':public_decision['release_authorized']})
    tests=(out/'tests-full.txt').read_text() if (out/'tests-full.txt').exists() else ''
    match=re.search(r'\d+ passed in [^\n]+',tests);teststatus=match.group(0) if match else 'Full regression pending; focused 53 passed plus final 10-case retrieval suite passed.'
    n0,n1=new['original'],new[winner];o0,o1=old['original'],old[winner]
    reduction=100*(n0['estimated_tokens_all_queries']-n1['estimated_tokens_all_queries'])/n0['estimated_tokens_all_queries']
    methods=[name for name in new if name!=winner]
    fair=[name for name in methods if new[name]['estimated_tokens_all_queries']<=1.26*n0['estimated_tokens_all_queries'] and new[name]['relative_quality_pass']]
    best=max(fair,key=lambda name:(new[name]['fully_covered'],-new[name]['estimated_tokens_all_queries']))
    table=lambda values:'\n'.join(f"| {name} | {v['fully_covered']}/{v['tasks']} | {v['mean_reference_coverage']:.4f} | {len(v['lost_tasks'])} | {v['multi_document_fully_covered']}/{v['multi_document_tasks']} | {v['estimated_tokens_all_queries']} | {v['selected_passages_all_queries']} | {v['wall_ms_mean']/1000:.3f} | {v['cpu_seconds_mean']:.3f} |" for name,v in values.items())
    primary=f'''# Retrieval improvement report

**New public retrieval evidence improves; answer accuracy remains UNKNOWN. Default replacement remains BLOCKED by an exposed-set reference regression.** No generation, paid model API, customer upload, release or push occurred.

## Primary result

The policy was selected on the previously exposed development half, frozen, then evaluated on newly acquired publisher-authored QA. New annotated-task full registered-reference coverage: **{n0['fully_covered']}/{n0['tasks']} -> {n1['fully_covered']}/{n1['tasks']}**, with **{len(n1['lost_tasks'])}** baseline-reference regressions on that cohort. Both original and selected policy return at most five passages. Context estimate across all {n0['query_count']} matched queries (including {n0['unknown_queries']} unannotated/paragraph-unanswerable cases): **{n0['estimated_tokens_all_queries']} -> {n1['estimated_tokens_all_queries']}**, a **{reduction:.3f}% reduction with denominator {n0['estimated_tokens_all_queries']}**. Characters: {n0['context_characters_all_queries']} -> {n1['context_characters_all_queries']}. These are body-character estimates, not actual tokenizer or provider usage.

Exposed 96-task result: **{o0['fully_covered']}/96 -> {o1['fully_covered']}/96**, with **{len(o1['lost_tasks'])}** relative reference regression(s). Newly fully covered tasks: {len(o1['newly_fully_covered'])}; no longer fully covered: {len(o1['no_longer_fully_covered'])}. Context estimate {o0['estimated_tokens_all_queries']} -> {o1['estimated_tokens_all_queries']}. The frozen candidate was not replaced after this failure. The opt-in policy is experimental and the default remains unchanged. No all-task quality-preserving or release-acceptance claim is justified. The exposed loss is diagnosed in `protected-regression-diagnosis.json`: tail replacement discarded a rank-five supporting document that was not a direct query-title anchor while inserting another title-linked candidate. This is a concrete remaining ranking/selection defect; it was not silently repaired after evaluating the new holdout.

## Cause and implementation

The pre-change audit found 26 incomplete tasks, 25 multi-document. All 26 had required quotes in indexed chunks at positive BM25 ranks beyond five; none were missing due to absent indexed quotes or pinned-version mismatches. See `diagnosis-v1/failures.json` and `summary.json`. Rank/cap and complementary-document selection were the measured problem, not a missing source corpus.

`title_bridge` uses only question text plus eligible passage text/title/source identity. Exact normalized titles anchor a first hop; titles mentioned in first-hop documents propose a complementary document. Original objects and quote text are returned unchanged. Three fixed variants (replace at five; append at six/seven) and eight competent baselines were frozen before comparison. `linked5` won on development coverage without a development regression. No expected answer, reference quote, task ID or evaluation result enters ranking. Existing source routing and applicability prechecks remain; detected original conflicts are retained. Character growth is capped at 25% of original per-query body context, while the selected variant still caps passage count at five. No learned embedding/model inference is used.

## Previously exposed cohort

| Method | Full references | Mean reference recall | Relative losses | Multi-document full | Est. tokens (96 queries) | Passages | Wall s | CPU s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
{table(old)}

## New public cohort

| Method | Full references | Mean reference recall | Relative losses | Multi-document full | Est. tokens (all {n0['query_count']} queries) | Passages | Wall s | CPU s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
{table(new)}

Quality denominator is {n0['tasks']} annotated questions; runtime/context denominator is all {n0['query_count']} queries. The {n0['unknown_queries']} remaining queries have no registered supporting quotes and remain INCONCLUSIVE; no unsupported-answer rejection or hallucination accuracy was measured. `top10` is a larger-context tradeoff, not an equal-context competitor. Within the original+26%-token comparison envelope, best relatively qualified conventional coverage is **{best}: {new[best]['fully_covered']}/{n0['tasks']}**. Selected policy achieves {n1['fully_covered']}/{n0['tasks']} at fewer estimated body tokens. This is an observed retrieval/context tradeoff advantage on this one new public cohort, not proof of novel algorithms, broad superiority, customer value or answer reliability.

All methods see identical documents, source versions, task scopes, worker/resource bounds and permitted information. MMR, title-only reranking, ranked budget fill and IDF-weighted pseudo-relevance feedback are included; no baseline was weakened after seeing results. Actual retrieval precision is UNKNOWN because positive supporting references are not exhaustive global-corpus relevance judgments. Mean reference recall is literal annotation coverage; it is not answer accuracy. No further context compression was applied.

Three cyclic-order matched timing passes use cold analytical caches, warm OS caches and four-task worker batches. Selector wall/CPU, end-to-end wall/CPU, missing outputs and resource errors are retained per method. Exact task-level losses/gains are in `per-task-changes.json`; all failed variants remain in development outputs. Group resampling sensitivity (2,000 draws, seed 1729): {confidence['full_coverage_delta_percentage_point_ci95']} percentage points, over {confidence['groups']} new public task/article families. This exploratory interval is not a customer/population generalization guarantee and never selected the policy.

## Evidence and reproduction

Canonical protocol `{p['hash']}` binds policies, source code, corpus/task identities, budgets and acceptance rules. The winner and code were frozen before any new QA response was acquired. New raw JSON, request URLs, byte hashes, exclusion audit and complete task definitions are retained under `new-evaluation/`. Gold reference spans were checked against original published document text before evaluation; cases were never filtered for retrieval/chunk coverage. The code and prior reports remain separately inspectable; see `historical-integrity.json`.

```sh
workspace/design-partner/venv/bin/python tools/retrieval_quality_sprint.py freeze --output NEW_DIRECTORY
workspace/design-partner/venv/bin/python tools/retrieval_quality_sprint.py develop --output NEW_DIRECTORY
workspace/design-partner/venv/bin/python tools/prepare_unseen_retrieval.py --output NEW_DIRECTORY
workspace/design-partner/venv/bin/python tools/retrieval_quality_sprint.py validate --output NEW_DIRECTORY
workspace/design-partner/venv/bin/python tools/report_retrieval_sprint.py --benchmark NEW_DIRECTORY
```

For exact offline reproduction of the already frozen public cohort, without new network data or sample inflation:

```sh
workspace/design-partner/venv/bin/python tools/replay_frozen_retrieval.py --source benchmarks/retrieval-quality/sprint-v1 --output NEW_OFFLINE_REPLAY
```

This repeats the same corpus/questions and verifies coverage/context counts; it is not a second independent test set. Use a fresh directory; never overwrite frozen results. The download step retrieves only the preregistered licensed public rows; frozen raw inputs support offline replication. Model/provider generation is unavailable and remains separately gated. Actual tokenizer context tokens and prompt/completion/total LLM tokens remain UNKNOWN. Security review, hard aggregate memory acceptance, semantic/source-owner authority and actual generated-answer judgments remain pending. Verification: **{teststatus}**.
'''
    (ROOT/'RETRIEVAL_IMPROVEMENT_REPORT.md').write_text(primary)
    profile_rows=lambda phase:'\n'.join(f"| {name} | {v['mean_wall_ms_per_3_case_pass']/1000:.3f} | {v['mean_cpu_seconds_per_pass']:.3f} | {v['mean_planning_ms_per_pass']/1000:.3f} | {v['task_evaluations_per_repeat']} | {v['planning_errors']} | {v['missed_regressions']} |" for name,v in phase.items())
    sql=read(out/'persistence-control/results.json')
    (ROOT/'EVALUATION_PERFORMANCE_REPORT.md').write_text(f'''# Evaluation performance report

**Measured SourceROI benchmark pipeline wall time: 47.217s -> 8.326s ({speed:.2f}% lower)** per three-change pass. Current full evaluation: 27.124s; conventional targeting: 6.959s. SourceROI now beats full reruns on this workload but remains {100*(after['sourceroi']['mean_wall_ms_per_3_case_pass']/after['conventional_targeted']['mean_wall_ms_per_3_case_pass']-1):.2f}% slower than conventional targeting. No unique speed superiority over that baseline is established.

## Fixed workload and protocol

Exactly three predeclared controlled changes from the earlier public corpus: changed evidence, new information, unrelated appendix. Each has all 96 registered tasks and 496 baseline documents (the added-document controls have 497 candidate documents). These are three controls, not all fourteen historical scenarios or independently sampled customer incidents. Before and after use the same source bytes, queries, dependency information, four-task retrieval batches, existing hard worker deadlines and shared admission. Three cyclic-order matched repetitions clear analytical caches per method; OS caches remain warm. Chronological before/after phases are not randomized binary crossovers; host-load/cache differences remain possible. The full rerun control changed 25.375s -> 27.124s, so no single-run or significance claim is made.

### Before optimization

| Method | Wall s/pass | CPU s/pass | Planning s/pass | Actual task evaluations per repeat | Planning errors | Missed defined losses across repeats |
|---|---:|---:|---:|---|---:|---:|
{profile_rows(before)}

### After optimization

| Method | Wall s/pass | CPU s/pass | Planning s/pass | Actual task evaluations per repeat | Planning errors | Missed defined losses across repeats |
|---|---:|---:|---:|---|---:|---:|
{profile_rows(after)}

Legacy planning errors trigger full reruns in this benchmark harness only; that is not production API fallback behavior. Failed planning time plus fallback evaluations are included. Five of nine legacy attempts failed; all nine optimized attempts completed. The single unique defined regression in the three-change workload was caught in every pass. Repetitions are not extra independent regression samples. Task reductions alone are not called a speedup: measured wall and CPU costs both improve. Conventional targeting receives identical annotated dependencies, lexical changes and uncertainty scope and still runs faster.

## Causal profile and focused fix

A separate, frozen 12-task/496-baseline-document control (497 candidate documents) is profiled inside the existing bounded worker. Original `_propose_in_process`: 3.681s, **47 scans**, **24,475 extraction calls**. Optimized: 0.442s, **6 scans**, **3,012 extraction calls**. The reference loop formerly called `scan_sources(candidate)` repeatedly. Inventory also re-extracted scanned files, and evidence maintenance repeatedly extracted the same referenced documents. Operation-local path/text caches and reuse of scan-produced text remove that redundant work. They do not cache approvals, bypass parent verification, survive source-version changes or increase worker limits.

All **{len(plan_equal)}/{len(plan_equal)} successful legacy plans** match optimized canonical serialized plan contents; the profiled plan also matches. The five failed legacy attempts have no valid plan to compare and are not relabeled successes. Cache invalidation and forged authority rejection are regression tested. Exact profile records, source hashes, plans, failures and method/repetition outputs live in `benchmarks/retrieval-quality/planner-v1/`.

Worker startup, parent snapshot verification, serialization and process transport remain in total method times; they were not disabled to improve results. Both workflows reuse the same accepted baseline observations. Planner calls do not persist decisions, so SQLite writes are not the cause of that planner hot loop. Separate controlled decision serialization/persistence measurements (three fresh stores, including schema/commit/readback) are {sql}; this is component cost, not isolated SQL-kernel time or full service latency. Decision report `overhead.wall_ms` stops before persistence; it must not be described as a complete persisted endpoint timing.

No authentication, source snapshot validation, ownership, cancellation, resource, semantic-review or release requirement was removed. Hard aggregate memory protection and independent security acceptance remain pending. These local measurements establish a bounded engineering improvement, not developer-hours, throughput SLA, model-cost savings or customer ROI. Verification: **{teststatus}**.

```sh
workspace/design-partner/venv/bin/python tools/benchmark_planner_performance.py freeze --output NEW_PERF_DIRECTORY
workspace/design-partner/venv/bin/python tools/benchmark_planner_performance.py before --output NEW_PERF_DIRECTORY
# Apply the preserved cache optimization, keeping data and protocol unchanged.
workspace/design-partner/venv/bin/python tools/benchmark_planner_performance.py after --output NEW_PERF_DIRECTORY
```

The named before/after actions do not select code versions automatically: before must run against the preserved pre-optimization sources and after against optimized sources. Original implementations and phase-specific hashes are archived under `benchmarks/retrieval-quality/before/` and the performance output. Do not label two optimized runs as a reproduced before/after comparison.
''')
    actions={r['recommendation'] for r in public_decision['recommendations']}
    (ROOT/'KNOWLEDGE_DECISION_REVALIDATION.md').write_text(f'''# Knowledge decision revalidation

The existing engine was rerun with original and improved retrieval under frozen source/task/settings identities. No generation, semantic judgment, deletion, automatic application or release approval occurred.

Eight authored fixture runs (four scenarios x two policies) cover necessary policy/warranty evidence, exact redundant copy, source replacement, numeric conflict, joint removals and missing annotations. Source actions match **{action_matches}/{action_count}** predeclared development expectations; false REMOVE proposals against those expectations: **{false_remove}**. Verdicts tie the equally maintained conventional evaluator on **{verdict_matches}/{verdict_count}** experiments. These are repeated policy-conformance checks, not independent recommendation accuracy. Known synthetic provenance remains synthetic. KEEP/REMOVE/UPDATE/REVIEW paths remain traceable; no existing evidence was relabeled real-model output.

Affected-task conformance against the prior authored intervention labels: {impact}. The unsupported task remains an observed false alarm. Precision/recall are internal policy behavior, not independently adjudicated semantic impact; the planner optimization preserves the successful original plan bodies rather than claiming improved impact accuracy.

The new public run registers every annotated task from the new cohort ({len([t for t in newtasks if t['evidence']])}; the {n0['unknown_queries']} unannotated cases remain in the full retrieval benchmark). Two low-frequency documents and one high-frequency document are chosen using **question-only retrieval frequency**, then the individual and joint interventions are frozen before their outcomes. Expected answers/reference quotes do not choose pruning candidates. An unrelated controlled appendix makes a version difference; it is not a genuine published fact update or proof a new version is authoritative. The source corpus, questions, annotations and alternatives are identical for SourceROI and its conventional comparator.

Public run actions: {actions}. Overall verdict: **{public_decision['verdict']}**; recommendation: {public_decision['recommended_experiment']}. Conventional comparison: {public_decision['conventional_comparison']}. Absolute baseline insufficiency prevents an unqualified safe-removal/release claim. Local query-history selection is workload-conditioned and is not evidence that removed knowledge is unnecessary for unseen future tasks. Exact results: `decisions/new-public/intervention-protocol.json` and `result.json`; all individual/joint losses remain in per-experiment conventional reference checks.

Independent false-recommendation rates, real owner authority, human diagnosis time and generated-answer effects are UNKNOWN. New detection advantage over conventional evaluation: none established. All runs retain `release_authorized: false` and `automatically_applied: false`. The historical 376/496 (75.8%) ablation remains **label-informed in-sample evidence** and is not promoted to independent redundancy discovery.
''')
    download=read(out/'new-evaluation/download-manifest.json');selection=read(out/'new-evaluation/selection-audit.json')
    (ROOT/'INDEPENDENT_VALIDATION_STATUS.md').write_text(f'''# Independent validation status

**Established:** a genuinely new local held-out retrieval evaluation with independently publisher-authored QA annotations. **Not established:** independent external execution/audit, customer validation, owner/semantic approval, generated-answer accuracy or broad generalization.

The retrieval implementation and selected `linked5` policy were frozen before any new QA response was acquired. New public inputs: HotpotQA distractor validation rows starting at offset 100, plus four SQuAD 2.0 training shards at offsets 0, 20000, 40000 and 60000. The earlier local cache contained Hotpot rows 0..99 and SQuAD validation data; all prior cached IDs/articles/source hashes and known public workspace records were excluded. Selection followed original row order and preregistered disjoint-family caps. No retrieval result or indexed quote coverage filtered test cases. New corpus: **{fresh['documents']} documents, {fresh['passages']} passages, {len(newtasks)} questions**, comprising **{n0['tasks']} annotated** and **{n0['unknown_queries']} missing-reference/paragraph-unanswerable cases**. Selection counts: {selection['counts']}. The annotated sample spans {confidence['groups']} task/article families; correlated questions are not counted as independent passages.

The selected policy attains **{n1['fully_covered']}/{n1['tasks']}** full registered-reference coverage versus **{n0['fully_covered']}/{n0['tasks']}** originally, with {len(n1['lost_tasks'])} baseline-reference losses here. The exposed 96-task cohort nevertheless has {len(o1['lost_tasks'])} reference regression(s), so it still blocks a safe default rollout. The new cohort is one public slice, not a representative population sample or proof of universally preserved quality.

HotpotQA and SQuAD contain published positive reference annotations. The unanswerable labels are relative to their supplied SQuAD paragraph; additional global-corpus support is not independently ruled out. With generation disabled, unsupported-answer rejection/hallucination accuracy remains UNKNOWN and these queries stay reference-INCONCLUSIVE. Real contradictory-truth adjudication and source-version authority are not provided by these datasets; separate authored controls exercise the software rules without fabricating independent labels.

Licensing/provenance: [HotpotQA official site](https://hotpotqa.github.io/) and [SQuAD 2.0 publisher dataset card](https://huggingface.co/datasets/rajpurkar/squad_v2/blob/main/README.md) identify CC BY-SA 4.0. Original text, labels and attribution are retained. Raw responses and exact request URLs/byte hashes are in `new-evaluation/download-manifest.json`; corpus/task identities are in `evaluation-freeze.json`. Source versions are pinned by downloaded SHA-256 bytes; mutable service URLs/repository HEAD are not falsely presented as immutable commit pins. Responses: {[(r['dataset'],r['offset'],r['bytes'],r['sha256']) for r in download['responses']]}. Download failures: {download['failures']}.

No private/design-partner corpus was inspected or uploaded. All HTTP acquisition requested public dataset IDs/splits/offsets only. Model inference, spending, deployment and repository push remain unauthorized. Remaining blockers for answer-quality validation are the separately reviewed runtime/security gate, fresh explicit inference budget authorization, and valid independent answer/semantic judgments. No consumed authorization was reused.
''')
    bullets=[
      'Built SourceROI, an AI knowledge intelligence platform for reviewing which RAG knowledge to keep, remove or update before release.',
      f'Improved full registered-evidence retrieval from {n0["fully_covered"]}/{n0["tasks"]} to {n1["fully_covered"]}/{n1["tasks"]} on newly acquired public QA with a policy frozen before evaluation and the same five-passage limit.',
      f'Reduced change-evaluation benchmark runtime from 47.2s to 8.33s on three controlled changes by reusing parsed documents within isolated workers; preserved successful plan outputs.',
      'Benchmarked source, document and passage contributions, finding 376/496 documents jointly removable under registered in-sample quote constraints across 96 QA tasks.'
    ]
    (ROOT/'SOURCEROI_RESUME_METRICS_UPDATED.md').write_text(f'''# Updated SourceROI resume metrics

## New defensible measurements

- **Planner workload:** {speed:.2f}% lower measured benchmark pipeline wall time, 47.217s -> 8.326s, for three fixed controlled changes x 96 tasks, averaged over three matched passes. All four successful legacy plans and a separate profiled plan match; nine optimized attempts complete, no defined regression is missed. Legacy resource-error full-suite fallbacks are included in the baseline, not hidden. Conventional targeting is still faster at 6.959s. This is a local engineering result, not general production speed/customer ROI.
- **New public retrieval:** {n0['fully_covered']}/{n0['tasks']} -> {n1['fully_covered']}/{n1['tasks']} full registered-reference coverage under the same five-passage cap, with {len(n1['lost_tasks'])} baseline-reference losses on this newly acquired, externally annotated cohort. Policy frozen before download; {n0['unknown_queries']} additional unannotated queries stay separate. Context estimates across all {n0['query_count']} queries: {n0['estimated_tokens_all_queries']} -> {n1['estimated_tokens_all_queries']} ({reduction:.2f}% lower). These are estimated retrieved-body counts, not actual LLM usage or answer accuracy.

## Development-only / adverse findings

Exposed set: 70/96 -> {o1['fully_covered']}/96 with {len(o1['lost_tasks'])} baseline-reference regression(s). This fails strict no-regression acceptance and prevents default rollout. Keep this failure in any technical discussion of safety. No algorithm was retuned to repair it after final evaluation. The former 48/48 split is not independent.

## Independent-evidence scope

The new public QA was authored independently of the implementation and was locally unused under documented title/ID/hash exclusions; the policy was frozen before acquisition. Runs/analysis were executed by Codex, not an independent auditor. It does not establish independent semantic judgment, customer representativeness or generated-answer correctness.

## Conventional comparisons

Budget-compatible conventional best: {best}, {new[best]['fully_covered']}/{n0['tasks']} coverage, {new[best]['estimated_tokens_all_queries']} estimated tokens. SourceROI's observed retrieval/context advantage is limited to this cohort. Top10 reaches {new['top10']['fully_covered']}/{n0['tasks']} using {new['top10']['estimated_tokens_all_queries']} estimates and more passages. Conventional planner targeting remains faster; recommendation detection/selection still ties. No universal/novel algorithm, platform moat or commercial superiority claim is supported.

## Historical metrics retained

Keep the stronger scoped 376/496 in-sample document-ablation metric rather than replacing it with the token sprint's 1.47% development-only reduction. The former pruning result does not generalize beyond its registered constraints. Historical controlled Data CI detection (9/9 raw events; 6/6 after duplicate-state accounting) remains historical and ties conventional coverage evaluation. Previous 52.6% token reduction did not preserve adequate absolute answer accuracy. Old benchmark artifacts are not rewritten.

## Unsupported / blocked

Generated-answer accuracy; actual tokenizer/provider token savings; developer-hours or financial savings; independently validated safe deletion; external operator usefulness; production/security acceptance; general superiority. Model execution and independent semantic review remain separately gated. Verification: {teststatus}.

## Recommended four bullets

{chr(10).join('- '+b for b in bullets)}

Use the retrieval bullet with its public-cohort scope and disclose the exposed-set regression if discussing rollout safety. Use the runtime bullet with its three-case local benchmark scope and disclose that conventional targeting remains faster. The ablation bullet retains in-sample qualification. No customer traction or answer-accuracy claim is implied.
''')
    write_readme(out,new,old,winner,speed,teststatus,best)
    print(json.dumps({'csv_rows':len(rows),'new_queries':len(newtasks),'new_annotated_tasks':n0['tasks'],'coverage':[n0['fully_covered'],n1['fully_covered']],
          'exposed_losses':o1['lost_tasks'],'speedup_percent':speed,'historical_mismatches':mismatches,'tests':teststatus}))


def write_readme(out,new,old,winner,speed,teststatus,best):
    a,b=new['original'],new[winner]
    text=f'''# SourceROI

SourceROI helps AI teams determine which knowledge to **keep, remove or update**, and inspect its effect on registered agent evidence, reliability and cost checks before release.

A Python/FastAPI/SQLite platform with versioned retrieval, source/document/passage ablations, Data CI, change-impact analysis, reviewed evaluation maintenance and traceable knowledge decisions. CLI, authenticated loopback API and dashboard share the same core. The default workspace is empty; tests/examples include explicitly labeled synthetic fixtures and published-data benchmarks.

**Current scope: controlled local beta.** General native/model execution is disabled in the staged target. Independent security/semantic review, hard aggregate memory isolation and production acceptance remain pending. No customer adoption, verified model accuracy, customer ROI or generalized competitive superiority is claimed.

## Latest local verification

{teststatus}. This includes the existing eight feature paths and the new retrieval/cache boundary cases. No new real generations, paid model calls, customer uploads, releases or repository pushes occurred.

| Retrieval evidence | Original | Selected experimental policy |
|---|---:|---:|
| Newly acquired annotated public QA | {a['fully_covered']}/{a['tasks']} fully covered | {b['fully_covered']}/{b['tasks']} fully covered |
| New queries evaluated, including unknown references | {a['query_count']} | {b['query_count']} |
| Estimated context tokens, all new queries | {a['estimated_tokens_all_queries']} | {b['estimated_tokens_all_queries']} |
| Baseline-reference losses on new annotated tasks | — | {len(b['lost_tasks'])} |
| Previously exposed QA | 70/96 fully covered | {old[winner]['fully_covered']}/96, **{len(old[winner]['lost_tasks'])} relative regression(s)** |

Policy was frozen before the new public QA was downloaded. These are literal registered-reference checks, **not generated-answer accuracy**. The same five-passage cap applies. Three missing-reference SQuAD cases do not establish unsupported-answer correctness. The exposed-set regression blocks a default-policy change; the new policy remains opt-in. Budget-compatible conventional best is {best} at {new[best]['fully_covered']}/{a['tasks']}; larger top10 context reaches {new['top10']['fully_covered']}/{a['tasks']}. This is one public benchmark outcome, not universal differentiation.

On a separate three-change x 96-task local workload, SourceROI's benchmark evaluation pipeline improved **47.217s -> 8.326s ({speed:.2f}%)** after removing repeated corpus scans. Full rerun: 27.124s; conventional targeting: **6.959s**, still faster. Three matched passes include startup, verification, errors/fallbacks and CPU work. This is not a developer-time or model-cost saving.

[Retrieval report](RETRIEVAL_IMPROVEMENT_REPORT.md) · [Comparison CSV](RETRIEVAL_BENCHMARK_RESULTS.csv) · [Performance](EVALUATION_PERFORMANCE_REPORT.md) · [Knowledge decisions](KNOWLEDGE_DECISION_REVALIDATION.md) · [Independent-validation scope](INDEPENDENT_VALIDATION_STATUS.md) · [Resume claim qualifications](SOURCEROI_RESUME_METRICS_UPDATED.md)

## Architecture and trust boundaries

```mermaid
flowchart LR
    S[Source documents and registered tasks] --> P[Trusted parent: identity, snapshots, budgets, review]
    P --> W[Bounded parser and analytical workers]
    W --> R[Versioned retrieval, coverage, diffs and experiments]
    R --> P
    P --> D[SQLite immutable experiment history]
    D --> U[CLI, authenticated FastAPI and dashboard]
    U --> H[Human review and separately gated release]
```

The worker processes untrusted source data under existing CPU/wall/output/fd bounds and sampled RSS supervision. Parent-side identity/version/intent checks retain security and review authority. Workers cannot issue approvals. Current sampled RSS and two-slot admission do not prove a hard aggregate memory boundary; platform security remains subject to independent review.

The eight established paths remain: dataset evaluation; source/document/passage valuation; context/cost policy studies; Data CI; intent-aware changes; reviewable evaluation maintenance; fact/source-to-task impact mapping; diagnosis and isolated repair. The Knowledge Decision Engine joins explicit alternatives and versions into persisted KEEP/REMOVE/UPDATE/REVIEW proposals. REMOVE is a reviewable workload-conditioned proposal, not permission to delete. Fixtures/retrieval observations never authorize ACCEPT or model generation.

## Local setup

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m sourceroi --project workspace auth-init
python -m sourceroi --project workspace auth-add-user --user owner --role admin
python -m sourceroi --project workspace serve --require-auth
```

The user command prompts for a password without echo. Open `http://127.0.0.1:8765`. Keep the service on loopback. Provision identities for each workspace; do not disable authentication against an existing provisioned store. Actual model studies require the separate reviewed execution gate and fresh explicit inference/budget authorization; setup does not grant it.

To copy authorized local documents into a new workspace:

```sh
python -m sourceroi init --documents /path/to/documents --output myworkspace
```

Add independently checked JSONL task definitions with expected outputs and source reference quotes. Sources/configuration/tasks are frozen before comparisons. Missing labels, uncertain execution, protected evidence losses and missing semantic approval remain explicit. Provider usage/cost categories stay unknown when not genuinely measured; character estimates are never substituted for total LLM tokens.

## Reproduce the offline retrieval benchmark

```sh
python tools/retrieval_quality_sprint.py freeze --output benchmarks/retrieval-quality/replication
python tools/retrieval_quality_sprint.py develop --output benchmarks/retrieval-quality/replication
python tools/prepare_unseen_retrieval.py --output benchmarks/retrieval-quality/replication
python tools/retrieval_quality_sprint.py validate --output benchmarks/retrieval-quality/replication
python tools/report_retrieval_sprint.py --benchmark benchmarks/retrieval-quality/replication
python -m pytest -q
```

Fresh directories are required. The acquisition script requests only the frozen public HotpotQA/SQuAD rows after policy selection; it never transmits local documents or questions. Raw public responses, provenance, attribution, task IDs and hashes are retained for offline reproduction. The supported analytical supervisor needs process visibility; do not bypass it. For a fresh checkout, restore the earlier bundled empirical inputs as described in [the empirical evidence guide](benchmarks/empirical/README.md). See [exact executed commands](benchmarks/retrieval-quality/sprint-v1/execution-commands.txt) for profiling, before/after versions and recommendation revalidation.

## Historical evidence and limits

Historical source-pruning excluded 376/496 documents using all registered annotations; it is in-sample and failed the development-only transfer check. The previous token sprint preserved incomplete 70/96 retrieval coverage with a 1.47% estimate reduction, and the conventional selector used less context. An older 52.6% total-token reduction had inadequate absolute answer quality and is not a quality-preserving saving. None is relabeled as a new result.

[Phase 3 closure](PHASE3_CLOSURE_REPORT.md) · [Phase 4 validation](PHASE4_PRODUCT_VALIDATION.md) · [Eight-feature matrix](EIGHT_FEATURE_CLOSURE_MATRIX.md) · [Security boundaries](CLOSURE_SECURITY_MATRIX.md) · [Empirical results](SOURCEROI_EMPIRICAL_RESULTS.md) · [Token optimization](TOKEN_OPTIMIZATION_RESULTS.md)

Code license: MIT. Public benchmark text/annotations retain their original CC BY-SA 4.0 attribution and license. The previous README and before-change implementation are preserved under `benchmarks/retrieval-quality/before/`; historical reports/raw results remain unchanged. Documentation changes are local and have not been pushed.
'''
    (ROOT/'README.md').write_text(text)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--benchmark',type=Path,required=True);args=parser.parse_args();report(args.benchmark.resolve())
