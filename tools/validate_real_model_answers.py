"""Run paired local inference on the exposed frozen retrieval cohort."""
import argparse
import json
from pathlib import Path
import sys
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sourceroi.live.config import read_config
from sourceroi.live.data_ci import digest, evidence_coverage
from sourceroi.live.experiment import Experiment, sha, write_once
from sourceroi.live.ingest import load_benchmark, scan_sources
from sourceroi.live.model_evaluation import POLICIES, usage_record
from sourceroi.live.native_gate import CERTIFICATE
from sourceroi.live.provider import SYSTEM, run_chat
from tools.run_empirical_experiment import conventional

SOURCE = Path('benchmarks/reliable-retrieval/sprint-v1')
ARMS = ('original', 'protected5')
BATCH_SIZE = 8
MODEL = {
    'name': 'qwen2.5-1.5b-instruct-q4_k_m', 'runtime': 'llama_cpp',
    'temperature': 0, 'seed': 1729, 'max_output_tokens': 96, 'timeout_seconds': 20,
    'compact_source_ids': True, 'response_format': 'json_object',
}


def read(path):
    return json.loads(path.read_text())


def inputs(source):
    cfg = read_config(source / 'new-evaluation/corpus')
    freeze = read(source / 'new-evaluation/evaluation-freeze.json')
    docs, chunks = scan_sources(cfg)
    tasks = load_benchmark(cfg)
    manifest = {doc['id']: doc['fingerprint'] for doc in docs}
    if (manifest != freeze['manifest'] or digest(chunks) != freeze['passage_hash']
            or digest(tasks) != freeze['task_hash']):
        raise ValueError('Frozen corpus, passages or questions differ')
    known = {chunk['id']: chunk for chunk in chunks}
    contexts = {}
    for arm in ARMS:
        path = source / f'new-public-timing/0-{arm}.json'
        observations = read(path)
        if not observations['complete'] or observations['errors']:
            raise ValueError(f'Unusable frozen observations for {arm}')
        if [row['task_id'] for row in observations['rows']] != [task['id'] for task in tasks]:
            raise ValueError(f'Frozen observation order differs for {arm}')
        contexts[arm] = {}
        for task, row in zip(tasks, observations['rows'], strict=True):
            ids = row['retrieved_chunk_ids']
            if len(ids) > 5 or len(set(ids)) != len(ids):
                raise ValueError('Invalid frozen passage selection')
            contexts[arm][task['id']] = [known[cid] for cid in ids]
            if evidence_coverage(task, row, contexts[arm][task["id"]]) != row['reference_coverage']:
                raise ValueError('Frozen reference coverage differs')
    return cfg, tasks, manifest, contexts


def run(source, output, authorization_basis):
    cfg, tasks, manifest, contexts = inputs(source)
    output.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    certificate = read(CERTIFICATE)
    protocol = {
        'cohort': 'Previously exposed retrieval-acceptance cohort',
        'source': str(source), 'task_hash': digest(tasks), 'source_manifest': manifest,
        'model': MODEL, 'model_sha256': certificate['files'][certificate['model']],
        'runtime_certificate_sha256': sha(CERTIFICATE.read_bytes()),
        'context_hashes': {arm: digest(contexts[arm]) for arm in ARMS},
        'policies': {arm: POLICIES[arm] for arm in ARMS},
        'implementation_hashes': {name: sha(Path(name).read_bytes()) for name in (
            __file__, 'sourceroi/live/provider.py', 'sourceroi/live/grade.py',
            'tools/run_empirical_experiment.py')},
        'system_prompt': SYSTEM,
        'schedule': 'Alternate arm order by frozen question index, 8 pairs per session',
        'maximum_attempts': 2 * len(tasks),
        'maximum_runtime_per_session_seconds': 90,
        'retries': 0, 'external_spend_usd': 0, 'release_authorized': False,
        'automatically_applied': False,
    }
    protocol['id'] = digest(protocol)
    write_once(output / 'protocol.json', protocol)
    cfg['model'] = MODEL
    for offset in range(0, len(tasks), BATCH_SIZE):
        group = tasks[offset:offset+BATCH_SIZE]
        session = output / f'batch-{offset:03}'
        session.mkdir()
        authorization = session / 'authorization.json'
        write_once(authorization, {
            'authorization_id': f'paired-answer-{uuid.uuid4().hex}',
            'status': 'approved', 'scope': 'benchmark',
            'authorization_basis': authorization_basis,
            'max_attempts': 2 * len(group), 'max_seconds': 90,
            'retries': 0, 'external_spend_usd': 0,
        })
        try:
            with Experiment(session / 'runtime', max_calls=2*len(group), max_seconds=90,
                            native_certificate=CERTIFICATE, authorization=authorization) as runner:
                local = runner.configure(cfg)
                for index, task in enumerate(group, offset):
                    order = ARMS if index % 2 == 0 else ARMS[::-1]
                    for arm in order:
                        context = contexts[arm][task['id']]
                        number = runner.calls + 1
                        write_once(session / f'{number:03}-binding.json', {
                            'protocol_id': protocol['id'], 'task_id': task['id'], 'arm': arm,
                            'request_id': f'{runner.run_id}-{number}',
                            'context_hash': digest(context),
                        })
                        result = run_chat(task['question'], context, local)
                        usage_record(result)
                        row = {
                            **result, 'id': task['id'], 'actual': result['answer'],
                            'knowledge_manifest': manifest, 'knowledge_version': digest(manifest),
                            'retrieved_chunk_ids': [c['id'] for c in context],
                        }
                        write_once(session / f'{number:03}-result.json', row)
                    print(f'Completed pair {index + 1}/{len(tasks)}', flush=True)
        except Exception as exc:
            write_once(session / 'failure.json', {'type': type(exc).__name__, 'message': str(exc)})
            print(f'Batch {offset}: {type(exc).__name__}: {exc}', file=sys.stderr, flush=True)
            break
        if read(session / 'runtime/reconciliation.json')['status'] != 'RECONCILED':
            print(f'Batch {offset} did not reconcile', file=sys.stderr, flush=True)
            break
    write_once(output / 'execution.json', {'elapsed_seconds': time.monotonic() - started})
    summarize(source, output)


def summarize(source, output):
    from tools.summarize_real_model_answers import summarize_run
    return summarize_run(source, output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('run', 'summarize'))
    parser.add_argument('output', type=Path)
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--authorization-basis')
    args = parser.parse_args()
    if args.mode == 'run':
        if not args.authorization_basis:
            parser.error('Provide the actual user authorization for a fresh local run')
        run(args.source, args.output, args.authorization_basis)
    else:
        summarize(args.source, args.output)
