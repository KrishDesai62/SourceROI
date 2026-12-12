"""Matched plain Copilot and SourceROI callback runs on the same frozen corpus."""
import argparse
import json
from pathlib import Path
import statistics
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from examples.equity_copilot.bridge import connect_copilot, create_bridge
from sourceroi.live.config import read_config
from sourceroi.live.experiment import sha, write_once


def measure(repo, run, output):
    protocol=json.loads((run/'protocol.json').read_text())
    if any(sha((repo/path).read_bytes())!=value for path,value in protocol['application_hashes'].items()):
        raise ValueError('Copilot code differs from the frozen benchmark')
    root=run/'baseline'
    tasks=protocol['tasks']
    answer,indices=connect_copilot(repo)
    local=indices.LocalIndex(root/'filings.sqlite')
    measurements=[]
    for i in range(3):
        result={}
        outputs={}
        for arm in ('plain','wrapped') if i%2==0 else ('wrapped','plain'):
            started=time.perf_counter()
            if arm=='plain':
                rows=[answer(t['question'],t['ticker'],as_of=t['as_of'],k=3,
                             retriever=local.retrieve) for t in tasks]
                outputs[arm]=[row['answer'] for row in rows]
                result['plain_wall_seconds']=time.perf_counter()-started
            else:
                callback,traces=create_bridge(repo,root,{t['id']:t for t in tasks})
                rows=callback(read_config(root),[{'id':t['id'],'question':t['question']} for t in tasks])
                result['wrapped_wall_seconds']=time.perf_counter()-started
                result['wrapped_application_seconds']=sum(v['application_seconds'] for v in traces.values())
                outputs[arm]=[row['actual'] for row in rows['tasks']]
        if outputs['plain']!=outputs['wrapped']:
            raise ValueError('Observed answer parity failure')
        measurements.append(result)
    write_once(output,{'tasks_per_arm':len(tasks),'passes':measurements,
                       'median_seconds':{key:statistics.median(p[key] for p in measurements)
                                         for key in measurements[0]},
                       'all_answers_byte_identical':True,'release_authorized':False})


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('copilot',type=Path)
    ap.add_argument('run',type=Path)
    ap.add_argument('output',type=Path)
    a=ap.parse_args()
    measure(a.copilot.resolve(),a.run.resolve(),a.output.resolve())
