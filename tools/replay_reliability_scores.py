"""Re-score frozen native RAG responses and preserve original conclusions separately."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sourceroi.live.component_grading import assess
from sourceroi.live.experiment import reconcile, write_once
from sourceroi.live.request_parity import validate_request


def replay(run, destination):
    protocol = json.loads((run/'protocol.json').read_text())
    tasks = {t['id']:t for t in protocol['tasks']}
    names = ('baseline-run','exhaustive','conventional','sourceroi')
    results = {}
    for name in names:
        folder = run/name
        assert reconcile(folder/'runtime')['status'] == 'RECONCILED'
        prior = json.loads((folder/'results.json').read_text())
        rows = []
        for row in prior['rows']:
            number = row['request_number']
            ledger = folder/'runtime/requests'
            body = json.loads((ledger/f'{number:03}-request.json').read_text())
            captured = json.loads((ledger/f'{number:03}-response.json').read_text())
            choice = json.loads(captured['body'])['choices'][0]
            if choice['message']['content'] != row['raw']:
                raise ValueError('Stored result differs from native response')
            context = row['context']
            validate_request(protocol['model'],body,context=context,envelope='json_object')
            new = assess(tasks[row['id']],row['raw'],retrieved=context,
                         aliases={str(i+1):c['id'] for i,c in enumerate(context)},
                         finish_reason=choice['finish_reason'])
            rows.append({'task_id':row['id'],'native_request':number,
                         'original':row['rating'],'replayed':new})
        results[name] = rows
    write_once(destination,results)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('run',type=Path)
    ap.add_argument('destination',type=Path)
    args = ap.parse_args()
    replay(args.run,args.destination)
