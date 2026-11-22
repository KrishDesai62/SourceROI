"""Separate local persistence/serialization control, never a release action."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import read,save,sha
from sourceroi.live import db


def profile(benchmark):
    out=benchmark/'persistence-control';out.mkdir(exist_ok=False)
    report=read(benchmark/'decisions/new-public/result.json')
    save(out/'protocol.json',{'code_sha256':sha(__file__),'report_sha256':sha(benchmark/'decisions/new-public/result.json'),
        'rule':'Three fresh local SQLite stores, exact existing non-authorizing report. Measure JSON serialization separately, then save_decision including schema/insert/commit/readback. No actor identity, approval or generation authority.',
        'not_end_to_end':'This is persistence component cost, not complete application or isolated SQL-kernel time.'})
    records=[]
    for i in range(3):
        folder=out/str(i);folder.mkdir();cfg={'_root':str(folder)}
        started=time.perf_counter();body=json.dumps(report,ensure_ascii=False);serialization=1000*(time.perf_counter()-started)
        started=time.perf_counter();saved=db.save_decision(cfg,deepcopy(report));elapsed=1000*(time.perf_counter()-started)
        assert saved==report and saved['release_authorized'] is False
        records.append({'repeat':i,'json_characters':len(body),'json_serialization_ms':serialization,
            'save_including_schema_commit_readback_ms':elapsed,'sqlite_bytes':db.db_path(cfg).stat().st_size})
    save(out/'results.json',records);print(json.dumps(records,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--benchmark',type=Path,required=True);profile(parser.parse_args().benchmark.resolve())
