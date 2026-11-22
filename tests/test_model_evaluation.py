"""Paired contract integrity; every generated-looking response is a fixture."""
from copy import deepcopy
import pytest
from sourceroi.live.model_evaluation import identity,prepare,record,compare,usage_record,require_generation_authorization,blinded_packets
from sourceroi.live.data_ci import digest
from tools.benchmark_knowledge_decision import workspace

MODEL={'name':'fixture-alpha','revision':'fixture-v1','provider':'offline-fixture','runtime':'deterministic','adapter':'chat_completions'}

@pytest.fixture
def sample(tmp_path):
    _,cfg,_=workspace(tmp_path/'project');plan=prepare(cfg,MODEL,persist=False)
    task=plan['tasks'][0];did=task['evidence'][0]['document_id']
    context=[{'id':did+'#chunk0','document_id':did,'document_version':plan['manifest'][did],'title':'Returns policy','text':'Returns period is 30 days.'}]
    response={'evaluation_model_identity':MODEL,'answer':'30','citations':[context[0]['id']],'invalid_citations':[],
        'response_complete':True,'json_format_valid':True,'input_tokens':20,'output_tokens':3,'total_tokens':23}
    return cfg,plan,task,context,response

@pytest.mark.parametrize('revision',['main','latest','unknown',''])
def test_revision_must_be_explicit(revision):
    with pytest.raises(ValueError):identity({**MODEL,'revision':revision})

def test_same_model_version_and_context_binding_required(sample):
    _,plan,task,context,response=sample
    for key in ['name','revision','runtime','provider','adapter']:
        changed=deepcopy(response);changed['evaluation_model_identity']={**MODEL,key:'changed'}
        with pytest.raises(ValueError,match='identity'):record(plan,'original',task,context,changed,fixture=True)
    wrong=deepcopy(context);wrong[0]['document_version']='other'
    with pytest.raises(ValueError,match='version'):record(plan,'original',task,wrong,response,fixture=True)
    tampered=deepcopy(plan);tampered['model']['name']='other'
    with pytest.raises(ValueError,match='identity'):record(tampered,'original',task,context,response,fixture=True)

def test_fixture_counters_cannot_become_real_usage(sample):
    _,plan,task,context,response=sample;r=record(plan,'original',task,context,response,fixture=True)
    assert r['usage']['prompt_tokens'] is None and r['usage']['fixture_counters']['derived_total']==23
    assert r['cost_usd'] is None and r['pricing_estimate_usd'] is None
    assert r['semantic_correctness'] is None and r['evidence_support'] is None
    assert r['exact_correct'] is True and not r['release_authorized']

@pytest.mark.parametrize('usage',[{'input_tokens':True},{'output_tokens':-1},{'total_tokens':3,'input_tokens':3,'output_tokens':2}])
def test_accounting_rejects_invalid_or_inconsistent_usage(usage):
    with pytest.raises(ValueError):usage_record(usage)

@pytest.mark.parametrize('status',['failed','incomplete','cancelled','unknown'])
def test_incomplete_and_cancelled_never_grade_as_success(sample,status):
    _,plan,task,context,response=sample;r=record(plan,'original',task,context,response,fixture=True,status=status)
    assert r['exact_correct'] is None
    report=compare(plan,[r],fixture=True)
    assert report['actual_answer_accuracy'] is None and report['verdict']=='INCONCLUSIVE'
    assert report['generation_attempts']==0

@pytest.mark.parametrize('citations',[None,[],['invented']])
def test_missing_invalid_citations_do_not_prove_support(sample,citations):
    _,plan,task,context,response=sample;response={**response,'citations':citations}
    r=record(plan,'original',task,context,response,fixture=True)
    assert r['citation_integrity'] is not True and r['evidence_support'] is None

def test_paired_gains_losses_missing_and_cross_model_mixing(sample):
    _,plan,task,context,response=sample
    rows=[]
    for t in plan['tasks']:
        for arm in plan['arms']:
            result={**response,'answer':t['expected'] if arm=='original' else 'wrong'}
            rows.append(record(plan,arm,t,context,result,fixture=True))
    report=compare(plan,rows,fixture=True)
    assert any(p['lost'] for p in report['pairs']) and report['actual_answer_accuracy'] is None
    assert not report['release_authorized']
    other=deepcopy(rows);other[0]['model']['revision']='other';other[0]['id']=digest({k:v for k,v in other[0].items() if k!='id'})
    with pytest.raises(ValueError,match='Cross-model'):compare(plan,other,fixture=True)
    with pytest.raises(ValueError,match='Duplicate'):compare(plan,rows+rows[:1],fixture=True)
    packets=blinded_packets(report)
    assert all('model' not in p and 'arm' not in p and p['context'] and p['question'] for p in packets['packets'])
    assert not packets['independent_adjudication_received']

def test_unknown_usage_remains_unknown():
    assert usage_record({})['derived_total_tokens'] is None
    with pytest.raises(PermissionError):require_generation_authorization({'approved':True,'old_permit':'anything'})

def test_authenticated_prepare_is_offline_and_not_a_generation_route(sample,monkeypatch):
    from sourceroi.live.security import SecurityStore
    from sourceroi.live.api import create_app
    from fastapi.testclient import TestClient
    def denied(*a,**kw):raise AssertionError('Offline prepare must not dispatch')
    monkeypatch.setattr('sourceroi.live.provider._post',denied)
    cfg,*_=sample;store=SecurityStore(cfg['_root'],initialize=True)
    for role in ['operator','viewer']:store.add_user(role,'Contract fixture password',role)
    with TestClient(create_app(cfg['_root']),base_url='http://localhost') as client:
        body={'model':MODEL,'task_limit':3}
        assert client.post('/api/v2/model-evaluations/prepare',json=body).status_code==401
        for role,expected in [('viewer',403),('operator',200)]:
            headers={'Authorization':'Bearer '+store.login(role,'Contract fixture password')['token']}
            response=client.post('/api/v2/model-evaluations/prepare',json=body,headers=headers)
            assert response.status_code==expected,response.text
        assert response.json()['generation_authorized'] is False
        assert client.post('/api/v2/model-evaluations/prepare',json={**body,'execute':True},headers=headers).status_code==422
        assert client.post('/api/v2/runs',json={'acknowledge_model_calls':True},headers=headers).status_code==403


