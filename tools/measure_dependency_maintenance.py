"""Deterministic scale fixture for incremental updates and equivalent selection."""
import argparse
from pathlib import Path
import statistics
import sys
import time
import tracemalloc

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sourceroi.live.dependency_impact import Change, Task
from sourceroi.live.experiment import write_once
from sourceroi.live.versioned_dependencies import Binding, Dependencies, ReverseIndex

WHEN='2026-11-24T12:00:00+00:00'


def one(size, indexed):
    tasks=[Task(str(i),'RAG',(f'tool:{i//4}',),'bounded') for i in range(size)]
    bindings=[Binding(f'doc:{i}',f'tool:{i}','1','1','configured',f'fixture-{i}',WHEN)
              for i in range((size+3)//4)]
    versions={node:'1' for b in bindings for node in (b.prerequisite,b.consumer)}
    tracemalloc.start()
    start=time.perf_counter()
    graph=Dependencies(tasks,bindings,versions)
    index=ReverseIndex(graph) if indexed else None
    if not index:
        graph.graph(Change(('doc:0',),('RAG',)))
    build=time.perf_counter()-start
    _,peak=tracemalloc.get_traced_memory()
    tracemalloc.stop()
    updates, queries=[],[]
    output=[]
    for i in range(30):
        target=i % len(bindings)
        old=bindings[target]
        new=Binding(old.prerequisite, f'tool:{(target+1)%len(bindings)}','1','1',
                    'configured',f'delta-{i}',WHEN)
        start=time.perf_counter()
        roots=graph.update({},add=[new],remove=[old])
        if index:
            index.refresh(roots)
        updates.append(time.perf_counter()-start)
        bindings[target]=new
        change=Change((old.prerequisite,),('RAG',))
        start=time.perf_counter()
        output.append(sorted(index.select(change) if index else graph.graph(change,conservative=True)))
        queries.append(time.perf_counter()-start)
    return {'build_seconds_with_tracemalloc':build,'build_peak_python_bytes':peak,
            'median_update_seconds':statistics.median(updates),
            'median_query_seconds':statistics.median(queries)},output


def run(out):
    results={}
    for size in (48,480,4800):
        graph,a=one(size,False)
        index,b=one(size,True)
        if a!=b:
            raise ValueError('Strategies received equivalent data but differed')
        results[str(size)]={'graph':graph,'reverse_index':index,'paired_updates':len(a)}
    write_once(out,results)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('output',type=Path)
    run(ap.parse_args().output)
