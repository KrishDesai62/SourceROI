"""Verify paired wire identity and summarize the two local native finance runs."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median

from analyze_equity_optimization import numeric_audit
from run_equity_financial_llm import grading
from sourceroi.live.experiment import reconcile


def read(path):
    return json.loads(path.read_text())


def summarize(run, tasks, inputs):
    comparison=read(run/'comparison.json')
    scores=comparison['run'] if 'run' in comparison else comparison['stronger']
    task_by_id={task['id']:task for task in tasks}
    raw, prompt, completion, timings, rss=[],0,0,[],[]
    wall=0.0
    for batch in sorted(run.glob('batch-*')):
        result=read(batch/'results.json')
        audit=result['audit']
        if audit!=reconcile(batch/'runtime') or audit['status']!='RECONCILED' or not audit['actual_live_inference']:
            raise ValueError(f'Unreconciled native result in {batch}')
        wall+=result['wall_seconds']
        tokens=0
        for index,row in enumerate(result['rows'],1):
            item=row['id']
            req=batch/'runtime/requests'/f'{index:03}-request.json'
            if read(req)!=inputs[item]['wire']:
                raise ValueError(f'Non-identical evidence or options on {item}')
            response=read(req.with_name(f'{index:03}-response.json'))
            body=json.loads(response['body'])
            if row['raw']!=body['choices'][0]['message']['content'] or row['usage']!=body['usage']:
                raise ValueError(f'Native response mismatch on {item}')
            grade=grading(task_by_id[item],row['raw'],inputs[item]['citations'],row['finish_reason'])
            if grade!=scores[item]['score'] or row['raw']!=scores[item]['raw']:
                raise ValueError(f'Frozen score mismatch on {item}')
            tokens+=body['usage']['total_tokens']
            prompt+=body['usage']['prompt_tokens']
            completion+=body['usage']['completion_tokens']
            timing=body['timings']
            timings.append((timing['prompt_ms']+timing['predicted_ms'])/1000)
            if row['rss_kib'] is not None:
                rss.append(row['rss_kib'])
            raw.append(item)
        if audit['complete_total_tokens']!=tokens or audit['confirmed_server_completions']!=len(result['rows']):
            raise ValueError(f'Native accounting mismatch in {batch}')
    if raw!=[t['id'] for t in tasks]:
        raise ValueError('Missing, duplicate, or reordered benchmark responses')
    repeated=read(run/'repeat/results.json')
    if repeated['audit']!=reconcile(run/'repeat/runtime') or repeated['audit']['status']!='RECONCILED':
        raise ValueError(f'Unreconciled repeat in {run}')
    matches=0
    for index,row in enumerate(repeated['rows'],1):
        item=tasks[index-1]['id']
        req=run/'repeat/runtime/requests'/f'{index:03}-request.json'
        if item!=row['id'] or read(req)!=inputs[item]['wire']:
            raise ValueError(f'Repeat wire mismatch on {item}')
        matches+=row['raw']==scores[item]['raw']
    if comparison['repeat_identical']!=matches or comparison['repeat_count']!=len(repeated['rows']):
        raise ValueError(f'Repeat summary mismatch in {run}')
    numeric=[t['id'] for t in tasks if t['expected']!='INSUFFICIENT_EVIDENCE']
    missing=[t['id'] for t in tasks if t['expected']=='INSUFFICIENT_EVIDENCE']
    count=lambda names,key:sum(bool(scores[name]['score'][key]) for name in names)
    normalized=sum(numeric_audit(scores[item]['raw'],task_by_id[item]['expected']) for item in numeric)
    return scores,{'cases':len(raw),'numeric_cases':len(numeric),'abstention_cases':len(missing),
        'numeric_correct':count(numeric,'value_correct'),'clean_abstention':count(missing,'protected_pass'),
        'posthoc_explicit_unit_numeric_correct':normalized,
        'protected':count(raw,'protected_pass'),'format_valid':count(raw,'format_valid'),
        'citation_ids_valid':count(raw,'citation_ids_valid'),'registered_literal_support':count(numeric,'registered_support'),
        'semantic_grounding_independently_reviewed':False,'input_tokens':prompt,'output_tokens':completion,
        'native_prompt_and_decode_seconds':sum(timings),'median_native_seconds_per_question':median(timings),
        'batch_wall_seconds':wall,'rss_sample_count':len(rss),'max_sampled_process_rss_kib':max(rss,default=None),
        'repeat_count':len(repeated['rows']),'repeat_identical':matches,
        'repeat_input_tokens':sum(r['usage']['prompt_tokens'] for r in repeated['rows']),
        'repeat_output_tokens':sum(r['usage']['completion_tokens'] for r in repeated['rows']),
        'repeat_wall_seconds':repeated['wall_seconds']}


def build(prior,control,strong):
    protocol=prior/'protocol.json'
    inputs=prior/'baseline-inputs.json'
    tasks=read(protocol)['tasks']
    frozen=read(inputs)
    baseline,small=summarize(control,tasks,frozen)
    challenger,big=summarize(strong,tasks,frozen)
    verbatim=sum(row['raw']==baseline[item]['raw'] for item,row in challenger.items())
    changes={}
    for key in ('protected_pass','value_correct','registered_support','format_valid','citation_ids_valid'):
        before={i for i,r in baseline.items() if r['score'][key]}
        after={i for i,r in challenger.items() if r['score'][key]}
        changes[key]={'gains':sorted(after-before),'losses':sorted(before-after)}
    return {'frozen_protocol_sha256':hashlib.sha256(protocol.read_bytes()).hexdigest(),
        'frozen_inputs_sha256':hashlib.sha256(inputs.read_bytes()).hexdigest(),
        'wire_identity_verified_for_both_models':True,'1.5B':small,'7B':big,'paired':changes,
        'exact_cross_model_matches':verbatim,'external_spend_usd':0,'release_authorized':False}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ('prior','control','strong','output'):
        parser.add_argument(arg,type=Path)
    args=parser.parse_args()
    result=build(args.prior,args.control,args.strong)
    with args.output.open('x') as stream:
        json.dump(result,stream,indent=2,sort_keys=True)
