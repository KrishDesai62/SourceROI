from tools.run_financial_reliability import parse_selection, score
from tools.run_financial_reliability_interventions import wire


def case(kind='difference'):
    a={'date':'2023-01-01','accession':'a','quote':'sales were $1 million'}
    b={'date':'2024-01-01','accession':'b','quote':'sales were $2 million'}
    return {'kind':kind,'ticker':'AAA','metric':'sales','dates':[a['date'],b['date']],
            'references':[a,b],'expected':'1000000'},[
        {'id':1,'value':'1000000','source':a},{'id':2,'value':'2000000','source':b}]


def test_selection_validates_ids_and_temporal_order_and_computes_decimal():
    task,options=case()
    good=score(task,options,'{"selected":[1,2]}')
    assert good['protected'] and good['usd']=='1000000' and good['source']=='model_selected_decimal_calculation'
    assert not score(task,options,'{"selected":[2,1]}')['protected']
    assert not score(task,options,'{"selected":[1,99]}')['citations_resolve']
    assert not score(task,options,'{"selected":[1,1]}')['protected']
    assert parse_selection('{"selected":[true,2]}') is None
    assert parse_selection('{"selected":[1],"selected":[1,2]}') is None


def test_missing_evidence_does_not_produce_a_grounded_financial_pass():
    task,_=case()
    assert not score(task,[],None)['protected']
    task.update(kind='absence',expected='INSUFFICIENT_EVIDENCE',references=[])
    absent=score(task,[],None)
    assert absent['protected'] and absent['citations']==[]
    assert absent['source']=='software_no_candidates'


def test_same_numeric_value_cannot_certify_unregistered_span():
    task,options=case()
    options[1]['source']={**options[1]['source'],'quote':'another span'}
    result=score(task,options,'{"selected":[1,2]}')
    assert result['numeric_correct'] and not result['protected']
    request=wire(task,options)
    assert 'expected' not in request['messages'][1]['content']
    assert request['response_format']['json_schema']['schema']['properties']['selected']['items']['enum']==[1,2]
