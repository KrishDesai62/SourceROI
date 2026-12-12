"""Actual lexical re-evaluation after an authentic filing removal and restoration."""
import argparse
import json
from pathlib import Path
import sys
import time
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from examples.equity_copilot.bridge import connect_copilot
from sourceroi.live.data_ci import digest
from sourceroi.live.experiment import Experiment,reconcile,sha,write_once
from sourceroi.live.native_gate import CERTIFICATE
from tools.run_financial_reliability import SYSTEM,MODEL,atoms,score


def read(path):
    return json.loads(path.read_text())


def create_inputs(index,tasks):
    result={}
    for task in tasks:
        options,hits=[],[]
        for dt in task['dates']:
            seen=set()
            for hit in index.retrieve(task['metric'],ticker=task['ticker'],date_range=(dt,dt),k=20):
                row=hit['metadata']
                if row['ticker']!=task['ticker'] or row['filing_date']!=dt:
                    raise ValueError('Exhaustive retrieval outside task scope')
                hits.append(row['chunk_id'])
                for metric,value,ref in atoms(row):
                    if metric==task['metric'] and value not in seen:
                        seen.add(value)
                        options.append({'id':len(options)+1,'value':value,'source':ref})
        if not all(any(o['source']['date']==dt for o in options) for dt in task['dates']):
            options=[]
        result[task['id']]={'options':options,'retrieved_chunk_ids':hits}
    return result


def wire(task,options):
    prompt={'issuer':task['ticker'],'metric':task['metric'],'dates':task['dates'],'options':options}
    schema={'type':'object','properties':{'selected':{'type':'array','items':{'type':'integer',
        'enum':[o['id'] for o in options]},'minItems':len(task['dates']),'maxItems':len(task['dates'])}},
        'required':['selected'],'additionalProperties':False}
    return {'model':MODEL['name'],'messages':[{'role':'system','content':SYSTEM},
            {'role':'user','content':json.dumps(prompt)}],'temperature':0,'seed':1729,
            'cache_prompt':False,'max_tokens':48,
            'response_format':{'type':'json_schema','json_schema':{
                'name':'operand_selection','strict':True,'schema':schema}}}


def evaluate(out,selected,packets,basis):
    out.mkdir()
    started=time.perf_counter()
    results={}
    for task in selected:
        options=packets[task['id']]['options']
        if not options:
            results[task['id']]={'raw':None,'score':score(task,[],None)}
    pending=[t for t in selected if t['id'] not in results]
    calls=tokens=0
    for off in range(0,len(pending),8):
        batch=pending[off:off+8]
        dest=out/f'batch-{off//8:02}'
        dest.mkdir()
        auth=dest/'auth.json'
        write_once(auth,{'authorization_id':'fin-change-'+uuid.uuid4().hex,'status':'approved',
             'scope':'benchmark','authorization_basis':basis,'max_attempts':len(batch),
             'max_seconds':90,'retries':0,'external_spend_usd':0})
        with Experiment(dest/'runtime',max_calls=len(batch),max_seconds=90,
                        native_certificate=CERTIFICATE,authorization=auth) as runner:
            for task in batch:
                tid=task['id']
                options=packets[tid]['options']
                data=runner.post('http://127.0.0.1:1/v1/chat/completions',wire(task,options),25)
                item=data['choices'][0]
                raw=item['message']['content']
                result={'raw':raw,'score':score(task,options,raw if item['finish_reason']=='stop' else ''),
                        'usage':data['usage']}
                results[tid]=result
                write_once(dest/(tid+'.json'),result)
        audit=reconcile(dest/'runtime')
        if audit['status']!='RECONCILED':raise ValueError('Native audit failed')
        calls+=audit['confirmed_server_completions']
        tokens+=audit['complete_total_tokens']
    overall={'rows':results,'calls':calls,'tokens':tokens,'wall_seconds':time.perf_counter()-started}
    write_once(out/'results.json',overall)
    return overall


