import pytest

from sourceroi.live import document_cases
from sourceroi.live.advanced_cases import calculate, verify
from sourceroi.live.config import read_config
from sourceroi.live.local_evaluation import read_passage
from test_document_cases import project


def test_advanced_cases_are_development_and_approval_rechecks_derivation(project):
    (project/'src'/'pair.md').write_text('First setting is enabled by default. Second setting is disabled by default.')
    (project/'src'/'numeric.csv').write_text('Period,Count\n2024,10.25\n2025,13.50\n')
    cfg = read_config(project)
    batch = document_cases.generate(cfg, advanced=True)
    assert batch['advanced']
    by_type = {case['category']: case for case in batch['cases']}
    assert {'multiple_passages','table_arithmetic'} <= by_type.keys()
    for case in by_type.values():
        assert case['split'] == 'development' and case['status'] == 'pending' and verify(case)
    arithmetic = by_type['table_arithmetic']
    assert arithmetic['expected'] == '3.25'
    pair = by_type['multiple_passages']
    assert len({a['passage_id'] for a in pair['evidence']}) == 2
    approved = document_cases.review(cfg,batch,arithmetic['id'],decision='approve',
                                     reviewer='fixture',rationale='Verified both operands')
    assert document_cases.export(cfg,approved)[0]['expected'] == '3.25'
    edited = document_cases.review(cfg,approved,arithmetic['id'],decision='edit',
                                   reviewer='fixture',expected='3.26')
    with pytest.raises(ValueError, match='recomputed'):
        document_cases.review(cfg,edited,arithmetic['id'],decision='approve',
                              reviewer='fixture',rationale='Wrong arithmetic')


def test_tool_allowlist_denies_writes_and_paths_and_fault_is_consumed_once():
    passages = {'A': {'text':'Registered example', 'id':'registered'}}
    fault = {'A'}
    request = {'tool':'read_passage','arguments':{'passage_id':'A'}}
    assert read_passage({'tool':'delete','passage_id':'A'},passages,fault)[0] == 'denied'
    assert read_passage({'tool':'read_passage','passage_id':'../../private'},passages,fault)[0] == 'denied'
    assert read_passage(request,passages,fault)[0] == 'error'
    assert read_passage(request,passages,fault) == ('completed', {'passage_id':'A','text':'Registered example'})
    assert calculate('decimal_subtraction',['0.30','0.10']) == '-0.20'
