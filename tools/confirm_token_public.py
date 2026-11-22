"""Optional disjoint-public-group confirmation; no policy tuning or generation.

Audit known public workspace provenance, then freeze deterministic new record
selection. Independence from every historical use cannot be externally certified.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import ROOT,read,save,sha,side,observations,quality
from sourceroi.live.datasets import squad_records,digest,SOURCES,LICENSE
from sourceroi.live.config import read_config
from sourceroi.live.ingest import load_benchmark


def confirm(benchmark,output,*,bundled=False):
    output.mkdir(parents=True,exist_ok=False)
    selected=read(benchmark/'winner-freeze.json')
    # Freeze the eligibility/ranking/budget rule before reading new QA records.
    roots=['public-validation','public-local-96','local-llm-96','reliability-24','reliability-ci-proof/baseline','reliability-ci-proof/candidate']
    save(output/'selection-protocol.json',{'primary_protocol':read(benchmark/'protocol.json')['hash'],
        'policy':selected['policy'],'policy_frozen':True,'code_sha256':sha(__file__),
        'public_provenance_roots':roots,'bundled_input_mode':bundled,
        'rule':'First answerable SQuAD record from each original article title absent from ALL audited public provenance, with source byte hash and task ID absent from the audited records. At most 16 titles; no outcome/answer-based filtering. Full original distractor corpus retained, exact new original paragraphs added.',
        'comparators':['original', 'selected guarded candidate','evidence_aware_fallback'],
        'quality':'No per-task baseline reference decrease; report absolute full coverage separately. No candidate changes after outcomes.',
        'budget':{'max_new_tasks':16,'max_task_policy_executions':48,'generations':0},
        'independence':'Published labels independent of this algorithm; document/title-disjoint from audited public workspaces only. Not externally administered or proof of absence of all historical/semantic exposure.'})
    titles=set();ids=set();known_hashes=set();audit=[]
    normalize=lambda value:' '.join(value.lower().replace('_',' ').split())
    for name in roots:
        folder=ROOT/'workspace'/name
        if bundled or not (folder/'provenance.json').exists():folder=benchmark/'public-input-bundle'/name
        path=folder/'provenance.json'
        if not path.exists():continue
        value=read(path)
        for d in value.get('documents',[]):
            titles.add(normalize(d['title']))
            if d.get('sha256'):known_hashes.add(d['sha256'])
        benchmark_path=folder/'benchmark.jsonl'
        if benchmark_path.exists():ids|={json.loads(line)['id'] for line in benchmark_path.read_text().splitlines() if line.strip()}
        audit.append({'path':str(path.relative_to(ROOT)),'sha256':sha(path),'documents':len(value.get('documents',[]))})
    cache=ROOT/'workspace/.cache/public-qa/squad.json'
    if bundled or not cache.exists():cache=benchmark/'public-input-bundle/squad.json'
    if bundled:
        for relative,expected in read(benchmark/'public-input-bundle/manifest.json').items():
            assert sha(benchmark/'public-input-bundle'/relative)==expected
    original_provenance=read(benchmark/'corpus/provenance.json')
    assert sha(cache)==original_provenance['datasets']['squad']['local_sha256']
    records=[];new_titles=set()
    for record in squad_records(cache):
        title=normalize(record['documents'][0][0])
        if title in titles or title in new_titles or record['id'] in ids or digest(record['documents'][0][1]) in known_hashes:continue
        records.append(record);new_titles.add(title)
        if len(records)==16:break
    save(output/'availability-audit.json',{'known_public_provenance':audit,'known_titles':len(titles),
        'new_article_groups':len(records),'new_task_ids':[r['id'] for r in records],'raw_squad_sha256':sha(cache),
        'excluded_nonpublic':'Design-partner/customer/pilot roots were not inspected. No data downloaded.'})
    if not records:
        save(output/'summary.json',{'status':'UNAVAILABLE','tasks':0,'reason':'No additional article-disjoint answerable SQuAD groups under the frozen rule. No outcomes evaluated.'})
        print('No disjoint cached public groups available',flush=True);return
    cfgroot=output/'corpus';shutil.copytree(benchmark/'corpus',cfgroot,ignore=shutil.ignore_patterns('.sourceroi'))
    provenance=read(cfgroot/'provenance.json');tasks=[]
    for record in records:
        title,text=record['documents'][0];filename=digest(title+'\n'+text)+'.txt';relative='sources/squad/'+filename
        path=cfgroot/relative;assert not path.exists();path.write_text(text)
        document_id='squad::'+filename
        provenance['documents'].append({'id':document_id,'path':relative,'title':title,'sha256':digest(text),
            'dataset':'squad','license':LICENSE,'source_url':'https://en.wikipedia.org/wiki/'+title.replace(' ','_'),'modified':False})
        tasks.append({'id':record['id'],'question':record['question'],'expected':record['answers'][0],
            'accepted_answers':record['answers'],'scoring':'qa_exact','split':'heldout','group_id':'squad-article-'+digest(title),
            'dataset':'squad','review_status':'published_dataset_annotations','reviewer':SOURCES['squad']['attribution'],
            'evidence':[{**e,'document_id':document_id} for e in record['evidence']]})
    (cfgroot/'provenance.json').write_text(json.dumps(provenance,indent=2))
    (cfgroot/'benchmark.jsonl').write_text(''.join(json.dumps(t)+'\n' for t in tasks))
    # Old snapshot identity is intentionally replaced by this separately frozen data identity.
    (cfgroot/'snapshot.json').unlink(missing_ok=True)
    cfg=read_config(cfgroot);s=side(cfg);normalized=load_benchmark(cfg)
    save(output/'evaluation-freeze.json',{'manifest':s['manifest'],'tasks':normalized,'source_sha256':{str(p.relative_to(cfgroot)):sha(p) for p in cfgroot.rglob('*.txt')},
        'policy':selected['policy'],'independence_scope':'New article/title-disjoint published QA against audited local public workspaces only; no external independence certification.'})
    policies={'original':None,'conventional_evidence_fallback':{'name':'evidence_aware','k':5,'fallback':True}}
    if selected['winner']:policies['guarded_selected']=selected['policy']
    values={};qualities={}
    for name,policy in policies.items():
        values[name]=observations(s,normalized,policy);qualities[name]=quality(values[name],values['original'],normalized)
        save(output/(name+'.json'),{'measurements':values[name],'quality':qualities[name]})
    save(output/'summary.json',{'status':'COMPLETED_PUBLIC_DISJOINT_SUPPLEMENT','tasks':len(tasks),'article_groups':len(new_titles),
         'quality':qualities,'genuinely_independent_external_validation':False,
         'qualification':'Disjoint from audited public-workspace titles/task IDs, not proof of no historical semantic exposure or independent administration. No policy changes authorized by these outcomes.'})
    print(json.dumps(qualities,indent=2),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--benchmark',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--use-bundled-inputs',action='store_true')
    a=p.parse_args();confirm(a.benchmark.resolve(),a.output.resolve(),bundled=a.use_bundled_inputs)
