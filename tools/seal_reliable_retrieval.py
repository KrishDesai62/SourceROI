"""Verify frozen code/history and seal derived sprint deliverables."""
import argparse,json,platform,re,shutil,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import ROOT,read,save,sha
from tools.reliable_retrieval_sprint import checked


def seal(out):
    protocol=checked(out);old=read(out/'historical-hashes.json')
    amendment=read(out/'execution-amendment.json')
    assert sha(ROOT/'sourceroi/live/runtime_resources.py')==amendment['runtime_after_sha256']
    shutil.copy2(ROOT/'sourceroi/live/runtime_resources.py',out/'code/sourceroi/live/runtime_resources.py')
    mismatches=[n for n,h in old.items() if not (ROOT/n).exists() or sha(ROOT/n)!=h]
    assert not mismatches,mismatches
    for r in read(out/'new-evaluation/download-manifest.json')['responses']:
        assert sha(out/'new-evaluation'/r['path'])==r['sha256']
    provenance=read(out/'new-evaluation/corpus/provenance.json')
    assert all(sha(out/'new-evaluation/corpus'/d['path'])==d['sha256'] for d in provenance['documents'])
    names=['RETRIEVAL_REGRESSION_FIX_REPORT.md','RETRIEVAL_INDEPENDENT_BENCHMARK.md','RETRIEVAL_COMPETITIVE_COMPARISON.csv','RETRIEVAL_FAILURE_ANALYSIS.md','SOURCEROI_RESUME_METRICS.md','README.md']
    assert all((ROOT/n).is_file() for n in names)
    finaltest=(out/'tests-full.txt').read_text();summary=finaltest.strip().splitlines()[-1]
    assert re.fullmatch(r'\d+ passed in .+',summary),summary
    assert read(out/'offline-replay/summary.json')['exact_quality_context_ids_reproduced']
    fixture=read(out/'decision-summary-derived.json');assert not fixture['release_authorized']
    for name in ['report_reliable_retrieval','replay_reliable_retrieval','finish_reliable_retrieval','correct_reliable_acquisition','analyze_reliable_failures','seal_reliable_retrieval']:
        target=out/'code/tools'/(name+'.py');target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/'tools'/(name+'.py'),target)
    for name in ['test_reliable_retrieval','test_reliable_workflow','test_runtime_inventory_race']:
        target=out/'code/tests'/(name+'.py');target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/'tests'/(name+'.py'),target)
    if (out/'development.log').exists():shutil.copy2(out/'development.log',out/'development.txt')
    save(out/'final-verification.json',{'protocol_hash':protocol['hash'],'frozen_source_hashes_match':True,
        'historical_files_checked':len(old),'historical_mismatches':mismatches,
        'authorized_document_updates':{n:{'before_sha256':sha(out/'before'/n),'after_sha256':sha(ROOT/n),'prior_version_archived':True} for n in ['README.md','SOURCEROI_RESUME_METRICS.md']},
        'tests_full':summary,'tests_workflow':(out/'tests-workflow.txt').read_text().strip().splitlines()[-1],
        'same_cohort_offline_replay':True,'new_independent_samples_from_replay':0,
        'acceptance':read(out/'acceptance.json'),'decision_fixture_summary':fixture,
        'new_query_count':len(read(out/'new-evaluation/evaluation-freeze.json')['tasks']),
        'acquisition_cap_correction_before_outcomes':read(out/'acquisition-correction.json'),
        'generation_calls':0,'external_spend_usd':0,'push':False,'default_policy_changed':False,
        'actual_tokenizer_tokens':None,'generated_answer_accuracy':None,'platform':platform.platform()})
    paths=[p for p in out.rglob('*') if p.is_file() and '.sourceroi' not in p.parts and '__pycache__' not in p.parts and p.suffix not in ['.sqlite3','.pyc','.log'] and p.name!='evidence-manifest.json']+[ROOT/n for n in names]
    save(out/'evidence-manifest.json',{str(p.relative_to(ROOT)):sha(p) for p in sorted(set(paths))})
    print('Sealed',len(paths),'files; historical integrity',len(old),'unchanged')
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);seal(ap.parse_args().output.resolve())