def run(repo,base,out,basis,unrelated=False):
    start=time.perf_counter()
    old_plan=read(base/'protocol.json')
    tasks=old_plan['cohorts']['heldout']
    baseline=read(base/'heldout/results.json')
    prev={p['task']['id']:p for p in read(base/'heldout/prepared.json')}
    kinds=[t for t in tasks if t['kind']!='absence']
    assert sum(baseline[t['id']]['score']['numeric_correct'] for t in kinds)/len(kinds)>=.8
    assert sum(r['score']['structured'] for r in baseline.values())/len(tasks)>=.9
    assert sum(r['score']['citations_resolve'] for r in baseline.values())/len(tasks)>=.95
    assert sum(r['score']['protected'] for r in baseline.values())/len(tasks)>=.7
    assert all(baseline[t['id']]['score']['abstention_correct'] for t in tasks if t['kind']=='absence')
    chosen=next(t for t in kinds if t['kind']=='amount' and baseline[t['id']]['score']['protected'])
    accession=chosen['references'][0]['accession']
    canary=next(t['id'] for t in kinds if t['ticker']!=chosen['ticker'] and baseline[t['id']]['score']['protected'])
    source=repo/'data/processed/research/retrieval_chunks.jsonl'
    payload=source.read_bytes()
    if sha(payload)!=old_plan['source_sha256']:
        raise ValueError('SEC source changed after the approved local benchmark')
    rows=[json.loads(line) for line in payload.splitlines()]
    issuer=chosen['ticker']
    if unrelated:
        issuers={t['ticker'] for t in tasks}
        filing=next(r for r in rows if r['ticker'] not in issuers)
        accession,issuer=filing['accession_number'],filing['ticker']
    removed={r['chunk_id'] for r in rows if r['accession_number']==accession}
    certsha=sha(CERTIFICATE.read_bytes())
    assert read(base/'runtime-identity.json')['certificate_sha256']==certsha
    _,indexmod=connect_copilot(repo)
    out.mkdir(parents=True,exist_ok=False)
    write_once(out/'protocol.json',{'base_protocol':old_plan['id'],'accession':accession,
        'ticker':issuer,'protected_reference_task':None if unrelated else chosen['id'],'unchanged_native_canary':canary,
        'stages':['remove_filing','restore_filing'],'shared_dependency':'FTS5 corpus-wide ranking',
        'selection':'complete request/evidence equality, pinned runtime; reevaluate unchanged canary',
        'certificate_sha256':certsha,'release_authorized':False})
    summary={}
    prior_scores=baseline
    prior=prev
    for stage in ('remove_filing','restore_filing'):
        started=time.perf_counter()
        work=out/stage
        work.mkdir()
        chosen_rows=[r for r in rows if stage=='restore_filing' or r['chunk_id'] not in removed]
        content=work/'rows.jsonl'
        with content.open('x') as f:
            for row in chosen_rows:f.write(json.dumps(row)+'\n')
        index=work/'filings.sqlite'
        indexmod.build_index(content,index)
        setup=time.perf_counter()-started
        started=time.perf_counter()
        packets=create_inputs(indexmod.LocalIndex(index),tasks)
        keys=lambda p: digest({'options':p['options'],'runtime':certsha})
        selected={t['id'] for t in tasks if keys(packets[t['id']])!=keys(prior[t['id']])}
        selected.add(canary)
        direct={t['id'] for t in tasks if t['ticker']==issuer}|{canary}
        historic={t['id'] for t in tasks if not prior[t['id']]['options']
                  or removed.intersection(prior[t['id']]['retrieved_chunk_ids'])}|{canary}
        probe=time.perf_counter()-started
        write_once(work/'selection.json',{'input_hash':sorted(selected),'issuer_only':sorted(direct),
                                         'historical':sorted(historic),'packets':packets})
        exhaustive=evaluate(work/'exhaustive',tasks,packets,basis)
        targeted=evaluate(work/'targeted',[t for t in tasks if t['id'] in selected],packets,basis)
        actual=exhaustive['rows']
        losses={tid for tid,row in actual.items() if prior_scores[tid]['score']['protected'] and not row['score']['protected']}
        gains={tid for tid,row in actual.items() if not prior_scores[tid]['score']['protected'] and row['score']['protected']}
        reused={**prior_scores,**targeted['rows']}
        disagree=[tid for tid,row in actual.items() if any(row[k]!=reused[tid][k] for k in ('score','raw'))]
        mapping={'exhaustive':set(actual),'issuer_only':direct,'historical':historic,
                 'equivalent_index_conservative':set(actual),'complete_input_hash':selected,'source_roi_preflight':selected}
        summary[stage]={'losses':sorted(losses),'gains':sorted(gains),'reuse_disagreements':disagree,
                        'setup_seconds':setup,'probe_seconds':probe,
                        'protected_passes':sum(r['score']['protected'] for r in actual.values()),
                        'strategy':{name:{'selected':len(ids),'detected':sorted(ids&losses),
                                           'missed':sorted(losses-ids)} for name,ids in mapping.items()},
                        'exhaustive':{k:exhaustive[k] for k in ('calls','tokens','wall_seconds')},
                        'targeted':{k:targeted[k] for k in ('calls','tokens','wall_seconds')}}
        prior,prior_scores=packets,actual
        print(stage,len(losses),len(gains),flush=True)
    write_once(out/'summary.json',{'stages':summary,'wall_seconds':time.perf_counter()-start,
                                  'external_spend_usd':0,'release_authorized':False})


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('copilot','baseline','output'):p.add_argument(k,type=Path)
    p.add_argument('--authorization-basis',required=True)
    p.add_argument('--unrelated',action='store_true')
    a=p.parse_args();run(a.copilot.resolve(),a.baseline.resolve(),a.output.resolve(),a.authorization_basis,a.unrelated)
