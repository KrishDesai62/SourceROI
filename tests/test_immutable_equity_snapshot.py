"""Negative tests for the pinned SQLite callback and reuse identity."""
import sqlite3

import pytest

from sourceroi.live.experiment import sha
from sourceroi.live.immutable_snapshot import ImmutableSnapshot
from sourceroi.live.retrieval_receipts import deterministic_input_key, ranking_receipt


def test_registration_rejects_wrong_hash(monkeypatch):
    monkeypatch.setattr('sourceroi.live.immutable_snapshot.scan_sources',
                        lambda cfg: pytest.fail('Invalid bytes must precede parser'))
    with pytest.raises(ValueError,match='Index bytes'):
        ImmutableSnapshot({},b'other','wrong',{})


def test_pinned_bytes_outlive_path_replacement_and_scope(monkeypatch,tmp_path):
    path=tmp_path/'filings.sqlite'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE demo(message)')
        db.execute("INSERT INTO demo VALUES ('registered')")
    monkeypatch.setattr('sourceroi.live.immutable_snapshot.scan_sources',lambda cfg: ([],[]))
    cfg={'_root':str(tmp_path)}
    raw=path.read_bytes()
    snapshot=ImmutableSnapshot(cfg,raw,sha(raw),{})
    class Application:
        def lookup(self,*,suffix='?mode=ro'):
            with sqlite3.connect(path.as_uri()+suffix,uri=True) as connection:
                return connection.execute('SELECT message FROM demo').fetchone()[0]
    with pytest.raises(ValueError,match='outside the registered workspace'):
        snapshot.bind_read_method(Application().lookup,tmp_path.parent/'other.sqlite')
    sealed=snapshot.bind_read_method(Application().lookup,path)
    path.write_bytes(b'replaced')
    assert sealed()=='registered'
    with pytest.raises(ValueError,match='Unexpected SQLite open'):
        sealed(suffix='')
    with pytest.raises(ValueError,match='different configuration/workspace'):
        snapshot.registry({'_root':str(tmp_path/'other')})
    with pytest.raises(sqlite3.OperationalError,match='readonly'):
        snapshot._connection.execute('DELETE FROM demo')
    snapshot.close()
    with pytest.raises(ValueError,match='closed'):
        snapshot.registry(cfg)


def test_reuse_identity_includes_order_prompt_runtime_and_tool_responses():
    wire={'model':'local','temperature':0,'seed':1729,'cache_prompt':False,'messages':['p']}
    args={'wire':wire,'ordered_evidence':['a','b'],'runtime_sha256':'a'*64,'model_sha256':'b'*64}
    before=deterministic_input_key(**args)
    assert before!=deterministic_input_key(**{**args,'ordered_evidence':['b','a']})
    assert before!=deterministic_input_key(**{**args,'runtime_sha256':'c'*64})
    assert before!=deterministic_input_key(**args,tool_responses=['x'])
    assert before!=deterministic_input_key(**{**args,'wire':{**wire,'messages':['new prompt']}})
    with pytest.raises(ValueError,match='pinned deterministic'):
        deterministic_input_key(**{**args,'wire':{**wire,'temperature':.2}})


def test_global_statistics_are_part_of_receipt_even_for_ticker_filtered_query():
    settings={'membership':['doc-a'],'index_sha256':'index','schema':{'tokenizer':'unicode61'},
              'statistics_sha256':'first','filters':['ticker'],'reranker_sha256':'code'}
    before=ranking_receipt(**settings)
    after=ranking_receipt(**{**settings,'statistics_sha256':'second'})
    assert before['id']!=after['id'] and after['dependency_scope']=='corpus_wide'


def test_optimized_copilot_matches_pinned_baseline_after_disk_change(tmp_path):
    import json
    from pathlib import Path
    from examples.equity_copilot.bridge import connect_copilot, create_bridge, load_receipt
    from sourceroi.live.config import read_config
    from tools.benchmark_equity_copilot import snapshot

    repo=Path(__file__).resolve().parents[2]/'equity-research-copilot'
    source=repo/'data/processed/research/retrieval_chunks.jsonl'
    if not source.is_file():
        pytest.skip('Local Copilot research snapshot is required')
    with source.open() as f:
        row=next(item for line in f if (item:=json.loads(line))['ticker']=='AAPL'
                 and item['section']=='risk_factors')
    _,idx=connect_copilot(repo)
    root=tmp_path/'snap'
    snapshot(root,[row],idx,{'model':'extractive','prompt':'none','retrieval':'fts'})
    cfg=read_config(root)
    receipt,payloads,registry=load_receipt(root)
    frozen=ImmutableSnapshot(cfg,(root/'filings.sqlite').read_bytes(),receipt['index_sha256'],registry)
    context={'one':{'ticker':'AAPL','as_of':row['filing_date']}}
    task=[{'id':'one','question':'What risk factors are disclosed?'}]
    try:
        frozen.validate_payloads(payloads)
        with pytest.raises(ValueError,match='Indexed passages'):
            frozen.validate_payloads({key:{**value,'text':'altered'} for key,value in payloads.items()})
        original,_=create_bridge(repo,root,context)
        expected=original(cfg,task)['tasks'][0]
        optimized,_=create_bridge(repo,root,context,immutable=frozen)
        (root/'filings.sqlite').write_bytes(b'different file')
        actual=optimized(cfg,task)['tasks'][0]
        assert actual['answer']==expected['answer']
        assert actual['raw_response']['native_citations']==expected['raw_response']['native_citations']
        assert actual['citations']
    finally:
        frozen.close()


def test_posthoc_finance_units_do_not_guess_scale_or_accept_ambiguous_ranges():
    from tools.analyze_equity_optimization import numeric_audit

    expected='11100000000'
    assert numeric_audit('{"usd":"11.1 billion"}',expected)
    assert numeric_audit('{"usd":"11,100,000,000"}',expected)
    assert not numeric_audit('{"usd":"11.1"}',expected)
    assert not numeric_audit('{"usd":"11.1 billion to 12 billion"}',expected)
    assert not numeric_audit('{"usd":"11.1 billion","usd":"11.1 billion"}',expected)
