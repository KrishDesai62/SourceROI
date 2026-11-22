"""Read-only failure diagnosis before retrieval/planner changes. No inference."""
import argparse,json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import ROOT,read,save,sha,side
from sourceroi.live.config import read_config
from sourceroi.live.analysis_boundary import call


def audit(output):
    output.mkdir(parents=True,exist_ok=False)
    old=ROOT/'benchmarks/token-optimization/sprint-v2';protocol=read(old/'protocol.json');tasks=protocol['dataset']['tasks']
    observed=read(old/'run/timing-0-original.json')['rows'];s=side(read_config(old/'corpus'));chunks=s['chunks'];details=[]
    for task,row in zip(tasks,observed):
        assert task['id']==row['task_id']
        if row['reference_coverage']==1:continue
        ranked=call('search',question=task['question'],chunks=chunks,k=len(chunks));positions={c['id']:i+1 for i,c in enumerate(ranked)}
        references=[]
        for reference in task['evidence']:
            hits=[c['id'] for c in chunks if c['document_id']==reference['document_id'] and reference['quote'] in c['text']]
            present=bool(set(hits)&set(row['retrieved_chunk_ids']))
            references.append({'document_id':reference['document_id'],'quote':reference['quote'],'corpus_hit_ids':hits,
                'selected':present,'best_rank':min((positions[c] for c in hits if c in positions),default=None)})
        missed=[r for r in references if not r['selected']]
        details.append({'task_id':task['id'],'question':task['question'],'coverage':row['reference_coverage'],
            'multi_document':len({r['document_id'] for r in references})>1,'references':references,
            'outside_top5':any(r['best_rank'] is not None and r['best_rank']>5 for r in missed),
            'no_positive_lexical_score':any(r['best_rank'] is None and r['corpus_hit_ids'] for r in missed),
            'fragmentation_absent_quote':any(not r['corpus_hit_ids'] for r in missed),
            'version_mismatches':row['reference_version_mismatches'],'original_selected_ids':row['retrieved_chunk_ids'],
            'routing':row['routing']})
    save(output/'failures.json',details)
    summary={'tasks':96,'baseline_fully_covered':70,'incomplete':len(details),
        'multi_document_incomplete':sum(d['multi_document'] for d in details),
        'outside_top5_cases':sum(d['outside_top5'] for d in details),
        'no_positive_lexical_score_cases':sum(d['no_positive_lexical_score'] for d in details),
        'fragmentation_absent_quote_cases':sum(d['fragmentation_absent_quote'] for d in details),
        'version_mismatch_cases':sum(bool(d['version_mismatches']) for d in details),
        'categories_overlap':True,'planner_static_cause':'_propose_in_process calls scan_sources(candidate) within reference/task loop; inventory/maintenance also repeat extraction. Parent verification/worker isolation must remain.',
        'planner_before_sha256':sha(ROOT/'sourceroi/live/assurance.py'),'retrieval_before_sha256':sha(ROOT/'sourceroi/live/policies.py')}
    save(output/'summary.json',summary);print(json.dumps(summary,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);audit(p.parse_args().output.resolve())
