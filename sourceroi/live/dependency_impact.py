"""Diagnostic propagation over registered dependencies, with explicit coverage limits."""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Literal

System = Literal['MODEL', 'RAG', 'AGENT']
Confidence = Literal['observed', 'configured', 'inferred', 'unknown']
SYSTEMS = {'MODEL', 'RAG', 'AGENT'}
LEVELS = {'observed', 'configured', 'inferred', 'unknown'}


@dataclass(frozen=True)
class Edge:
    prerequisite: str
    consumer: str
    confidence: Confidence
    provenance: str


@dataclass(frozen=True)
class Task:
    id: str
    system: System
    direct: tuple[str, ...]
    coverage: Literal['bounded', 'incomplete', 'missing']


@dataclass(frozen=True)
class Change:
    roots: tuple[str, ...]
    systems: tuple[System, ...]
    global_change: bool = False


class ImpactGraph:
    def __init__(self, tasks: list[Task], edges: list[Edge]):
        self.tasks = {task.id: task for task in tasks}
        if (len(self.tasks) != len(tasks)
                or any(not task.id or task.system not in SYSTEMS
                       or task.coverage not in ('bounded', 'incomplete', 'missing') for task in tasks)):
            raise ValueError('Invalid task registry')
        self.outgoing = defaultdict(list)
        for edge in edges:
            if not all((edge.prerequisite, edge.consumer, edge.provenance)) or edge.confidence not in LEVELS:
                raise ValueError('A dependency needs two identities, provenance and confidence')
            self.outgoing[edge.prerequisite].append(edge)
        for task in tasks:
            for node in task.direct:
                self.outgoing[node].append(Edge(node, 'task:'+task.id, 'configured', 'registered direct dependency'))
        for edges_for_node in self.outgoing.values():
            edges_for_node.sort(key=lambda e: (e.consumer, e.confidence, e.provenance))

    def select(self, change: Change) -> dict:
        if not change.systems or not set(change.systems) <= SYSTEMS or any(not root for root in change.roots):
            raise ValueError('Invalid change scope')
        evidence = defaultdict(list)
        if not change.global_change:
            # Keep one deterministic shortest witness per root and reachable node.
            for root in sorted(set(change.roots)):
                paths = {root: ()}
                queue = deque([root])
                while queue:
                    node = queue.popleft()
                    if node.startswith('task:'):
                        evidence[node.removeprefix('task:')].append((root, paths[node]))
                    for edge in self.outgoing.get(node, ()):
                        if edge.consumer in paths:
                            continue
                        paths[edge.consumer] = (*paths[node], edge)
                        queue.append(edge.consumer)
        selected = {}
        for task in self.tasks.values():
            if task.system not in change.systems:
                continue
            witnesses = evidence.get(task.id, ())
            reasons = ['dependency_path'] if witnesses else []
            if change.global_change:
                reasons.append('global_configuration_change')
            if task.coverage != 'bounded':
                reasons.append('incomplete_dependency_coverage')
            if reasons:
                selected[task.id] = {
                    'reasons': reasons, 'paths': [{'root': root, 'edges': [
                        {'prerequisite': edge.prerequisite, 'consumer': edge.consumer,
                         'confidence': edge.confidence, 'provenance': edge.provenance}
                        for edge in path]} for root, path in witnesses]
                }
        return {'selected': selected, 'release_authorized': False}


def conventional(tasks: list[Task], change: Change) -> set[str]:
    roots = set(change.roots)
    return {task.id for task in tasks if task.system in change.systems and
            (change.global_change or task.coverage != 'bounded' or roots.intersection(task.direct))}
