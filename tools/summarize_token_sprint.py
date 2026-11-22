"""Assemble measured token-sprint reports, including the separate public supplement."""
import argparse
import csv
import json
from pathlib import Path
import random
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import ROOT,read,save,sha,render,BASELINES,CANDIDATES


def summarize(out):
    # Rendering updates derived reports only; frozen inputs and observations remain immutable.
    render(out);s=read(out/'summary.json');p=read(out/'protocol.json');winner=s['winner'];q=s['quality']
    csvpath=ROOT/'TOKEN_OPTIMIZATION_COMPARISON.csv'
    with csvpath.open() as f:rows=list(csv.DictReader(f))
    for row in rows:
        row['stage']='primary_exposed_all96'
        row['evidence']=str(out/'summary.json')+'#quality/'+row['configuration']
        row['raw_rows_path']=str(out/'run'/('timing-0-'+row['configuration']+'.json'))
        row['timing_evidence']=str(out/'run/timing-summary.json')
    # Preserve every predeclared candidate's development result, without pretending
    # unselected variants received a final/independent evaluation.
    for name,policy in CANDIDATES.items():
        entry=read(out/'run'/('development-'+name+'.json'));value=entry['quality'];measurement=entry['measurements']
        row={key:'' for key in rows[0]};row.update(stage='development_selection_only',
          dataset_hash=rows[0]['dataset_hash'],task_hash=p['dataset']['task_hash'],configuration=name,
          policy=json.dumps(policy),tasks=48,baseline_estimated_tokens=s['development_quality']['original']['estimated_tokens'],
          candidate_estimated_tokens=value['estimated_tokens'],context_characters=value['characters'],
          reduction_percent=100*(1-value['estimated_tokens']/s['development_quality']['original']['estimated_tokens']),
          selected_passages=value['selected_passages'],fully_covered_tasks=value['fully_covered'],registered_tasks=48,
          mean_reference_coverage=value['mean_reference_coverage'],regression_count=len(value['lost_tasks']),
          relative_quality_pass=value['relative_quality_pass'],absolute_quality_pass=value['absolute_quality_pass'],
          multi_document_fully_covered=value['multi_document_fully_covered'],multi_document_tasks=value['multi_document_tasks'],
          wall_ms_mean=measurement['wall_ms'],cpu_seconds_mean=measurement['cpu_seconds'],
          selection_wall_ms_mean=measurement['selection_wall_ms'],selection_cpu_ms_mean=measurement['selection_cpu_ms'],
          independence='Exposed development selection only, no confirmation for unselected variants',
          evidence=str(out/'run'/('development-'+name+'.json')),raw_rows_path=str(out/'run'/('development-'+name+'.json')))
        rows.append(row)
    supplement=read(out/'public-confirmation/summary.json') if (out/'public-confirmation/summary.json').exists() else {'status':'NOT_EXECUTED','tasks':0}
    if supplement['tasks']:
        original=supplement['quality']['original']
        for name,value in supplement['quality'].items():
            path=out/'public-confirmation'/(name+'.json');measurement=read(path)['measurements']
            row={key:'' for key in rows[0]};row.update(stage='separate_public_disjoint_supplement',configuration=name,
                dataset_hash=__import__('sourceroi.live.data_ci',fromlist=['digest']).digest(read(out/'public-confirmation/evaluation-freeze.json')['manifest']),
                tasks=supplement['tasks'],registered_tasks=supplement['tasks'],
                baseline_estimated_tokens=original['estimated_tokens'],candidate_estimated_tokens=value['estimated_tokens'],
                reduction_percent=100*(1-value['estimated_tokens']/original['estimated_tokens']),context_characters=value['characters'],
                selected_passages=value['selected_passages'],fully_covered_tasks=value['fully_covered'],
                mean_reference_coverage=value['mean_reference_coverage'],regression_count=len(value['lost_tasks']),
                relative_quality_pass=value['relative_quality_pass'],absolute_quality_pass=value['absolute_quality_pass'],
                multi_document_fully_covered=value['multi_document_fully_covered'],multi_document_tasks=value['multi_document_tasks'],
                wall_ms_mean=measurement['wall_ms'],cpu_seconds_mean=measurement['cpu_seconds'],
                selection_wall_ms_mean=measurement['selection_wall_ms'],selection_cpu_ms_mean=measurement['selection_cpu_ms'],
                independence='New article/task absent from audited public workspaces; externally certified independence NOT established',
                evidence=str(path),raw_rows_path=str(path))
            rows.append(row)
    with csvpath.open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    base=read(out/'run/timing-0-original.json')['rows']
    candidate=read(out/'run'/('timing-0-'+winner+'.json'))['rows'] if winner else []
    byid={r['task_id']:r for r in base};changes=[]
    for row in candidate:
        before=byid[row['task_id']]
        if before['retrieved_chunk_ids']!=row['retrieved_chunk_ids']:
            changes.append({'task_id':row['task_id'],'before':before,'after':row})
    artifact={'changed_task_count':len(changes),'tasks':96,'cases':changes}
    if not (out/'candidate-change-audit.json').exists():save(out/'candidate-change-audit.json',artifact)
    else:assert read(out/'candidate-change-audit.json')==artifact
    diagnoses=[]
    task_by_id={t['id']:t for t in p['dataset']['tasks']}
    for name,quality_entry in q.items():
        observed={r['task_id']:r for r in read(out/'run'/('timing-0-'+name+'.json'))['rows']}
        for tid in quality_entry['lost_tasks']:
            before=byid[tid];after_row=observed[tid];references={e['document_id'] for e in task_by_id[tid]['evidence']}
            docs=lambda ids:{cid.split('#chunk')[0] for cid in ids}
            old_docs=docs(before['retrieved_chunk_ids']);new_docs=docs(after_row['retrieved_chunk_ids'])
            dropped=sorted((references&old_docs)-new_docs)
            diagnoses.append({'method':name,'task_id':tid,'question':task_by_id[tid]['question'],
                'baseline_reference_coverage':before['reference_coverage'],'candidate_reference_coverage':after_row['reference_coverage'],
                'omitted_previously_retrieved_reference_documents':dropped,
                'changed_chunks_within_retained_reference_documents':not bool(dropped),
                'before_ids':before['retrieved_chunk_ids'],'after_ids':after_row['retrieved_chunk_ids'],
                'interpretation':'Observed annotated evidence loss, not generated-answer failure or independent semantic diagnosis.'})
    if not (out/'evidence-loss-diagnosis.json').exists():save(out/'evidence-loss-diagnosis.json',diagnoses)
    else:assert read(out/'evidence-loss-diagnosis.json')==diagnoses
    # Exploratory cluster resampling, never used to choose/reject a configuration.
    group={}
    for task in p['dataset']['tasks']:group.setdefault(task['group_id'],[]).append(task['id'])
    rng=random.Random(1729);dist=[];after={r['task_id']:r for r in candidate}
    if winner:
        for _ in range(2000):
            ids=[tid for gid in rng.choices(sorted(group),k=len(group)) for tid in group[gid]]
            a=sum(byid[t]['estimated_context_tokens'] for t in ids);b=sum(after[t]['estimated_context_tokens'] for t in ids)
            dist.append(100*(a-b)/a)
        dist.sort()
    stats={'seed':1729,'draws':2000,'groups':len(group),'reduction_percent_group_bootstrap_ci95':[dist[49],dist[1949]] if dist else None,
           'classification':'Exploratory post-primary-protocol sensitivity on exposed data, no significance/generalization claim; never used for winner selection.'}
    if not (out/'grouped-sensitivity.json').exists():save(out/'grouped-sensitivity.json',stats)
    else:assert read(out/'grouped-sensitivity.json')==stats
    tests=(out/'tests-full.txt').read_text() if (out/'tests-full.txt').exists() else ''
    testmatch=re.search(r'\d+ passed in [^\n]+',tests)
    teststatus=testmatch.group(0) if testmatch else 'Full regression run still pending; focused 14 tests passed.'
    if supplement['tasks']:
        qs=supplement['quality'];pub=f"The frozen eligibility rule found **{supplement['tasks']} additional SQuAD task/article group** after auditing 666 previously used public titles. All three methods retain {qs['original']['fully_covered']}/{supplement['tasks']} registered coverage. Original, guarded and conventional contexts are each **{qs['original']['estimated_tokens']} estimated tokens**: **0% reduction**. This one-case, single-document supplement does not validate generalization; title/task/source-byte disjointness from audited workspaces is narrower than independently administered or historically/semantically unexposed evaluation. No policy was changed after this outcome."
    else:pub=f"No additional disjoint public case was evaluated: {supplement}. Independent generalization remains unverified."
    additions=f'''

## Additional audit, robustness interpretation and final verification

{pub}

Supplement rule was frozen before consulting new QA records; raw data/labels, corpus manifest, exact exclusions and three policies are in `public-confirmation/`. It uses only the existing authorized public cache, with no downloads or private roots. Primary 96-task results and the separate new case are never combined into an inflated sample count.

Only **{len(changes)}/96 tasks** change selected passage IDs under the guarded policy; exact before/after contexts are in `candidate-change-audit.json`. The other tasks keep the configured original context. Every relative loss from the conventional smaller-context methods is diagnosed in `evidence-loss-diagnosis.json`: it records required documents dropped, changed chunks, before/after coverage and original task questions. These are evidence-selection observations, not generated-answer failure diagnoses. Exploratory group-level bootstrap interval for estimated reduction: {stats['reduction_percent_group_bootstrap_ci95']}%, resampled over {stats['groups']} original groups with seed 1729 and 2,000 draws. This is a descriptive sensitivity check on exposed development data, not independent statistical validation.

Robustness results are 24 method/case checks over eight authored definitions, not 24 independent observations. The case named `complementary_quotes_same_document` in the frozen protocol actually uses two document IDs; it is another multi-document conformance check. Its original definition/name is preserved rather than retroactively changed. Genuine same-document containment and metadata separation are additionally covered in the focused unit tests. Detected conflicts are retained within the original configured context; this is not exhaustive conflict discovery across the entire corpus.

No configuration in the comparison attains absolute complete evidence on all 96 tasks; top20 reaches 92/96 at 278,003 estimated tokens. The objective of absolute evidence-sufficient minimal context is therefore **NOT established**. The new opt-in policy supports only the smaller relative-baseline-preservation result. Do not use this result as a broad quality-preserving optimization claim or a startup differentiation claim.

Verification: **{teststatus}**. Existing policy defaults, analytical worker limits, authentication, source/version filters, semantic review and generation/release gates remain intact. Historical source text and previous sprint reports/results are unchanged. Historical integrity checks and exact commands are included under this sprint's evidence directory.

Opt-in configuration for controlled offline evaluation:

```json
{{"settings":{{"retrieval_policy":{{"name":"guarded_coverage","k":5,"min_keep":3}}}}}}
```

This is not automatically applied to a project or promoted to a release. The current benchmark is development-only. Reproduction including the supplement and assembled reports:

```sh
workspace/design-partner/venv/bin/python tools/benchmark_token_optimization.py freeze --output NEW_DIRECTORY
workspace/design-partner/venv/bin/python tools/benchmark_token_optimization.py run --output NEW_DIRECTORY
cp -R benchmarks/token-optimization/sprint-v2/public-input-bundle NEW_DIRECTORY/public-input-bundle
workspace/design-partner/venv/bin/python tools/confirm_token_public.py --benchmark NEW_DIRECTORY --output NEW_DIRECTORY/public-confirmation --use-bundled-inputs
workspace/design-partner/venv/bin/python tools/summarize_token_sprint.py --benchmark NEW_DIRECTORY
```
'''
    results=ROOT/'TOKEN_OPTIMIZATION_RESULTS.md'
    text=results.read_text().replace('no independently authored new benchmark questions or externally administered source-owner review was obtained','no new externally administered benchmark or source-owner review was obtained for the primary comparison')
    results.write_text(text+additions)
    with (ROOT/'TOKEN_OPTIMIZATION_FAILURES.md').open('a') as f:f.write('\n\n'+pub+'\n\nAbsolute evidence-sufficient optimization failed for every compared method. The duplicated multi-document robustness definition is not independent evidence. '+teststatus+'\n')
    with (ROOT/'TOKEN_OPTIMIZATION_RESUME_CLAIMS.md').open('a') as f:
        f.write('\n\nThe new disjoint-public one-task supplement saves **0%**, so it supplies no independent token-reduction claim. The 1.5% sentence above is technically supported only as an exposed development measurement and retains the 70/96 qualification. It is weaker than the existing source-pruning project metric and is not evidence of product differentiation. Do not replace that qualification with “maintaining answer accuracy.”\n')
    print(json.dumps({'csv_rows':len(rows),'changed_primary_tasks':len(changes),'public_confirmation_tasks':supplement['tasks'],'tests':teststatus}))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--benchmark',type=Path,required=True)
    summarize(parser.parse_args().benchmark.resolve())
