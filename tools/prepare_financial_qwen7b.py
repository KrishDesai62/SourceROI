"""Provision a separate native root using the existing gate and a fresh ledger."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import os

ROOT=Path(__file__).resolve().parents[1]
ORIGINAL=ROOT/'workspace/execution-resolution/native-certificate.json'
REVISION='bb5d59e06d9551d752d08b292a50eb208b07ab1f'
SHARDS={
    'qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf':'dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db',
    'qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf':'539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a',
}


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def prepare(cache,sandbox,output,basis,prior):
    original=json.loads(ORIGINAL.read_text())
    for filename,expected in SHARDS.items():
        if checksum(cache/filename)!=expected:
            raise ValueError('Downloaded model hash differs from the publisher receipt')
    for path,expected in original['files'].items():
        if checksum(Path(path))!=expected:
            raise ValueError('Original native root no longer matches its certificate')
    sandbox.mkdir(parents=True,exist_ok=False)
    shutil.copytree(ROOT/'sourceroi',sandbox/'sourceroi',ignore=shutil.ignore_patterns('__pycache__'))
    cert_path=sandbox/'workspace/execution-resolution/native-certificate.json'
    cert_path.parent.mkdir(parents=True)
    files={k:v for k,v in original['files'].items() if k!=original['model']}
    files.update({str(cache/name):value for name,value in SHARDS.items()})
    for file in ('native/accounting.h','native_accounting.py','experiment.py','experiment_worker.py','native_gate.py'):
        here=sandbox/'sourceroi/live'/file
        if checksum(here)!=original['files'][str(ROOT/'sourceroi/live'/file)]:
            raise ValueError('Isolated gate differs from certified implementation')
        files[str(here)]=checksum(here)
    receipt={'kind':original['kind'],'protocol_gate':'VERIFIED','native_smoke':'PENDING',
             'model':str(cache/next(iter(SHARDS))),'binary':original['binary'],'files':files,
             'publisher':'Qwen/Qwen2.5-7B-Instruct-GGUF','revision':REVISION,
             'quantization':'Q4_K_M split GGUF','context_length':4096,
             'base_certificate_sha256':checksum(ORIGINAL),'release_authorized':False}
    with cert_path.open('x') as stream:json.dump(receipt,stream,indent=2)
    env={**os.environ,'PYTHONPATH':str(sandbox),'PYTHONDONTWRITEBYTECODE':'1'}
    return subprocess.call([sys.executable,str(ROOT/'tools/compare_financial_qwen7b.py'),str(output),str(prior),
                            '--authorization-basis',basis],env=env,cwd=sandbox)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('cache','sandbox','output','prior'):p.add_argument(name,type=Path)
    p.add_argument('--authorization-basis',required=True)
    a=p.parse_args()
    raise SystemExit(prepare(a.cache.resolve(),a.sandbox.resolve(),a.output.resolve(),
                             a.authorization_basis,a.prior.resolve()))
