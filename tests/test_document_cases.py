import json

from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError
import pytest

from sourceroi.live import document_cases as cases
from sourceroi.live.api import create_app
from sourceroi.live.cli import main
from sourceroi.live.config import read_config
from sourceroi.live.evaluation_contracts import EvaluationProject, EvaluationResult
from sourceroi.live.security import SecurityStore


@pytest.fixture
def project(tmp_path):
    root = tmp_path / 'project'
    source = root / 'src'
    source.mkdir(parents=True)
    (source / 'manual.md').write_text('# Access\nAuth method: WebAuthn\nPeer enrollment is available on weekdays.\n')
    (source / 'archive.md').write_text('# Legacy\nAuth method: shared password\nRetention period: 14 days\n')
    (source / 'limits.csv').write_text('Route,Limit\nRead,42\n')
    (source / 'unsupported.bin').write_bytes(b'opaque')
    (root / 'benchmark.jsonl').touch()
    (root / 'project.json').write_text(json.dumps({
        'id': 'test-generated-cases', 'sources': [{'id': 'doc', 'path': 'src', 'extra_secret': 'secret-fixture'}],
        'model': {'name': 'unavailable', 'base_url': 'http://127.0.0.1:1/v1', 'local_only': True},
    }))
    return root


def test_generate_literal_anchors_conflicts_and_coverage(project):
    cfg = read_config(project)
    batch = cases.generate(cfg, budget=10, use_case='access')
    assert batch == cases.generate(cfg, budget=10, use_case='access')
    assert len(batch['cases']) == 4
    assert 'extra_secret' not in batch['binding']['sources']['doc']
    assert len(batch['coverage']['document_id']) == 2
    assert {issue['issue'] for issue in batch['issues']} == {
        'unsupported_format', 'table_retained_requires_task_authoring'}
    assert sum(c['verification'] == 'competing_values_require_review' for c in batch['cases']) == 2
    for case in batch['cases']:
        anchor, = case['evidence']
        source = project / 'src' / anchor['document_id'].split('::')[1]
        assert source.read_text()[anchor['start']:anchor['end']] == anchor['quote']
        assert case['expected'] in anchor['quote']
        assert case['split'] == 'development' and case['status'] == 'pending'
    with pytest.raises(ValueError, match='unknown source'):
        cases.generate(cfg, priority_sources=['different-tenant'])


def test_review_exports_bound_development_cases_and_rejects_stale_source(project):
    cfg = read_config(project)
    batch = cases.save(cfg, cases.generate(cfg))
    case = next(c for c in batch['cases'] if c['expected'] == '14 days')
    assert cases.export(cfg, batch) == []
    rejected = cases.review(cfg, batch, case['id'], decision='reject', reviewer='reviewer')
    assert cases.export(cfg, rejected) == []
    assert next(item for item in rejected['cases'] if item['id'] == case['id'])['status'] == 'rejected'
    edited = cases.review(cfg, batch, case['id'], decision='edit', reviewer='regular reviewer',
                          question='How long does the legacy retention period last?', critical=True)
    approved = cases.save(cfg, cases.review(cfg, edited, case['id'], decision='approve',
                                           reviewer='reviewer', rationale='Verified legacy retention clause'))
    assert approved['parent_id'] == edited['id'] and not approved['release_authorized']
    approved_case, = cases.export(cfg, cases.get(cfg, approved['id']))
    assert approved_case['critical'] and approved_case['split'] == 'development'
    assert cases.get(cfg, batch['id']) == batch
    unsupported = cases.review(cfg, batch, case['id'], decision='edit',
                               reviewer='reviewer', expected='90 days')
    with pytest.raises(ValueError, match='literally'):
        cases.review(cfg, unsupported, case['id'], decision='approve',
                     reviewer='reviewer', rationale='Wrong label')
    (project / 'src' / 'archive.md').write_text('Retention period: 30 days\n')
    with pytest.raises(ValueError, match='snapshot changed'):
        cases.export(cfg, approved)


