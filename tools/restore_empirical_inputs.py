"""Restore bundled PUBLIC benchmark inputs only into missing local workspace paths."""
import argparse
import json
from pathlib import Path
import shutil
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_empirical import ROOT, sha


def restore(benchmark):
    manifest=json.loads((benchmark/'portable-input-hashes.json').read_text())
    for rel,expected in manifest.items():
        if sha(benchmark/rel)!=expected:raise ValueError('Bundled public input mismatch: '+rel)
    mapping={'corpus':'workspace/public-local-96','public-irs/accepted':'workspace/irs-e2e/accepted',
             'public-irs/candidate':'workspace/irs-e2e/candidate'}
    for source,target in mapping.items():
        destination=ROOT/target
        if destination.exists():
            print('Existing input retained:',target);continue
        shutil.copytree(benchmark/source,destination,ignore=shutil.ignore_patterns('.sourceroi'))
        print('Restored public benchmark input:',target)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--benchmark',type=Path,required=True)
    restore(p.parse_args().benchmark.resolve())
