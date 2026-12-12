"""Replay equal-information selectors and audit numeric representations separately."""
import argparse
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from examples.equity_copilot.bridge import load_receipt, registered_id
from sourceroi.live.component_grading import _unique_object
from sourceroi.live.experiment import reconcile, sha, write_once

UNIT=re.compile(r'^(?:USD\s+)?\$?(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?:\s+(million|billion))?$',re.I)


def read(path):
    return json.loads(path.read_text())


def numeric_audit(raw,expected):
    try:
        payload=json.loads(raw,object_pairs_hook=_unique_object)
    except ValueError:
        return False
    raw=payload.get('usd') if isinstance(payload,dict) else None
    if type(raw) not in (int,str):return False
    if raw=='INSUFFICIENT_EVIDENCE':return raw==expected
    hit=UNIT.fullmatch(str(raw).strip())
    if hit is None or expected=='INSUFFICIENT_EVIDENCE':return False
    units={'million':10**6,'billion':10**9,None:1}
    return Decimal(hit[1].replace(',',''))*units[hit[2].lower() if hit[2] else None]==Decimal(expected)


def analyze(finance, prior, out):
    summary=read(finance/'summary.json')
    protocol=read(finance/'protocol.json')
    tasks={t['id']:t for t in protocol['tasks']}
    ticker={'add-apple':'AAPL','remove-amazon':'AMZN','add-target':'TGT'}
    buckets={}
    audited=Counter()
    runtime_digests=set()
    for p in sorted(finance.glob('*/results.json')):
        report=read(p)
        stage_root=Path(report.get('observation_source',p.parent))
        roots=[stage_root/name for name in report['segments']] if 'segments' in report else [stage_root]
        native_rows=[]
        for root in roots:
            observed=read(root/'results.json')
            native=reconcile(root/'runtime')
            if native!=observed['audit'] or native['status']!='RECONCILED':
                raise ValueError('Native results changed')
            cap=read(root/'runtime/manifest.json')['native_certificate']
            runtime_digests.add(tuple(sorted(cap['files'].items())))
            audited.update({k:observed[k] for k in ('generations','input_tokens','output_tokens')})
            for i,row in enumerate(observed['rows'],1):
                capture=read(root/'runtime/requests'/f'{i:03}-response.json')
                message=json.loads(capture['body'])['choices'][0]['message']['content']
                if row['raw']!=message:
                    raise ValueError('Scored output differs from the native response')
            native_rows.extend(observed['rows'])
        if native_rows!=report['rows']:
            raise ValueError('Stage aggregate differs from native segment artifacts')
    if len(runtime_digests)!=1:
        raise ValueError('Native runtime versions differ across the comparison')
    old_input=None
    original_snapshots={'add-apple':('baseline','snapshot-add-aapl'),
         'remove-amazon':('snapshot-add-aapl','snapshot-remove-amzn'),
         'add-target':('snapshot-remove-amzn','snapshot-add-unrelated')}
    for key,_,_ in protocol['stages']:
        result=summary['stages'][key]
        observations=read(finance/key/'results.json')['rows']
        choices={r['id']:r for r in observations}
        included=set(tasks)
        inputs=read(finance/(key+'-inputs.json'))
        if key in ticker:
            direct={tid for tid,item in tasks.items() if item['ticker']==ticker[key]}
            before,after=original_snapshots[key]
            old=read(prior/before/'receipt.json')['registered_manifest']
            new=read(prior/after/'receipt.json')['registered_manifest']
            # Relevant old citations are discovered through native row ID membership.
            _,old_rows,_=load_receipt(prior/before)
            modified={cid for cid,row in old_rows.items() if old.get(registered_id(row))!=new.get(registered_id(row))}
            historical={tid for tid,item in old_input.items() if
                        not item['citations'] or any(c['chunk_id'] in modified for c in item['citations'])}
        else:
            direct=historical=included
        hashed={tid for tid,new in inputs.items() if old_input is None or old_input[tid]['key']!=new['key']}
        assert hashed==set(result['selected'])
        method={'exhaustive':included,'issuer_only':direct,'citation_history':historical,
                'dependency_index_with_shared_fallback':included,'plain_complete_hash':hashed,
                'source_roi_preflight':hashed}
        loss=set(result['losses'])
        tables={}
        for name,selected in method.items():
            tables[name]={'tasks':len(selected),'detected':len(loss&selected),'missed':sorted(loss-selected),
                          'replay_tokens':sum(choices[tid]['usage']['total_tokens'] for tid in selected)}
        audit=[row['id'] for row in observations if not row['score']['value_correct']
               and numeric_audit(row['raw'],tasks[row['id']]['expected'])]
        counts=Counter()
        for row in observations:
            t=tasks[row['id']]
            rating=row['score']
            if t['kind']=='closed_snapshot_abstention':
                counts['abstention_value_matches']+=int(rating['value_correct'])
                counts['valid_abstentions']+=int(rating['protected_pass'])
            else:
                counts['amount_and_calculation_count']+=1
                counts['amount_and_calculation_frozen_correct']+=int(rating['value_correct'])
                counts['amount_and_calculation_posthoc_correct']+=int(numeric_audit(row['raw'],t['expected']))
                counts['supplied_all_registered_refs']+=int(rating['reference_retrieved'])
                counts['cited_all_registered_refs']+=int(rating['registered_support'])
        buckets[key]={'strategies':tables,'numeric_representation_only_differences':audit,
                      'quality_counts':dict(counts),
                      'artifact_sha256':sha((finance/key/'results.json').read_bytes())}
        old_input=inputs
    write_once(out,{'native_total':dict(audited),'per_stage':buckets,
                    'raw_artifacts_and_frozen_scoring_preserved':True,
                    'external_spend_usd':0,'release_authorized':False})


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ('finance','prior','output'):ap.add_argument(k,type=Path)
    a=ap.parse_args()
    analyze(a.finance,a.prior,a.output)
