"""Register a reconciled local diagnostic for inspection in the existing Run History."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sourceroi.live import db
from sourceroi.live.config import read_config
from sourceroi.live.data_ci import digest
from sourceroi.live.experiment import reconcile
from sourceroi.live.ingest import scan_sources
from sourceroi.live.workspace_lock import workspace_lock


def register(project, folder):
    protocol = json.loads((folder/'protocol.json').read_text())
    report = json.loads((folder/'results.json').read_text())
    audit = reconcile(folder/'runtime')
    if (audit != report.get('native_audit') or audit['status'] != 'RECONCILED'
            or audit['runtime_kind'] != 'native_instrumented' or report['failure']
            or report['release_authorized'] is not False or report['automatically_applied'] is not False
            or protocol['id'] != digest({k: v for k, v in protocol.items() if k != 'id'})):
        raise ValueError('Only reconciled native diagnostics with intact bindings can be displayed')
    with workspace_lock(project):
        cfg = read_config(project)
        docs, chunks = scan_sources(cfg)
        if (protocol['manifest'] != {d['id']: d['fingerprint'] for d in docs}
                or protocol['passages_sha256'] != digest(chunks)):
            raise ValueError('Diagnostic source snapshot differs from this workspace')
        identifier = db.begin(cfg, 'local_p1_'+protocol['system_type'].lower(), [])
        db.finish(cfg, identifier, {**report, 'kind': 'local_system_diagnostic', 'protocol': protocol})
    return identifier


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('run', type=Path)
    args = parser.parse_args()
    print(register(args.project, args.run))
