"""Build audited future QA exclusions from known public exposure, without downloads."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import ROOT,read,save,sha
from sourceroi.live.parser_boundary import json_data
from sourceroi.live.datasets import hotpot_records,digest


def normalize(text):return ' '.join(text.casefold().replace('_',' ').split())

def eligible(record,exclusions):
    # Publisher annotations/outcomes never enter eligibility.
    if record['id'] in exclusions['task_ids'] or normalize(record['question']) in exclusions['question_strings']:return False
    return not any(normalize(title) in exclusions['titles'] or digest(text) in exclusions['document_sha256'] for title,text in record['documents'])


def prepare(out):
    titles=set();questions=set();ids=set();hashes=set();inputs=[];seen=set()
    for path in sorted((ROOT/'benchmarks').glob('**/exclusions.json')):
        if 'model-evaluation' in path.parts:continue
        value=read(path);titles.update(value.get('titles',[]));questions.update(value.get('question_strings',[]));ids.update(value.get('task_ids',[]));hashes.update(value.get('document_sha256',[]))
        inputs.append({'path':str(path.relative_to(ROOT)),'sha256':sha(path)})
    # ALL previous retrieval sprint downloaded windows, including rejected rows.
    for relative in ['benchmarks/retrieval-quality/sprint-v1/new-evaluation/raw','benchmarks/reliable-retrieval/sprint-v1/new-evaluation/raw']:
        for path in sorted((ROOT/relative).glob('*.json')):
            fingerprint=sha(path)
            if fingerprint in seen:continue
            seen.add(fingerprint);inputs.append({'path':str(path.relative_to(ROOT)),'sha256':fingerprint})
            if path.name.startswith('hotpot'):
                for r in hotpot_records(path):
                    ids.add(r['id']);questions.add(normalize(r['question']))
                    for title,text in r['documents']:titles.add(normalize(title));hashes.add(digest(text))
            else:
                for wrapper in json_data(path)['rows']:
                    r=wrapper['row'];ids.add('squad-'+r['id']);questions.add(normalize(r['question']));titles.add(normalize(r['title']));hashes.add(digest(r['context']))
    result={'titles':sorted(titles),'question_strings':sorted(questions),'task_ids':sorted(ids),'document_sha256':sorted(hashes),
        'source_files':inputs,'code_sha256':sha(__file__),'downloads':0,'independent_samples':0,
        'next_step':'Freeze a verified authorized model/runtime/prompt and acquisition windows before new public downloads; apply these exclusions plus within-sample article-family disjointness in publisher row order. No outcome filtering.'}
    save(out,result);print(json.dumps({k:len(result[k]) for k in ['titles','question_strings','task_ids','document_sha256']}))
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);prepare(ap.parse_args().output.resolve())
