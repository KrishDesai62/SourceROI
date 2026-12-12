"""Preserve and classify all frozen financial baseline responses."""
import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sourceroi.live.experiment import reconcile,sha,write_once
from tools.analyze_equity_optimization import numeric_audit,UNIT
from sourceroi.live.component_grading import _unique_object


def read(path):
    return json.loads(path.read_text())


def audit(root,out):
    plan=read(root/'protocol.json')
    stored=read(root/'baseline/results.json')
    origin=Path(stored.get('observation_source',root/'baseline'))
    assert reconcile(origin/'runtime')==stored['audit']
    inputs=read(root/'baseline-inputs.json')
    audit=[]
    for i,(task,row) in enumerate(zip(plan['tasks'],stored['rows'],strict=True),1):
        assert task['id']==row['id']
        packet=inputs[task['id']]
        ledger=origin/'runtime/requests'
        response=read(ledger/f'{i:03}-response.json')
        choice=json.loads(response['body'])['choices'][0]
        assert choice['message']['content']==row['raw']
        assert read(ledger/f'{i:03}-request.json')==packet['wire']
        try: body=json.loads(row['raw'],object_pairs_hook=_unique_object)
        except ValueError: body={}
        if not isinstance(body,dict):body={}
        rawids=body.get('citations')
        aliases={str(i):c for i,c in enumerate(packet['citations'],1)}
        chosen=[aliases[str(x)] for x in rawids if type(x) in (str,int) and str(x) in aliases] if isinstance(rawids,list) else []
        checks={'missing_supplied_reference':row['score']['reference_retrieved'] is False,
                'reference_available_but_not_cited':row['score']['reference_retrieved'] is True and not row['score']['registered_support'],
                'invalid_or_unsupported_citation_ids':not row['score']['citation_ids_valid'],
                'nonexistent_citation_on_empty_context':not aliases and bool(rawids),
                'invalid_frozen_output_envelope':not row['score']['format_valid'],
                'incorrect_abstention_contract':task['kind']=='closed_snapshot_abstention' and not row['score']['protected_pass'],
                'explicit_unit_or_grouping_match_rejected':not row['score']['value_correct'] and numeric_audit(row['raw'],task['expected']),
                'cited_dates_omit_expected_filing':bool(chosen and {r['id'] for r in task['references']}-
                    {c['chunk_id'] for c in chosen} and not row['score']['registered_support']),
                'wrong_calculation_despite_literal_cited_operands':task['kind']=='cross_filing_subtraction'
                    and row['score']['registered_support'] and not row['score']['value_correct']}
        if checks['cited_dates_omit_expected_filing']:
            requested={r['accession'] for r in task['references']}
            checks['cited_dates_omit_expected_filing']=not requested<={c['accession_number'] for c in chosen}
        amount=body.get('usd')
        unit_omission=False
        if task['kind']!='closed_snapshot_abstention' and type(amount) in (int,str):
            m=UNIT.fullmatch(str(amount))
            if m and not m[2]:
                try:
                    v=Decimal(m[1].replace(',',''))
                    unit_omission=v!=Decimal(task['expected']) and any(
                        v*unit==Decimal(task['expected']) for unit in (10**6,10**9))
                except InvalidOperation:pass
        checks['possible_missing_million_billion_scale']=unit_omission
        checks['inexact_value_with_literal_citation']=task['kind']=='usd_amount' and row['score']['registered_support'] and not (
            row['score']['value_correct'] or checks['explicit_unit_or_grouping_match_rejected'] or unit_omission)
        audit.append({'id':task['id'],'reference':task['references'],'supplied':packet['citations'],
                      'raw':row['raw'],'frozen':row['score'],'checks':checks,
                      'native_response_sha256':sha((ledger/f'{i:03}-response.json').read_bytes()),
                      'semantic_cause':None})
    assert len(audit)==33
    write_once(out,{'rows':audit,'counts':dict(Counter(k for r in audit for k,v in r['checks'].items() if v)),
                    'counts_overlap':True,'historical_scores_unchanged':True,'independent_review':None})


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('run',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args()
    audit(a.run,a.output)