def test_authenticated_routes_enforce_role_and_reviewer(project):
    store = SecurityStore(project, initialize=True)
    password = 'workspace password for this test'
    store.add_user('operator', password, 'operator')
    store.add_user('reviewer', password, 'reviewer')

    def sign_in(client, username):
        response = client.post('/api/v2/auth/login', json={'username': username, 'password': password})
        assert response.status_code == 200
        return {'origin': 'http://localhost', 'x-csrf-token': response.json()['csrf']}

    app = create_app(project)
    with TestClient(app, base_url='http://localhost') as operator, TestClient(app, base_url='http://localhost') as reviewer:
        root = '/api/v2/document-cases'
        assert operator.post(root, json={}).status_code == 401
        op = sign_in(operator, 'operator')
        assert operator.post(root, headers=op, json={'source_path': '../secret'}).status_code == 422
        response = operator.post(root, headers=op, json={'budget': 2})
        assert response.status_code == 201, response.text
        batch = response.json()
        revision = root + '/' + batch['id']
        payload = {'case_id': batch['cases'][0]['id'], 'decision': 'approve', 'rationale': 'Reviewed source.'}
        assert operator.post(revision+'/review', headers=op, json=payload).status_code == 403
        rev = sign_in(reviewer, 'reviewer')
        assert reviewer.post(root, headers=rev, json={}).status_code == 403
        assert reviewer.post(revision+'/review', headers=rev, json={**payload, 'reviewer':'admin'}).status_code == 403
        response = reviewer.post(revision+'/review', headers=rev, json=payload)
        assert response.status_code == 201, response.text
        exported = reviewer.get(root+'/'+response.json()['id']+'/export')
        assert exported.status_code == 200 and exported.json()['cases'][0]['reviewer'] == 'reviewer'


def test_cli_generation_and_export_pending(project, capsys):
    prefix = ['--project', str(project), 'document-cases']
    assert main([*prefix, 'generate', '--budget', '1']) == 0
    revision = json.loads(capsys.readouterr().out)
    assert len(revision['cases']) == 1
    assert main([*prefix, 'export', revision['id']]) == 0
    assert capsys.readouterr().out == ''


def test_system_contracts_have_distinct_metrics_and_require_valid_trace():
    adapter = TypeAdapter(EvaluationResult)
    identity = {'name':'engine','revision':'pinned-sha','prompt_sha256':'b'*64}
    shared = {'task_id':'one','identity':identity,'provenance':'fixture','status':'completed'}
    assert adapter.validate_python({**shared, 'system_type':'MODEL'}).usage.input_tokens is None
    with pytest.raises(ValidationError):
        adapter.validate_python({**shared,'system_type':'MODEL','retrieved_passage_ids':[]})
    model = {**shared,'system_type':'RAG','retrieved_passage_ids':['p1'],'cited_passage_ids':['p1']}
    assert adapter.validate_python(model).retrieved_passage_ids == ['p1']
    agent = {**shared,'system_type':'AGENT','run_id':'run-1',
             'steps':[{'step_id':'a','tool_name':'local-read','status':'error'},
                      {'step_id':'b','parent_id':'a','tool_name':'write','status':'denied'}]}
    assert adapter.validate_python(agent).steps[-1].status == 'denied'
    with pytest.raises(ValidationError, match='parents must occur earlier'):
        adapter.validate_python({**agent,'steps':agent['steps'][::-1]})
    with pytest.raises(ValidationError, match='Extra inputs'):
        adapter.validate_python({**agent, 'steps':[{**agent['steps'][0], 'inputs':{'secret':'bad'}}]})
    project = {'name':'evaluation','system_type':'MODEL','adapter':'chat_completions',
               'baseline':identity,'candidate':identity,'task_ids':['one'],'max_calls':2,'max_seconds':10}
    assert EvaluationProject.model_validate(project).require_human_review
    with pytest.raises(ValidationError, match='does not support'):
        EvaluationProject.model_validate({**project,'system_type':'AGENT'})
