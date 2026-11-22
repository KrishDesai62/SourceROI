"""Offline empirical sprint. Freeze first, then execute; never invokes generation.

Uses published local corpora, existing bounded knowledge_measure/impact workers,
Data CI's literal coverage definition, and explicitly labeled controlled changes.
"""
import argparse
from copy import deepcopy
import csv
import hashlib
import json
from pathlib import Path
import platform
import random
import resource
import shutil
import statistics
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sourceroi.live.config import read_config
from sourceroi.live.ingest import scan_sources, load_benchmark
from sourceroi.live.data_ci import freeze, digest
from sourceroi.live.analysis_boundary import call, public
from sourceroi.live import assurance, parser_boundary
from sourceroi.live.knowledge_decision import Alternative, Requirements, conventional


def write(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x') as f:
        json.dump(value, f, indent=2, ensure_ascii=False); f.write('\n')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def clear_cache():
    # Equal process-cold analytical caches; OS filesystem cache remains warm.
    with parser_boundary._CACHE_LOCK:
        parser_boundary._CACHE.clear(); parser_boundary._CACHE_SIZES.clear()


def side(cfg):
    docs, chunks = scan_sources(cfg)
    return {'cfg': {'sources': public(cfg)['sources'], 'settings': cfg.get('settings', {})},
            'chunks': chunks, 'manifest': {d['id']: d['fingerprint'] for d in docs}}, docs


def measure(s, tasks, alternative=None, *, batch_size=12):
    alternative=deepcopy(alternative or {})
    # Bulk experiments construct a reduced input corpus, rather than expanding
    # production DecisionRequest exclusion limits. IDs/text remain unchanged.
    limits={'exclude_sources':64,'exclude_documents':128,'exclude_passages':256}
    if any(len(alternative.get(k,[]))>v for k,v in limits.items()):
        s=deepcopy(s)
        for key,field in [('exclude_sources','source_id'),('exclude_documents','document_id'),('exclude_passages','id')]:
            removed=set(alternative.pop(key,[]))
            s['chunks']=[c for c in s['chunks'] if c[field] not in removed]
        remaining={c['document_id'] for c in s['chunks']}
        s['manifest']={k:v for k,v in s['manifest'].items() if k in remaining}
    alt = Alternative(name='measured', corpus='baseline', **alternative).model_dump()
    rows = []
    # Keep each bounded operation small; complete suite, never a prefix truncation.
    for i in range(0, len(tasks), batch_size):
        rows += call('knowledge_measure', baseline=s, candidate=s, tasks=tasks[i:i+batch_size], alternatives=[alt])[0]['tasks']
    assert [r['task_id'] for r in rows] == [t['id'] for t in tasks]
    return rows


def coverage(chunks, task):
    refs = task['evidence']
    return sum(any(c['document_id'] == e['document_id'] and e['quote'] in c['text'] for c in chunks) for e in refs)/len(refs) if refs else None


def loss(before, after):
    a = {r['task_id']: r['reference_coverage'] for r in before}
    return sorted(r['task_id'] for r in after if a[r['task_id']] is not None and r['reference_coverage'] is not None and r['reference_coverage'] < a[r['task_id']])


def confusion(predicted, actual, universe):
    p, a, u = set(predicted), set(actual), set(universe)
    assert p <= u and a <= u
    tp, fp, fn, tn = len(p&a), len(p-a), len(a-p), len(u-(p|a))
    return {'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn,
            'precision': tp/(tp+fp) if tp+fp else None,
            'recall': tp/(tp+fn) if tp+fn else None,
            'f1': 2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None}


def interval(values, seed=1729):
    if not values: return None
    rng = random.Random(seed)
    means = sorted(statistics.mean(rng.choices(values, k=len(values))) for _ in range(2000))
    return [means[49], means[1949]]


def freeze_protocol(output):
    output.mkdir(parents=True, exist_ok=False)
    audit = []
    # Known public/fictional evaluation roots only; no customer/private data discovery.
    names = ['public-local-96','public-validation','local-llm-96','irs-e2e/source','irs-e2e/candidate',
             'execution-resolution/benchmark/source','execution-resolution/benchmark/candidate',
             'engineering-sprint/original','final-hardening-optimizer']
    for name in names:
        root = ROOT/'workspace'/name
        if not (root/'project.json').exists(): continue
        cfg=read_config(root); docs,chunks=scan_sources(cfg); tasks=load_benchmark(cfg)
        audit.append({'path':str(root.relative_to(ROOT)), 'sources':len(cfg['sources']), 'documents':len(docs),
                      'unique_document_bytes':len({sha(root/d['path']) for d in docs}), 'passages':len(chunks),
                      'tasks':len(tasks),'task_hash':digest(tasks),'manifest_hash':digest({d['id']:d['fingerprint'] for d in docs}),
                      'classification':'published_data_annotations' if name in ('public-local-96','public-validation','local-llm-96') else 'authentic_IRS_Codex_development_labels' if 'irs' in name or 'execution-resolution' in name or 'engineering-sprint' in name else 'development_fixture',
                      'splits':{s:sum(t.get('split')==s for t in tasks) for s in sorted({t.get('split','development') for t in tasks})}})
    write(output/'audit.json', {'datasets':audit,
        'not_additive':'Repeated corpora/snapshots are not independent samples. local-llm-96 and public-local-96 reuse the same corpus.',
        'known_historical_evidence':['docs/artifacts/local-llm-96.json','docs/artifacts/engineering-sprint/results.json','docs/artifacts/full-empirical-benchmark/summary.json','docs/artifacts/knowledge-decision/benchmark-v3/summary.json'],
        'unavailable':'No new independent semantic labels, human effort measurements, or generation authority.',
        'private_data':'Design-partner/customer roots excluded; no network/downloads.'})
    src=ROOT/'workspace/public-local-96'; cfg=read_config(src)
    provenance=json.loads((src/'provenance.json').read_text())
    for doc in provenance['documents']:
        if sha(src/doc['path']) != doc['sha256']: raise ValueError('Public provenance mismatch')
    base=output/'corpus';freeze(cfg,base);cfg=read_config(base);s,docs=side(cfg);tasks=load_benchmark(cfg)
    chunks=s['chunks']; refs={e['document_id'] for t in tasks for e in t['evidence']}
    supported=sorted(refs);unrelated=sorted(set(s['manifest'])-refs)
    changes=[]
    # Two distinct referenced documents, first IDs in each dataset, selected without retrieval outputs.
    anchors=[next(d for d in supported if d.startswith(sid+'::')) for sid in sorted({d.split('::')[0] for d in supported})]
    paths={d['id']:d['path'] for d in docs}
    for n,doc in enumerate(anchors):
        linked=sorted(t['id'] for t in tasks if any(e['document_id']==doc for e in t['evidence']))
        for kind in ['updated_fact','removed_evidence','new_information','contradiction','redundant_unchanged','version_replacement','unrelated']:
            target=unrelated[n] if kind=='unrelated' else doc
            changes.append({'id':f'{n}-{kind}','kind':kind,'document_id':target,'path':paths[target],
                'affected_task_labels':linked if kind in ('updated_fact','removed_evidence','version_replacement','new_information','contradiction') else [],
                'label_origin':'Development-authored intervention/dependency oracle on published references; not independent semantic change labels'})
    protocol={'version':1,'classification':'PUBLIC_EXPOSED_RETRIEVAL_AND_CONTROLLED_DEVELOPMENT_CHANGES',
        'created_before_comparisons':True,'seed':1729,'repeats':3,
        'dataset':{'path':'workspace/public-local-96','manifest':s['manifest'],'passage_hash':digest(chunks),
                   'task_hash':digest(tasks),'tasks':tasks,'provenance_sha256':sha(src/'provenance.json'),
                   'sources':len(cfg['sources']),'documents':len(docs),'passages':len(chunks)},
        'changes':changes,
        'A':{'eligibility':'All registered sources/documents/passages. Availability ablate each individually, then joint all individually preserving entities. Retrieval: all source singles; first 8 lexicographic referenced and 8 unreferenced documents/passages, plus availability-safe joint sets.',
             'criterion':'No decrease for ANY registered task; report absolute full-reference coverage and preexisting failures separately. Potential redundancy is restricted to these annotations, never permission to delete.',
             'bulk_intervention':'For sets larger than production request limits, construct reduced input corpus with unchanged retained chunk identities/text. Production limits stay unchanged.',
             'retrieval_single_budget_per_level':16},
        'B':{'oracle':'Frozen authored labels above; TP/FP/FN/TN over all task-change pairs; preserve errors.'},
        'C':{'gate':'Existing Data CI evidence_coverage definition and Knowledge Decision conventional gate; direct full retrieval, no answer execution. Legacy run_data_ci replay explicitly retrieval-only if executed.',
             'thresholds':{'min_reference_coverage':1.0,'max_reference_regressions':0},
             'oracle':'Relative literal reference losses from exhaustive candidate retrieval, not independent semantic judgments.',
             'uncertainty_cases':'Also reexecute existing missing-label and contradictory development fixtures through full decision engine.'},
        'D':{'baseline':'Cached accepted retrieval + execute ALL 96 candidate tasks each change.',
             'candidate':'Existing assurance.propose potentially_affected selection + execute selected candidate tasks.',
             'strong_baseline':'Same source diff, registered references, historical retrieval and lexical overlap threshold >=2; unknown dependencies retained.',
             'history':'None, for both targeted selectors. References and lexical info shared.',
             'pass':'No missed exhaustive relative reference losses. Any miss fails efficiency qualification.',
             'timing':'3 matched repeats; cyclic method order; clear analytical cache before each method; warm OS cache; include ingestion/plan and selection overhead. Full accepted baseline cost reported separately; same for every method.'},
        'E':{'baseline':{'name':'original'},'candidates':[{'name':'top_k','k':1},{'name':'passage_coverage','k':5}],
             'rule':'Predeclared policies; no policy fitting or label changes. Report all failures. Character and ceil(chars/4) context only, quality unproven.'},
        'budget':{'generation_calls':0,'external_spend_usd':0,'changes':14,'timing_repeats':3,'max_retrieval_single_interventions':34},
        'statistics':'Task-level paired bootstrap for context difference; change-level paired bootstrap for runtime; neither establishes generalization/significance. No IID passage confidence intervals.',
        'missing_evidence':'null coverage is UNKNOWN, never safe. Missing independent quality -> BLOCKED answer study.',
        'heldout':'Preserve existing 48/48 split; previously exposed, no fresh heldout generalization claim.',
        'historical_token_result':'52.6% exploratory result remains historical, 1/3 supported correctness in both arms; no new generation or quality claim.',
        'code_sha256':sha(__file__),'environment':{'platform':platform.platform(),'python':sys.version,'machine':platform.machine()},
        'reproduce':['workspace/design-partner/venv/bin/python tools/benchmark_empirical.py freeze --output NEW_DIRECTORY',
                     'workspace/design-partner/venv/bin/python tools/benchmark_empirical.py run --output NEW_DIRECTORY']}
    protocol['hash']=digest(protocol);write(output/'protocol.json',protocol)
    write(output/'historical-hashes.json',{str(p.relative_to(ROOT)):sha(p) for p in list(ROOT.glob('*.md'))+list((ROOT/'docs/artifacts').rglob('*.json')) if not p.is_relative_to(output)})
    print(json.dumps({'protocol_hash':protocol['hash'],'audit':audit,'changes':len(changes)}),flush=True)


def strong_select(tasks, spec):
    touched={c['document_id'] for c in spec['changes']}
    selected=[]
    for t in tasks:
        refs={e['document_id'] for e in t['evidence']}
        related=bool(refs&touched) or any(len(assurance.terms(t['question']) & assurance.terms(' '.join(c['removed_passages']+c['added_passages'])))>=2 for c in spec['changes'])
        if related or not refs: selected.append(t['id'])
    return selected


def modify(root, change, tasks):
    path=root/change['path'];text=path.read_text();kind=change['kind']
    quotes={e['quote'] for t in tasks for e in t['evidence'] if e['document_id']==change['document_id']}
    if kind=='removed_evidence':path.unlink()
    elif kind in ('updated_fact','version_replacement'):
        for quote in sorted(quotes,key=len,reverse=True):text=text.replace(quote,'[CONTROLLED EVIDENCE REPLACEMENT]')
        path.write_text(text)
    elif kind=='unrelated':path.write_text(text+'\nControlled unrelated appendix zqxv 1741.\n')
    elif kind=='redundant_unchanged':(path.parent/('controlled-copy-'+path.name)).write_text(text)
    else:
        # Explicit authored stress inputs; do not portray as real Wikipedia revisions.
        question=next(t['question'] for t in tasks if any(e['document_id']==change['document_id'] for e in t['evidence']))
        (path.parent/('controlled-addition-'+path.name)).write_text('CONTROLLED '+kind+' stress input. '+question+' The experimental value is 999999.\n')


def availability_ablation(s,tasks,level):
    field={'source':'source_id','document':'document_id','passage':'id'}[level]
    entities=sorted({c[field] for c in s['chunks']})
    before={t['id']:coverage(s['chunks'],t) for t in tasks}
    observations=[]
    # Cache exact reference matching; all containment checks use Data CI literal semantics.
    matches={(t['id'],i):{c[field] for c in s['chunks'] if c['document_id']==e['document_id'] and e['quote'] in c['text']}
             for t in tasks for i,e in enumerate(t['evidence'])}
    for entity in entities:
        lost=[t['id'] for t in tasks if any(ids=={entity} for (tid,_),ids in matches.items() if tid==t['id'])]
        observations.append({'entity':entity,'lost_tasks':lost,'potentially_redundant':not lost})
    safe={r['entity'] for r in observations if r['potentially_redundant']}
    retained=[c for c in s['chunks'] if c[field] not in safe]
    after={t['id']:coverage(retained,t) for t in tasks}
    joint_lost=[t for t in before if before[t] is not None and after[t]<before[t]]
    return {'level':level,'eligible':len(entities),'individual_potentially_redundant':len(safe),
            'fraction':len(safe)/len(entities),'safe_entities':sorted(safe),'individual':observations,
            'joint_lost_tasks':joint_lost,'joint_preserves_all':not joint_lost,
            'coverage_before':before,'coverage_after_joint':after,
            'scope':'Corpus availability only, not retrieved coverage or answer quality; existing Data CI literal document/quote semantics'},retained


def run(output, resume=False):
    protocol=json.loads((output/'protocol.json').read_text())
    assert protocol['hash']==digest({k:v for k,v in protocol.items() if k!='hash'})
    if resume:
        amendment=json.loads((output/'continuation-protocol.json').read_text())
        assert amendment['runner_sha256']==sha(__file__) and amendment['original_protocol_hash']==protocol['hash']
    else:
        assert protocol['code_sha256']==sha(__file__), 'Runner changed after freeze'
    result_dir=output/'run'
    if resume:
        initial=output/'run-initial';result_dir.rename(initial);result_dir.mkdir()
        for artifact in initial.glob('*.json'):
            if artifact.name=='baseline.json' or artifact.name.startswith('A-'):shutil.copy2(artifact,result_dir/artifact.name)
    else:result_dir.mkdir(exist_ok=False)
    cfg=read_config(output/'corpus');s,docs=side(cfg);tasks=load_benchmark(cfg)
    assert digest(tasks)==protocol['dataset']['task_hash'] and s['manifest']==protocol['dataset']['manifest']
    ids=[t['id'] for t in tasks]
    if resume:
        previous=json.loads((result_dir/'baseline.json').read_text());base=previous['rows'];baseline_ms=previous['wall_ms']
    else:
        start=time.perf_counter();base=measure(s,tasks);baseline_ms=(time.perf_counter()-start)*1000
        write(result_dir/'baseline.json',{'rows':base,'wall_ms':baseline_ms})
    print('Baseline retrieval complete',flush=True)
    a_results=[]
    refs={e['document_id'] for t in tasks for e in t['evidence']}
    for level,field,key in [('source','source_id','exclude_sources'),('document','document_id','exclude_documents'),('passage','id','exclude_passages')]:
        if resume:
            report=json.loads((result_dir/f'A-{level}-retrieval.json').read_text())
            a_results.append({k:v for k,v in report.items() if k not in ('interventions','availability_safe_joint_rows','retrieval_safe_subset_joint_rows')});continue
        start=time.perf_counter();available,retained=availability_ablation(s,tasks,level)
        write(result_dir/f'A-{level}-availability.json',available)
        entities=sorted({c[field] for c in s['chunks']})
        referenced={c[field] for c in s['chunks'] if any(c['document_id']==e['document_id'] and e['quote'] in c['text'] for t in tasks for e in t['evidence'])}
        singles=entities if level=='source' else sorted(referenced)[:8]+sorted(set(entities)-referenced)[:8]
        interventions=[]
        for entity in singles:
            rows=measure(s,tasks,{key:[entity]})
            interventions.append({'entities':[entity],'rows':rows,'lost_tasks':loss(base,rows)})
        joint=measure(s,tasks,{key:available['safe_entities']})
        individually_safe=[r['entities'][0] for r in interventions if not r['lost_tasks']]
        subset_joint=measure(s,tasks,{key:individually_safe}) if individually_safe else base
        report={'level':level,'eligible':len(entities),'tested_individual':len(singles),'individual_preserving':len(individually_safe),
                'selection':'All sources; first 8 referenced and first 8 unreferenced IDs for document/passage retrieval singles',
                'availability_safe_joint_count':len(available['safe_entities']),'availability_safe_joint_lost_tasks':loss(base,joint),
                'retrieval_safe_subset_joint_count':len(individually_safe),'retrieval_safe_subset_joint_lost_tasks':loss(base,subset_joint),
                'interventions':interventions,'availability_safe_joint_rows':joint,'retrieval_safe_subset_joint_rows':subset_joint,
                'wall_ms':1000*(time.perf_counter()-start), 'false_recommendations_vs_independent_labels':None}
        write(result_dir/f'A-{level}-retrieval.json',report)
        a_results.append({k:v for k,v in report.items() if k not in ('interventions','availability_safe_joint_rows','retrieval_safe_subset_joint_rows')})
        print('A '+level+' complete',flush=True)
    efficiency=[];changes=[]
    for change in protocol['changes']:
        root=output/'changes'/change['id']
        if not root.exists():
            shutil.copytree(output/'corpus',root,ignore=shutil.ignore_patterns('.sourceroi'));modify(root,change,tasks)
        candidate=read_config(root);cs,_=side(candidate)
        full=measure(cs,tasks)
        truth=loss(base,full)
        initial_plan_error=None
        try:spec=assurance.propose(cfg,candidate)
        except Exception as exc:
            initial_plan_error=str(exc)
            old_inventory,_=assurance.inventory(cfg);new_inventory,_=assurance.inventory(candidate)
            diff=[]
            for d in sorted(set(old_inventory)|set(new_inventory)):
                old,new=old_inventory.get(d),new_inventory.get(d)
                if old==new:continue
                aa=old['passages'] if old else [];bb=new['passages'] if new else []
                diff.append({'document_id':d,'removed_passages':[v for v in aa if v not in set(bb)],'added_passages':[v for v in bb if v not in set(aa)]})
            spec={'changes':diff,'impact':[{'task_id':t,'potentially_affected':True,'reason':'BENCHMARK_FULL_SUITE_FALLBACK_AFTER_RESOURCE_FAILURE'} for t in ids]}
        predicted=[r['task_id'] for r in spec['impact'] if r['potentially_affected']]
        conventional_ids=strong_select(tasks,spec)
        gate=conventional(full,base,Requirements(),set(ids))
        # Conventional coverage comparator has the identical observations and authority.
        ordinary_failed=sorted(r['task_id'] for r in full if r['reference_coverage'] is not None and r['reference_coverage']<1)
        ordinary_verdict='BLOCK' if ordinary_failed or truth else 'INCONCLUSIVE' if any(r['reference_coverage'] is None for r in full) else 'REVIEW'
        entry={'initial_plan_error':initial_plan_error,'change':change,'candidate_manifest':cs['manifest'],'spec':spec,'rows':full,'relative_reference_losses':truth,
               'impact_metrics':confusion(predicted,change['affected_task_labels'],ids),
               'predicted':predicted,'strong_predicted':conventional_ids,
               'gate':gate,'conventional_verdict':ordinary_verdict,
               'baseline_failed_tasks':sorted(r['task_id'] for r in base if r['reference_coverage'] is not None and r['reference_coverage']<1),
               'missed_regressions':sorted(set(truth)-set(predicted)),
               'false_impact_examples':{'false_positives':sorted(set(predicted)-set(change['affected_task_labels'])), 'false_negatives':sorted(set(change['affected_task_labels'])-set(predicted))}}
        write(result_dir/(change['id']+'.json'),entry);changes.append(entry)
        for repeat in range(protocol['repeats']):
            methods=['full','sourceroi','conventional_targeted'];methods=methods[repeat:]+methods[:repeat]
            for method in methods:
                clear_cache();start=time.perf_counter();planning=0;planning_error=None
                cpu_start=sum(resource.getrusage(w).ru_utime+resource.getrusage(w).ru_stime for w in (resource.RUSAGE_SELF,resource.RUSAGE_CHILDREN))
                executions_start=parser_boundary._METRICS['executions']
                if method=='full':
                    current,_=side(candidate);selected=ids
                elif method=='sourceroi':
                    try:
                        plan=assurance.propose(cfg,candidate)
                        selected=[r['task_id'] for r in plan['impact'] if r['potentially_affected']]
                    except Exception as exc:
                        planning_error=str(exc);selected=ids
                    current,_=side(candidate);planning=1000*(time.perf_counter()-start)
                else:
                    # Competent ordinary diff+dependency selection; same term/quote observations.
                    old_inventory,_=assurance.inventory(cfg);new_inventory,_=assurance.inventory(candidate)
                    diff=[]
                    for d in sorted(set(old_inventory)|set(new_inventory)):
                        old,new=old_inventory.get(d),new_inventory.get(d)
                        if old==new:continue
                        a=old['passages'] if old else [];b=new['passages'] if new else []
                        diff.append({'document_id':d,'removed_passages':[p for p in a if p not in set(b)],'added_passages':[p for p in b if p not in set(a)]})
                    selected=strong_select(tasks,{'changes':diff});current,_=side(candidate);planning=1000*(time.perf_counter()-start)
                observed=measure(current,[t for t in tasks if t['id'] in set(selected)])
                elapsed=1000*(time.perf_counter()-start)
                efficiency.append({'change_id':change['id'],'repeat':repeat,'method':method,
                     'cpu_seconds_including_children':sum(resource.getrusage(w).ru_utime+resource.getrusage(w).ru_stime for w in (resource.RUSAGE_SELF,resource.RUSAGE_CHILDREN))-cpu_start,
                     'worker_executions':parser_boundary._METRICS['executions']-executions_start,
                     'planning_error':planning_error,'full_suite_fallback':planning_error is not None,
                     'evaluations':len(observed),'avoided':len(tasks)-len(observed),'planning_ms':planning,'wall_ms':elapsed,
                     'missed_regressions':sorted(set(truth)-set(selected)),
                     'detected_regressions':loss([r for r in base if r['task_id'] in set(selected)],observed)})
                with (result_dir/'D-progress.jsonl').open('a') as progress:progress.write(json.dumps(efficiency[-1])+'\n')
        print('B-D '+change['id']+' complete',flush=True)
    write(result_dir/'D-efficiency.json',efficiency)
    e=[]
    for policy in protocol['E']['candidates']:
        start=time.perf_counter();rows=measure(s,tasks,{'policy':policy},batch_size=1)
        e.append({'policy':policy,'rows':rows,'lost_tasks':loss(base,rows),'wall_ms':1000*(time.perf_counter()-start),
                  'context_characters':sum(r['context_characters'] for r in rows),
                  'estimated_context_tokens':sum(r['estimated_context_tokens'] for r in rows),
                  'paired_character_delta_mean_ci95':interval([r['context_characters']-b['context_characters'] for r,b in zip(rows,base)]),
                  'answer_quality':None,'provider_total_tokens':None})
    write(result_dir/'E-context.json',e)
    # Run complete existing decision engine on its frozen scenario contract, new outputs.
    from tools.benchmark_knowledge_decision import main as fixture_main
    original_argv=sys.argv
    try:
        sys.argv=[original_argv[0],'--output',str(output/'decision-fixtures')];fixture_main()
    finally:sys.argv=original_argv
    # Authentic annual source replacement, unchanged exposed task annotations.
    before=read_config(ROOT/'workspace/irs-e2e/accepted');after=read_config(ROOT/'workspace/irs-e2e/candidate')
    its=load_benchmark(before);bs,_=side(before);as_,_=side(after)
    irsbase=measure(bs,its);irsnew=measure(as_,its)
    write(result_dir/'IRS-real-version.json',{'baseline_manifest':bs['manifest'],'candidate_manifest':as_['manifest'],
          'tasks':its,'baseline':irsbase,'candidate':irsnew,'lost_reference_tasks':loss(irsbase,irsnew),
          'qualification':'Authentic annual version change, old exposed Codex annotations; loss is not a semantic regression or proof the new notice is wrong.'})
    # Preserve raw timing and content-bound summary; no answer quantities fabricated.
    totals={k:sum(c['impact_metrics'][k] for c in changes) for k in ('tp','fp','fn','tn')}
    tp,fp,fn=totals['tp'],totals['fp'],totals['fn']
    totals.update(precision=tp/(tp+fp) if tp+fp else None,recall=tp/(tp+fn) if tp+fn else None,f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None)
    timing={}
    for method in ('full','sourceroi','conventional_targeted'):
        rs=[r for r in efficiency if r['method']==method]
        # Unique task/change counts from repeat 0; repetitions are not extra samples.
        one=[r for r in rs if r['repeat']==0]
        timing[method]={'fallback_attempts':sum(r['full_suite_fallback'] for r in rs),
             'evaluations':sum(r['evaluations'] for r in one),'possible':len(tasks)*len(changes),
             'missed_regressions':sum(len(r['missed_regressions']) for r in one),
             'detected_regression_task_changes':sum(len(r['detected_regressions']) for r in one),
             'mean_total_ms_per_suite':sum(r['wall_ms'] for r in rs)/protocol['repeats'],
             'mean_cpu_seconds_per_suite':sum(r['cpu_seconds_including_children'] for r in rs)/protocol['repeats'],
             'mean_worker_executions_per_suite':sum(r['worker_executions'] for r in rs)/protocol['repeats'],
             'mean_planning_ms_per_suite':sum(r['planning_ms'] for r in rs)/protocol['repeats'],
             'per_repeat_total_ms':[sum(r['wall_ms'] for r in rs if r['repeat']==i) for i in range(protocol['repeats'])]}
    deltas=[]
    for c in changes:
        cid=c['change']['id'];sr=statistics.mean(r['wall_ms'] for r in efficiency if r['change_id']==cid and r['method']=='sourceroi');fullms=statistics.mean(r['wall_ms'] for r in efficiency if r['change_id']==cid and r['method']=='full');deltas.append(sr-fullms)
    summary={'protocol_hash':protocol['hash'],'A':a_results,'B':totals,'D':timing,
             'D_paired_change_mean_ms_delta_ci95':interval(deltas),
             'C':{'changes':len(changes),'relative_regression_changes':sum(bool(c['relative_reference_losses']) for c in changes),
                  'relative_regression_task_changes':sum(len(c['relative_reference_losses']) for c in changes),
                  'blocked':sum(c['gate']['verdict']=='BLOCK' for c in changes),
                  'detection_ties':sum(c['gate']['verdict']==c['conventional_verdict'] for c in changes),
                  'nonregression_blocked':sum(not c['relative_reference_losses'] and c['gate']['verdict']=='BLOCK' for c in changes),
                  'note':'Absolute full-coverage failures can BLOCK even with no new regression; report as inherited deficiency alarms, not independent false positives.'},
             'baseline':{'fully_covered_tasks':sum(r['reference_coverage']==1 for r in base),'tasks':len(tasks),
                         'context_characters':sum(r['context_characters'] for r in base),
                         'estimated_context_tokens':sum(r['estimated_context_tokens'] for r in base)},
             'E':[{k:v for k,v in row.items() if k!='rows'} for row in e],
             'real_generations':0,'external_spend_usd':0,'answer_quality_study':'BLOCKED: fresh generation authority and independent semantic review unavailable'}
    engine_changes=[c for c in changes if not c.get('initial_plan_error')]
    engine_totals={k:sum(c['impact_metrics'][k] for c in engine_changes) for k in ('tp','fp','fn','tn')}
    etp,efp,efn=engine_totals['tp'],engine_totals['fp'],engine_totals['fn']
    engine_totals.update(precision=etp/(etp+efp) if etp+efp else None,recall=etp/(etp+efn) if etp+efn else None,f1=2*etp/(2*etp+efp+efn) if 2*etp+efp+efn else None)
    summary['B_engine_only']=engine_totals
    summary['B_unknown_initial_plans']=[c['change']['id'] for c in changes if c.get('initial_plan_error')]
    write(output/'summary.json',summary)
    historical=json.loads((output/'historical-hashes.json').read_text())
    write(output/'historical-integrity.json',{'checked':len(historical),'mismatches':[p for p,h in historical.items() if sha(ROOT/p)!=h]})
    print(json.dumps(summary,indent=2),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['freeze','run','resume']);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();out=args.output.resolve()
    try:
        if args.action=='freeze':freeze_protocol(out)
        else:run(out,resume=args.action=='resume')
    except Exception:
        if out.exists():
            with (out/('failure-'+str(time.time_ns())+'.txt')).open('x') as f:traceback.print_exc(file=f)
        raise

if __name__=='__main__':main()
