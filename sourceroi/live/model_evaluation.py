"""Frozen paired evaluation plans and model-neutral records; no inference dispatcher.

Plans never confer authority. Only fixed developer fixtures execute in this slice.
Existing provider, callback, semantic-review and durable authorization paths remain
separate; this module cannot mint a permit or consume a historical one.
"""
from copy import deepcopy
import math
import secrets
import hashlib
from pathlib import Path
from .data_ci import digest
from .grade import grade
from . import db

POLICIES={'original':None,
    'protected5':{'name':'title_bridge','mode':'protected','k':5,'base_k':5,'growth':.25},
    'title_rerank5':{'name':'title_bridge','mode':'anchor','k':5,'base_k':5,'growth':.25},
    'top10':{'name':'top_k','k':10}}


def identity(value):
    fields={'name','revision','provider','runtime','adapter'}
    if not isinstance(value,dict) or set(value)!=fields or any(not isinstance(v,str) or not v.strip() or len(v)>500 for v in value.values()):
        raise ValueError('Explicit model name, exact revision, provider, runtime and adapter required')
    if value['revision'].lower() in ('latest','main','unknown','default'):raise ValueError('Mutable or unknown model revision cannot be frozen')
    if value['adapter'] not in ('chat_completions','http_agent_v2','python_callback'):raise ValueError('Unsupported existing adapter type')
    return deepcopy(value)


def validate_plan(plan):
    if plan.get('id')!=digest({k:v for k,v in plan.items() if k!='id'}):raise ValueError('Evaluation plan identity changed')
    identity(plan['model'])
    for name,value in plan.get('implementation_sha256',{}).items():
        if name not in ('provider','adapter','policies','linked_retrieval','grade','model_evaluation','runtime_resources','engine','knowledge_decision','analysis_boundary','config','ingest','data_ci') or hashlib.sha256((Path(__file__).parent/(name+'.py')).read_bytes()).hexdigest()!=value:
            raise ValueError('Frozen evaluation implementation changed')
    if plan['generation_authorized'] is not False or plan['release_authorized'] is not False:raise ValueError('Plan cannot grant authority')
    return plan


def prepare(cfg,model,*,task_limit=8,persist=True):
    from .ingest import scan_sources,load_benchmark
    from .provider import SYSTEM
    from .analysis_boundary import public
    if type(task_limit) is not int or not 1<=task_limit<=32:raise ValueError('Offline plan task limit must be in 1..32')
    model=identity(model);tasks=load_benchmark(cfg)[:task_limit]
    if not tasks:raise ValueError('Register development tasks before preparing a plan')
    docs,_=scan_sources(cfg);manifest={d['id']:d['fingerprint'] for d in docs}
    controlled=public(cfg)
    plan={'kind':'paired_model_evaluation_plan','version':1,'model':model,'model_identity_status':'configured_not_runtime_verified',
        'model_parameters':{k:cfg.get('model',{}).get(k) for k in ('temperature','seed','max_output_tokens','response_format','compact_source_ids','runtime')},
        'pricing':{k:cfg.get('model',{}).get(k) for k in ('input_price_per_million_usd','output_price_per_million_usd')},
        'prompt':{'template_sha256':digest(SYSTEM) if model['adapter']=='chat_completions' else None,'external_prompt_identity':cfg.get('agent',{}).get('execution_identity',{}).get('prompt'),'scope':'Chat: existing provider.SYSTEM plus deterministic question/context rendering. External: application must acknowledge its frozen prompt identity; not replaced by chat SYSTEM.'},
        'implementation_sha256':{name:hashlib.sha256((Path(__file__).parent/(name+'.py')).read_bytes()).hexdigest() for name in ('provider','adapter','policies','linked_retrieval','grade','model_evaluation','runtime_resources','engine','knowledge_decision','analysis_boundary','config','ingest','data_ci')},
        'configuration_sha256':digest(controlled),'manifest':manifest,'tasks':tasks,'task_sha256':digest(tasks),'arms':deepcopy(POLICIES),
        'selection':'First bounded development tasks in registered order; exposed implementation material, not independent validation.',
        'future_acquisition':{'enabled':False,'rule':'After verified model/revision + prompt + policies freeze, first eligible publisher rows; exclude prior task/question/title/source-byte and downloaded-window exposure; no outcome filtering.',
            'required':'Record licensing, upstream response hashes, original labels, group IDs and frozen exclusions before scoring. Independently administered review remains separate.'},
        'failure_policy':{'retries':0,'incomplete_or_cancelled':'UNKNOWN; no redispatch','unknown_usage':'null; never zero'},
        'generation_authorized':False,'release_authorized':False,'actual_answer_accuracy':None,'actual_token_savings':None}
    plan['id']=digest(plan)
    if persist:
        rid=db.begin(cfg,'model_evaluation_plan',[]);db.finish(cfg,rid,plan)
    return plan


