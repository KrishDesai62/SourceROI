"""Read-only overlay for former 0/4 RAG and MODEL diagnostics."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sourceroi.live.component_grading import assess
from sourceroi.live.experiment import reconcile, sha, write_once
from sourceroi.live.request_parity import validate_request

ROOT = Path('benchmarks/p1-evaluation')


def read(p):
    return json.loads(p.read_text())


def audit(output):
    observations = []
    corrected = []
    for name in ('RAG-initial', 'RAG', 'MODEL-initial', 'MODEL'):
        folder = ROOT / name
        plan = read(folder/'protocol.json')
        result = read(folder/'results.json')
        assert reconcile(folder/'runtime')['status'] == 'RECONCILED'
        tasks = {t['id']: t for t in plan['selected_tasks']}
        number = 0
        for arm, rows in result['arms'].items():
            for row in rows:
                number += 1
                requests = folder/'runtime/requests'
                raw_artifact = requests/f'{number:03}-response.json'
                choice = json.loads(read(raw_artifact)['body'])['choices'][0]
                raw = choice['message']['content']
                task = tasks[row['id']]
                context = row.get('retrieved_evidence')
                wire = read(requests/f'{number:03}-request.json')
                model = {**plan['model'], **({'compact_source_ids': False} if name == 'RAG' else {})}
                if name.startswith('MODEL'):
                    model['max_output_tokens'] = 150
                validate_request(model, wire, context=context, envelope='json_object')
                alias = {str(i+1): c['id'] for i,c in enumerate(context or [])} if model['compact_source_ids'] else {}
                rating = assess(task, raw, retrieved=context, aliases=alias, historical=True,
                                finish_reason=choice['finish_reason'])
                statuses = [field['status'] for field in rating['fields'].values()]
                observations.append({'run':name, 'arm':arm, 'task_id':row['id'], 'question':task['question'],
                                     'legacy_correct':row['correct'], 'legacy_format_valid':row.get('json_format_valid',
                                         row.get('result',{}).get('status') == 'completed'),
                                     'result':rating, 'response_sha256':sha(raw_artifact.read_bytes()),
                                     'labels': {'missing_components':'missing' in statuses,
                                                'assigned_component_mismatch':'incorrect' in statuses,
                                                'complete_content_despite_legacy_score':rating['content_correct'] and not row['correct'],
                                                'missing_reference_evidence':False in (rating['retrieved_quote_hits'] or []),
                                                'citation_ids_invalid_or_missing':rating['citation_ids_valid'] is False,
                                                'criterion_ambiguity_review_required':True,
                                                'reasoning_failure_confirmed':None}})
        corrected.append({'historical_protocol':plan['id'], 'run':name,
                          'effective_model_controls':model, 'requests_verified':number,
                          'prior_artifacts_modified':False})
    output.mkdir(parents=True, exist_ok=False)
    write_once(output/'historical-overlay.json',observations)
    write_once(output/'protocol-addendum.json',corrected)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('output',type=Path)
    audit(ap.parse_args().output)
