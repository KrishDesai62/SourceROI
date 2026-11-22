"""Exercise existing product integration harness with the opt-in corrected policy."""
import json
import pytest
from test_live import workspace,mock_model
from test_isolated_eight_features import test_isolated_feature_and_source_version_boundary as _exercise
from sourceroi.live.config import read_config
from sourceroi.live.ingest import scan_sources
from sourceroi.live.knowledge_decision import run
from sourceroi.live.data_ci import freeze
from tools.benchmark_knowledge_decision import workspace as decision_workspace

POLICY={'name':'title_bridge','mode':'protected','k':5,'base_k':5,'growth':.25}

@pytest.mark.parametrize('pillar',['dataset','valuation','optimization','data_ci','intent','maintenance','impact','diagnosis_repair'])
def test_corrected_policy_existing_feature_paths(workspace,tmp_path,pillar):
    path=workspace/'project.json';cfg=json.loads(path.read_text())
    cfg['settings']['retrieval_policy']=POLICY;path.write_text(json.dumps(cfg))
    _exercise(workspace,tmp_path,pillar)


def test_corrected_policy_document_passage_counterfactuals(tmp_path,monkeypatch):
    def forbidden(*a,**kw):raise AssertionError('No real generation in knowledge decisions')
    monkeypatch.setattr('sourceroi.live.provider._post',forbidden)
    root=tmp_path/'decision';_,_,request=decision_workspace(root)
    path=root/'project.json';cfg=json.loads(path.read_text());cfg['settings']['retrieval_policy']=POLICY;path.write_text(json.dumps(cfg))
    current=read_config(root);snapshot='e'*32;frozen=root/'.sourceroi/snapshots'/snapshot;freeze(current,frozen)
    _,chunks=scan_sources(current);pid=next(c['id'] for c in chunks if c['source_id']=='duplicate')
    request={'snapshot_id':snapshot,'alternatives':[
        {'name':'source','corpus':'baseline','exclude_sources':['duplicate']},
        {'name':'document','corpus':'baseline','exclude_documents':['duplicate::returns-copy.txt']},
        {'name':'passage','corpus':'baseline','exclude_passages':[pid]}]}
    result=run(read_config(frozen),current,request)
    assert {r['level'] for r in result['recommendations']}=={'source','document','passage'}
    assert not result['release_authorized'] and result['overhead']['generation_attempts']==0
    assert all(e['verdict']==e['conventional']['verdict'] for e in result['experiments'])
    assert next(r for r in result['recommendations'] if r['level']=='passage')['recommendation']=='REMOVE'


def test_corrected_policy_authenticated_api(tmp_path,monkeypatch):
    from test_knowledge_decision import test_authenticated_operator_only_and_no_generation as exercise
    def forbidden(*a,**kw):raise AssertionError('No real generation in API decision test')
    monkeypatch.setattr('sourceroi.live.provider._post',forbidden)
    root=tmp_path/'api';_,_,request=decision_workspace(root)
    path=root/'project.json';cfg=json.loads(path.read_text());cfg['settings']['retrieval_policy']=POLICY;path.write_text(json.dumps(cfg))
    current=read_config(root);snapshot='f'*32;frozen=root/'.sourceroi/snapshots'/snapshot;freeze(current,frozen)
    request['snapshot_id']=snapshot
    exercise((read_config(frozen),current,request))
