"""Reconcile recorded runs and summarize measured vs replay-based effects."""
import argparse
import json
from pathlib import Path
import re
import statistics
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sourceroi.live.component_grading import _unique_object
from sourceroi.live.data_ci import digest
from sourceroi.live.dependency_impact import Change, Task
from sourceroi.live.experiment import reconcile, sha, write_once
from sourceroi.live.versioned_dependencies import Binding, Dependencies, ReverseIndex

METHODS=('exhaustive','direct','reverse_index','versioned_graph','conservative_graph')


def read(path):
    return json.loads(path.read_text())


def score_numeric_representation(row,label):
    try:
        result=json.loads(row['raw'],object_pairs_hook=_unique_object)
    except (ValueError,TypeError):
        return False
    fields=result.get('fields') if isinstance(result,dict) else None
    answer=fields.get('answer') if isinstance(fields,dict) else None
    return (type(answer) is int and str(answer)==label) or (
        isinstance(answer,str) and re.fullmatch(r'\d+',answer.strip()) is not None and answer.strip()==label)


def value_judgment(row, task):
    """Post hoc numeric check for an unambiguous, explicitly named metric alias."""
    try:
        result=json.loads(row['raw'],object_pairs_hook=_unique_object)
    except (ValueError,TypeError):
        return 'unresolved'
    fields=result.get('fields') if isinstance(result,dict) else None
    if not isinstance(fields,dict) or len(fields)!=1:
        return 'unresolved'
    key,value=next(iter(fields.items()))
    if key not in ('answer',task['metric'],'registered_'+task['metric']):
        return 'unresolved'
    if value=='INSUFFICIENT_EVIDENCE':
        return 'abstained'
    if type(value) is int:
        value=str(value)
    if not isinstance(value,str) or re.fullmatch(r'\d+',value.strip()) is None:
        return 'unresolved'
    return 'correct' if value.strip()==task['expected'] else 'incorrect_value'


def changes(run, plan):
    baseline={s['name']:s for s in plan['sources']}
    original=read(run/'bindings.json')
    tasks=[Task(t['id'],t['system'],tuple(t['direct']),t['coverage']) for t in original['tasks']]
    bindings=[]
    for item in original['bindings']:
        receipt=(run/item['provenance']).resolve()
        if not receipt.is_relative_to((run/'baseline').resolve()) or not receipt.is_file():
            raise ValueError('Trace provenance is outside the baseline')
        bindings.append(Binding(**{**item,'provenance':'sha256:'+sha(receipt.read_bytes())}))
    versions=original['versions']
    graph=Dependencies(tasks,bindings,versions)
    index_base=Dependencies(tasks,bindings,versions)
    index=ReverseIndex(index_base)
    history=[{'intervention':'baseline','snapshot':graph.snapshot()}]
    introduced=False
    for name,op,root,metric,value in plan['interventions']:
        state=dict(versions)
        if op in ('edit','note'):
            record=json.loads(json.dumps(baseline[root]))
            if op=='edit':record['values'][metric]=value
            else:record['note']=value
            state['doc:'+root]=digest(record)
        if op=='remove':state['doc:'+root]='removed'
        if op=='add':
            state['doc:Receipt-999']=digest({'name':root,'values':dict.fromkeys(('attempts','completions','tokens'),'0')})
            introduced=True
        elif introduced:
            state['doc:Receipt-999']='removed'
        if op.startswith('tool'):state['tool:read']=digest((name,op,root,metric,value))
        if op in ('prompt','retrieval'):state[root]=digest((name,op,root,metric,value))
        scope=('AGENT',) if op.startswith('tool') else ('RAG',) if op in ('prompt','retrieval') else ('RAG','AGENT')
        roots=('tool:read',) if op.startswith('tool') else (root,) if op in ('prompt','retrieval') else ('doc:'+root,)
        change=Change(roots,scope,op in ('prompt','retrieval'))
        tick=time.perf_counter()
        graph.update(state)
        graph_update=time.perf_counter()-tick
        tick=time.perf_counter()
        index.refresh(index_base.update(state))
        index_update=time.perf_counter()-tick
        expected=read(run/(name+'-selection.json'))['choices']
        graph_times,index_times=[],[]
        for _ in range(30):
            tick=time.perf_counter()
            selection=graph.graph(change,conservative=True)
            graph_times.append(time.perf_counter()-tick)
            tick=time.perf_counter()
            flat=index.select(change)
            index_times.append(time.perf_counter()-tick)
        assert set(selection)==flat==set(expected['reverse_index'])
        history.append({'intervention':name,'snapshot':graph.snapshot(),
                        'graph_update_seconds':graph_update,'index_update_seconds':index_update,
                        'graph_median_query_seconds':statistics.median(graph_times),
                        'index_median_query_seconds':statistics.median(index_times)})
    return history


