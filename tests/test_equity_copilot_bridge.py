"""Tests use Copilot's actual offline QA module when its local checkout is present."""
from pathlib import Path
import json

import pytest

from examples.equity_copilot.bridge import connect_copilot, create_bridge, load_receipt
from sourceroi.live.config import read_config
from tools.benchmark_equity_copilot import snapshot
from tools.replay_equity_retrieval_preflight import ordered_payload_digest


def test_ordered_candidate_receipt_does_not_treat_bm25_score_as_answer_input():
    rows=[{'metadata':{'chunk_id':'one','text':'old'},'lexical_rank':-3},
          {'metadata':{'chunk_id':'two','text':'second'},'lexical_rank':-2}]
    assert ordered_payload_digest(rows)==ordered_payload_digest([{**r,'lexical_rank':-6} for r in rows])
    assert ordered_payload_digest(rows)!=ordered_payload_digest(list(reversed(rows)))
    assert ordered_payload_digest(rows)!=ordered_payload_digest(
        [{**rows[0],'metadata':{**rows[0]['metadata'],'text':'new'}},rows[1]])


def test_actual_copilot_callback_keeps_ticker_date_and_index_bound(tmp_path):
    repo=Path(__file__).resolve().parents[2]/'equity-research-copilot'
    if not (repo/'src/agents/qa_agent.py').is_file():
        pytest.skip('Local Equity Research Copilot checkout is required')
    origin=repo/'data/processed/research/retrieval_chunks.jsonl'
    if not origin.is_file():
        pytest.skip('Local Copilot research snapshot is required')
    candidates=[json.loads(line) for line in origin.read_text().splitlines()]
    old=next(row for row in candidates if row['ticker']=='AAPL' and row['filing_date']=='2024-11-01'
             and row['section']=='risk_factors')
    late=next(row for row in candidates if row['ticker']=='AAPL' and row['filing_date']=='2025-10-31'
              and row['section']=='risk_factors')
    foreign=next(row for row in candidates if row['ticker']=='AMZN' and row['section']=='risk_factors')
    _,module=connect_copilot(repo)
    root=tmp_path/'frozen'
    identity={'model':'extractive','prompt':'none','retrieval':'fts'}
    snapshot(root,[old,late,foreign],module,identity)
    callback,trace=create_bridge(repo,root,{'old':{'ticker':'AAPL','as_of':'2024-11-01'},
                                         'empty':{'ticker':'AAPL','as_of':'2024-10-31'}})
    result=callback(read_config(root),[{'id':key,'question':'What risk factors are disclosed?'}
                                      for key in ('old','empty')])
    assert trace['old']['retrieved'] and {r['native_id'] for r in trace['old']['retrieved']}=={old['chunk_id']}
    assert result['tasks'][0]['citations'] and result['tasks'][0]['prompt_tokens'] is None
    assert trace['empty']['status']=='unavailable' and not result['tasks'][1]['citations']
    with (root/'filings.sqlite').open('ab') as file:
        file.write(b'cipher')
    with pytest.raises(ValueError,match='frozen receipt'):
        load_receipt(root)
