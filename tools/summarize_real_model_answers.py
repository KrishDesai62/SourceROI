"""Score paired native answer records and export blinded semantic review inputs."""
from collections import Counter, defaultdict
import argparse
import json
from pathlib import Path
import random
import secrets
from statistics import mean, median

from sourceroi.live.data_ci import digest, evidence_coverage
from sourceroi.live.experiment import events, reconcile, sha, write_once
from sourceroi.live.grade import grade, wilson_interval
from sourceroi.live.provider import _parse_response
from sourceroi.live.release_policy import inspect
from tools.run_empirical_experiment import conventional
from tools.validate_real_model_answers import ARMS, SOURCE, inputs, read


def rate(results):
    known = [value for value in results if value is not None]
    count = sum(known)
    return {'count': count, 'denominator': len(known), 'rate': count/len(known) if known else None,
            'wilson_95': wilson_interval(count, len(known))}


def paired_interval(items):
    grouped = defaultdict(list)
    for group, difference in items:
        grouped[group].append(difference)
    groups = sorted(grouped)
    if not groups:
        return None
    totals = [(sum(grouped[group]), len(grouped[group])) for group in groups]
    rng = random.Random(1729)
    draws = []
    for _ in range(10000):
        sample = rng.choices(totals, k=len(totals))
        draws.append(sum(total for total, _ in sample) / sum(size for _, size in sample))
    draws.sort()
    return [draws[249], draws[9749]]


