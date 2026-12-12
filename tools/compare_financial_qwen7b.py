"""Run frozen requests in a hash-bound local native installation."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
import uuid

from sourceroi.live.experiment import Experiment,reconcile,sha,write_once
from sourceroi.live.native_gate import CERTIFICATE
from run_equity_financial_llm import grading

ROOT=Path(__file__).resolve().parents[1]
LEASE=ROOT/'workspace/.local-llm/experiment.lock'


def session(out,items,basis,smoke=False):
    out.mkdir()
    auth=out/'authorization.json'
    write_once(auth,{'authorization_id':'existing-two-call-accounting-smoke' if smoke else 'qwen7b-'+uuid.uuid4().hex,
        'status':'approved','authorization_basis':basis,'scope':'accounting_smoke' if smoke else 'benchmark',
        'max_attempts':len(items),'max_seconds':30 if smoke else 90,'retries':0,'external_spend_usd':0})
    rows=[]
    started=time.perf_counter()
    with Experiment(out/'runtime',max_calls=len(items),max_seconds=30 if smoke else 90,
                    native_certificate=CERTIFICATE,authorization=auth,lease_path=LEASE) as runner:
        for item,wire in items:
            response=runner.post('http://127.0.0.1:1/v1/chat/completions',wire,30)
            choice=response['choices'][0]
            pid=json.loads((out/'runtime/runtime-start.json').read_text())['runtime_pid']
            rss=subprocess.run(['/bin/ps','-p',str(pid),'-o','rss='],capture_output=True,text=True,timeout=2)
            value=rss.stdout.strip()
            row={'id':item,'raw':choice['message']['content'],'finish_reason':choice['finish_reason'],
                 'usage':response['usage'],'reported_model':response.get('model'),
                 'rss_kib':int(value) if value.isdigit() else None}
            write_once(out/(item+'.json'),row)
            rows.append(row)
    audit=reconcile(out/'runtime')
    if audit['status']!='RECONCILED':raise ValueError('Isolated native session failed reconciliation')
    write_once(out/'results.json',{'audit':audit,'rows':rows,'wall_seconds':time.perf_counter()-started})
    return rows


def run(output,prior,basis,control=False):
    isolated=CERTIFICATE.is_relative_to(ROOT/'workspace/.local-llm/qwen7b')
    if control==isolated:
        raise ValueError('Use the original installation for the control and the isolated installation for 7B')
    output.mkdir(parents=True,exist_ok=False)
    cert=json.loads(CERTIFICATE.read_text())
    if isolated:
        write_once(output/'certificate-before-smoke.json',cert)
        wire={'model':'local','messages':[{'role':'user','content':'Return the one-word answer YES.'}],
              'temperature':0,'seed':1729,'cache_prompt':False,'max_tokens':8}
        session(output/'smoke',[('smoke',wire)],basis,True)
        cert['native_smoke']='RECONCILED'
        cert['smoke_receipt_sha256']=sha((output/'smoke/results.json').read_bytes())
        CERTIFICATE.write_text(json.dumps(cert,indent=2))
    write_once(output/'certified.json',cert)
    plan=json.loads((prior/'protocol.json').read_text())
    stored=json.loads((prior/'baseline/results.json').read_text())
    inputs=json.loads((prior/'baseline-inputs.json').read_text())
    original=Path(stored['observation_source']) if 'observation_source' in stored else prior/'baseline'
    if reconcile(original/'runtime')!=stored['audit']:
        raise ValueError('Original 1.5B baseline differs from native recordings')
    for i,t in enumerate(plan['tasks'],1):
        expected=json.loads((original/'runtime/requests'/f'{i:03}-request.json').read_text())
        if expected!=inputs[t['id']]['wire']:
            raise ValueError('Comparison wire differs from original benchmark')
    rows={}
    for offset in range(0,len(plan['tasks']),3):
        subset=plan['tasks'][offset:offset+3]
        batch=session(output/f'batch-{offset//3:02}',[(t['id'],inputs[t['id']]['wire']) for t in subset],basis)
        for task,row in zip(subset,batch,strict=True):
            rows[task['id']]={**row,'score':grading(task,row['raw'],inputs[task['id']]['citations'],row['finish_reason'])}
        print('1.5B' if control else '7B',len(rows),flush=True)
    repeat=session(output/'repeat',[(t['id'],inputs[t['id']]['wire']) for t in plan['tasks'][:3]],basis)
    write_once(output/'comparison.json',{'original':stored['rows'],'run':rows,'repeat_count':len(repeat),
        'repeat_identical':sum(row['raw']==rows[row['id']]['raw'] for row in repeat),
        'release_authorized':False,'external_spend_usd':0})


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('output',type=Path);ap.add_argument('prior',type=Path)
    ap.add_argument('--authorization-basis',required=True)
    ap.add_argument('--control',action='store_true')
    args=ap.parse_args();run(args.output.resolve(),args.prior.resolve(),args.authorization_basis,args.control)
