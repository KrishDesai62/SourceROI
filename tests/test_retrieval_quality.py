"""Retrieval budgets/identity and operation-local planner cache boundaries."""
from copy import deepcopy
import json
from pathlib import Path
import pytest
from sourceroi.live.policies import select_context,validate_policy
from sourceroi.live.config import read_config
from sourceroi.live.data_ci import freeze,digest
from sourceroi.live import assurance


def chunk(name,text,title=None):
    return {'id':'s::'+name+'#chunk0','document_id':'s::'+name,'source_id':'s','title':title or name,'text':text}


def cfg(policy):return {'sources':[{'id':'s'}],'settings':{'max_chunks':2,'retrieval_policy':policy}}


def test_linked_append_preserves_original_and_budget():
    rows=[chunk('A','The director of Silver Film is Morgan Example.','Silver Film'),
          chunk('B','Silver Film award details and director credits.'),
          chunk('C','Morgan Example studied at North College.','Morgan Example')]
    original,_=select_context('Which institution did the director of Silver Film attend?',rows,cfg({'name':'top_k','k':2}))
    selected,trace=select_context('Which institution did the director of Silver Film attend?',rows,cfg({'name':'title_bridge','k':3,'base_k':2,'growth':1.0}))
    assert {c['id'] for c in original}<={c['id'] for c in selected}
    assert sum(len(c['text']) for c in selected)<=trace['context_character_cap']
    assert all(c['text']==next(r['text'] for r in rows if r['id']==c['id']) for c in selected)
    assert not any(c['document_id']=='s::C' for c in original)
    assert any(c['document_id']=='s::C' for c in selected)


def test_title_aliases_and_distinct_source_identity():
    rows=[chunk('A','Alpha band has four members.','Alpha_Band'),chunk('B','Beta band has five members.','Beta Band'),chunk('C','Alpha and Beta bands are mentioned here.')]
    selected,trace=select_context('Compare Alpha Band and Beta Band members.',rows,cfg({'name':'title_bridge','k':3,'base_k':2,'growth':1.0}))
    assert {a['document_id'] for a in trace['title_anchors']}=={'s::A','s::B'}
    assert len({c['id'] for c in selected})==len(selected)


def test_conflicting_original_is_not_hidden_by_reranking():
    rows=[chunk('A','Return period is 30 days.','Return policy'),chunk('B','Return period is 14 days.','Return policy'),chunk('C','Return period is described here.')]
    selected,trace=select_context('Return period?',rows,cfg({'name':'title_bridge','mode':'anchor','k':2,'base_k':2,'growth':1.0}))
    assert trace['potential_conflicts_preserved']
    assert {c['id'] for c in selected}>={'s::A#chunk0','s::B#chunk0'}


@pytest.mark.parametrize('policy',[{'name':'title_bridge','growth':1.1},{'name':'title_bridge','base_k':0},
                                   {'name':'title_bridge','k':2,'base_k':3},{'name':'title_bridge','mode':'invented'},
                                   {'name':'mmr','relevance_weight':float('nan')}])
def test_new_policy_parameters_are_bounded(policy):
    with pytest.raises(ValueError):validate_policy(policy)


def project(root):
    (root/'sources/s').mkdir(parents=True)
    (root/'sources/s/policy.txt').write_text('Return policy allows 30 days.\n')
    tasks=[{'id':'task'+str(i),'question':'What is the return policy?','expected':'30',
            'behavior_constraint':'protected','evidence':[{'document_id':'s::policy.txt','quote':'30 days'}]} for i in range(8)]
    (root/'benchmark.jsonl').write_text(''.join(json.dumps(t)+'\n' for t in tasks))
    (root/'project.json').write_text(json.dumps({'id':'cache-fixture','sources':[{'id':'s','path':'sources/s','authority':'fixture'}],
       'model':{'name':'DISABLED','base_url':'http://127.0.0.1:1/v1','local_only':True},'settings':{'max_chunks':5}}))
    return read_config(root)


def test_plan_cache_does_not_survive_source_version_change(tmp_path):
    candidate=project(tmp_path/'candidate');freeze(candidate,tmp_path/'baseline');old=read_config(tmp_path/'baseline')
    first=assurance.propose(old,candidate)
    assert not any(r['potentially_affected'] for r in first['impact'])
    (tmp_path/'candidate/sources/s/policy.txt').write_text('Return policy allows 14 days.\n')
    second=assurance.propose(old,candidate)
    assert first['candidate_sources']!=second['candidate_sources']
    assert all(r['potentially_affected'] for r in second['impact'])
    assert all(r['classification']=='PROTECTED_UNCHANGED' and r['suggested_expected'] is None for r in second['evaluation_proposals'])


def test_profile_wrapper_cannot_grant_release_authority(tmp_path,monkeypatch):
    from sourceroi.live import analysis_boundary
    candidate=project(tmp_path/'candidate');freeze(candidate,tmp_path/'baseline');old=read_config(tmp_path/'baseline')
    spec=assurance.propose(old,candidate);forged=deepcopy(spec);forged['release_authorized']=True
    forged['id']=digest({k:v for k,v in forged.items() if k!='id'})
    original=analysis_boundary.boundary.run
    def injected(request,files,**kwargs):
        if request.get('operation')=='analysis' and request.get('analysis')=='plan':return {'specification':forged,'profile':[]}
        return original(request,files,**kwargs)
    monkeypatch.setattr(analysis_boundary.boundary,'run',injected)
    with pytest.raises(ValueError,match='authority field'):analysis_boundary.plan(old,candidate,None,None,profile=True)
