"""Acquire licensed public QA only after policy freeze; deterministic exclusions.

No private data is sent. HTTP requests contain dataset IDs/split/offset only.
All QA JSON parsing uses the existing bounded parser operation.
"""
from collections import defaultdict
import argparse
import hashlib
import json
from pathlib import Path
import sys
from urllib.parse import urlencode,quote
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.reliable_retrieval_sprint import checked as assert_frozen
from tools.benchmark_token_optimization import ROOT,read,save,sha,side
from sourceroi.live.parser_boundary import json_data
from sourceroi.live.datasets import SOURCES,LICENSE,digest,hotpot_records
from sourceroi.live.config import read_config
from sourceroi.live.ingest import load_benchmark


def fetch(url,path):
    count=0
    with httpx.stream('GET',url,timeout=30,follow_redirects=True) as response:
        response.raise_for_status()
        if response.url.scheme!='https' or response.url.host!='datasets-server.huggingface.co':raise ValueError('Unexpected public data redirect')
        with path.open('xb') as stream:
            for data in response.iter_bytes():
                count+=len(data)
                if count>12*1024*1024:raise ValueError('Public row response exceeds existing parser input bound')
                stream.write(data)
        return {'url':url,'resolved_url':str(response.url),'bytes':count,'sha256':sha(path),
            'etag':response.headers.get('etag'),'source_version':'sha256:'+sha(path)}


