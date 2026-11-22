"""Post-evaluation literal evidence diagnosis. No policy changes or model calls."""
import argparse,json,sys
from pathlib import Path
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import read,save,side
from tools.reliable_retrieval_sprint import checked
from sourceroi.live.config import read_config
from sourceroi.live.parser_boundary import json_data


def analyze(out):
    checked(out);assert (out/'new-public-timing/summary.json').exists()
    frozen=read(out/'new-evaluation/evaluation-freeze.json');pool=side(read_config(out/'new-evaluation/corpus'))
    tasks={t['id']:t for t in frozen['tasks']};rows=read(out/'new-public-timing/0-protected5.json')['rows']
    details=[];counts=Counter()
    for row in rows:
        if row['reference_coverage'] is None or row['reference_coverage']==1:continue
        selected=set(row['retrieved_chunk_ids']);ranked=row['selection']['ranked_ids'];refs=[]
        for ref in tasks[row['task_id']]['evidence']:
            hits=[c['id'] for c in pool['chunks'] if c['document_id']==ref['document_id'] and ref['quote'] in c['text']]
            if selected.intersection(hits):continue
            reason='quote_absent_from_indexed_passages' if not hits else 'quote_outside_ranked100' if not set(ranked).intersection(hits) else 'positive_rank_not_selected'
            counts[reason]+=1;refs.append({'document_id':ref['document_id'],'quote':ref['quote'],'indexed_hit_ids':hits,
                'best_rank':min((ranked.index(h)+1 for h in hits if h in ranked),default=None),'reason':reason})
        details.append({'task_id':row['task_id'],'coverage':row['reference_coverage'],
            'replacement_guard':row['selection'].get('replacement_guard'),
            'linked_document_ids':[x['document_id'] for x in row['selection'].get('linked_evidence',[])],
            'missing_references':refs})
    save(out/'failure-mechanisms.json',{'classification':'Post-evaluation literal quote/rank diagnosis; not used to tune the frozen policy.',
        'missing_reference_counts':dict(counts),'incomplete_queries':len(details),'details':details})
    initial=read(out/'acquisition-initial-v1/corpus/provenance.json')
    current=read(out/'new-evaluation/corpus/provenance.json')
    kept_ids={d['id'] for d in current['documents']}
    normalize=lambda text:' '.join(text.casefold().replace('_',' ').split())
    removed_titles={normalize(d['title']) for d in initial['documents'] if d['id'] not in kept_ids}
    squad_titles=set()
    for path in (out/'new-evaluation/raw').glob('squad-*.json'):
        squad_titles|={normalize(w['row']['title']) for w in json_data(path)['rows']}
    save(out/'acquisition-correction-eligibility-audit.json',{
        'removed_hotpot_titles_overlapping_downloaded_squad_articles':sorted(removed_titles&squad_titles),
        'squad_article_eligibility_unchanged_by_correction':not bool(removed_titles&squad_titles),
        'policy_or_task_selection_changed_after_outcomes':False})
    print(json.dumps(dict(counts),sort_keys=True))
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);analyze(ap.parse_args().output.resolve())
