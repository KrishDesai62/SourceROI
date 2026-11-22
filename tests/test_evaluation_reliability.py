from copy import deepcopy

import pytest

from sourceroi.live.component_grading import assess
from sourceroi.live.document_cases import generate, review, export
from sourceroi.live.config import read_config
from sourceroi.live.request_parity import validate_request
from test_document_cases import project


TASK = {'expected':'yes | no','components':{'first':'yes','second':'no'},
        'evidence':[{'document_id':'a','quote':'yes'},{'document_id':'b','quote':'no'}]}
CONTEXT = [{'id':'a#1','title':'A','document_id':'a','text':'yes'},
           {'id':'b#1','title':'B','document_id':'b','text':'no'}]


def test_format_content_and_citations_are_independent():
    score = assess(TASK,'{"fields":{"first":"yes","second":"no"},"citations":[1,2]}',
                   retrieved=CONTEXT,aliases={'1':'a#1','2':'b#1'})
    assert score['content_correct'] and not score['format_valid']
    assert score['citation_ids_valid'] and not score['citation_schema_valid']
    assert score['cited_quote_hits']==[True,True] and score['semantic_grounding'] is None
    invalid = assess(TASK,'{"fields":{"first":"yes"},"citations":["a#1",true]}',retrieved=CONTEXT)
    assert not invalid['citation_ids_valid'] and not invalid['content_correct']
    assert invalid['fields']['second']['status']=='missing'


def test_duplicate_and_nonfinite_values_are_rejected_and_legacy_spacing_is_separate():
    for output in ('{"fields":{"first":"yes","first":"no","second":"no"}}',
                   '{"fields":{"first":NaN,"second":"no"}}',
                   '{"fields":{"first":1e400,"second":"no"}}'):
        assert not assess(TASK,output)['format_valid']
    assert assess(TASK,'{"answer":"yes|no"}',historical=True)['content_correct']
    assert not assess(TASK,'{"answer":"no|yes"}',historical=True)['content_correct']
    assert assess(TASK,'{"answer":"no"}',historical=True)['fields']['second']['status']=='correct'


def test_frozen_wire_controls_and_source_ids():
    model = {'name':'qwen','temperature':0,'seed':1729,'max_output_tokens':96,'compact_source_ids':False}
    request = {'model':'qwen','temperature':0,'seed':1729,'cache_prompt':False,'max_tokens':96,
               'response_format':{'type':'json_object'},
               'messages':[{'content':'EVIDENCE:\n[SOURCE_ID: a#1] [A]\nyes\n\nQUESTION:\nQ'}]}
    validate_request(model,request,context=CONTEXT[:1],envelope='json_object')
    with pytest.raises(ValueError,match='citation identifiers'):
        validate_request({**model,'compact_source_ids':True},request,context=CONTEXT[:1])
    with pytest.raises(ValueError,match='decoding'):
        validate_request(model,{**request,'seed':1},context=CONTEXT[:1])
    with pytest.raises(ValueError,match='response format'):
        validate_request(model,{**request,'response_format':{}},envelope='json_object')


def test_catalogue_requires_unique_explicit_join(project):
    (project/'src/lookup.csv').write_text('lookup_key,next_key\nfirst,key1\nsecond,key2\n')
    values = project/'src/values.csv'
    values.write_text('next_key,lookup_value\nkey1,Alpha\nkey2,Beta\n')
    cfg = read_config(project)
    batch = generate(cfg,advanced=True)
    joins = [case for case in batch['cases'] if case['category']=='dependent_catalog_lookup']
    assert len(joins)==2 and joins[0]['components']=={'next_key':'key1','lookup_value':'Alpha'}
    approved = review(cfg,batch,joins[0]['id'],decision='approve',reviewer='fixture',rationale='Two rows verified')
    assert export(cfg,approved)[0]['components']==joins[0]['components']
    values.write_text('next_key,lookup_value\nkey1,Alpha\nkey1,Gamma\n')
    assert not any(c['category']=='dependent_catalog_lookup' for c in generate(cfg,advanced=True)['cases'])