def load_results(output, protocol, contexts):
    results, audits = {}, []
    for batch in sorted(output.glob('batch-*')):
        runtime = batch / 'runtime'
        failure = batch / 'failure.json'
        audit = (reconcile(runtime) if (runtime / 'manifest.json').is_file()
                 else {'status': 'INCONCLUSIVE', 'failures': ['no_runtime_manifest']})
        worker = runtime / 'worker-exit.json'
        audits.append({'batch': batch.name, **audit,
                       'worker': read(worker) if worker.exists() else None,
                       'error': read(failure) if failure.exists() else None})
        if audit['status'] != 'RECONCILED':
            continue
        native_events = events(runtime)
        responses = {event['request_id']: event for event in native_events
                     if event['event'] == 'response'}
        requests = {event['request_id']: event for event in native_events
                    if event['event'] == 'reserved'}
        for path in sorted(batch.glob('*-result.json')):
            prefix = path.name.removesuffix('-result.json')
            binding = read(batch / f'{prefix}-binding.json')
            arm, task_id = binding['arm'], binding['task_id']
            key = (arm, task_id)
            row = read(path)
            request_event = requests[binding['request_id']]
            response_event = responses[binding['request_id']]
            wire = read(runtime / request_event['artifact'])
            raw = json.loads(read(runtime / response_event['artifact'])['body'])
            choice = raw['choices'][0]
            answer, citations, valid, _ = _parse_response(choice['message']['content'])
            aliases = {str(i): c['id'] for i, c in enumerate(contexts[arm][task_id], 1)}
            citations = [aliases.get(cid, cid) for cid in citations]
            allowed = set(aliases.values())
            if (key in results or binding['protocol_id'] != protocol['id']
                    or binding['context_hash'] != digest(contexts[arm][task_id])
                    or row['id'] != task_id or row['answer_origin'] != 'model'
                    or row['request_shape_sha256'] != sha(json.dumps(wire, sort_keys=True).encode())
                    or request_event['artifact'] != f'requests/{prefix}-request.json'
                    or row['raw_response'] != choice['message']['content']
                    or row['model_name'] != raw['model'] or row['finish_reason'] != choice['finish_reason']
                    or row['answer'] != answer or row['json_format_valid'] != valid
                    or row['citations'] != [cid for cid in citations if cid in allowed]
                    or row['invalid_citations'] != [cid for cid in citations if cid not in allowed]
                    or [row['input_tokens'], row['output_tokens'], row['total_tokens']]
                    != [raw['usage'][k] for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')]):
                raise ValueError(f'Unbound generation record {path}')
            results[key] = (row, {'batch': batch.name, **binding,
                                  'response_artifact': response_event['artifact'],
                                  'response_sha256': response_event['artifact_sha256']})
    return results, audits


def assess(task, row, context, cfg, manifest_hash, conventional_row, binding, arm):
    known = {chunk['id']: chunk for chunk in context}
    retrieved = evidence_coverage(task, row, context)
    complete = row['response_complete'] and row['answer_contract_valid']
    annotated = bool(task.get('evidence'))
    abstained = row['answer'] == 'INSUFFICIENT_EVIDENCE' if complete else None
    factual = complete and not abstained
    exact = bool(complete and grade(row['answer'], task)) if annotated else None
    assessment = inspect(task, row, context, cfg, manifest_hash, builtin=True)
    cites = list(dict.fromkeys(row['citations'] + row['invalid_citations']))
    citation_checks = [
        {'passage_id': cid, 'document_id': known[cid]['document_id'] if cid in known else None,
         'source_id': known[cid]['source_id'] if cid in known else None,
         'valid_id': cid in known, 'semantic_support': None,
         'contains_registered_quote': any(
             ref['document_id'] == known[cid]['document_id'] and ref['quote'] in known[cid]['text']
             for ref in task.get('evidence', [])) if cid in known else False}
        for cid in cites
    ]
    literal_grounded = exact and assessment['citation_status'] == 'PASS' if annotated else None
    failure = []
    if annotated and retrieved != 1:
        failure.append('incomplete_retrieved_reference_evidence')
    if not complete:
        failure.append('response_contract_or_truncation_failure')
    if exact is False and factual:
        failure.append('answer_mismatch_despite_full_references' if retrieved == 1
                       else 'answer_mismatch_with_incomplete_references')
    if abstained and annotated:
        failure.append('abstained_on_publisher_answerable_question')
    if factual and assessment['citation_status'] == 'BLOCK':
        failure.append('citation_id_or_registered_support_failure')
    strict_block = bool(exact is False or assessment['citation_status'] == 'BLOCK'
                        or assessment['scope_status'] == 'BLOCK')
    return {
        'task_id': task['id'], 'arm': arm, 'question': task['question'], 'group_id': task.get('group_id'),
        'answer': row['answer'], 'raw_response': row['raw_response'], 'finish_reason': row['finish_reason'],
        'status': 'completed' if complete else 'incomplete', 'model': row['model_name'],
        'prompt_sha256': row['prompt_sha256'], 'generation': binding,
        'retrieved_passages': context, 'reference_answer': task['expected'],
        'accepted_answers': task.get('accepted_answers'), 'reference_evidence': task.get('evidence'),
        'reference_coverage': retrieved, 'answer_exact_correct': exact, 'semantic_correctness': None,
        'unsupported_claims': None, 'grounded_correct': None,
        'exact_correct_with_full_cited_references': literal_grounded,
        'cited_reference_coverage': assessment['cited_reference_coverage'], 'citations': citation_checks,
        'citation_status': assessment['citation_status'], 'semantic_review_status': assessment['semantic_status'],
        'abstained': abstained, 'abstention_appropriate': None,
        'publisher_label_abstention_agreement': bool(complete and abstained == (not annotated)),
        'abstention_scope': 'publisher original paragraph only' if not annotated else 'publisher answerable',
        'input_tokens': row['input_tokens'], 'output_tokens': row['output_tokens'],
        'latency_ms': row['model_latency_ms'], 'failures': failure,
        'sourceroi_deterministic_block': strict_block if annotated else None,
        'conventional': conventional_row,
        'release_authorized': False, 'automatically_applied': False,
    }


def metrics(rows):
    annotated = [r for r in rows if r['reference_evidence']]
    paragraph_only = [r for r in rows if not r['reference_evidence']]
    results = {
        'rows': len(rows), 'valid_answers': sum(r['status'] == 'completed' for r in rows),
        'exact_answer_accuracy': rate(r['answer_exact_correct'] for r in annotated),
        'exact_correct_with_full_cited_references': rate(
            r['exact_correct_with_full_cited_references'] for r in annotated),
        'registered_quote_citation_precision': rate(
            c['contains_registered_quote'] for r in annotated for c in r['citations']),
        'valid_citation_id_rate': rate(c['valid_id'] for r in rows for c in r['citations']),
        'abstentions_on_publisher_answerable': rate(
            r['abstained'] for r in annotated),
        'abstentions_on_publisher_paragraph_unanswerable': rate(
            r['abstained'] for r in paragraph_only),
        'abstention_behavior_agreement_on_answerable': rate(
            r['publisher_label_abstention_agreement'] for r in annotated),
        'failure_counts': dict(Counter(failure for r in rows for failure in r['failures'])),
        'answerable_abstentions_with_full_references': sum(
            r['abstained'] is True and r['reference_coverage'] == 1 for r in annotated),
        'semantic_citation_precision': None, 'hallucination_rate': None,
        'grounded_correct_answer_rate': None, 'pooled_corpus_abstention_accuracy': None,
    }
    for field in ('input_tokens', 'output_tokens', 'latency_ms'):
        values = sorted(r[field] for r in rows if r[field] is not None)
        results[field] = {'count': len(values), 'sum': sum(values),
                          'mean': mean(values) if values else None,
                          'median': median(values) if values else None}
    return results


def summarize_run(source, output, destination=None):
    cfg, tasks, manifest, contexts = inputs(source)
    protocol = read(output / 'protocol.json')
    if (protocol['id'] != digest({k: v for k, v in protocol.items() if k != 'id'})
            or protocol['task_hash'] != digest(tasks) or protocol['source_manifest'] != manifest
            or any(protocol['context_hashes'][arm] != digest(contexts[arm]) for arm in ARMS)):
        raise ValueError('Frozen run inputs differ')
    results, audits = load_results(output, protocol, contexts)
    output_rows = {}
    conventional_results = {}
    for arm in ARMS:
        raw = [results[arm, task['id']][0] for task in tasks if (arm, task['id']) in results]
        comparison = conventional(cfg, tasks, raw, contexts[arm])
        comparison_by_id = {r['id']: r for r in comparison['tasks']}
        conventional_results[arm] = comparison
        for task in tasks:
            key = (arm, task['id'])
            if key not in results:
                output_rows[key] = {'task_id': task['id'], 'arm': arm, 'status': 'unavailable',
                                    'question': task['question'], 'reference_answer': task['expected'],
                                    'reference_evidence': task.get('evidence'),
                                    'retrieved_passages': contexts[arm][task['id']]}
                continue
            row, binding = results[key]
            output_rows[key] = assess(task, row, contexts[arm][task['id']], cfg, digest(manifest),
                                      comparison_by_id[task['id']], binding, arm)

    paired, gained, lost, extra_coverage_no_gain, detection_differences = [], [], [], [], []
    secondary = defaultdict(list)
    conventional_gained, conventional_lost = [], []
    cost_fields = ('input_tokens', 'output_tokens', 'latency_ms')
    grounded_field = 'exact_correct_with_full_cited_references'
    review, mapping, pair_rows = [], {}, []
    order = list(results)
    secrets.SystemRandom().shuffle(order)
    for key in order:
        row = output_rows[key]
        blind_id = secrets.token_hex(16)
        mapping[blind_id] = {'arm': key[0], 'task_id': key[1]}
        review.append({**{k: row[k] for k in (
            'question', 'answer', 'raw_response', 'status', 'retrieved_passages', 'citations',
            'reference_answer', 'accepted_answers', 'reference_evidence', 'abstention_scope')},
            'blind_id': blind_id, 'semantic_correctness': None, 'citation_support': None,
            'unsupported_claims': None, 'abstention_appropriate': None})
    for task in tasks:
        tid = task['id']
        before, after = (output_rows[arm, tid] for arm in ARMS)
        a, b = before.get('answer_exact_correct'), after.get('answer_exact_correct')
        delta = int(b) - int(a) if a is not None and b is not None else None
        before_ids = {c['id'] for c in before['retrieved_passages']}
        after_ids = {c['id'] for c in after['retrieved_passages']}
        pair_rows.append({'task_id': tid, 'group_id': task['group_id'], 'exact_delta': delta,
                          'original_coverage': before.get('reference_coverage'),
                          'protected_coverage': after.get('reference_coverage'),
                          'original_status': before['status'], 'protected_status': after['status'],
                          'added_passages': sorted(after_ids - before_ids),
                          'removed_passages': sorted(before_ids - after_ids)})
        for field in (*cost_fields, grounded_field):
            old_value, new_value = before.get(field), after.get(field)
            if old_value is not None and new_value is not None:
                secondary[field].append((task['group_id'], int(new_value) - int(old_value)
                                         if field == grounded_field else new_value - old_value))
        if delta is None:
            continue
        paired.append((task['group_id'], delta))
        if delta > 0:
            gained.append(tid)
        if delta < 0:
            lost.append(tid)
        conventional_delta = int(after['conventional']['answer_correct']) - int(before['conventional']['answer_correct'])
        if conventional_delta > 0:
            conventional_gained.append(tid)
        if conventional_delta < 0:
            conventional_lost.append(tid)
        if after['reference_coverage'] > before['reference_coverage'] and not after['answer_exact_correct']:
            extra_coverage_no_gain.append(tid)
        for row in (before, after):
            if row['sourceroi_deterministic_block'] != (row['conventional']['status'] == 'BLOCK'):
                detection_differences.append({'task_id': tid, 'arm': row['arm'],
                                              'sourceroi_block': row['sourceroi_deterministic_block'],
                                              'conventional_status': row['conventional']['status']})
    execution = output / 'execution.json'
    summary = {
        'protocol_id': protocol['id'], 'cohort': protocol['cohort'], 'questions': len(tasks),
        'real_model_generations': sum(a.get('confirmed_server_completions', 0) for a in audits),
        'dispatched_attempts': sum(a.get('dispatched_attempts', 0) for a in audits),
        'elapsed_seconds': read(execution)['elapsed_seconds'] if execution.exists() else None,
        'reconciled_scored_records': len(results), 'audits': audits,
        'metrics': {arm: metrics([output_rows[key] for key in results if key[0] == arm]) for arm in ARMS},
        'paired_annotated_count': len(paired), 'delta_exact_accuracy': mean(v for _, v in paired) if paired else None,
        'paired_group_bootstrap_95': paired_interval(paired),
        'paired_secondary': {field: {'pairs': len(items), 'delta_mean': mean(v for _, v in items),
                                     'group_bootstrap_95': paired_interval(items)}
                             for field, items in secondary.items()},
        'scoring_script_sha256': sha(Path(__file__).read_bytes()),
        'improvements': gained, 'regressions': lost, 'reference_coverage_gain_candidate_wrong': extra_coverage_no_gain,
        'conventional': conventional_results, 'deterministic_block_differences': detection_differences,
        'conventional_answer_improvements': conventional_gained,
        'conventional_answer_regressions': conventional_lost,
        'source_impact_validation': 'No source interventions or independently adjudicated source-impact labels',
        'workflow_time_savings': None,
        'independent_semantic_review': 'PENDING', 'external_spend_usd': 0,
        'release_authorized': False, 'automatically_applied': False, 'pilot': 'NO-GO',
    }
    if destination is None:
        destination = output
    else:
        destination.mkdir(parents=True, exist_ok=False)
    write_once(destination / 'per-question.json', list(output_rows.values()))
    write_once(destination / 'pairs.json', pair_rows)
    write_once(destination / 'review-packet.json', review)
    write_once(destination / 'review-key.json', mapping)
    write_once(destination / 'summary.json', summary)
    print(f"Recorded {len(results)} results and {len(paired)} annotated pairs", flush=True)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--source', type=Path, default=SOURCE)
    args = parser.parse_args()
    summarize_run(args.source, args.run, args.destination)
