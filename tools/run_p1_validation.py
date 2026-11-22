"""Bounded RAG, standalone and read-only agent diagnostics via llama.cpp."""
import argparse
import json
from pathlib import Path
import sys
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sourceroi.live.config import read_config
from sourceroi.live.data_ci import digest, evidence_coverage
from sourceroi.live.document_cases import export, generate, get
from sourceroi.live.engine import evaluate_variant
from sourceroi.live.experiment import Experiment, reconcile, sha, write_once
from sourceroi.live.grade import grade
from sourceroi.live.ingest import scan_sources
from sourceroi.live.local_evaluation import agent, standalone, AGENT_SYSTEM, TOOL
from sourceroi.live.native_gate import CERTIFICATE
from sourceroi.live.request_parity import validate_request
from tools.run_empirical_experiment import conventional
from tools.validate_real_model_answers import MODEL

PROMPTS = ('Return a JSON object with exactly one string field named answer.',
           'Return a JSON object with exactly one string field named answer. Return only the requested short values in that field.')
LIMITS = {'RAG': 8, 'MODEL': 8, 'AGENT': 30}


def execute(kind, project, out, basis, approved, targeted_against=None):
    config = read_config(project)
    drafts = get(config, approved) if approved else generate(config, budget=12, advanced=True)
    cases = export(config, drafts) if approved else drafts['cases']
    tasks = [task for task in cases if task['category'] == 'multiple_passages'][:4 if kind != 'AGENT' else 2]
    exhaustive_protocol = None
    if targeted_against:
        if kind != 'AGENT':
            raise ValueError('Targeted evaluation currently supports the controlled AGENT fault only')
        exhaustive_protocol = json.loads((targeted_against/'protocol.json').read_text())
        if (exhaustive_protocol['draft_revision'] != drafts['id']
                or exhaustive_protocol['selected_tasks'] != tasks
                or exhaustive_protocol['candidate_fault_task'] != tasks[0]['id']):
            raise ValueError('Targeted run differs from the exhaustive task binding')
        unsafe = json.loads((targeted_against/'results.json').read_text())
        if unsafe['failure'] or unsafe['native_audit']['status'] != 'RECONCILED':
            raise ValueError('Exhaustive run must reconcile before targeting')
        tasks = [tasks[0]]
    if not tasks:
        raise ValueError('No eligible multi-passage cases')
    docs, chunks = scan_sources(config)
    manifest = {doc['id']: doc['fingerprint'] for doc in docs}
    if manifest != drafts['binding']['documents']:
        raise ValueError('Source snapshot changed')
    known = {c['id']: c for c in chunks}
    certificate = json.loads(CERTIFICATE.read_text())
    revision = certificate['files'][certificate['model']]
    model = MODEL['name']
    config['model'] = {**MODEL, 'compact_source_ids': False} if kind == 'RAG' else MODEL
    if exhaustive_protocol and any(exhaustive_protocol[k] != v for k, v in {
        'revision': revision, 'model': config['model'], 'agent_system': AGENT_SYSTEM,
        'tool': TOOL, 'passages_sha256': digest(chunks), 'manifest': manifest,
    }.items()):
        raise ValueError('Targeted run changes the frozen agent or its source snapshot')
    out.mkdir(parents=True, exist_ok=False)
    auth = out/'authorization.json'
    limit = 10 if targeted_against else LIMITS[kind]
    write_once(auth, {'authorization_id': 'p1-'+uuid.uuid4().hex, 'authorization_basis': basis,
                      'status': 'approved', 'scope': 'benchmark', 'max_attempts': limit,
                      'max_seconds': 90, 'retries': 0, 'external_spend_usd': 0})
    protocol = {'system_type': kind, 'model': config['model'], 'revision': revision, 'selected_tasks': tasks,
                'reviewed': bool(approved), 'draft_revision': drafts['id'], 'manifest': manifest,
                'passages_sha256': digest(chunks), 'prompts': PROMPTS, 'agent_system': AGENT_SYSTEM,
                'tool': TOOL, 'targeted_against': exhaustive_protocol['id'] if exhaustive_protocol else None, 'rag_arms': [5, 2], 'candidate_fault_task': tasks[0]['id'],
                'code_hashes': {name: sha(Path(name).read_bytes()) for name in (
                    __file__, 'sourceroi/live/advanced_cases.py', 'sourceroi/live/document_cases.py',
                    'sourceroi/live/local_evaluation.py', 'sourceroi/live/engine.py')},
                'release_authorized': False, 'automatically_applied': False}
    write_once(out/'protocol.json', {'id': digest(protocol), **protocol})
    write_once(out/'drafts.json', drafts)
    arms = {'baseline': [], 'candidate': []}
    comparisons = {}
    started = time.perf_counter()
    failed = None
    try:
        with Experiment(out/'runtime', max_calls=limit, max_seconds=90,
                        native_certificate=CERTIFICATE, authorization=auth) as runner:
            for name, rows in arms.items():
                candidate = name == 'candidate'
                if kind == 'RAG':
                    local = runner.configure(config)
                    local['settings'] = {**local['settings'], 'max_chunks': 2 if candidate else 5}
                    first_request = runner.calls + 1
                    variant = evaluate_variant(local, tasks, chunks, [])
                    contexts = {}
                    for number, (task, row) in enumerate(zip(tasks, variant['tasks'], strict=True), first_request):
                        context = [known[c] for c in row['retrieved_chunk_ids']]
                        wire = json.loads((out/'runtime/requests'/f'{number:03}-request.json').read_text())
                        validate_request(protocol['model'],wire,context=context,envelope='json_object')
                        if row['request_shape_sha256'] != sha(json.dumps(wire, sort_keys=True).encode()):
                            raise ValueError('Stored result differs from dispatched native request')
                        contexts[task['id']] = context
                        rows.append({**row, 'knowledge_manifest': manifest, 'knowledge_version': digest(manifest),
                                     'reference_coverage': evidence_coverage(task, row, context),
                                     'cited_coverage': evidence_coverage(task, {'retrieved_chunk_ids': row['citations']}, context),
                                     'retrieved_evidence': context, 'semantic_support': None})
                    comparisons[name] = conventional(config, tasks, rows, contexts)
                    continue
                for task in tasks:
                    trace = None
                    if kind == 'MODEL':
                        # No retrieval. The benchmark supplies the two source quotes as user input.
                        prompt_task = {**task, 'question': task['question'] + '\nProvided statements:\n' +
                                       '\n'.join(a['quote'] for a in task['evidence'])}
                        result = standalone(runner, model, revision, prompt_task, PROMPTS[int(candidate)])
                    else:
                        available = {key: known[ref['passage_id']] for key, ref in zip('AB', task['evidence'], strict=True)}
                        result, trace = agent(runner, model, revision, task, available,
                                              inject_failure=candidate and task == tasks[0])
                    correct = result.answer is not None and grade(result.answer, task)
                    read_ids = {doc for step in result.steps for doc in step.knowledge_ids} if kind == 'AGENT' else set()
                    required = {ref['passage_id'] for ref in task['evidence']}
                    rows.append({'id': task['id'], 'result': result.model_dump(), 'correct': correct,
                                 'abstained': result.answer == 'INSUFFICIENT_EVIDENCE', 'trace': trace,
                                 'task_success': correct and read_ids == required if kind == 'AGENT' else correct})
    except Exception as exc:
        failed = {'type': type(exc).__name__, 'message': str(exc)}
    audit = reconcile(out/'runtime') if (out/'runtime/manifest.json').exists() else None
    pairs = [{'task_id': a['id'], 'baseline': a.get('task_success', a['correct']),
              'candidate': b.get('task_success', b['correct'])} for a,b in zip(*arms.values())]
    summary = {'arms': arms, 'pairs': pairs, 'conventional': comparisons, 'failure': failed,
               'elapsed_seconds': time.perf_counter()-started, 'native_audit': audit, 'external_spend_usd': 0,
               'release_authorized': False, 'automatically_applied': False}
    if targeted_against and not failed and audit and audit['status'] == 'RECONCILED':
        exhaustive = json.loads((targeted_against/'results.json').read_text())
        old = {r['task_id'] for r in exhaustive['pairs'] if r['baseline'] and not r['candidate']}
        new = {r['task_id'] for r in pairs if r['baseline'] and not r['candidate']}
        summary['impact'] = {
            'affected_task': tasks[0]['id'], 'mechanism': 'Explicit fault selector, bound to the frozen task ID',
            'exhaustive_assessments': sum(map(len, exhaustive['arms'].values())),
            'targeted_assessments': sum(map(len, arms.values())),
            'generations_avoided': exhaustive['native_audit']['confirmed_server_completions'] - audit['confirmed_server_completions'],
            'tokens_avoided': exhaustive['native_audit']['complete_total_tokens'] - audit['complete_total_tokens'],
            'runtime_difference_seconds': summary['elapsed_seconds'] - exhaustive['elapsed_seconds'],
            'regressions_detected': sorted(new), 'exhaustive_regressions_missed': sorted(old-new),
            'comparison_agrees_on_selected_task': pairs[0] == exhaustive['pairs'][0],
        }
    write_once(out/'results.json', summary)
    print(kind, json.dumps({k: summary[k] for k in ('pairs','failure','native_audit','elapsed_seconds')}))
    return failed is None and audit and audit['status']=='RECONCILED'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=LIMITS)
    parser.add_argument('project', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--authorization-basis', required=True)
    parser.add_argument('--approved-revision')
    parser.add_argument('--targeted-against', type=Path)
    args = parser.parse_args()
    raise SystemExit(0 if execute(args.kind,args.project,args.output,args.authorization_basis,args.approved_revision,args.targeted_against) else 1)
