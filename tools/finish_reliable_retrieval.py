"""Sequential verification driver after full tests, preserving every process log."""
import argparse,json,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def finish(out,wait):
    if wait:
        deadline=time.monotonic()+2400
        while time.monotonic()<deadline:
            text=(out/'tests-full.txt').read_text()
            if ' passed in ' in text:break
            if ' failed' in text and ('short test summary' in text or 'ERRORS' in text):raise RuntimeError('Full suite failed; inspect preserved output')
            time.sleep(5)
        else:raise RuntimeError('Full suite still incomplete; no timing run started')
        time.sleep(2)
    amendment=json.loads((out/'execution-amendment.json').read_text())
    import hashlib
    assert hashlib.sha256((ROOT/'sourceroi/live/runtime_resources.py').read_bytes()).hexdigest()==amendment['runtime_after_sha256']
    py=sys.executable;relative=str(out.relative_to(ROOT))
    commands=[
        ('evaluation.txt',[py,'tools/reliable_retrieval_sprint.py','evaluate','--output',relative]),
        ('decisions.txt',[py,'tools/reliable_retrieval_sprint.py','decisions','--output',relative]),
        ('tests-workflow.txt',[py,'-m','pytest','-q','tests/test_reliable_workflow.py']),
        ('replay.txt',[py,'tools/replay_reliable_retrieval.py','--source',relative,'--output',relative+'/offline-replay']),
        ('tests-full.txt',[py,'-m','pytest','-q']),
        ('report.txt',[py,'tools/report_reliable_retrieval.py','--output',relative])]
    for logfile,cmd in commands:
        with (out/'execution-driver.jsonl').open('a') as f:f.write(json.dumps({'argv':cmd,'stdout_stderr':logfile,'start_unix':time.time()})+'\n')
        print('starting',logfile,flush=True)
        with (out/logfile).open('x') as f:subprocess.run(cmd,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,check=True)
        print('completed',logfile,flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);ap.add_argument('--wait-full-tests',action='store_true');a=ap.parse_args();finish(a.output.resolve(),a.wait_full_tests)