def require_generation_authorization(*args,**kwargs):
    # There is deliberately no new provider/command/URL/authorization escape hatch.
    raise PermissionError('Real inference disabled: separately reviewed execution/security gate and fresh durable authorization required')


def usage_record(result,*,fixture=False):
    prompt=result.get('input_tokens',result.get('prompt_tokens'));completion=result.get('output_tokens',result.get('completion_tokens'))
    total=result.get('total_tokens')
    for v in (prompt,completion,total):
        if v is not None and (type(v) is not int or v<0):raise ValueError('Token usage must be nonnegative integers or unknown')
    if total is not None and prompt is not None and completion is not None and total!=prompt+completion:raise ValueError('Inconsistent total token accounting')
    inferred=prompt+completion if prompt is not None and completion is not None else None
    return {'prompt_tokens':None if fixture else prompt,'completion_tokens':None if fixture else completion,
        'reported_total_tokens':None if fixture else total,'derived_total_tokens':None if fixture else inferred,
        'fixture_counters':{'prompt':prompt,'completion':completion,'reported_total':total,'derived_total':inferred} if fixture else None,
        'source':'fixture_only' if fixture else result.get('usage_source','unavailable')}


def record(plan,arm,task,context,result,*,fixture=False,status='completed'):
    validate_plan(plan)
    if arm not in plan['arms'] or task not in plan['tasks']:raise ValueError('Task/arm outside frozen protocol')
    if status not in ('completed','failed','incomplete','cancelled','unknown'):raise ValueError('Invalid execution status')
    if result.get('evaluation_model_identity')!=plan['model']:raise ValueError('Observed model/revision/provider identity changed or missing')
    if result.get('model_name') is not None and result['model_name']!=plan['model']['name']:raise ValueError('Provider reported another model')
    known={c['id']:c for c in context}
    if any(c['document_id'] not in plan['manifest'] for c in context):raise ValueError('Context outside frozen source versions')
    if len(known)!=len(context):raise ValueError('Duplicate selected passage identity')
    for c in context:
        if c.get('document_version')!=plan['manifest'][c['document_id']]:raise ValueError('Selected document version changed')
    complete=status=='completed' and result.get('response_complete') is True and result.get('json_format_valid') is True
    answer=result.get('answer');cites=result.get('citations');invalid=result.get('invalid_citations',[])
    if cites is not None and (not isinstance(cites,list) or any(not isinstance(c,str) for c in cites)):raise ValueError('Invalid citation contract')
    if not isinstance(invalid,list) or any(not isinstance(c,str) for c in invalid):raise ValueError('Invalid rejected-citation contract')
    bad=sorted(set(invalid)|(set(cites or [])-set(known)))
    exact=grade(answer,task) if complete and isinstance(answer,str) and task.get('scoring','exact') in ('exact','qa_exact','structured_exact') else None
    refs=task.get('evidence',[])
    coverage=sum(any(c['document_id']==r['document_id'] and r['quote'] in c['text'] for c in context) for r in refs)/len(refs) if refs else None
    row={'protocol_id':plan['id'],'task_id':task['id'],'arm':arm,'model':deepcopy(plan['model']),
        'identity_verification':'fixture_assertion' if fixture else 'adapter_assertion_not_external_attestation',
        'configured_parameters':plan['model_parameters'],'prompt_sha256':result.get('prompt_sha256'),'request_shape_sha256':result.get('request_shape_sha256'),'finish_reason':result.get('finish_reason'),
        'request_binding':digest({'protocol':plan['id'],'task':task['id'],'arm':arm,'context':[{'id':c['id'],'version':c['document_version'],'text_hash':digest(c['text'])} for c in context]}),
        'question':task['question'],'context':[{'id':c['id'],'text':c['text'],'document_version':c['document_version']} for c in context],
        'status':status if complete or status!='completed' else 'incomplete','fixture_only':fixture,
        'answer':answer,'raw_response':result.get('raw_response'),'citations':cites,'invalid_citations':bad,
        'citation_integrity':None if not complete or cites is None else bool(cites) and not bad,
        'exact_correct':exact,'semantic_correctness':None,'evidence_support':None,'unsupported_claims':None,
        'abstained':answer=='INSUFFICIENT_EVIDENCE' if complete else None,
        'unanswerable_accuracy':None,'multi_document':len({r['document_id'] for r in refs})>1,
        'reference_coverage':coverage,'selected_evidence':[{'id':c['id'],'document_id':c['document_id'],'document_version':c['document_version'],'text_sha256':digest(c['text'])} for c in context],
        'context_characters':sum(len(c['text']) for c in context),'estimated_context_tokens':sum(math.ceil(len(c['text'])/4) for c in context),
        'actual_tokenizer_context_tokens':None,'usage':usage_record(result,fixture=fixture),
        'model_latency_ms':result.get('model_latency_ms'),'cost_usd':None,'pricing_estimate_usd':None,
        'authorization':{'real_generation':False if fixture else None,'provenance':'Fixed offline contract fixture' if fixture else 'Imported adapter record is not a generation permit'},
        'release_authorized':False}
    if not fixture and all(row['usage'][k] is not None for k in ('prompt_tokens','completion_tokens')):
        rates=plan['pricing'];a=rates.get('input_price_per_million_usd');b=rates.get('output_price_per_million_usd')
        if a is not None and b is not None:
            if any(type(v) not in (float,int) or not math.isfinite(v) or v<0 for v in (a,b)):raise ValueError('Invalid configured prices')
            row['pricing_estimate_usd']=(row['usage']['prompt_tokens']*a+row['usage']['completion_tokens']*b)/1e6
    row['id']=digest(row);return row


