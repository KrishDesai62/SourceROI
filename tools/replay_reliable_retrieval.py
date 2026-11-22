"""Offline replay of the same frozen public cohort, adding zero new samples."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import read,save,side,observations
from tools.reliable_retrieval_sprint import checked,METHODS
from sourceroi.live.config import read_config
from sourceroi.live.ingest import load_benchmark
from sourceroi.live.data_ci import digest


def replay(source,output):
    p=checked(source);output.mkdir(parents=True,exist_ok=False)
    freeze=read(source/'new-evaluation/evaluation-freeze.json')
    cfg=read_config(source/'new-evaluation/corpus');pool=side(cfg);tasks=load_benchmark(cfg)
    assert pool['manifest']==freeze['manifest'] and digest(tasks)==freeze['task_hash']
    assert digest(pool['chunks'])==freeze['passage_hash']
    save(output/'protocol.json',{'source_protocol':p['hash'],'rule':'Same tasks and corpus; no network, no additional independent samples. Compare reference evidence, IDs, characters and estimates, excluding variable timings.'})
    keys=['task_id','retrieved_chunk_ids','reference_coverage','context_characters','estimated_context_tokens','potential_conflicts','unknown_applicability_ids','reference_version_mismatches']
    summaries={}
    for method in ['original','protected5','title_rerank5']:
        value=observations(pool,tasks,METHODS[method]);save(output/(method+'.json'),value)
        expected=read(source/f'new-public-timing/0-{method}.json')
        assert value['complete'] and not value['errors']
        assert [{k:r[k] for k in keys} for r in value['rows']]==[{k:r[k] for k in keys} for r in expected['rows']]
        summaries[method]={'full_coverage':sum(r['reference_coverage']==1 for r in value['rows']),
            'estimated_tokens':sum(r['estimated_context_tokens'] for r in value['rows']),'queries':len(tasks)}
    checked(source);save(output/'summary.json',{'exact_quality_context_ids_reproduced':True,'new_independent_samples':0,'methods':summaries})
    print(json.dumps(summaries,indent=2))

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--source',type=Path,required=True);ap.add_argument('--output',type=Path,required=True)
    a=ap.parse_args();replay(a.source.resolve(),a.output.resolve())