def test_http_agent_v2_compatibility_and_reported_total(sample,monkeypatch):
    from sourceroi.live.provider import run_external
    from sourceroi.live.data_ci import digest
    _,plan,task,context,_=sample;manifest=plan['manifest'];cid=context[0]['id']
    cfg={'sources':[{'id':'policy'}],'model':{},'agent':{'url':'http://127.0.0.1:1/agent','protocol_version':2,'capabilities':[],
        'knowledge_manifest':manifest,'execution_identity':{'model':'fixture-rev','prompt':'fixture-prompt','retrieval':'fixture-retrieval'}}}
    def response(url,body,*a):
        assert 'expected' not in body and 'evidence' not in body
        return {'answer':'30','citations':[cid],'retrieved_chunk_ids':[cid],'filter_applied':True,
            'request_id':body['request_id'],'knowledge_version':body['knowledge_version'],'knowledge_manifest':manifest,'execution_identity':body['execution_identity'],
            'enforced_restrictions':{k:body[k] for k in ['allowed_source_ids','excluded_source_ids','excluded_document_ids']},
            'retrieval_controls_applied':{},'usage':{'prompt_tokens':8,'completion_tokens':2,'total_tokens':10}}
    monkeypatch.setattr('sourceroi.live.provider._post',response)
    result=run_external(task['question'],['policy'],[],[],cfg,task['id'])
    assert result['total_tokens']==10 and result['retrieved_chunk_ids']==[cid]
    assert usage_record(result,fixture=True)['derived_total_tokens'] is None


def test_existing_llama_cpp_chat_request_preserved_without_runtime(sample):
    from sourceroi.live.provider import run_chat
    _,plan,task,context,_=sample;captured=[]
    def transport(url,body,*a):
        captured.append(body)
        return {'model':'Qwen-fixture-only','choices':[{'message':{'content':'{"answer":"30","citations":["'+context[0]['id']+'"]}'},'finish_reason':'stop'}],
            'usage':{'prompt_tokens':9,'completion_tokens':2,'total_tokens':11}}
    cfg={'model':{'name':'Qwen-fixture-only','base_url':'http://127.0.0.1:1/v1','local_only':True,'runtime':'llama_cpp','seed':1729},
         'sources':[{'id':'policy'}],'_require_citations':True,'_experiment_transport':transport}
    result=run_chat(task['question'],context,cfg)
    assert captured[0]['cache_prompt'] is False and captured[0]['seed']==1729
    assert captured[0]['response_format']['type']=='json_schema'
    assert result['total_tokens']==11 and result['response_complete']


def test_callback_manifest_and_identity_cannot_drift(sample):
    from sourceroi.live.adapter import callback_for
    cfg,plan,task,context,_=sample
    with pytest.raises(ValueError,match='manifest'):
        callback_for(lambda **kw:{'answer':'30'})(cfg,[task])
    cfg=deepcopy(cfg);cfg['agent']={'execution_identity':{'model':'bound-model','prompt':'bound-prompt','retrieval':'bound-policy'}}
    def changed(**kw):
        return {'answer':'30','knowledge_manifest':kw['knowledge_manifest'],'knowledge_version':digest(kw['knowledge_manifest']),
            'execution_identity':{'model':'other','prompt':'bound-prompt','retrieval':'bound-policy'}}
    with pytest.raises(ValueError,match='identity'):callback_for(changed)(cfg,[task])


def test_provider_model_alias_drift_is_not_silently_accepted(sample):
    _,plan,task,context,response=sample
    with pytest.raises(ValueError,match='another model'):record(plan,'original',task,context,{**response,'model_name':'different-model'},fixture=True)


def test_real_usage_and_price_estimate_are_separate_from_actual_billing(sample):
    _,plan,task,context,response=sample;plan=deepcopy(plan)
    plan['pricing']={'input_price_per_million_usd':2.0,'output_price_per_million_usd':4.0}
    plan['id']=digest({k:v for k,v in plan.items() if k!='id'})
    # Accounting-function contract data only; does not dispatch a provider.
    result=record(plan,'original',task,context,response,fixture=False)
    assert result['usage']['reported_total_tokens']==23
    assert result['pricing_estimate_usd']==52/1e6 and result['cost_usd'] is None


def test_future_dataset_eligibility_uses_source_exposure_not_outcomes():
    from tools.prepare_model_evaluation_data import eligible,normalize
    base={'id':'new','question':'A new question?','documents':[('A_new_article','fresh text')],'expected':'unseen label'}
    exclusions={'task_ids':['old'],'question_strings':['old question?'],'titles':['old article'],'document_sha256':[__import__('hashlib').sha256(b'old text').hexdigest()]}
    assert eligible(base,exclusions)
    assert not eligible({**base,'id':'old'},exclusions)
    assert not eligible({**base,'question':'OLD QUESTION?'},exclusions)
    assert not eligible({**base,'documents':[('Old_article','fresh text')]},exclusions)
    assert not eligible({**base,'documents':[('new title','old text')]},exclusions)
    assert eligible({**base,'expected':'different label','retrieval_success':False},exclusions)