def compare(plan,records,*,fixture=False):
    validate_plan(plan);expected={(t['id'],a) for t in plan['tasks'] for a in plan['arms']};seen={};pending=[]
    for r in records:
        if r.get('id')!=digest({k:v for k,v in r.items() if k!='id'}):raise ValueError('Evaluation record modified')
        if r['protocol_id']!=plan['id'] or r['model']!=plan['model'] or r['fixture_only']!=fixture:raise ValueError('Cross-model/protocol/provenance mixing refused')
        key=(r['task_id'],r['arm'])
        if key not in expected or key in seen:raise ValueError('Duplicate or unknown paired result')
        seen[key]=r
    for key in sorted(expected-set(seen)):pending.append({'task_id':key[0],'arm':key[1],'status':'missing'})
    pairs=[]
    for t in plan['tasks']:
        a=seen.get((t['id'],'original'))
        for arm in plan['arms']:
            if arm=='original':continue
            b=seen.get((t['id'],arm));known=a is not None and b is not None and a['exact_correct'] is not None and b['exact_correct'] is not None
            pairs.append({'task_id':t['id'],'arm':arm,'baseline_correct':a['exact_correct'] if a else None,'candidate_correct':b['exact_correct'] if b else None,
                'gained':known and not a['exact_correct'] and b['exact_correct'],'lost':known and a['exact_correct'] and not b['exact_correct'],'paired_known':known})
    report={'kind':'paired_model_evaluation','protocol_id':plan['id'],'model':plan['model'],'fixture_only':fixture,
        'records':records,'pairs':pairs,'missing':pending,'verdict':'INCONCLUSIVE' if pending or any(r['status']!='completed' for r in records) else 'REVIEW',
        'actual_answer_accuracy':None if fixture or pending else {arm:sum(r['exact_correct'] is True for r in records if r['arm']==arm)/len(plan['tasks']) if all(r['exact_correct'] is not None for r in records if r['arm']==arm) else None for arm in plan['arms']},
        'semantic_correctness':None,'actual_token_savings':None,'generation_attempts':0 if fixture else None,'release_authorized':False}
    report['id']=digest(report);return report


def blinded_packets(report):
    # Export only: no client-supplied independent-approval importer is introduced.
    packets=[];mapping={}
    for row in report['records']:
        if row['status']!='completed':continue
        nonce=secrets.token_hex(16);mapping[nonce]={'record_id':row['id'],'arm':row['arm'],'model':row['model']}
        packets.append({'blind_id':nonce,'task_id':row['task_id'],'question':row['question'],'context':row['context'],'answer':row['answer'],'citations':row['citations'],
            'selected_evidence':row['selected_evidence'],'review_status':'PENDING','semantic_correctness':None})
    return {'packets':packets,'private_mapping':mapping,'independent_adjudication_received':False,'release_authorized':False}
