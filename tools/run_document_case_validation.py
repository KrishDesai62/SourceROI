"""Run a bounded local RAG comparison on newly generated development cases."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sourceroi.live.config import read_config
from sourceroi.live.data_ci import digest, evidence_coverage
from sourceroi.live.document_cases import export, generate, get, save
from sourceroi.live.engine import evaluate_variant, compare_variants
from sourceroi.live.experiment import Experiment, reconcile, sha, write_once
from sourceroi.live.ingest import scan_sources
from sourceroi.live.native_gate import CERTIFICATE
from sourceroi.live.provider import SYSTEM
from tools.run_empirical_experiment import conventional
from tools.validate_real_model_answers import MODEL


def execute(project, output, authorization_basis, approved_revision=None):
    started = time.monotonic()
    cfg = read_config(project)
    if approved_revision:
        drafts = get(cfg, approved_revision)
        eligible = export(cfg, drafts)
        scope = 'Reviewer-approved development cases. Independent answer and citation judgments pending.'
    else:
        drafts = save(cfg, generate(cfg, budget=8, use_case='architecture execution safety audit validation'))
        eligible = [c for c in drafts['cases'] if c['verification'] == 'literal_rule_match']
        scope = 'Literal-match development diagnostic. Case approval and semantic review pending.'
    if not eligible:
        raise ValueError('No literal development cases qualify for the diagnostic')
    tasks = eligible[:6]
    docs, chunks = scan_sources(cfg)
    manifest = {d['id']: d['fingerprint'] for d in docs}
    if manifest != drafts['binding']['documents']:
        raise ValueError('Generation and RAG document versions differ')
    output.mkdir(parents=True, exist_ok=False)
    write_once(output / 'drafts.json', drafts)
    cert = json.loads(CERTIFICATE.read_text())
    protocol = {
        'tasks': tasks, 'model': MODEL, 'model_sha256': cert['files'][cert['model']],
        'runtime_certificate_sha256': sha(CERTIFICATE.read_bytes()), 'system_prompt': SYSTEM,
        'settings': cfg['settings'], 'source_sha256': {d['id']: sha((project/d['path']).read_bytes()) for d in docs},
        'source_manifest': manifest, 'passage_sha256': digest(chunks),
        'code_sha256': {name: sha(Path(name).read_bytes()) for name in (
            __file__, 'sourceroi/live/document_cases.py', 'sourceroi/live/engine.py',
            'sourceroi/live/provider.py', 'sourceroi/live/grade.py')},
        'arms': {'original': 5, 'candidate': 2},
        'scope': scope,
        'external_spend_usd': 0, 'release_authorized': False, 'automatically_applied': False,
    }
    protocol['id'] = digest(protocol)
    write_once(output / 'protocol.json', protocol)
    auth = output / 'authorization.json'
    write_once(auth, {'authorization_id': f'document-cases-{output.name}-{time.time_ns()}',
                      'authorization_basis': authorization_basis, 'scope': 'benchmark', 'status': 'approved',
                      'max_attempts': len(tasks)*2, 'max_seconds': 90, 'retries': 0, 'external_spend_usd': 0})
    cfg['model'] = MODEL
    arms = {}
    failure = None
    runtime = output / 'runtime'
    try:
        with Experiment(runtime, max_calls=2*len(tasks), max_seconds=90,
                        native_certificate=CERTIFICATE, authorization=auth) as runner:
            for arm, limit in protocol['arms'].items():
                local = runner.configure(cfg)
                local['settings'] = {**local['settings'], 'max_chunks': limit}
                pending = []
                local['_partial_tasks'] = pending
                try:
                    arms[arm] = evaluate_variant(local, tasks, chunks, [])
                finally:
                    write_once(output / f'{arm}-rows.json', pending)
    except Exception as exc:
        failure = {'type': type(exc).__name__, 'message': str(exc)}
    audit = reconcile(runtime) if (runtime/'manifest.json').exists() else None
    evaluations = {}
    if all(a in arms for a in ('original', 'candidate')) and audit and audit['status'] == 'RECONCILED':
        known = {c['id']: c for c in chunks}
        for arm, result in arms.items():
            results = deepcopy(result['tasks'])
            contexts = {row['id']: [known[c] for c in row['retrieved_chunk_ids']] for row in results}
            for row in results:
                row.update(knowledge_manifest=manifest, knowledge_version=digest(manifest))
            comparison = conventional(cfg, tasks, results, contexts)
            for task, row in zip(tasks, results, strict=True):
                row.update(reference_answer=task['expected'], evidence=task['evidence'],
                           retrieved_evidence=contexts[row['id']],
                           reference_coverage=evidence_coverage(task, row, contexts[row['id']]),
                           cited_reference_coverage=evidence_coverage(task, {'retrieved_chunk_ids': row['citations']},
                                                                    contexts[row['id']]),
                           semantic_correctness=None, semantic_citation_support=None)
            evaluations[arm] = {'metrics': result['metrics'], 'conventional': comparison, 'tasks': results}
    summary = {
        'protocol_id': protocol['id'], 'scope': protocol['scope'], 'failure': failure, 'native_audit': audit,
        'draft_count': len(drafts['cases']), 'case_count': len(tasks), 'reviewed_case_count': len(tasks) if approved_revision else 0,
        'evaluations': evaluations, 'paired': compare_variants(arms['original'], arms['candidate']) if evaluations else None,
        'elapsed_seconds': time.monotonic()-started, 'external_spend_usd': 0,
        'release_authorized': False, 'automatically_applied': False,
    }
    write_once(output / 'results.json', summary)
    print(json.dumps({k: v for k, v in summary.items() if k != 'evaluations'}, indent=2))
    return bool(evaluations)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--authorization-basis', required=True)
    parser.add_argument('--approved-revision')
    args = parser.parse_args()
    raise SystemExit(0 if execute(args.project, args.output, args.authorization_basis, args.approved_revision) else 1)