def prepare(out):
    p=assert_frozen(out);winner={'policy':p['selected_policy'],'implementation_sha256':p['source_sha256']}
    target=out/'new-evaluation';target.mkdir(exist_ok=False);raw=target/'raw';raw.mkdir()
    save(target/'acquisition-protocol.json',{'parent_protocol':p['hash'],'selected_policy':winner['policy'],
       'implementation_sha256':winner['implementation_sha256'],'new_data_rule':p['new_data'],
       'selection_code_sha256':sha(__file__),'external_review':'Publisher annotations, not customer/source-owner adjudication. No generation or external spending.'})
    excluded_titles=set();excluded_hashes=set();excluded_ids=set();excluded_questions=set();exclusion_files=[]
    normalize=lambda text:' '.join(text.casefold().replace('_',' ').split())
    for relative in ['workspace/public-validation','workspace/public-local-96','workspace/local-llm-96','workspace/reliability-24',
                     'workspace/reliability-ci-proof/baseline','workspace/reliability-ci-proof/candidate',
                     'benchmarks/token-optimization/sprint-v2/public-confirmation/corpus']:
        root=ROOT/relative;path=root/'provenance.json'
        if not path.exists():continue
        value=json_data(path);exclusion_files.append({'path':str(path.relative_to(ROOT)),'sha256':sha(path)})
        for doc in value.get('documents',[]):
            excluded_titles.add(normalize(doc['title']))
            if doc.get('sha256'):excluded_hashes.add(doc['sha256'])
        benchmark=root/'benchmark.jsonl'
        if benchmark.exists():
            for line in benchmark.read_text().splitlines():
                if line.strip():excluded_ids.add(json.loads(line)['id'])
    # Exclude ALL previously cached public validation records, not only selected tasks.
    old_hotpot=ROOT/'workspace/.cache/public-qa/hotpot.json'
    for record in hotpot_records(old_hotpot):
        excluded_ids.add(record['id']);excluded_questions.add(normalize(record['question']))
        for title,text in record['documents']:excluded_titles.add(normalize(title));excluded_hashes.add(digest(text))
    old_squad=ROOT/'workspace/.cache/public-qa/squad.json';old=json_data(old_squad)
    for article in old['data']:
        excluded_titles.add(normalize(article['title']))
        for paragraph in article['paragraphs']:
            excluded_hashes.add(digest(paragraph['context']))
            excluded_ids|={'squad-'+q['id'] for q in paragraph['qas']}
            excluded_questions|={normalize(q['question']) for q in paragraph['qas']}
    # Entire previously downloaded row windows are exposed, including rejected rows.
    prior=ROOT/'benchmarks/retrieval-quality/sprint-v1/new-evaluation/raw'
    for path in sorted(prior.glob('*.json')):
        exclusion_files.append({'path':str(path.relative_to(ROOT)),'sha256':sha(path)})
        if path.name.startswith('hotpot'):
            for rec in hotpot_records(path):
                excluded_ids.add(rec['id']);excluded_questions.add(normalize(rec['question']))
                for title,text in rec['documents']:
                    excluded_titles.add(normalize(title));excluded_hashes.add(digest(text))
        else:
            for wrapper in json_data(path)['rows']:
                row=wrapper['row'];excluded_ids.add('squad-'+row['id'])
                excluded_questions.add(normalize(row['question']))
                excluded_titles.add(normalize(row['title']));excluded_hashes.add(digest(row['context']))
    for path in [ROOT/'benchmarks/retrieval-quality/sprint-v1/development-corpus/benchmark.jsonl',
                 ROOT/'benchmarks/retrieval-quality/sprint-v1/new-evaluation/corpus/benchmark.jsonl']:
        for line in path.read_text().splitlines():
            if line.strip():excluded_questions.add(normalize(json.loads(line)['question']))
    save(target/'exclusions.json',{'files':exclusion_files,'titles':sorted(excluded_titles),'document_sha256':sorted(excluded_hashes),
        'question_strings':sorted(excluded_questions),'task_ids':sorted(excluded_ids),'old_cache_sha256':{'hotpot':sha(old_hotpot),'squad':sha(old_squad)},
        'scope':'Known public workspaces, cached validation and ALL previous sprint downloaded rows. No private roots inspected.'})
    acquisition=[];paths=defaultdict(list);failures=[]
    for name in ['hotpot','squad']:
        spec=p['new_data'][name]
        for offset in spec['offsets']:
            path=raw/f'{name}-{offset}.json';url='https://datasets-server.huggingface.co/rows?'+urlencode({
                'dataset':spec['dataset'],'config':spec['config'],'split':spec['split'],'offset':offset,'length':spec['length']})
            try:
                record=fetch(url,path);json_data(path);acquisition.append({'dataset':name,'offset':offset,'path':str(path.relative_to(target)),**record});paths[name].append(path)
                print('downloaded',name,offset,record['bytes'],flush=True)
            except Exception as exc:
                failures.append({'dataset':name,'offset':offset,'url':url,'error':str(exc)})
    save(target/'download-manifest.json',{'responses':acquisition,'failures':failures,'license':LICENSE,
        'license_verified_sources':p['new_data']['license_urls'],'generation_calls':0,'external_spend_usd':0})
    chosen=[];chosen_titles=set();chosen_hashes=set();chosen_questions=set();rejected=[]
    for path in paths['hotpot']:
        for record in hotpot_records(path):
            titles={normalize(title) for title,_ in record['documents']};hashes={digest(text) for _,text in record['documents']}
            if record['id'] in excluded_ids or normalize(record['question']) in (excluded_questions|chosen_questions) or titles&(excluded_titles|chosen_titles) or hashes&(excluded_hashes|chosen_hashes):
                rejected.append({'id':record['id'],'reason':'prior_or_within_final_document_family_overlap'});continue
            record['group_id']='new-'+record['id'];record['split']='heldout';chosen.append(record);chosen_titles|=titles;chosen_hashes|=hashes;chosen_questions.add(normalize(record['question']))
            if sum(r['dataset']=='hotpot' for r in chosen)>=p['new_data']['hotpot']['max_tasks']:break
    squad_counts=defaultdict(lambda:[0,0]);accepted_squad_titles=set()
    for path in paths['squad']:
        value=json_data(path)
        for wrapper in value['rows']:
            row=wrapper['row'];title=row['title'];text=row['context'];nt=normalize(title);tid='squad-'+row['id'];answers=row['answers']['text']
            unanswerable=not answers
            if tid in excluded_ids or normalize(row['question']) in (excluded_questions|chosen_questions) or nt in excluded_titles or digest(text) in excluded_hashes:continue
            if nt in chosen_titles and nt not in accepted_squad_titles:continue
            slot=1 if unanswerable else 0;cap=1 if unanswerable else 2
            if squad_counts[nt][slot]>=cap:continue
            total=sum(r['dataset']=='squad' and bool(r.get('unanswerable'))==unanswerable for r in chosen)
            if total>=p['new_data']['squad']['max_unanswerable' if unanswerable else 'max_answerable']:continue
            refs=[]
            for start,answer in zip(row['answers']['answer_start'],answers):
                if text[start:start+len(answer)]!=answer:raise ValueError('Published answer span mismatch; no outcome filtering permitted')
                refs.append({'title':title,'start':start,'end':start+len(answer),'quote':answer})
            chosen.append({'id':tid,'question':row['question'],'answers':list(dict.fromkeys(answers)) or ['INSUFFICIENT_EVIDENCE'],
                'documents':[(title,text)],'evidence':refs,'dataset':'squad','reasoning':'unanswerable_original_paragraph' if unanswerable else 'single_document',
                'group_id':'new-squad-article-'+digest(title),'split':'heldout','unanswerable':unanswerable})
            chosen_questions.add(normalize(row['question']));squad_counts[nt][slot]+=1;accepted_squad_titles.add(nt);chosen_titles.add(nt);chosen_hashes.add(digest(text))
    save(target/'selection-audit.json',{'selected_task_ids':[r['id'] for r in chosen],
        'counts':{'hotpot':sum(r['dataset']=='hotpot' for r in chosen),'squad_answerable':sum(r['dataset']=='squad' and not r.get('unanswerable') for r in chosen),
                  'squad_unanswerable':sum(r.get('unanswerable',False) for r in chosen)},
        'selected_groups':sorted({r['group_id'] for r in chosen}),'rejected':rejected,
        'selection_uses_results_or_chunk_coverage':False,'policy_frozen_before_any_response':True})
    if not chosen:
        save(target/'status.json',{'status':'UNAVAILABLE','reason':'No eligible data after acquisition/exclusion; preserve all failures.'});raise ValueError('No new eligible public QA data; continue development-only reporting')
    corpus=target/'corpus';corpus.mkdir();documents={};tasks=[]
    for record in chosen:
        mapped={}
        for title,text in record['documents']:
            filename=digest(title+'\n'+text)+'.txt';relative='sources/'+record['dataset']+'/'+filename;path=corpus/relative
            if not path.exists():path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text)
            did=record['dataset']+'::'+filename;mapped[title]=did
            documents[did]={'id':did,'path':relative,'title':title,'sha256':digest(text),'dataset':record['dataset'],'license':LICENSE,
                'source_url':'https://en.wikipedia.org/wiki/'+quote(title.replace(' ','_')),'modified':False}
        tasks.append({'id':record['id'],'question':record['question'],'expected':record['answers'][0],
            'accepted_answers':record['answers'],'scoring':'qa_exact','split':'heldout','group_id':record['group_id'],
            'dataset':record['dataset'],'category':record['dataset']+'/'+record['reasoning'],
            'review_status':'published_dataset_annotations','reviewer':SOURCES[record['dataset']]['attribution'],
            'evidence':[{**ref,'document_id':mapped[ref['title']]} for ref in record['evidence']]})
    (corpus/'benchmark.jsonl').write_text(''.join(json.dumps(t)+'\n' for t in tasks))
    provenance={'kind':'published_external_data','version':1,'license':LICENSE,'datasets':{name:{**SOURCES[name],'url':'https://huggingface.co/datasets/'+p['new_data'][name]['dataset'],'license':LICENSE} for name in ['hotpot','squad']},'documents':list(documents.values()),
       'raw_responses':acquisition,'limitations':['New public QA after policy freeze, not customer evaluation or semantic adjudication.',
           'Unanswerable labels are relative to the original paragraph; global-corpus unsupported-answer correctness remains unmeasured.',
           'Semantic near-duplicate or historical exposure beyond audited records cannot be ruled out.']}
    (corpus/'provenance.json').write_text(json.dumps(provenance,indent=2))
    (corpus/'project.json').write_text(json.dumps({'id':'new-public-retrieval','benchmark':'benchmark.jsonl','data_provenance':'provenance.json',
        'sources':[{'id':name,'path':'sources/'+name,'authority':'Published benchmark snapshot'} for name in ['hotpot','squad'] if any(r['dataset']==name for r in chosen)],
        'model':{'name':'DISABLED','base_url':'http://127.0.0.1:1/v1','local_only':True},
        'settings':{'max_chunks':5,'chunk_chars':1100,'overlap_chars':150,'max_model_calls_per_run':1000}},indent=2))
    (corpus/'ATTRIBUTION.md').write_text('# Public QA attribution\n\n'+ '\n\n'.join(v['attribution']+' — '+v['homepage'] for v in SOURCES.values())+'\n\nLicense: '+LICENSE+'\nOriginal source text and published reference annotations retained.\n')
    cfg=read_config(corpus);pool=side(cfg);normalized=load_benchmark(cfg)
    assert not {t['id'] for t in normalized}&excluded_ids
    assert not {normalize(t['question']) for t in normalized}&excluded_questions
    assert not {normalize(d['title']) for d in documents.values()}&excluded_titles
    assert not {d['sha256'] for d in documents.values()}&excluded_hashes
    assert_frozen(out)
    save(target/'evaluation-freeze.json',{'manifest':pool['manifest'],'passage_hash':__import__('sourceroi.live.data_ci',fromlist=['digest']).digest(pool['chunks']),
        'task_hash':__import__('sourceroi.live.data_ci',fromlist=['digest']).digest(normalized),'tasks':normalized,'documents':len(documents),'passages':len(pool['chunks']),
        'policy':winner['policy'],'source_code_sha256':winner['implementation_sha256'],'questions_published_independently':True,
        'frozen_before_evaluation':True,'external_semantic_adjudication':False})
    print(json.dumps({'new_tasks':len(normalized),'annotated':sum(bool(t['evidence']) for t in normalized),'documents':len(documents),'passages':len(pool['chunks'])}),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args();out=args.output.resolve()
    try:prepare(out)
    except Exception:
        import traceback,time
        if out.exists():
            with (out/f'new-data-failure-{time.time_ns()}.txt').open('x') as f:traceback.print_exc(file=f)
        raise