def summarize(run, out):
    protocol=read(run/'protocol.json')
    assert protocol['id']==digest({k:v for k,v in protocol.items() if k!='id'})
    summary=read(run/'summary.json')
    costs={}
    for p in run.glob('*/results.json'):
        result=read(p)
        audit=reconcile(p.parent/'runtime')
        assert audit==result['audit'] and audit['status']=='RECONCILED'
        assert result['input_tokens']+result['output_tokens']==audit['complete_total_tokens']
        costs[p.parent.name]={key:result[key] for key in ('wall_seconds','generations','input_tokens','output_tokens')}
    label={t['id']:t['expected'] for t in protocol['tasks']}
    baseline=read(run/'baseline/results.json')
    numeric0={r['task_id'] for r in baseline['rows'] if score_numeric_representation(r,label[r['task_id']])}
    definitions={task['id']:task for task in protocol['tasks']}
    baseline_values={r['task_id']:value_judgment(r,definitions[r['task_id']]) for r in baseline['rows']}
    by_case={}
    for name, case in summary['cases'].items():
        rows=read(run/name/'results.json')['rows']
        numeric={r['task_id'] for r in rows if score_numeric_representation(r,label[r['task_id']])}
        values={r['task_id']:value_judgment(r,definitions[r['task_id']]) for r in rows}
        value_losses={key for key,v in values.items()
                      if baseline_values[key]=='correct' and v=='incorrect_value'}
        known=read(run/(name+'-selection.json'))['choices']
        loss_types={key:('numeric_value_regression' if key in value_losses else
                         'format_only' if values[key]=='correct' else
                         'abstention' if values[key]=='abstained' else 'unresolved')
                    for key in case['regressions']}
        cited=[]
        for row in rows:
            if 'context' not in row:
                continue
            task=definitions[row['task_id']]
            cited_ids=set(row['rating']['cited_passage_ids'] or ())
            quote=f"{task['metric']}: {task['expected']}"
            literal_support=any(c['id'] in cited_ids and c['document_id']=='doc:'+task['source']
                                and quote in c['text'].splitlines() for c in row['context'])
            cited.append({'task_id':task['id'],'original_registered_quote_cited':literal_support})
        by_case[name]={'numeric_matches':len(numeric),'numeric_regressions':sorted(numeric0-numeric),
                       'source_quote_checks':cited,
                       'posthoc_value_matches':sum(v=='correct' for v in values.values()),
                       'posthoc_value_regressions':sorted(value_losses),
                       'posthoc_value_misses':{k:sorted(value_losses-set(ids)) for k,ids in known.items()},
                       'primary_regression_breakdown':loss_types,
                       'citation_ids_valid':sum(r['rating']['citation_ids_valid'] is True for r in rows),
                       'rag_rows':sum('context' in r for r in rows),
                       'semantic_grounding':None}
    totals={}
    for method in METHODS:
        values=[c['strategies'][method] for c in summary['cases'].values()]
        totals[method]={key:sum(value[key] for value in values) for key in (
            'tasks','replay_generations','replay_input_tokens','replay_output_tokens','nonregressing_evaluations')}
        totals[method].update({key:sum(len(value[key]) for value in values)
                               for key in ('detected','missed','protected_missed')})
    samples=run/'sampled-native-rss.jsonl'
    rss=[json.loads(line)['rss_kib'] for line in samples.read_text().splitlines()] if samples.exists() else []
    history=changes(run,protocol)
    out.mkdir(parents=True,exist_ok=False)
    write_once(out/'dependency-history.json',history)
    write_once(out/'verified-results.json',{'costs':costs,'replay_strategy_totals':totals,
               'posthoc_numeric_representation':{'baseline_matches':len(numeric0),'per_intervention':by_case,
                                                   'baseline_values':baseline_values},
               'native_sample_count':len(rss),'native_sampled_peak_kib':max(rss) if rss else None,
               'driver_peak_rss_bytes_macos':summary['driver_peak_rss_bytes_macos'],
               'actual_wall_seconds':summary['wall_seconds'],'external_spend_usd':0,
               'release_authorized':False})


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('run',type=Path)
    ap.add_argument('output',type=Path)
    a=ap.parse_args()
    summarize(a.run,a.output)
