"""Version-bound diagnostic dependency maintenance and equivalent reverse indexing."""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from datetime import datetime
import re

from .data_ci import digest
from .dependency_impact import SYSTEMS, Edge, ImpactGraph, Task


@dataclass(frozen=True)
class Binding:
    prerequisite: str
    consumer: str
    prerequisite_version: str
    consumer_version: str
    confidence: str
    provenance: str
    observed_at: str

    def __post_init__(self):
        when = datetime.fromisoformat(self.observed_at)
        if (when.utcoffset() is None or self.confidence not in ('observed','configured','inferred','unknown')
                or not all((self.prerequisite,self.consumer,self.prerequisite_version,
                            self.consumer_version,self.provenance))):
            raise ValueError('Invalid versioned dependency')

    def edge(self):
        return Edge(self.prerequisite,self.consumer,self.confidence,self.provenance)


def observation(task_id, retrieved, versions, *, artifact, observed_at):
    """Accept only pre-validated local trace identifiers. No trace body crosses this boundary."""
    consumer = 'task:'+task_id
    if not artifact or '\n' in artifact or len(artifact) > 240:
        raise ValueError('Expected a bounded artifact identifier')
    if consumer not in versions:
        raise ValueError('Unregistered task version')
    if any(node not in versions for node in retrieved):
        raise ValueError('Unregistered trace dependency')
    return [Binding(node,consumer,versions[node],versions[consumer],'observed',artifact,observed_at)
            for node in sorted(set(retrieved))]


def observe_receipt(task_id, retrieved, versions, *, receipt_sha256, observed_at):
    """Project a caller-verified receipt using only its digest and registered IDs."""
    if not isinstance(receipt_sha256,str) or not re.fullmatch(r'[a-f0-9]{64}',receipt_sha256):
        raise ValueError('A verified SHA-256 receipt identifier is required')
    return observation(task_id,retrieved,versions,artifact='sha256:'+receipt_sha256,
                       observed_at=observed_at)


