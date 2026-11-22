"""Question-only selection, citation identity and fail-closed quality guards."""
from copy import deepcopy
import pytest
from sourceroi.live.policies import select_context, validate_policy
from sourceroi.live.evidence import select_guarded


def chunks():
    return [{'id':f's::d{i}#0','document_id':f's::d{i}','source_id':'s','title':'Return policy' if i==0 else 'Appendix',
             'text':'The return policy is described here.' if i==0 else 'Unrelated appendix material.', 'score':5-i} for i in range(5)]


def config(**settings):return {'sources':[{'id':'s'}],'settings':{'max_chunks':5,**settings}}


def test_direct_anchor_can_prune_tail_without_using_labels():
    selected,trace=select_guarded('What is the return policy?',chunks(),config(),{'min_keep':1,'k':5})
    assert [c['id'] for c in selected]==['s::d0#0']
    assert not trace['fallback_to_original']


@pytest.mark.parametrize('question',['What is the return policy and its warranty?','What is the father of the return policy?','What is the return policy for 2025?','What is an unmentioned lunar entitlement?'])
def test_uncertain_complementarity_retains_original(question):
    selected,trace=select_guarded(question,chunks(),config(),{'min_keep':1,'k':5})
    assert selected==chunks() and trace['fallback_to_original']


def test_duplicate_documents_keep_distinct_citation_identity():
    rows=chunks()[:2];rows[1].update(text=rows[0]['text'],title=rows[0]['title'])
    selected,_=select_guarded('What is the return policy and warranty?',rows,config(),{'min_keep':1,'k':5})
    assert len(selected)==2


def test_same_document_containment_preserves_original_text_and_metadata():
    rows=chunks()[:2];rows[1].update(document_id=rows[0]['document_id'],title=rows[0]['title'],text=rows[0]['text']+' A further sentence.')
    selected,trace=select_guarded('What is the return policy and warranty?',rows,config(),{'min_keep':1,'k':5})
    assert len(selected)==1 and selected[0]==rows[1]
    assert trace['removed_same_document_containment']
    rows[0]['jurisdiction']='CA';rows[1]['jurisdiction']='US'
    assert len(select_guarded('What is the return policy and warranty?',rows,config(),{'min_keep':1,'k':5})[0])==2


def test_conflict_and_explicit_scope_prevent_pruning():
    rows=chunks();rows[0]['text']='Return policy period is 30 days.';rows[1]['text']='Return policy period is 14 days.'
    selected,trace=select_guarded('What is the return policy period?',rows,config(),{'min_keep':1,'k':5})
    assert selected==rows and trace['conflict_guard_retained_original']
    cfg=config();cfg['_task_scope']={'as_of':'2026-11-15'}
    assert select_guarded('What is the return policy?',chunks(),cfg,{'min_keep':1,'k':5})[0]==chunks()


def test_budget_cannot_silently_drop_guarded_evidence():
    cfg=config(retrieval_policy={'name':'guarded_coverage','min_keep':1},max_context_chars=1)
    selected,trace=select_context('What is the return policy?',chunks(),cfg)
    assert selected==[] and trace['budget_fact_abstention']


@pytest.mark.parametrize('minimum',[True,0,101,1.5])
def test_guarded_policy_rejects_invalid_limits(minimum):
    with pytest.raises(ValueError):validate_policy({'name':'guarded_coverage','min_keep':minimum})


def test_expected_answers_and_reference_quotes_never_enter_selection(monkeypatch):
    from sourceroi.live import knowledge_decision,ingest,policies
    monkeypatch.setattr(ingest,'_WORKER_ACTIVE',True)
    original=policies.select_context;seen=[]
    def spy(question,pool,cfg):
        assert not {'expected','evidence','task_id','id'} & set(cfg)
        seen.append((question,deepcopy(cfg)))
        return original(question,pool,cfg)
    monkeypatch.setattr(policies,'select_context',spy)
    side={'cfg':config(retrieval_policy={'name':'guarded_coverage','min_keep':1}),'chunks':chunks(),'manifest':{c['document_id']:'v' for c in chunks()}}
    task={'id':'private-label-id','question':'What is the return policy?','expected':'DO NOT PASS','evidence':[{'document_id':'s::d0','quote':'return policy'}]}
    from sourceroi.live.knowledge_decision import Alternative
    payload={'baseline':side,'candidate':side,'tasks':[task],'alternatives':[Alternative(name='test',corpus='baseline').model_dump()]}
    first=knowledge_decision.measure_worker(payload)[0]['tasks'][0]['retrieved_chunk_ids']
    task.update(expected='DIFFERENT ANSWER',evidence=[{'document_id':'s::d4','quote':'appendix'}])
    second=knowledge_decision.measure_worker(payload)[0]['tasks'][0]['retrieved_chunk_ids']
    assert first==second and seen[0]==seen[1]
