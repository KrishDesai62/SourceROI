"""Render empirical deliverables from preserved measurements; no experiments."""
import argparse
import csv
import json
from pathlib import Path
import random
import re
import statistics
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_empirical import ROOT, confusion, sha, write


def pct(a,b):return f'{100*a/b:.1f}%' if b else 'undefined'
def n(value):return f'{value:.3f}' if isinstance(value,float) else str(value)
def load(p):return json.loads(Path(p).read_text())
def derived(path,value):
    if path.exists():
        if load(path)!=value:raise ValueError("Derived evidence changed: "+str(path))
        return
    write(path,value)

def lost_count(e):return "UNKNOWN" if e.get("lost_tasks") is None else str(len(e["lost_tasks"]))+"/96"


def report(out):
    s=load(out/'summary.json');p=load(out/'protocol.json');base=load(out/'run/baseline.json')['rows']
    changes=[load(out/'run'/(c['id']+'.json')) for c in p['changes']]
    unique_changes=[];seen_manifests=set()
    for c in changes:
        key=json.dumps(c['candidate_manifest'],sort_keys=True)
        if key not in seen_manifests:unique_changes.append(c);seen_manifests.add(key)
    unique_ids={c['change']['id'] for c in unique_changes}
    ci=load(out/'ci-replay/summary.json');fixtures=load(out/'decision-fixtures/summary.json')
    evid=str(out.relative_to(ROOT)) if out.is_relative_to(ROOT) else str(out);rows=[]
    def row(experiment,identity,baseline,candidate,metric,b,c,denominator,qualification,path):
        rows.append({'experiment':experiment,'dataset_identity':identity,'baseline':baseline,'candidate':candidate,
                     'metric':metric,'baseline_value':b,'candidate_value':c,'denominator':denominator,
                     'quality_qualification':qualification,'evidence_path':path,'protocol_hash':p['hash']})
    identity=p['dataset']['task_hash']+':'+__import__('sourceroi.live.data_ci',fromlist=['digest']).digest(p['dataset']['manifest'])
    a_lines=[];a_details=[]
    split_check=load(out/'split-check/results.json')
    split_description='; '.join(f"{r['level']}: remove {r['removed']}/{r['eligible']}, heldout full retrieval {r['splits']['heldout']['baseline_fully_covered']}/{r['splits']['heldout']['tasks']} -> {r['splits']['heldout']['candidate_fully_covered']}/{r['splits']['heldout']['tasks']}, {len(r['splits']['heldout']['relative_losses'])} tasks lose coverage" for r in split_check)
    for level in ['source','document','passage']:
        a=load(out/f'run/A-{level}-availability.json');r=load(out/f'run/A-{level}-retrieval.json')
        joint=r['availability_safe_joint_rows'];subset=r['retrieval_safe_subset_joint_rows']
        a_lines.append(f"| {level} | {a['eligible']} | {a['individual_potentially_redundant']} ({pct(a['individual_potentially_redundant'],a['eligible'])}) | {len(a['joint_lost_tasks'])} | {r['tested_individual']} | {r['individual_preserving']} | {len(r['availability_safe_joint_lost_tasks'])} |")
        a_details.append(f"- {level}: availability-safe joint removal gives full retrieved coverage on {sum(x['reference_coverage']==1 for x in joint)}/96 tasks (baseline 70/96); {len(r['availability_safe_joint_lost_tasks'])}/96 tasks lose relative coverage. Separately, jointly removing the {r['retrieval_safe_subset_joint_count']} sampled individually preserving entities loses coverage on {len(r['retrieval_safe_subset_joint_lost_tasks'])}/96 tasks. End-to-end A measurement overhead: {r['wall_ms']/1000:.3f} s, including individual/joint experiments and immutable-cache hits.")
        row('A',identity,'all registered entities','availability-safe joint removal',f'{level}_entities_removed',0,a['individual_potentially_redundant'],a['eligible'],'Corpus quote availability only; no answer quality claim',f'{evid}/run/A-{level}-availability.json')
        row('A',identity,'baseline retrieval','availability-safe joint removal',f'{level}_relative_coverage_losses',0,len(r['availability_safe_joint_lost_tasks']),96,'No decrease for any task required; baseline already incomplete',f'{evid}/run/A-{level}-retrieval.json')
        row('A',identity,'baseline retrieval','availability-safe joint removal',f'{level}_fully_retrieved_quote_tasks',sum(x['reference_coverage']==1 for x in base),sum(x['reference_coverage']==1 for x in joint),96,'In-sample registered reference constraints, not answer accuracy',f'{evid}/run/A-{level}-retrieval.json')
        row('A',identity,'baseline retrieval','joint sampled individually preserving entities',f'{level}_relative_coverage_losses',0,len(r['retrieval_safe_subset_joint_lost_tasks']),96,'Joint removal measured directly, no extrapolation from singles',f'{evid}/run/A-{level}-retrieval.json')
        for i,x in enumerate(r['interventions']):
            row('A',identity,'baseline retrieval','exclude '+','.join(x['entities']),f'{level}_relative_coverage_losses',0,len(x['lost_tasks']),96,'Deterministic subset; not an all-corpus retrieval redundancy percentage',f'{evid}/run/A-{level}-retrieval.json#interventions/{i}')
    b=s['B'];engine=s.get('B_engine_only',b);unknown_plans=s.get('B_unknown_initial_plans',[]);universe=[t['id'] for t in p['dataset']['tasks']]
    strong={k:sum(confusion(c['strong_predicted'],c['change']['affected_task_labels'],universe)[k] for c in changes) for k in ['tp','fp','fn','tn']}
    row('B',identity,'conventional targeted','SourceROI benchmark pipeline (fallback included)','true_positive_task_changes',strong['tp'],b['tp'],b['tp']+b['fn'],'Controlled authored change labels; published task annotations do not independently validate change semantics',f'{evid}/run/*-*.json')
    for metric in ['fp','fn','tn']:
        row('B',identity,'conventional targeted','SourceROI benchmark pipeline (fallback included)',metric,strong[metric],b[metric],96*14,'Development policy behavior, not independent semantic accuracy',f'{evid}/summary.json')
    for c in changes:
        row('B_per_change',identity,'conventional targeted','SourceROI pipeline '+c['change']['id'],'predicted_task_count',len(c['strong_predicted']),len(c['predicted']),96,'Authored labels; confusion='+str(c['impact_metrics'])+'; initial_plan_error='+str(c.get('initial_plan_error')),f"{evid}/run/{c['change']['id']}.json")
    for c in ci['cases']:
        row('C',identity,'exhaustive ordinary coverage comparator','existing Data CI retrieval replay','detected_protected_reference_losses',len(c['expected_relative_losses']),len(c['detected']),96,'Adapter answer fields unmeasured; no new model calls',f"{evid}/ci-replay/{c['change_id']}.json")
    full=s['D']['full'];sr=s['D']['sourceroi'];target=s['D']['conventional_targeted'];avoided=full['evaluations']-sr['evaluations']
    timing_rows=load(out/'run/D-efficiency.json')
    repeat_counts=[sum(r['evaluations'] for r in timing_rows if r['method']=='sourceroi' and r['repeat']==i) for i in range(3)]
    row('C_unique_states',identity,'ordinary relative quote coverage','existing Data CI retrieval replay','detected_protected_reference_losses',sum(len(x['expected_relative_losses']) for x in ci['cases'] if x['change_id'] in unique_ids),sum(len(set(x['expected_relative_losses'])&set(x['detected'])) for x in ci['cases'] if x['change_id'] in unique_ids),sum(len(x['expected_relative_losses']) for x in ci['cases'] if x['change_id'] in unique_ids),'Exact candidate manifests deduplicated; authored interventions; no answer correctness claim',f'{evid}/ci-replay/summary.json')
    for method,d in s['D'].items():
        row('D',identity,'full candidate suite',method,'task_evaluations',full['evaluations'],d['evaluations'],full['possible'],'Predesignated repetition 0 of 14 scenarios; see per-repeat rows; cached accepted baseline shared; repeats not independent samples',f'{evid}/run/D-efficiency.json')
        for metric in ['mean_total_ms_per_suite','mean_planning_ms_per_suite','mean_cpu_seconds_per_suite','mean_worker_executions_per_suite','missed_regressions']:
            row('D',identity,'full candidate suite',method,metric,full[metric],d[metric],14,'3 matched cyclic-order repetitions; analytical cache cleared; warm OS cache',f'{evid}/run/D-efficiency.json')
    for i,r in enumerate(timing_rows):
        full_row=next(x for x in timing_rows if x['change_id']==r['change_id'] and x['repeat']==r['repeat'] and x['method']=='full')
        row('D_per_change_repeat',identity,'full candidate suite',r['method']+' '+r['change_id']+' repeat '+str(r['repeat']),'wall_ms',full_row['wall_ms'],r['wall_ms'],96,'Matched timing; actual evaluations='+str(r['evaluations'])+'; full_suite_fallback='+str(r['full_suite_fallback']),f'{evid}/run/D-efficiency.json#{i}')
    for r in split_check:
        for name,v in r['splits'].items():
            row('A_split_sensitivity',identity,'original retrieval','development-only '+r['level']+' pruning: '+name,'fully_retrieved_quote_tasks',v['baseline_fully_covered'],v['candidate_fully_covered'],v['tasks'],'Supplement frozen before execution; historically exposed split; no fresh independent heldout claim',f'{evid}/split-check/results.json')
    e_lines=[]
    for e in s['E']:
        row('E',identity,'original retrieval',str(e['policy']),'context_characters',s['baseline']['context_characters'],e['context_characters'],96,'Retrieval only; generated quality and provider tokens UNKNOWN',f'{evid}/run/E-context.json')
        row('E',identity,'original retrieval',str(e['policy']),'estimated_context_tokens',s['baseline']['estimated_context_tokens'],e['estimated_context_tokens'],96,'ceil(characters/4) per passage, no tokenizer or model savings claim',f'{evid}/run/E-context.json')
        e_lines.append(f"| `{e['policy']}` | {e['context_characters']} | {e['estimated_context_tokens']} | {lost_count(e)} |")
    ci_reg=[x for x in ci['cases'] if x['expected_relative_losses']];ci_non=[x for x in ci['cases'] if not x['expected_relative_losses']]
    detected=sum(bool(x['detected']) for x in ci_reg);false=sum(bool(x['detected']) for x in ci_non)
    total_reg=sum(len(x['expected_relative_losses']) for x in ci['cases'])
    unique_ci=[x for x in ci['cases'] if x['change_id'] in unique_ids]
    unique_events=sum(len(x['expected_relative_losses']) for x in unique_ci)
    unique_detected=sum(len(set(x['expected_relative_losses'])&set(x['detected'])) for x in unique_ci)
    unique_non=[x for x in unique_ci if not x['expected_relative_losses']]
    unique_false=sum(bool(x['detected']) for x in unique_non)
    actual_detect=sum(len(set(x['expected_relative_losses']) & set(x['detected'])) for x in ci['cases'])
    efficiency_pass=sr['missed_regressions']==0
    runtime_improves=sr['mean_total_ms_per_suite']<full['mean_total_ms_per_suite']
    fallbacks=sr.get('fallback_attempts',0)
    document=load(out/'run/A-document-availability.json');docretr=load(out/'run/A-document-retrieval.json')
    passage=load(out/'run/A-passage-availability.json')
    doc_full=sum(r['reference_coverage']==1 for r in docretr['availability_safe_joint_rows'])
    d_table='\n'.join(f"| {method} | {d['evaluations']}/{d['possible']} | {d['missed_regressions']} | {d['mean_total_ms_per_suite']/1000:.3f} | {d['mean_planning_ms_per_suite']/1000:.3f} | {d['mean_cpu_seconds_per_suite']:.3f} | {d['mean_worker_executions_per_suite']:.0f} |" for method,d in s['D'].items())
    with (ROOT/'SOURCEROI_BENCHMARK_COMPARISON.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    # Additional group-level sensitivity interval: no fitting or success threshold changes.
    es=load(out/'run/E-context.json');rng=random.Random(1729);groups={}
    for i,t in enumerate(p['dataset']['tasks']):groups.setdefault(t['group_id'],[]).append(i)
    sensitivity=[]
    for e in es:
        if not e.get('complete',True):
            sensitivity.append({'policy':e['policy'],'status':'INCONCLUSIVE','errors':e.get('errors',[])});continue
        deltas=[];keys=sorted(groups)
        for _ in range(2000):
            indexes=[i for group in rng.choices(keys,k=len(keys)) for i in groups[group]]
            deltas.append(statistics.mean(e['rows'][i]['context_characters']-base[i]['context_characters'] for i in indexes))
        deltas.sort();sensitivity.append({'policy':e['policy'],'mean_character_delta_group_bootstrap_ci95':[deltas[49],deltas[1949]],'groups':len(keys)})
    dedup_counts={k:sum(c['impact_metrics'][k] for c in unique_changes) for k in ('tp','fp','fn','tn')}
    derived(out/'unique-state-analysis.json',{'scenario_executions':14,'distinct_candidate_states':len(unique_changes),'retained_change_ids':sorted(unique_ids),'impact_confusion':dedup_counts,'data_ci_unique_regression_events':unique_events,'data_ci_unique_events_detected':unique_detected,'nonregressing_unique_states':len(unique_non),'false_alarms':unique_false})
    derived(out/'grouped-context-sensitivity.json',{'seed':1729,'draws':2000,'supplemental':'Group-resampling sensitivity; no policy selection or changed acceptance threshold','results':sensitivity})
    failures=[]
    for folder in sorted(out.parent.glob('sprint-*')):
        failures += [str(f.relative_to(ROOT)) for f in folder.glob('failure-*.txt')]
    test_text=(out/'tests-full.txt').read_text() if (out/'tests-full.txt').exists() else ''
    test_match=re.search(r'\d+ passed in [^\n]+',test_text)
    test_verdict=test_match.group(0) if test_match else 'Full regression result not yet recorded'
    report=f'''# SourceROI empirical results

New offline measurements on existing public documents; **no new model inference, paid calls, customer data, deployment or semantic review**. This sprint measures literal evidence and local computational work. Generation/answer-quality evaluation is **BLOCKED** pending its separate reviewed gate and fresh authorization.

## Executive results

- Corpus-availability ablation: {document['individual_potentially_redundant']}/{document['eligible']} documents ({pct(document['individual_potentially_redundant'],document['eligible'])}) and {passage['individual_potentially_redundant']}/{passage['eligible']} passages ({pct(passage['individual_potentially_redundant'],passage['eligible'])}) jointly removable while retaining all registered quote evidence for 96/96 tasks. These are benchmark-relative potential redundancies, not adjudicated safe deletions. Removed documents are unreferenced for these registered tasks, including distractor documents; they are not 376 duplicate files or evidence of useless knowledge for other tasks.
- Baseline retrieval has full quote coverage on **70/96** tasks. Joint document removal loses relative coverage on {len(docretr['availability_safe_joint_lost_tasks'])}/96 tasks. Do not reinterpret 96/96 corpus availability as 96/96 retrieval or answer accuracy.
- Scale: **14 controlled scenario executions, {len(unique_changes)} distinct candidate corpus states**. Updated-fact and version-replacement cases share edited bytes and are not independent examples.
- Impact mapping pipeline (including full-suite fallback after {len(unknown_plans)} unknown initial plans): TP {b['tp']}, FP {b['fp']}, FN {b['fn']}, TN {b['tn']} over **1,344 task-change pairs**; precision {n(b['precision'])}, recall {n(b['recall'])}, F1 {n(b['f1'])}. This tests authored controlled-change labels, not independent semantic change accuracy.
- Existing Data CI retrieval replay detects {actual_detect}/{total_reg} relative protected-reference losses across {detected}/{len(ci_reg)} regressing changes, with {false}/{len(ci_non)} nonregressing changes flagged. Conventional evaluator receives identical retrieval evidence; all {sum(x['matches'] for x in ci['cases'])}/14 relative detection sets match.
- Targeted reevaluation executes {repeat_counts} candidate task evaluations in the three timing passes, versus {full['evaluations']} per full pass. In predesignated repetition zero: {sr['evaluations']}/{full['evaluations']} evaluations: {avoided}/{full['evaluations']} avoided ({pct(avoided,full['evaluations'])}); misses {sr['missed_regressions']} defined relative losses. Safety qualification: **{'PASS for the benchmark pipeline including explicit full-suite fallbacks' if efficiency_pass else 'FAIL: missed regression(s), no safe-efficiency claim'}**. Conventional targeted executes {target['evaluations']}, misses {target['missed_regressions']}. No differentiated advantage is established.
- Planner worker-termination/resource errors triggered **{fallbacks}/42 SourceROI timing attempts** to fall back to full evaluation in the benchmark harness. This fallback is not production API behavior. Every failed planning attempt remains counted in wall/CPU cost. The supervisor reported a generic termination/resource error; the precise OS exit signal was not captured, so no specific CPU or memory cause is asserted.
- Total local evaluation time including planning: full {full['mean_total_ms_per_suite']/1000:.3f} s, SourceROI {sr['mean_total_ms_per_suite']/1000:.3f} s, conventional targeted {target['mean_total_ms_per_suite']/1000:.3f} s (mean of three complete 14-change passes). Task-count reduction and runtime/CPU outcomes are separate claims. {'Planning overhead exceeds the full-suite runtime; this is a negative net-speed result.' if not runtime_improves else 'This workload shows a local net-speed improvement; generalization remains unproven.'}

## Audit and frozen protocol

Selected the largest suitable local published QA corpus found: **2 sources, 496 distinct document byte hashes, 549 passage identities, 96 tasks**. All 96 published task annotations are retained. Source/paragraph overlaps and multiple references are not extra samples. The preexisting split is 48 development/48 designated heldout, previously exposed to this repository. No new heldout generalization claim is made; retrieval-policy parameters were not fitted this sprint. A's corpus pruning explicitly used all registered reference annotations, including the historically designated heldout split, so its preservation result is in-sample to those constraints. See `{evid}/audit.json` for all audited corpus/version counts and exclusions. Public-local and local-LLM collections overlap and are not summed. Independent published answer/reference annotations are distinct from this sprint's developer-authored intervention labels; no independent semantic reviewer was obtained.

Protocol hash: `{p['hash']}`. Task hash: `{p['dataset']['task_hash']}`. Exact document fingerprints, original tasks/configuration, policies, change IDs, labels, selection rules, thresholds, seed, budget and environment are frozen in `{evid}/protocol.json` and `corpus/snapshot.json`. The protocol and code hash were saved before comparisons. Earlier preparation failures/freezes remain separate; no labels, configurations or thresholds were tuned to observed results. A saved pre-continuation amendment added error recording, per-row timing checkpoints, and a conservative full-suite harness fallback after a worker resource failure; the initial run and exact initial runner are preserved in `run-initial/` and `runner-frozen.py`. The original protocol code hash applies to the initial execution; the continuation runner hash is bound in `continuation-protocol.json`. The separate E completion protocol and `runner-continuation.py` preserve the second failure and as-run code before the final tooling adopted smaller E batches. Interventions create new controlled workspace copies and never rewrite original public documents or frozen historical results.

Actual annual IRS editions are also remeasured offline in `run/IRS-real-version.json`; their old-reference losses are not legal/semantic errors in the newer notice. The 14 primary changes cover two distinct document anchors across seven controlled types: new information, updated fact, removed evidence, contradiction stress input, redundant unchanged copy, version replacement, unrelated appendix. Controlled additions are not real Wikipedia revisions. Deduplicating exact candidate manifests leaves {len(unique_changes)} distinct states; Data CI detects {unique_detected}/{unique_events} relative evidence-loss events over those unique states. Deduplicated detail is in `unique-state-analysis.json`. The contradiction-labeled public stress addition is an authored candidate claim, not independently adjudicated contradictory truth; the separate full-engine numeric-conflict fixture exercises a defined same-predicate contradiction. Updated-fact/version-replacement manipulations are correlated stress cases, not 14 independent naturally sampled incidents.

## A — Redundancy

| Level | All eligible | Individual availability-preserving | Joint availability losses | Retrieval singles tested | Individually retrieval-preserving | Availability-safe joint retrieval losses |
|---|---:|---:|---:|---:|---:|---:|
{chr(10).join(a_lines)}

{chr(10).join(a_details)}

Each of all 1,047 eligible entity singles was checked for literal corpus availability; joint removals were evaluated directly. Retrieval singles are **2/2 sources, 16/496 documents, 16/549 passages**, selected by frozen ID/reference strata. Those sampled retrieval percentages must not be extrapolated to all eligible entities. Complete joint sets were tested across all 96 retrieval tasks using the existing bounded measurement operation; large sets construct reduced input corpora without increasing production request limits. See each `A-*-availability.json` and `A-*-retrieval.json` for exact identities, rows and joint failures. All original corpus availability values are 1.0; baseline retrieval deficiencies are retained. Independent false-removal recommendations remain UNKNOWN; no deletion was applied.

A supplemental leakage sensitivity check freezes a development-only pruning rule before executing it, then evaluates the previously exposed heldout tasks: **{split_description}**. This directly tests the risk of extrapolating registered-evidence redundancy to tasks outside the pruning constraints. It is a separately frozen post-primary-protocol supplement, not a fresh independent heldout study. Relative losses also count tasks whose baseline quote coverage was partial. The registered-task document candidate itself still falls short of absolute full retrieved evidence on 1/96 tasks and grants no release approval. Raw protocol and both split results: `split-check/`.

## B — Impact prediction

Pipeline including benchmark fallback: TP {b['tp']}, FP {b['fp']}, FN {b['fn']}, TN {b['tn']}; precision {n(b['precision'])}, recall {n(b['recall'])}, F1 {n(b['f1'])}. Strong conventional comparator: TP {strong['tp']}, FP {strong['fp']}, FN {strong['fn']}, TN {strong['tn']}. Denominator 14 x 96 = 1,344 task-change pairs; positive denominator {b['tp']+b['fn']}; predicted-positive denominator {b['tp']+b['fp']}. No IID accuracy interval is appropriate for these correlated authored cases. Every false positive/negative is retained per case under `false_impact_examples`; selection details and causes remain in `spec.impact`. Successful engine-only plans: {14-len(unknown_plans)}/14; TP {engine['tp']}, FP {engine['fp']}, FN {engine['fn']}, TN {engine['tn']}; precision {n(engine['precision'])}, recall {n(engine['recall'])}, F1 {n(engine['f1'])}. Unknown initial engine plans: {unknown_plans}. Their fallback predictions are excluded from engine-only accuracy. Neither source-owner intent nor semantic change impact was independently adjudicated.

## C — Data CI

The real `run_data_ci` function was executed for all **14 changes**, using exact frozen retrieval observations at its evaluator boundary. It detected {actual_detect}/{total_reg} relative evidence-loss task/change events and blocked {detected}/{len(ci_reg)} regressing changes; false alarms {false}/{len(ci_non)} nonregressing changes. It ties the ordinary relative-coverage comparator on {sum(x['matches'] for x in ci['cases'])}/14 sets. These are Data CI's existing literal evidence checks, not generated answer checks. Adapter `correct=false`, accuracy=0 and variant latency=0 are explicit UNMEASURED sentinels; they must never be cited as observed answer quality. Model usage remains null. Real Data CI records were persisted in disposable candidate SQLite history.

The stricter Knowledge Decision absolute-full-coverage gate BLOCKs {s['C']['blocked']}/14 changes, including {s['C']['nonregression_blocked']} changes with no new relative regression, because the baseline already fails coverage on 26/96 tasks. These inherited-deficiency alarms are preserved. The two rules answer different questions; neither is relabeled to improve a result. Full decision-engine reexecution additionally preserves the existing four authored uncertainty fixtures (28 experiment verdicts); missing labels remain INCONCLUSIVE and sufficient unchanged evidence remains REVIEW, never production ACCEPT. This is a **new execution of an existing fixture**, not 28 new independent examples. Evidence: `decision-fixtures/summary.json`, `run/*-*.json`, `ci-replay/*.json`.

## D — Reevaluation efficiency and net overhead

Accepted baseline retrieval is computed once and shared by all methods; its measured cost was {load(out/'run/baseline.json')['wall_ms']/1000:.3f} s. Full reruns execute every candidate task. SourceROI executes its existing conservative impact planner then selected candidate tasks. On resource error, the amended benchmark harness executes all tasks and records the error; this does not silently grant a successful product plan. There were {fallbacks}/42 fallback timing attempts. If an initial per-case plan fails, its prediction is explicitly a benchmark fallback, not successful product impact analysis; `initial_plan_error` records this distinction. Conventional targeting independently computes source differences plus registered-reference and lexical dependencies with the same history (none) and uncertainty treatment.

| Method | Candidate evaluations | Missed relative regressions | Wall seconds per 14 changes | Planning seconds | CPU seconds incl. children | Worker executions |
|---|---:|---:|---:|---:|---:|---:|
{d_table}

The table's task counts use predesignated repeat zero only; SourceROI counts across all three passes are {repeat_counts}, because fallback-triggering resource failures vary. Conventional targeting uses 281 evaluations and full reruns 1,344 in every pass. Three repeated matched runs improve timing measurement, not independent sample size. No best repetition was selected. Method order rotates per repetition. Analytical result caches are cleared before every method; OS/disk caches remain warm and comparable. Wall time includes source ingestion, planning, worker supervision, context evaluation and result transfer. CPU includes this Python process and reaped children (including supervision); it is not whole-machine utilization. Read-only local benchmark results omit production service overhead and model cost. Raw per-method/per-change/per-repeat rows and overhead are in `run/D-efficiency.json`. Mean per-change SourceROI-minus-full wall delta bootstrap 95% interval: {s['D_paired_change_mean_ms_delta_ci95']} ms, resampled over 14 controlled changes; correlated change types/anchors limit interpretation. No significance/generalization claim is made. No human time was measured. There is no claim of lower net computational work when wall or CPU overhead exceeds the baseline.

## E — Context efficiency

| Configuration | Retrieved characters | Estimated context tokens | Tasks losing relative quote coverage |
|---|---:|---:|---:|
| Original | {s['baseline']['context_characters']} | {s['baseline']['estimated_context_tokens']} | 0/96 |
{chr(10).join(e_lines)}

Estimates sum ceil(passage characters/4), exclude prompt scaffolding and completion, and are not tokenizer counts. Actual tokenizer context, provider prompt/completion/total tokens, independent answer correctness, inference cost and acceptable-answer-quality savings are UNKNOWN. All failed policies are retained; no success is selected after observing labels. The initial 12-task policy batch terminated with a worker resource/termination error; `completion-protocol.json` records an unchanged-policy retry with one task per operation. Completion and per-policy overhead are in `E-context.json`; the failed run remains in the failure logs. Bounded batch size was reduced, not resource limits increased. Task-level paired context intervals are in `E-context.json`; supplemental group-resampling intervals (2,000 draws, seed 1729) are in `grouped-context-sensitivity.json`. Neither proves answer-quality equivalence. Historical exploratory 52.6% total-token reduction had only 1/3 supported answers correct in both configurations; it is historical and remains unsuitable as a quality-preserving savings claim.

## Preservation, limitations and reproduction

Original feature/authentication/isolation/release code is unchanged. No model server was started; new generations **0**, external spend **$0**. Existing Phase 3 security, hard aggregate memory, recovery and independent authority blockers remain. This is controlled offline validation, not production acceptance. Independent heldout semantic change labels, adjudicated removal labels, actual representative customer integrations and measured developer time remain missing.

Historical preservation: `{evid}/historical-integrity.json`. Supplemental raw-byte audit corrects the preparation audit's overly broad same-corpus wording: public-local-96 and local-llm-96 share 452/496 document hashes, with 540 distinct hashes in their union; they are overlapping historical variants, not independent replicated samples. See `audit-supplement.json`. Failure logs: {', '.join(failures) if failures else 'none'}; initial restricted /bin/ps failure preserved. Preparation-only `sprint-v2` was superseded before comparisons to support explicit bulk reduced-corpus inputs and CPU accounting; labels and thresholds were unchanged. Regression verification: **{test_verdict}**. Tests and exact executed commands are in `{evid}/execution-commands.txt` and `tests-full.txt`. The benchmark does not require network access, paid services, or a tokenizer/model binary; it requires the supported macOS supervisor permissions and existing Python dependencies. Corpus/provenance are retained locally for reproduction, with original attribution.

```sh
workspace/design-partner/venv/bin/python tools/benchmark_empirical.py freeze --output NEW_DIRECTORY
workspace/design-partner/venv/bin/python tools/benchmark_empirical.py run --output NEW_DIRECTORY
workspace/design-partner/venv/bin/python tools/check_empirical_split.py --benchmark NEW_DIRECTORY --output NEW_DIRECTORY/split-check
workspace/design-partner/venv/bin/python tools/replay_empirical_ci.py --benchmark NEW_DIRECTORY --output NEW_DIRECTORY/ci-replay
workspace/design-partner/venv/bin/python tools/report_empirical.py --benchmark NEW_DIRECTORY
workspace/design-partner/venv/bin/python -m pytest -q
```

Fresh directories are required. If a resource error interrupts only the final E stage after `run/D-efficiency.json` exists, preserve the failure and use `tools/finish_empirical.py --benchmark NEW_DIRECTORY` to finish unchanged policies in individual-task batches; never increase worker limits. In a fresh checkout, first run `tools/restore_empirical_inputs.py --benchmark benchmarks/empirical/sprint-v3` with the configured Python environment; it restores bundled public inputs only into missing workspace paths and refuses hash mismatches. Any configured Python 3.10+ environment with project/dev dependencies may replace the local venv path. The report renderer updates only derived deliverables and refuses to replace different statistical evidence; original raw results and protocols remain immutable. Compare semantic measurements, hashes and counts; wall times, run IDs and transient paths naturally differ.
'''
    (ROOT/'SOURCEROI_EMPIRICAL_RESULTS.md').write_text(report)
    doc_full=sum(r['reference_coverage']==1 for r in docretr['availability_safe_joint_rows'])
    qualified_doc=not docretr['availability_safe_joint_lost_tasks'] and document['joint_preserves_all']
    approved=f"Measured {document['individual_potentially_redundant']}/{document['eligible']} benchmark documents ({pct(document['individual_potentially_redundant'],document['eligible'])}) as jointly removable while retaining registered quote evidence across 96 public QA tasks" if qualified_doc else 'Quantified corpus quote redundancy; joint retrieved coverage did not preserve all tasks, so no retrieval-safe document reduction claim.'
    dclaim=f"Candidate reevaluation counts were {repeat_counts} across three 14-scenario passes, versus {full['evaluations']} per full pass, without missing {total_reg} defined reference-loss events per pass; no extra regression detection over conventional targeting" if efficiency_pass else 'Targeted reruns missed defined regressions; no safe evaluation-work reduction claim.'
    metrics=f'''# SourceROI resume metrics

## Suitable now, with scope retained

1. **{approved}.** Full registered-quote retrieval coverage increased from 70/96 to {doc_full}/96 tasks in this joint document intervention. Experiment A; `{evid}/run/A-document-availability.json` and `A-document-retrieval.json`. Public corpus; evidence-only; baseline retrieved full coverage 70/96. No answer-quality claim; labels informed the removal set, so this is in-sample evidence preservation. {'Joint retrieval condition passed.' if qualified_doc else 'Use corpus availability wording only.'}
2. **{dclaim}.** Experiment D; `{evid}/run/D-efficiency.json`, C replay. Planning/runtime/CPU are separate; no competitive superiority or human-time claim. {'Local runtime was higher than full reruns, so this is task-count reduction only, not computational efficiency.' if not runtime_improves else 'Local timing improvement is limited to this workload.'} Full-suite fallbacks occurred in {fallbacks}/42 timing attempts and are included.
3. **Detected {unique_detected}/{unique_events} defined protected-reference losses across {len(unique_ci)-len(unique_non)} regressing states among {len(unique_ci)} distinct controlled corpus states, with {unique_false}/{len(unique_non)} nonregressing-state alarms.** Existing Data CI retrieval replay; `{evid}/ci-replay/summary.json`. Ties competent conventional coverage checks; authored stress cases, no semantic accuracy claim.

## True but misleading without substantial qualification

- {pct(document['individual_potentially_redundant'],document['eligible'])} redundant documents: restricted to registered evidence on 96 previously exposed public tasks, not real-world knowledge redundancy or approved deletions.
- {pct(avoided,full['evaluations'])} fewer reevaluations: workload/task counts only; {'no observed relative loss missed' if efficiency_pass else 'fails safety because a loss was missed'}, same conventional dependency information available, full runtime includes planner overhead.
- Pipeline including fallback precision {n(b['precision'])}/recall {n(b['recall'])}; successful engine-only precision {n(engine['precision'])}/recall {n(engine['recall'])} ({len(unknown_plans)} initial plans unknown): development-authored change oracle, {b['tp']+b['fn']} positive task-change labels, correlated intervention types. Published original task answers do not independently adjudicate these changes.
- Context reductions: retrieval characters/estimates only; policies may drop protected evidence and no new answers were generated.
- Regression tests are preservation evidence, not a product-impact metric; historical 594 tests and 20/20 replay are not new outcomes.

## Cannot be claimed

Independent semantic answer accuracy; quality-preserving LLM-token/cost savings; developer-hours saved; customer adoption/ROI; superiority over a maintained conventional targeted evaluator; production security acceptance; generalization to unseen tasks or naturally occurring revisions. Historical 52.6% token reduction is not acceptable-quality savings.

## Independent review still required

A reviewer should verify the frozen published corpus/annotation lineage, removal scope, controlled-change oracle, fair conventional targeting, cache/timing accounting, adapter-only answer fields, and proposed resume wording. No independent reviewer has signed these metrics. Semantic accuracy, real customer value and generation remain unvalidated. The startup vision may be stated as product purpose, not achieved business impact.
'''
    (ROOT/'SOURCEROI_RESUME_METRICS.md').write_text(metrics)
    bullets=[
        r'\item Built SourceROI, an AI knowledge intelligence platform for evaluating RAG sources, tracking knowledge changes, and producing reviewable release decisions.',
        (rf'\item Measured {document["individual_potentially_redundant"]}/{document["eligible"]} public-corpus documents as jointly removable on a registered-task benchmark, increasing full quote retrieval from 70/96 to {doc_full}/96 QA tasks without losing registered evidence.' if qualified_doc else r'\item Quantified source, document, and passage contributions on 496 public documents and 96 QA tasks, measuring corpus evidence retention and retrieved coverage separately.'),
        (rf'\item Reduced candidate reevaluation from {full["evaluations"]:,} to {sr["evaluations"]:,} tasks across 14 controlled changes without missing {total_reg} defined evidence regressions; matched a conventional targeted baseline.' if efficiency_pass else r'\item Benchmarked dependency-based reevaluation against full-suite and conventional targeted evaluation, preserving missed regressions and planning overhead as explicit failure criteria.'),
        rf'\item Exercised Data CI on {len(unique_changes)} distinct controlled corpus states, detecting {unique_detected}/{unique_events} protected-reference losses with {unique_false}/{len(unique_non)} nonregressing-state alarms; preserved reproducible protocols and raw evidence.'
    ]
    if not runtime_improves:
        bullets[2]=r'\item Implemented versioned source, document, and passage contribution analysis with joint ablations, protected-evidence checks, and reviewable knowledge-change decisions.'
    (ROOT/'SOURCEROI_RESUME_BULLETS.tex').write_text('% Retrieval/evidence-only measurements; controlled changes, no generated-answer quality claims.\n\\begin{itemize}\n'+'\n'.join(bullets)+'\n\\end{itemize}\n')
    print(json.dumps({'csv_rows':len(rows),'A_joint_retrieval_qualified':qualified_doc,'D_qualified':efficiency_pass,'data_ci_reference_events':total_reg}))

if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--benchmark',type=Path,required=True);args=a.parse_args();report(args.benchmark.resolve())