class Dependencies:
    def __init__(self,tasks,bindings,versions):
        self.tasks = {t.id:t for t in tasks}
        if len(self.tasks)!=len(tasks):
            raise ValueError('Duplicate tasks')
        self.bindings = set(bindings)
        self.versions = dict(versions)
        self.outgoing = defaultdict(set)
        self.incoming = defaultdict(set)
        self.invalidated = set()
        self._selector = None
        self._pairs = defaultdict(set)
        for binding in self.bindings:
            self._pairs[binding.prerequisite,binding.consumer].add(binding)
            self.outgoing[binding.prerequisite].add(binding.consumer)
            self.incoming[binding.consumer].add(binding.prerequisite)
        for task in tasks:
            for direct in task.direct:
                self.outgoing[direct].add('task:'+task.id)
                self.incoming['task:'+task.id].add(direct)

    @staticmethod
    def closure(start, adjacent):
        seen = set(start)
        queue = deque(seen)
        while queue:
            for node in adjacent.get(queue.popleft(),()):
                if node not in seen:
                    seen.add(node)
                    queue.append(node)
        return seen

    def update(self, versions, *, add=(), remove=(), reviewed_tasks=()):
        """Apply a delta. Return roots whose cached reverse entries can change."""
        added, removed = set(add), set(remove)
        if added & self.bindings or not removed <= self.bindings or added & removed:
            raise ValueError('Invalid dependency delta')
        reviewed = set(reviewed_tasks)
        if any(task not in self.tasks or self.tasks[task].coverage != 'bounded' for task in reviewed):
            raise ValueError('Only registered bounded tasks can have invalidation cleared')
        invalidated = self.closure((b.consumer for b in removed), self.outgoing)
        self.invalidated.update(node[5:] for node in invalidated if node.startswith('task:'))
        self.invalidated.difference_update(reviewed)
        pairs = {(b.prerequisite,b.consumer) for b in added|removed}
        roots = {left for left,_ in pairs}
        affected = self.closure(roots,self.incoming)
        self.bindings.difference_update(removed)
        self.bindings.update(added)
        for binding in removed:
            self._pairs[binding.prerequisite,binding.consumer].remove(binding)
        for binding in added:
            self._pairs[binding.prerequisite,binding.consumer].add(binding)
        for left,right in pairs:
            live = self._pairs[left,right]
            task = self.tasks.get(right[5:]) if right.startswith('task:') else None
            direct = task is not None and left in task.direct
            if live or direct:
                self.outgoing[left].add(right)
                self.incoming[right].add(left)
            else:
                self.outgoing[left].discard(right)
                self.incoming[right].discard(left)
            if self._selector is not None:
                entries = [edge for edge in self._selector.outgoing[left] if edge.consumer != right]
                entries.extend(b.edge() for b in live)
                if direct:
                    entries.append(Edge(left,right,'configured','registered direct dependency'))
                self._selector.outgoing[left] = sorted(
                    entries,key=lambda e:(e.consumer,e.confidence,e.provenance))
        self.versions.update(versions)
        return affected | self.closure(roots,self.incoming)

    def stale_bindings(self):
        return {b for b in self.bindings if self.versions.get(b.prerequisite) != b.prerequisite_version
                or self.versions.get(b.consumer) != b.consumer_version}

    def uncertainty(self):
        stale_nodes = {b.consumer for b in self.stale_bindings()}
        stale_nodes.update(b.consumer for b in self.bindings if b.confidence in ('unknown','inferred'))
        downstream = self.closure(stale_nodes,self.outgoing)
        return self.invalidated | {t.id for t in self.tasks.values()
                                   if t.coverage!='bounded' or 'task:'+t.id in downstream}

    def snapshot(self):
        rows = sorted(self.bindings, key=lambda b: tuple(asdict(b).values()))
        state = {'schema_version':1, 'versions':dict(self.versions),
                 'bindings':[asdict(row) for row in rows],
                 'tasks':[asdict(self.tasks[key]) for key in sorted(self.tasks)],
                 'invalidated_tasks':sorted(self.invalidated)}
        return {'id':digest(state),**state}

    def policy(self, change, selected, conservative):
        if not change.systems or not set(change.systems) <= SYSTEMS or any(not root for root in change.roots):
            raise ValueError('Invalid change scope')
        scoped = {t.id for t in self.tasks.values() if t.system in change.systems}
        if change.global_change:
            return scoped
        if conservative:
            selected = selected | self.uncertainty()
        return selected & scoped

    def decision(self, change, *, conservative=True):
        selection = self.graph(change,conservative=conservative)
        return {'snapshot_id':self.snapshot()['id'],'selected':selection,
                'excluded':{t.id:('out_of_scope' if t.system not in change.systems
                                  else 'no_reachable_dependency_under_current_policy')
                            for t in self.tasks.values() if t.id not in selection},
                'stale_bindings': [asdict(b) for b in sorted(
                    self.stale_bindings(),key=lambda b:tuple(asdict(b).values()))],
                'release_authorized':False}

    def graph(self, change, *, conservative=False):
        if self._selector is None:
            tasks = [Task(t.id,t.system,t.direct,'bounded') for t in self.tasks.values()]
            self._selector = ImpactGraph(tasks,[b.edge() for b in self.bindings])
        explanation = self._selector.select(change)['selected']
        selected = self.policy(change,set(explanation),conservative)
        for task in selected-explanation.keys():
            explanation[task] = {'reasons':['stale_or_incomplete_dependency'],'paths':[]}
        return {task:explanation[task] for task in selected}


class ReverseIndex:
    """Materialize root-to-task reachability and update only predecessor roots."""
    def __init__(self, graph):
        self.graph = graph
        self.entries = {}
        self.refresh(set(graph.outgoing) | set(graph.incoming) | {'task:'+key for key in graph.tasks})

    def refresh(self, roots):
        for root in roots:
            reachable = self.graph.closure((root,),self.graph.outgoing)
            self.entries[root] = {node[5:] for node in reachable if node.startswith('task:')}

    def select(self, change, *, conservative=True):
        found = set().union(*(self.entries.get(root,set()) for root in change.roots))
        return self.graph.policy(change,found,conservative)
