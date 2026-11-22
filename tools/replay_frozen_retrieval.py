"""Offline reproduction of the same held-out cohort, not a new validation sample."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import read,save,sha,side,observations,quality
from tools.retrieval_quality_sprint import assert_frozen,BASELINES
from sourceroi.live.config import read_config
from sourceroi.live.ingest import load_benchmark


def replay(source,output):
    assert_frozen(source);output.mkdir(parents=True,exist_ok=False)
    frozen=read(source/'new-evaluation/evaluation-freeze.json');winner=read(source/'winner-freeze.json')
    cfg=read_config(source/'new-evaluation/corpus');pool=side(cfg);tasks=load_benchmark(cfg)
    assert pool['manifest']==frozen['manifest']
    ids={t['id'] for t in tasks if t['evidence']};supported=[t for t in tasks if t['evidence']]
    save(output/'protocol.json',{'source_protocol':read(source/'protocol.json')['hash'],'code_sha256':sha(__file__),
        'rule':'Replay original, frozen selected policy and title-only conventional comparison on exact bundled corpus/tasks. No network or new data. Not an additional independent sample.'})
    results={};summary={}
    for name,policy in [('original',None),(winner['winner'],winner['policy']),('title_rerank5',BASELINES['title_rerank5'])]:
        value=observations(pool,tasks,policy);results[name]=value
        filtered={**value,'rows':[r for r in value['rows'] if r['task_id'] in ids]}
        baseline={**results['original'],'rows':[r for r in results['original']['rows'] if r['task_id'] in ids]}
        q=quality(filtered,baseline,supported)
        summary[name]={'fully_covered':q['fully_covered'],'annotated_tasks':len(supported),'reference_losses':q['lost_tasks'],
            'estimated_tokens_all_queries':sum(r['estimated_context_tokens'] for r in value['rows']),'queries':len(tasks)}
        save(output/(name+'.json'),value)
    expected=read(source/'retrieval-summary-derived.json')['new_public']
    for name,value in summary.items():
        assert value['fully_covered']==expected[name]['fully_covered']
        assert value['reference_losses']==expected[name]['lost_tasks']
        assert value['estimated_tokens_all_queries']==expected[name]['estimated_tokens_all_queries']
    save(output/'summary.json',{'quality_and_context_counts_reproduced':True,'methods':summary,'new_independent_samples':0,
        'classification':'Exact-data replay of the same 35 queries, including 32 annotated; no new heldout sample or model generation.'})
    print(json.dumps(summary,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--source',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    a=parser.parse_args();replay(a.source.resolve(),a.output.resolve())
