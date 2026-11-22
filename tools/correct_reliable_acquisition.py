"""Honor the frozen global Hotpot cap before observing any retrieval outcomes."""
import json,shutil,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import ROOT,read,save,sha,side
from tools.reliable_retrieval_sprint import checked
from sourceroi.live.config import read_config
from sourceroi.live.ingest import load_benchmark
from sourceroi.live.data_ci import digest
from sourceroi.live.datasets import hotpot_records,digest as textdigest

def correct(out):
    p=checked(out);assert not (out/'new-public-timing').exists(),'Correction is permitted only before evaluation'
    target=out/'new-evaluation';archive=out/'acquisition-initial-v1';target.rename(archive);shutil.copytree(archive,target)
    initial=read(archive/'evaluation-freeze.json');tasks=initial['tasks'];cap=p['new_data']['hotpot']['max_tasks']
    keep_hotpot=[t['id'] for t in tasks if t['dataset']=='hotpot'][:cap];ids=set(keep_hotpot)
    kept=[t for t in tasks if t['dataset']!='hotpot' or t['id'] in ids]
    keep_docs=set()
    for path in sorted((target/'raw').glob('hotpot-*.json')):
        for r in hotpot_records(path):
            if r['id'] in ids:
                keep_docs|={'hotpot::'+textdigest(title+'\n'+text)+'.txt' for title,text in r['documents']}
    corpus=target/'corpus';prov=read(corpus/'provenance.json')
    keep_docs|={d['id'] for d in prov['documents'] if d['dataset']!='hotpot'}
    removed=[d for d in prov['documents'] if d['id'] not in keep_docs]
    for d in removed:(corpus/d['path']).unlink()
    prov['documents']=[d for d in prov['documents'] if d['id'] in keep_docs]
    (corpus/'provenance.json').write_text(json.dumps(prov,indent=2))
    (corpus/'benchmark.jsonl').write_text(''.join(json.dumps(t)+'\n' for t in kept))
    audit=read(target/'selection-audit.json');audit['selected_task_ids']=[t['id'] for t in kept]
    audit['counts']={'hotpot':len(keep_hotpot),'squad_answerable':sum(t['dataset']=='squad' and bool(t['evidence']) for t in kept),'squad_unanswerable':sum(not t['evidence'] for t in kept)}
    audit['selected_groups']=sorted({t['group_id'] for t in kept});audit['global_cap_corrected_before_retrieval_outcomes']=True
    (target/'selection-audit.json').write_text(json.dumps(audit,indent=2))
    cfg=read_config(corpus);pool=side(cfg);normalized=load_benchmark(cfg)
    final={**initial,'manifest':pool['manifest'],'passage_hash':digest(pool['chunks']),'task_hash':digest(normalized),'tasks':normalized,
        'documents':len(pool['manifest']),'passages':len(pool['chunks']),'acquisition_correction':'Global cap enforced before retrieval outcomes; original 117-query freeze preserved under acquisition-initial-v1.'}
    (target/'evaluation-freeze.json').write_text(json.dumps(final,indent=2))
    save(out/'acquisition-correction.json',{'protocol_hash':p['hash'],'correction_code_sha256':sha(__file__),
        'cause':'Inner-loop break failed to stop subsequent download windows after global Hotpot cap. No retrieval outcomes were produced or inspected.',
        'rule':'Keep the first frozen-cap Hotpot records in existing selection order; retain all SQuAD records. Remove only documents exclusive to excluded records. No labels/results choose records.',
        'initial_tasks':len(tasks),'corrected_tasks':len(normalized),'removed_task_ids':[t['id'] for t in tasks if t['id'] not in {x['id'] for x in kept}],
        'removed_documents':[d['id'] for d in removed],'initial_task_hash':initial['task_hash'],'corrected_task_hash':final['task_hash'],
        'policy_code_changed':False,'before_evaluation':True,'original_acquisition_preserved':True})
    print(json.dumps({'queries':len(normalized),'annotated':sum(bool(t['evidence']) for t in normalized),'documents':final['documents'],'passages':final['passages']}))
if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True)
    correct(ap.parse_args().output.resolve())
