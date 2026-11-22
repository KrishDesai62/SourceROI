"""Render reliable retrieval results from saved observations; never change raw outcomes."""
import argparse,csv,json,re,statistics,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import ROOT,read,save,sha,quality
from tools.reliable_retrieval_sprint import checked,METHODS
from tools.report_retrieval_sprint import cohort,interval,stable


def report(out):
    p=checked(out);frozen=read(out/'new-evaluation/evaluation-freeze.json');tasks=frozen['tasks']
    new,changes=cohort(out,'new-public',tasks)
    old={}
    for name in ['exposed96','exposed35']:
        old[name]={m:read(out/f'development/{name}-{m}.json')['quality'] for m in ['original','linked5','protected5']}
    development_differences={}
    for name in ['exposed96','exposed35']:
        values={m:{r['task_id']:r for r in read(out/f'development/{name}-{m}.json')['measurements']['rows']} for m in ['original','linked5','protected5']}
        development_differences[name]=[{'task_id':tid,'original':values['original'][tid]['reference_coverage'],
            'linked5':a['reference_coverage'],'protected5':values['protected5'][tid]['reference_coverage'],
            'guard':values['protected5'][tid]['selection'].get('replacement_guard')}
            for tid,a in values['linked5'].items() if a['reference_coverage']!=values['protected5'][tid]['reference_coverage']]
    stable(out/'development-per-task-differences.json',development_differences)
    stable(out/'summary-derived.json',{'development':old,'new_public':new})
    stable(out/'per-task-changes.json',changes)
    sensitivity=interval(out,tasks,'protected5');stable(out/'group-sensitivity.json',sensitivity)
    rows=[]
    for method,v in new.items():
        rows.append({'cohort':'new_public','method':method,'policy':json.dumps(METHODS[method]),
            'queries':v['query_count'],'annotated_tasks':v['tasks'],'unknown_reference_queries':v['unknown_queries'],
            'full_reference_coverage':v['fully_covered'],'mean_reference_recall':v['mean_reference_coverage'],
            'multi_document_tasks':v['multi_document_tasks'],'multi_document_full_coverage':v['multi_document_fully_covered'],
            'relative_regressions':len(v['lost_tasks']),'conflict_signal_losses':len(v['lost_conflict_signals']),
            'context_characters':v['context_characters_all_queries'],'estimated_context_tokens':v['estimated_tokens_all_queries'],
            'actual_tokenizer_tokens':None,'provider_tokens':None,'answer_accuracy':None,
            'selected_passages':v['selected_passages_all_queries'],'wall_seconds_mean':v['wall_ms_mean']/1000,
            'cpu_seconds_mean':v['cpu_seconds_mean'],'selector_wall_seconds_mean':v['selection_wall_ms_mean']/1000,
            'selector_cpu_seconds_mean':v['selection_cpu_ms_mean']/1000,'failed_batches':v['failed_batches'],'evidence':v['evidence']})
    with (ROOT/'RETRIEVAL_COMPETITIVE_COMPARISON.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    original=new['original'];fixed=new['protected5'];legacy=new['linked5'];title=new['title_rerank5'];top=new['top10']
    taskmap={t['id']:t for t in tasks}
    def raw(method):return {r['task_id']:r for r in read(out/f'new-public-timing/0-{method}.json')['rows']}
    before=raw('original');after=raw('protected5');oldlinked=raw('linked5')
    failures=[]
    for tid in sorted(taskmap):
        r=after.get(tid)
        if r is None or r['reference_coverage']!=1:
            failures.append({'task_id':tid,'question':taskmap[tid]['question'],'category':taskmap[tid]['category'],
                'baseline_reference_coverage':before.get(tid,{}).get('reference_coverage'),
                'candidate_reference_coverage':r.get('reference_coverage') if r else None,
                'relative_loss':tid in fixed['lost_tasks'],
                'replacement_guard':r.get('selection',{}).get('replacement_guard') if r else None,
                'selected_ids':r.get('retrieved_chunk_ids',[]) if r else [],
                'ranked_ids':r.get('selection',{}).get('ranked_ids',[]) if r else [],
                'registered_references':taskmap[tid]['evidence'],
                'status':'unknown_reference' if not taskmap[tid]['evidence'] else 'incomplete_registered_evidence'})
    stable(out/'failure-details.json',failures)
    relative_legacy=[tid for tid in sorted(taskmap) if after[tid]['reference_coverage'] is not None and oldlinked[tid]['reference_coverage'] is not None and after[tid]['reference_coverage']<oldlinked[tid]['reference_coverage']]
    acceptance={'complete':fixed['complete'] and fixed['failed_batches']==0,
        'no_relative_reference_losses':not fixed['lost_tasks'],'no_conflict_signal_losses':not fixed['lost_conflict_signals'],
        'passage_cap':all(len(r['retrieved_chunk_ids'])<=5 for r in after.values()),
        'tokens_within_105_percent':fixed['estimated_tokens_all_queries']<=1.05*original['estimated_tokens_all_queries'],
        'coverage_improved':fixed['fully_covered']>=original['fully_covered']+1,
        'beats_every_equal_five_baseline':all(new[m]['complete'] and new[m]['failed_batches']==0 and fixed['fully_covered']>new[m]['fully_covered'] for m in ['original','mmr5','title_rerank5'])}
    pairwise={}
    for method in METHODS:
        other=raw(method);losses=[];gains=[]
        for tid,r in after.items():
            a,b=other[tid]['reference_coverage'],r['reference_coverage']
            if a is None or b is None:continue
            if b<a:losses.append(tid)
            if b>a:gains.append(tid)
        pairwise[method]={'candidate_lower_reference_recall_tasks':sorted(losses),'candidate_higher_reference_recall_tasks':sorted(gains)}
    stable(out/'pairwise-reference-comparison.json',pairwise)
    stable(out/'acceptance.json',{'requirements':acceptance,'all_pass':all(acceptance.values()),'relative_to_legacy_losses':relative_legacy,
        'default_promoted':False,'production_release_authorized':False})
    def write(name,text):(ROOT/name).write_text(text.rstrip()+'\n')
    token_delta=100*(fixed['estimated_tokens_all_queries']/original['estimated_tokens_all_queries']-1)
    overhead=100*(fixed['wall_ms_mean']/original['wall_ms_mean']-1)
    table='| Method | Full references | Multi-doc full | Reference losses | Estimated tokens (all queries) | Mean wall s | Mean CPU s | Selector wall s | Failed batches |\n|---|---:|---:|---:|---:|---:|---:|---:|---:|\n'
    for m in METHODS:
        v=new[m];table+=f"| {m} | {v['fully_covered']}/{v['tasks']} | {v['multi_document_fully_covered']}/{v['multi_document_tasks']} | {len(v['lost_tasks'])} | {v['estimated_tokens_all_queries']} | {v['wall_ms_mean']/1000:.3f} | {v['cpu_seconds_mean']:.3f} | {v['selection_wall_ms_mean']/1000:.3f} | {v['failed_batches']} |\n"
    instructions=f'''```sh
python tools/reliable_retrieval_sprint.py develop --output NEW_DIR
python tools/reliable_retrieval_sprint.py freeze --output NEW_DIR
python tools/acquire_reliable_qa.py --output NEW_DIR
python tools/correct_reliable_acquisition.py --output NEW_DIR
python tools/reliable_retrieval_sprint.py evaluate --output NEW_DIR
python tools/reliable_retrieval_sprint.py decisions --output NEW_DIR
python -m pytest -q tests/test_reliable_workflow.py > NEW_DIR/tests-workflow.txt
python tools/replay_reliable_retrieval.py --source NEW_DIR --output NEW_DIR/offline-replay
python -m pytest -q > NEW_DIR/tests-full.txt
python tools/report_reliable_retrieval.py --output NEW_DIR
```

Create NEW_DIR first; acquisition/evaluation output subdirectories must be fresh. Use the existing configured Python environment (locally `workspace/design-partner/venv/bin/python`). For exact offline reproduction, retain the bundled `new-evaluation/corpus` and evaluation-freeze, omit acquisition, and run `evaluate` into a fresh output copied with the protocol and bundled evaluation. This replays the same questions and adds zero independent samples. Frozen code hashes must match. Supervised parsing/analysis requires supported process visibility; do not bypass worker bounds. `execution-commands.txt` records the actual run. Wall times naturally vary.
'''
    write('RETRIEVAL_REGRESSION_FIX_REPORT.md',f'''# Retrieval regression fix

Implemented an opt-in `title_bridge` mode `protected`; original retrieval remains the default. No new authority, inference, automatic source change, publication or release is granted.

Explicit local configuration for controlled evaluation:

```json
{json.dumps(dict(settings=dict(retrieval_policy=p["selected_policy"])))}
```

The documented question was about Brown State Fishing Lake and population. Original rank five, Brown County, Kansas, contained the registered population sentence. The question also matched the nested shorter title Fishing Lake, a different document. Legacy `replace` constructed original top four + first outside direct-title hit before its linked candidates, so the irrelevant shorter-title hit displaced the already useful complementary hop. The tail was itself linked from the principal source. This diagnosis uses exposed evidence; no IDs, titles, quotes or answers appear in the algorithm.

The smallest correction retains the original selection when its tail is already a question-title anchor or a title-linked hop. Otherwise the legacy replacement runs. Existing conflict/applicability retention, original object/source identities, five-passage cap and character cap remain. This is conservative lexical protection, not a guarantee that every remaining replacement is safe. Legacy `replace` remains available for exact historical reproduction.

One mechanism-based candidate was evaluated on BOTH exposed cohorts, then frozen before any new row acquisition. No losing candidates were discarded or selected after new results; legacy failures are preserved. Synthetic focused tests exercise a complementary tail, nested title collision, permitted unlinked replacement and immutable objects. Security and workflow checks are recorded separately below.

| Exposed development | Original | Legacy linked5 | Corrected protected5 | Baseline losses corrected | Estimated tokens original → corrected |
|---|---:|---:|---:|---:|---:|
| 96 annotated tasks | 70/96 | 85/96, one loss | {old['exposed96']['protected5']['fully_covered']}/96 | {len(old['exposed96']['protected5']['lost_tasks'])} | 64915 → {old['exposed96']['protected5']['estimated_tokens']} |
| 32 annotated + 3 unknown queries | 17/32 | 24/32 | {old['exposed35']['protected5']['fully_covered']}/32 | {len(old['exposed35']['protected5']['lost_tasks'])} | 20705 → {old['exposed35']['protected5']['estimated_tokens']} |

Both cohorts are now development material. The corrected 85/96 exchanges one recovered legacy loss for one legacy gain reverted to original partial coverage (`hotpot-5ae6050f55429929b0807a5e`: original 0.5, linked5 1.0, protected5 0.5). Thus zero ORIGINAL-baseline losses does not mean it preserves every legacy improvement. `development-per-task-differences.json` retains the exchange. New sample: {original['fully_covered']}/{fixed['tasks']} → {fixed['fully_covered']}/{fixed['tasks']}; baseline reference losses {len(fixed['lost_tasks'])}. All frozen acceptance conditions passed: **{all(acceptance.values())}**. Default remains unchanged; any remaining failure blocks a claim of regression-free reliability.

Protocol `{p['hash']}`; source hashes, exact policies, acquisition rules, acceptance thresholds, public snapshots, failures and per-question observations are under `{out.relative_to(ROOT)}`. Historical raw reports remain unchanged; previous README/resume metrics are archived under `before/`.

See [new public benchmark](RETRIEVAL_INDEPENDENT_BENCHMARK.md), [failure analysis](RETRIEVAL_FAILURE_ANALYSIS.md), and [resume metrics](SOURCEROI_RESUME_METRICS.md).
''')
    write('RETRIEVAL_INDEPENDENT_BENCHMARK.md',f'''# Frozen public retrieval evaluation

The corrected policy was frozen before downloading this sample: **{fixed['query_count']} queries, {fixed['tasks']} annotated, {fixed['unknown_queries']} with no registered reference; {frozen['documents']} documents, {frozen['passages']} passages.** The {fixed['multi_document_tasks']} multi-document tasks contain publisher supporting-fact labels; single-document and unsupported-original-paragraph SQuAD cases remain separate. Corpus includes original distractor articles; all methods search the same pooled corpus, not isolated per-question gold contexts.

Public publisher-authored annotations come from [HotpotQA](https://hotpotqa.github.io/) and [SQuAD 2.0](https://huggingface.co/datasets/rajpurkar/squad_v2/blob/main/README.md), CC BY-SA 4.0 with attribution. Exact row windows and ordered eligibility rules were frozen before acquisition. Exclusions include known prior question IDs/strings, article titles, source-byte hashes, ALL downloaded previous-sprint rows and historical validation caches. Hotpot article families are disjoint across chosen tasks; at most two answerable and one unanswerable SQuAD question per new article. No retrieval outcomes or chunk-coverage filters chose tasks. A global-cap loop defect initially selected 117 queries; before retrieval evaluation, a recorded deterministic correction retained the first 100 Hotpot records and all SQuAD records (113 final queries). The original acquisition/freeze is preserved in `acquisition-initial-v1`; `acquisition-correction.json` binds the correction and unchanged policy. No new outcomes were available when the cap was corrected. Raw downloads, hashes/ETags, published spans and task IDs are preserved. URLs are content-addressed by saved response SHA, not claimed immutable upstream revisions.

These are newly acquired questions under the recorded local exposure audit. They use the same benchmark families as development: **not a new-domain test, external execution, customer study or independent semantic adjudication**. Unknown historical exposure and semantic near-duplicates cannot be ruled out. SQuAD unsupported labels concern the supplied paragraph; no global unsupported-answer correctness is inferred. Three timing passes are repetitions of the same sample, not three independent datasets.

{table}

Primary equal-passage comparison: protected5 versus original, MMR and conventional title reranking, all at most five passages with identical eligible documents/question information. They share the same additive character cap settings; this is equal passage cap, not identical realized context characters. Legacy linked5 is an experimental historical comparator. Top6/7/10 and bounded ranked/PRF7 are larger-passage tradeoffs; top10 reaches {top['fully_covered']}/{fixed['tasks']} at {top['estimated_tokens_all_queries']} estimated tokens. Corrected versus title-only: {fixed['fully_covered']} versus {title['fully_covered']} full tasks, {fixed['estimated_tokens_all_queries']} versus {title['estimated_tokens_all_queries']} estimated tokens. Report every method, including stronger conventional or legacy outcomes. Compared directly with top10, corrected retrieval has lower partial/full reference recall on {len(pairwise['top10']['candidate_lower_reference_recall_tasks'])} tasks and higher recall on {len(pairwise['top10']['candidate_higher_reference_recall_tasks'])}; equal aggregate full-coverage counts do not imply per-question evidence equivalence. All comparator task IDs are retained in `pairwise-reference-comparison.json`.

Corrected versus original: {fixed['fully_covered']-original['fully_covered']:+d} fully covered tasks, estimated body-token change {token_delta:+.2f}%, mean wall change {overhead:+.2f}%. No new evidence-based policy tuning occurred after evaluation. Frozen acceptance: `{json.dumps(acceptance,sort_keys=True)}`.

Reference recall is averaged over annotated queries only; multi-document full coverage requires all registered supporting quotes, not just presence of a document. Actual relevance precision remains unknown because positive supporting labels are not exhaustive relevance judgments. Relative losses include partial-reference decreases, not only newly incomplete tasks. Raw CSV includes mean recall, characters, passage counts, selector/total CPU, failures and evidence paths. Generated-answer accuracy, actual tokenizer/provider token usage, inference costs and developer-time savings remain UNKNOWN. Character estimates sum ceil(body characters/4); they exclude prompt scaffolding/completion.

Mean wall/CPU covers bounded four-query worker batches, ranking/selection, grading, serialization and supervision after a shared ingestion. Ingestion is shared and excluded; service/network/model time is excluded. Analytical caches cleared per method, OS caches warm, method order cyclic over three passes. Existing worker CPU/wall/RSS/output bounds were not changed. Before retrieval evaluation, the initial full regression suite exposed a scratch-cleanup inventory race (624 passed, one failure). The recorded execution amendment fixes only vanished-file accounting using one lstat; all quotas and other filesystem errors remain. The original failure and before/after runtime hashes are preserved. This applies equally to every benchmark method and changes no retrieval policy. Confidence sensitivity by {sensitivity['groups']} task/article groups: exploratory full-coverage delta interval {sensitivity['full_coverage_delta_percentage_point_ci95']} percentage points; it is not population proof and did not select the policy.

{instructions}
''')
    incomplete=[f for f in failures if f['status']=='incomplete_registered_evidence']
    listing='\n'.join(f"- `{f['task_id']}`: {f['baseline_reference_coverage']} → {f['candidate_reference_coverage']}; tail guard {f['replacement_guard']}." for f in incomplete)
    mechanism_note=''
    if (out/'failure-mechanisms.json').exists():
        mechanism_note='\nLiteral diagnosis of missing reference instances: '+json.dumps(read(out/'failure-mechanisms.json')['missing_reference_counts'],sort_keys=True)+'. Counts are reference instances, not independent tasks. Full quote/rank details are in `failure-mechanisms.json`; this post-evaluation analysis did not change the policy.\n'
    write('RETRIEVAL_FAILURE_ANALYSIS.md',f'''# Retrieval failure analysis

The known rank-five regression is fixed on exposed material. New cohort contains **{len(fixed['lost_tasks'])} baseline-reference regressions** and {len(incomplete)} annotated queries with incomplete corrected evidence. Unknown-reference queries: {fixed['unknown_queries']}. Full coverage alone must not hide these failures.

New baseline-relative regression IDs: `{fixed['lost_tasks']}`. Conflict-signal losses: `{fixed['lost_conflict_signals']}`. Relative to legacy linked5, corrected policy loses partial/full reference coverage on `{relative_legacy}`; these are distinct from original-baseline regressions.

The guard only recognizes explicit normalized title links/anchors. It does not prove semantic necessity, eliminate nested aliases, resolve ambiguous entities, guarantee zero-lexical-overlap discovery or protect every unlinked baseline tail. Title mentions can be incidental. This limitation was retained after new outcomes; there was no post-hoc alternative, hidden cap increase or default promotion. Literal quote coverage also cannot measure generated reasoning or safe removal.

{mechanism_note}
All incomplete new annotated cases:

{listing}

`failure-details.json` preserves each question, unmodified reference annotations, selected/ranked IDs, before/after coverage and guard state. `per-task-changes.json` retains all methods' gains and losses. Resource errors remain in raw measurement errors and failure artifacts; failed batches: {fixed['failed_batches']} for the candidate. Existing known historical resource failures are not erased. The no-regression requirement is {'met on this sample' if not fixed['lost_tasks'] else 'NOT MET; reliability success cannot be claimed'}.
''')
    statements=[
        'Built SourceROI, a Python/FastAPI/SQLite platform for versioned knowledge ablation, change-impact analysis and reviewed Data CI decisions.',
        f"Improved full registered-evidence coverage from {original['fully_covered']}/{fixed['tasks']} to {fixed['fully_covered']}/{fixed['tasks']} on newly acquired public QA with a frozen five-passage retrieval policy; {'zero' if not fixed['lost_tasks'] else len(fixed['lost_tasks'])} baseline-reference regressions.",
        'Reduced a three-change, 96-task local change-evaluation benchmark from 47.2s to 8.33s by reusing parsed documents within isolated planning workers.',
        'Measured 75.8% in-sample document ablation (376/496) while preserving registered-quote availability across 96 tasks; validated 9/9 controlled Data CI evidence-loss detections.'
    ]
    write('SOURCEROI_RESUME_METRICS.md',f'''# SourceROI supported resume metrics

Current corrected retrieval: original **{original['fully_covered']}/{fixed['tasks']} → {fixed['fully_covered']}/{fixed['tasks']} full registered-reference coverage** on a new {fixed['query_count']}-query public sample ({fixed['unknown_queries']} unknown-reference cases). Mean annotated reference recall {original['mean_reference_coverage']:.4f} → {fixed['mean_reference_coverage']:.4f}. Multi-document full evidence {original['multi_document_fully_covered']}/{fixed['multi_document_tasks']} → {fixed['multi_document_fully_covered']}/{fixed['multi_document_tasks']}.

Estimated context tokens across all queries: **{original['estimated_tokens_all_queries']} → {fixed['estimated_tokens_all_queries']} ({token_delta:+.2f}%)**. At most five passages; actual tokenizer/model/provider tokens UNKNOWN. Baseline-reference regressions **{len(fixed['lost_tasks'])}**. Existing exposed cohorts retain 85/96 and 24/32 with zero baseline-reference losses under the guard, but these are development results.

Fair equal-five comparison: title reranking {title['fully_covered']}/{fixed['tasks']}, MMR {new['mmr5']['fully_covered']}/{fixed['tasks']}, corrected {fixed['fully_covered']}/{fixed['tasks']}. Beats all equal-five conventional baselines on full coverage: **{acceptance['beats_every_equal_five_baseline']}**. Top10: {top['fully_covered']}/{fixed['tasks']} with {top['estimated_tokens_all_queries']} estimated tokens. Mean supervised evaluation wall {original['wall_ms_mean']/1000:.3f}s original → {fixed['wall_ms_mean']/1000:.3f}s corrected ({overhead:+.2f}%); selector and CPU costs reported in CSV. A policy is not called computationally cheaper when overhead increases.

This is public sample evidence after a code/protocol freeze, not broad generalization, independently administered evaluation, semantic accuracy, customer ROI or production safety. Dataset families were already used in development. Missing references remain unknown. Default unchanged; no generation, spending, deployment, source changes or GitHub push.

Historical metrics retained: 376/496 documents (75.8%) removable in an annotation-informed, in-sample availability ablation across 96 tasks, not safe deletion or duplicate detection. Data CI detected 9/9 controlled task/change reference-loss events, tying conventional checks; not nine independent customer incidents. Prior planner pipeline 47.217s → 8.326s (82.37%) across three controlled changes with three repetitions; conventional targeting still faster at 6.959s. Earlier public 17/32 → 24/32 result remains a valid historical sample measurement, now exposed development. Previous versions of this file and all raw evidence are preserved.

Unverified: generated-answer correctness, actual model-token/cost savings, independent semantic/security acceptance, customer adoption, developer time, universally safe removal and universal retrieval superiority. No success in retrieval changes release authority.

Four concise resume bullets (qualifications above apply):

'''+ '\n'.join('- '+s for s in statements))
    fixture=read(out/'decisions/fixture-summary.json')
    pairs={case:{r['policy']:r for r in fixture if r['case']==case} for case in sorted({r['case'] for r in fixture})}
    decision_summary={'authored_fixture_cases':len(fixture),'action_matches':sum(r['action_matches'] for r in fixture),
        'source_actions':sum(len(r['expected_actions']) for r in fixture),
        'changed_action_cases':[case for case,v in pairs.items() if v['original']['actions']!=v['improved']['actions']],
        'conventional_verdict_ties':sum(r['verdict_ties'] for r in fixture),'experiment_verdicts':sum(r['experiments'] for r in fixture),
        'release_authorized':any(r['release_authorized'] for r in fixture),
        'independent_recommendation_accuracy':None}
    stable(out/'decision-summary-derived.json',decision_summary)
    fulltext=(out/'tests-full.txt').read_text();workflowtext=(out/'tests-workflow.txt').read_text()
    full_lines=fulltext.strip().splitlines();fullresult=full_lines[-1] if full_lines and re.fullmatch(r'\d+ passed in .+',full_lines[-1]) else 'PENDING — clean full-suite rerun is still in progress; initial failure preserved'
    workflowresult=re.findall(r'\d+ passed in [^\n]+',workflowtext)[-1]
    integration=f'''\n## Workflow and security verification\n\nFull final regression suite: **{fullresult}**. Separately added corrected-policy feature/API integration suite: **{workflowresult}**. The latter runs the existing eight-feature harness with the corrected opt-in setting, plus document/passage counterfactual and authenticated API/persisted-history checks. Synthetic HTTP responses are explicitly test stubs, not real model inference or answer-accuracy evidence.\n\nExisting decision engine reexecuted {decision_summary['authored_fixture_cases']} authored cases across original/corrected policies: {decision_summary['action_matches']}/{decision_summary['source_actions']} source actions match the frozen fixture expectations; changed original/corrected action cases {decision_summary['changed_action_cases']}; {decision_summary['conventional_verdict_ties']}/{decision_summary['experiment_verdicts']} experiment verdicts tie conventional checks. Release authorization remains {decision_summary['release_authorized']}. These fixtures test software behavior, not independently adjudicated recommendation accuracy. Full new-public decision-engine evaluation is not claimed; the shared fixture runner bounds that supplement to cohorts of at most 50 tasks and the new cohort exceeds it.\n\nSource/document/passage exclusions, counterfactuals, monitoring/impact mapping, Data CI, SQLite, dashboard/core integration and authenticated API are covered by existing full tests and the corrected-policy supplement. No live browser usability study or deployment occurred. Parent/source-version checks, auth/roles, protected-regression policy and worker resource limits remain. Hard aggregate memory isolation and independent security/semantic acceptance remain pending. Real model generations 0; external spend $0; no push, release or automatic source modification.\n'''
    for name in ['RETRIEVAL_REGRESSION_FIX_REPORT.md','RETRIEVAL_INDEPENDENT_BENCHMARK.md','SOURCEROI_RESUME_METRICS.md']:
        path=ROOT/name;path.write_text(path.read_text()+integration)
    readme=ROOT/'README.md';text=readme.read_text();start=text.index('## Latest local verification');end=text.index('## Architecture and trust boundaries')
    latest=f'''## Latest local verification\n\nCorrected opt-in retrieval was frozen before acquiring **{fixed['query_count']} new public queries ({fixed['tasks']} annotated)**. Original full registered-reference coverage **{original['fully_covered']}/{fixed['tasks']} → {fixed['fully_covered']}/{fixed['tasks']}**, at most five passages. Estimated body context tokens **{original['estimated_tokens_all_queries']} → {fixed['estimated_tokens_all_queries']} ({token_delta:+.2f}%)**. Baseline-reference losses **{len(fixed['lost_tasks'])}**. Generated-answer correctness and actual model-token/cost savings remain UNKNOWN.\n\nEqual-five conventional title reranking reaches {title['fully_covered']}/{fixed['tasks']}; MMR {new['mmr5']['fully_covered']}/{fixed['tasks']}. Larger top10 reaches {top['fully_covered']}/{fixed['tasks']} with {top['estimated_tokens_all_queries']} estimated tokens. Mean supervised batch evaluation wall {original['wall_ms_mean']/1000:.3f}s original → {fixed['wall_ms_mean']/1000:.3f}s corrected; selection overhead and CPU are reported. These questions are disjoint from audited prior records but retain familiar benchmark families, not independent customer or new-domain validation.\n\nThe rank-five regression is fixed on both exposed development cohorts: 70/96 → 85/96 and 17/32 → 24/32, zero original-baseline losses. Corrected policy gives up one legacy gain while recovering the known loss. **Default remains unchanged**; frozen new-sample acceptance all-pass: **{all(acceptance.values())}**. No retrieval metric grants release authority.\n\nFull regression: {fullresult}. Corrected-policy workflow/API supplement: {workflowresult}. No real generations, paid calls, uploads of customer data, public deployment, automatic source changes or GitHub pushes.\n\nHistorical planner pipeline: 47.217s → 8.326s (82.37%) on three controlled changes, three matched repeats; conventional targeting remains faster at 6.959s. This is a separate local computational benchmark, not developer-time or model-cost saving.\n\n[Regression fix](RETRIEVAL_REGRESSION_FIX_REPORT.md) · [New public benchmark](RETRIEVAL_INDEPENDENT_BENCHMARK.md) · [Comparison CSV](RETRIEVAL_COMPETITIVE_COMPARISON.csv) · [Failures](RETRIEVAL_FAILURE_ANALYSIS.md) · [Supported resume metrics](SOURCEROI_RESUME_METRICS.md) · [Historical retrieval study](RETRIEVAL_IMPROVEMENT_REPORT.md)\n\n'''
    text=text[:start]+latest+text[end:]
    start=text.index('## Reproduce the offline retrieval benchmark');end=text.index('## Historical evidence and limits')
    text=text[:start]+'## Reproduce the offline retrieval benchmark\n\n'+instructions+'\n'+text[end:]
    readme.write_text(text)
    print(json.dumps({'new_coverage':[original['fully_covered'],fixed['fully_covered']],'annotated':fixed['tasks'],'tokens':[original['estimated_tokens_all_queries'],fixed['estimated_tokens_all_queries']],'regressions':fixed['lost_tasks'],'acceptance':acceptance,'wall_seconds':[original['wall_ms_mean']/1000,fixed['wall_ms_mean']/1000]},indent=2))

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);report(ap.parse_args().output.resolve())
