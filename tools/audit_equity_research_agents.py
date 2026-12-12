"""Read-only smoke check for Copilot's existing deterministic bull and bear paths."""
import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from examples.equity_copilot.bridge import connect_copilot, load_receipt
from sourceroi.live.experiment import sha, write_once


def audit(repo,run,out):
    _,mod=connect_copilot(repo)
    from src.agents_full.bear_agent import BearAgent
    from src.agents_full.bull_agent import BullAgent
    protocol=json.loads((run/'protocol.json').read_text())
    label={t['ticker']:t['as_of'] for t in protocol['tasks'] if t['reference']}
    rows={}
    for mode in ('snapshot-remove-amzn','snapshot-add-unrelated'):
        receipt,registered,_=load_receipt(run/mode)
        index=mod.LocalIndex(run/mode/'filings.sqlite')
        started=time.perf_counter()
        observations=[]
        for ticker,cutoff in sorted(label.items()):
            cik=next(r['cik'] for r in registered.values() if r['ticker']==ticker)
            for agent in ('bull','bear'):
                impl=BullAgent(retriever=index.retrieve) if agent=='bull' else BearAgent(retriever=index.retrieve)
                call=impl.analyze_bull_case if agent=='bull' else impl.analyze_bear_case
                outcome=call(ticker,cik,as_of_date=cutoff)
                if any(c['filing_date']>cutoff or c['cik']!=str(cik).zfill(10) for c in outcome['citations']):
                    raise ValueError('Research agent scope violation')
                observations.append({'id':f'{ticker}-{agent}','outcome':outcome})
        rows[mode]={'index_sha256':receipt['index_sha256'],'rows':observations,
                    'wall_seconds':time.perf_counter()-started}
    before,after=rows.values()
    write_once(out,{'snapshots':rows,
        'changed_outcomes':[a['id'] for a,b in zip(before['rows'],after['rows'],strict=True) if a!=b],
        'application_code_sha256':{name:sha((repo/name).read_bytes()) for name in (
            'src/agents_full/bull_agent.py','src/agents_full/bear_agent.py','src/agents_full/evidence.py')},
        'generations':0,'tokens':0,'risk_model_release_bypassed':False,'release_authorized':False})


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    for field in ('copilot','run','output'):ap.add_argument(field,type=Path)
    a=ap.parse_args()
    audit(a.copilot.resolve(),a.run.resolve(),a.output.resolve())
