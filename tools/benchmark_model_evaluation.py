"""Offline fixed-fixture contract exercise and blocked real-model paired plan."""
import argparse,csv,json,shutil,sys,time,hashlib
from pathlib import Path
from copy import deepcopy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import ROOT,read,save,sha,side,observations
from tools.benchmark_knowledge_decision import workspace
from sourceroi.live.config import read_config
from sourceroi.live.data_ci import digest
from sourceroi.live.ingest import load_benchmark
from sourceroi.live import model_evaluation as me,db
from sourceroi.live.provider import run_chat,ProviderError

MODEL={'name':'fixture-chat-alpha','revision':'fixture-v1','provider':'offline-fixture','runtime':'deterministic-private-transport','adapter':'chat_completions'}


def run(out):
    out.mkdir(parents=True,exist_ok=True)
    save(out/'runner-freeze.json',{'runner_sha256':sha(__file__),'generation_authorized':False,'fixture_only':True})
    root=out/'fixture-corpus';_,_,_=workspace(root,unsupported=True)
    config=read(root/'project.json');config['model']['name']=MODEL['name'];config['settings']['max_chunks']=5
    (root/'project.json').write_text(json.dumps(config,indent=2))
    tasks=[json.loads(line) for line in (root/'benchmark.jsonl').read_text().splitlines()]
    for case in ['missing-citations','invalid-citations','truncated','unknown-usage','transport-failure','cancelled']:
        tasks.append({**deepcopy(tasks[0]),'id':case,'question':case+' fixture: What is the returns period?'})
    (root/'benchmark.jsonl').write_text(''.join(json.dumps(t)+'\n' for t in tasks))
    cfg=read_config(root);plan=me.prepare(cfg,MODEL,task_limit=10);save(out/'protocol.json',plan)
    start=time.perf_counter();pool=side(cfg);bychunk={c['id']:c for c in pool['chunks']};records=[];attempts=[]
    for arm,policy in plan['arms'].items():
        measurement=observations(pool,plan['tasks'],policy);save(out/('retrieval-'+arm+'.json'),measurement)
        assert measurement['complete'] and not measurement['errors']
        for task,m in zip(plan['tasks'],measurement['rows']):
            context=[{**bychunk[cid],'document_version':plan['manifest'][bychunk[cid]['document_id']]} for cid in m['retrieved_chunk_ids']]
            status='cancelled' if task['id']=='cancelled' else 'completed'
            def transport(url,body,timeout,*args):
                # Fixed transport: never opens a socket, starts a runtime or reads gold.
                attempts.append({'arm':arm,'task_id':task['id'],'request_sha256':digest(body),'kind':'fixture_attempt','url_was_not_contacted':True})
                if task['id']=='transport-failure':raise ProviderError('Authored transport failure; no retry')
                question=body['messages'][1]['content'].rsplit('QUESTION:',1)[-1].lower()
                answer='INSUFFICIENT_EVIDENCE' if 'lunar' in question else '30 and 365' if 'together' in question else '365' if 'warranty' in question else '30'
                citations=[c['id'] for c in context if ('returns' in c['text'].lower() and '30' in answer) or ('warranty' in c['text'].lower() and '365' in answer)]
                payload={'answer':answer,'citations':['forged'] if task['id']=='invalid-citations' else citations}
                if task['id']=='missing-citations':payload.pop('citations')
                return {'model':MODEL['name'],'choices':[{'message':{'content':json.dumps(payload)},'finish_reason':'length' if task['id']=='truncated' else 'stop'}],
                    'usage':{} if task['id']=='unknown-usage' else {'prompt_tokens':100,'completion_tokens':10,'total_tokens':110}}
            if status=='cancelled':result={'evaluation_model_identity':MODEL,'response_complete':False}
            else:
                try:result={**run_chat(task['question'],context,{**cfg,'_experiment_transport':transport}),'evaluation_model_identity':MODEL}
                except ProviderError as exc:
                    status='failed';result={'evaluation_model_identity':MODEL,'response_complete':False,'raw_response':{'fixture_error':str(exc)}}
            records.append(me.record(plan,arm,task,context,result,fixture=True,status=status))
    report=me.compare(plan,records,fixture=True);save(out/'fixture-report.json',report);save(out/'fixture-attempts.json',attempts)
    rid=db.begin(cfg,'model_evaluation_fixture',[]);db.finish(cfg,rid,report);assert db.get(cfg,rid)['report']==report
    packets=me.blinded_packets(report);private=packets.pop('private_mapping');save(out/'review-packets.json',packets)
    save(out/'review-private-mapping.json',private);(out/'review-private-mapping.json').chmod(0o600)
    # Existing callback path, a second adapter type. Explicit test stub, no gold input.
    from sourceroi.live.adapter import callback_for
    callback_identity={'model':'fixture-callback-v1','prompt':'fixed-fixture','retrieval':'source-bound-fixture'}
    callback_cfg=deepcopy(cfg);callback_cfg.setdefault('agent',{})['execution_identity']=callback_identity
    def answer_question(**request):
        question=request['question'].lower();manifest=request['knowledge_manifest']
        selected=[c['id'] for c in pool['chunks'] if ('returns' in question and 'returns' in c['text'].lower()) or ('warranty' in question and 'warranty' in c['text'].lower())]
        return {'answer':'30 and 365' if 'together' in question else '365' if 'warranty' in question else '30',
            'citations':selected,'retrieved_chunk_ids':selected,'knowledge_manifest':manifest,'knowledge_version':digest(manifest),
            'execution_identity':callback_identity,'response_complete':True,'usage':{}}
    cb=callback_for(answer_question)(callback_cfg,plan['tasks'][:3]);save(out/'callback-contract-fixture.json',{'fixture_only':True,'result':cb,'real_generations':0})
    # Verify historical metrics against saved raw observations; do not rerun old inference.
    prior=ROOT/'benchmarks/reliable-retrieval/sprint-v1';audit={}
    for method,full,tokens in [('original',69,63833),('protected5',90,63784),('title_rerank5',75,63945),('top10',90,143604)]:
        value=read(prior/f'new-public-timing/0-{method}.json');actual=[sum(r['reference_coverage']==1 for r in value['rows']),sum(r['estimated_context_tokens'] for r in value['rows'])]
        assert actual==[full,tokens];audit[method]=actual
    save(out/'retrieval-history-audit.json',audit)
    real={'name':'Qwen2.5-1.5B-Instruct','revision':'sha256:'+read(ROOT/'workspace/execution-resolution/native-certificate.json')['files'][read(ROOT/'workspace/execution-resolution/native-certificate.json')['model']],
        'provider':'local','runtime':'llama_cpp','adapter':'chat_completions'}
    # Exposed public development subset: fixed category prefixes, not chosen by outcomes.
    from sourceroi.live.data_ci import freeze
    public_root=out/'public-development';freeze(read_config(prior/'new-evaluation/corpus'),public_root)
    public_tasks=load_benchmark(read_config(public_root))
    chosen=[t for t in public_tasks if len({r['document_id'] for r in t['evidence']})>1][:4]
    chosen += [t for t in public_tasks if len({r['document_id'] for r in t['evidence']})==1][:4]
    chosen += [t for t in public_tasks if not t['evidence']][:3]
    (public_root/'benchmark.jsonl').write_text(''.join(json.dumps(t)+'\n' for t in chosen));(public_root/'snapshot.json').unlink()
    public_config=read(public_root/'project.json');public_config['model'].update(name=real['name'],revision=real['revision'],runtime='llama_cpp',temperature=0,seed=1729,max_output_tokens=192)
    (public_root/'project.json').write_text(json.dumps(public_config,indent=2));public_cfg=read_config(public_root)
    real_plan=me.prepare(public_cfg,real,task_limit=11,persist=False);save(out/'blocked-qwen-plan.json',real_plan)
    public_pool=side(public_cfg);public_rows={}
    for arm,policy in real_plan['arms'].items():
        value=observations(public_pool,real_plan['tasks'],policy);assert value['complete'] and not value['errors']
        save(out/('public-retrieval-'+arm+'.json'),value);public_rows[arm]={r['task_id']:r for r in value['rows']}
    save(out/'future-data-protocol.json',{'enabled':False,'reason':'Real model configuration is planned, not runtime-verified/authorized; no new independent questions acquired.',
        'development_sample_rule':'First four multi-document, first four single-document and first three unknown-reference tasks from exposed 113-query corpus; original corpus bytes unchanged.',
        'exposure_inputs':[{'path':str(path.relative_to(ROOT)),'sha256':sha(path)} for path in sorted((ROOT/'benchmarks').glob('**/exclusions.json')) if 'model-evaluation' not in path.parts],
        'next_selection_rule':real_plan['future_acquisition'],'model_plan':real_plan['id'],'new_independent_samples':0})

    save(out/'status.json',{'fixture_tasks':len(plan['tasks']),'fixture_arms':len(plan['arms']),'fixture_records':len(records),'fixture_transport_attempts':len(attempts),
        'callback_fixture_tasks':len(cb['tasks']),'wall_seconds':time.perf_counter()-start,'real_generations':0,'external_spend_usd':0,
        'real_model_status':'BLOCKED; prompt does not authorize inference, hard aggregate memory and independent security assessment unresolved',
        'second_real_model':'NOT_CONFIGURED; no weights downloaded','public_development_tasks':len(chosen),'public_retrieval_arms':len(public_rows),'actual_answer_accuracy':None,'real_token_savings':None,'release_authorized':False})
    columns=['model','revision','adapter','task_id','arm','measurement_kind','status','actual_exact_correct','fixture_exact_correct','reference_coverage','citation_integrity','semantic_correctness','estimated_context_tokens','actual_prompt_tokens','actual_completion_tokens','actual_total_tokens','fixture_prompt_counter','fixture_completion_counter','cost_usd','model_latency_ms','release_authorized']
    with (ROOT/'MODEL_COMPARISON_RESULTS.csv').open('w') as f:
        writer=csv.DictWriter(f,fieldnames=columns);writer.writeheader()
        for row in records:
            counts=row['usage']['fixture_counters'] or {}
            writer.writerow({'model':row['model']['name'],'revision':row['model']['revision'],'adapter':row['model']['adapter'],'task_id':row['task_id'],'arm':row['arm'],
                'measurement_kind':'offline_fixture','status':row['status'],'fixture_exact_correct':row['exact_correct'],'reference_coverage':row['reference_coverage'],'citation_integrity':row['citation_integrity'],
                'estimated_context_tokens':row['estimated_context_tokens'],'fixture_prompt_counter':counts.get('prompt'),'fixture_completion_counter':counts.get('completion'),'model_latency_ms':row['model_latency_ms'],'release_authorized':False})
        for task in real_plan['tasks']:
            for arm in real_plan['arms']:writer.writerow({'model':real['name'],'revision':real['revision'],'adapter':real['adapter'],'task_id':task['id'],'arm':arm,'measurement_kind':'blocked_real_inference','status':'BLOCKED','reference_coverage':public_rows[arm][task['id']]['reference_coverage'],'estimated_context_tokens':public_rows[arm][task['id']]['estimated_context_tokens'],'release_authorized':False})
    print(json.dumps(read(out/'status.json'),indent=2))

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);a=ap.parse_args()
    try:run(a.output.resolve())
    except Exception:
        import traceback
        with (a.output/'failure.txt').open('x') as f:traceback.print_exc(file=f)
        raise
