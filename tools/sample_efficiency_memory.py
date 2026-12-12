"""Sample RSS from known native runtime PIDs without collecting process arguments."""
import argparse
import json
from pathlib import Path
import subprocess
import time


def sample(root, maximum_seconds):
    with (root/'sampled-native-rss.jsonl').open('x') as stream:
        until = time.monotonic() + maximum_seconds
        while time.monotonic() < until and not (root/'summary.json').exists():
            for manifest in root.glob('*/runtime/runtime-start.json'):
                if (manifest.parent/'worker-exit.json').exists():
                    continue
                try:
                    pid = json.loads(manifest.read_text())['runtime_pid']
                    sample = subprocess.run(['/bin/ps','-p',str(pid),'-o','rss=','-o','comm='],
                                            capture_output=True,text=True,timeout=2)
                    fields = sample.stdout.strip().split(maxsplit=1)
                except (OSError,ValueError,subprocess.SubprocessError):
                    continue
                if len(fields)==2 and fields[0].isdigit() and fields[1].endswith('llama-server'):
                    stream.write(json.dumps({'session':manifest.parts[-3],'rss_kib':int(fields[0])})+'\n')
                    stream.flush()
            time.sleep(1)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('run',type=Path)
    ap.add_argument('--maximum-seconds',type=int,default=480)
    a = ap.parse_args()
    sample(a.run,a.maximum_seconds)
