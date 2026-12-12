import pytest

from sourceroi.live.dependency_impact import Change, Task
from sourceroi.live.versioned_dependencies import Binding, Dependencies, ReverseIndex, observation

NOW = '2026-11-24T12:00:00+00:00'
DOC = 'doc:counts'
TOOL = 'tool:lookup'


def make():
    tasks = [Task('one','AGENT',(TOOL,),'bounded'),Task('two','RAG',(),'missing')]
    versions = {DOC:'1',TOOL:'1','task:one':'1','task:two':'1'}
    edge = Binding(DOC,TOOL,'1','1','observed','artifact:one',NOW)
    graph = Dependencies(tasks,[edge],versions)
    return graph, edge, versions


def test_version_staleness_and_explicit_scoped_exclusions():
    graph, _, _ = make()
    change = Change(('doc:unrelated',),('AGENT',))
    assert not graph.graph(change,conservative=True)
    original_id = graph.snapshot()['id']
    graph.update({DOC:'2'})
    decision = graph.decision(change)
    assert set(decision['selected']) == {'one'}
    assert decision['selected']['one']['reasons'] == ['stale_or_incomplete_dependency']
    assert decision['excluded'] == {'two':'out_of_scope'}
    assert decision['stale_bindings'][0]['prerequisite_version'] == '1'
    assert decision['snapshot_id'] != original_id and not decision['release_authorized']


def test_incremental_add_remove_preserves_policy_equivalence_and_invalidates():
    graph, old, _ = make()
    index = ReverseIndex(graph)
    former = Change((DOC,),('AGENT',))
    assert set(graph.graph(former)) == index.select(former) == {'one'}
    new = Binding('doc:replacement',TOOL,'2','1','configured','artifact:two',NOW)
    roots = graph.update({'doc:replacement':'2'},add=[new],remove=[old])
    index.refresh(roots)
    assert set(graph.graph(former)) == index.select(former,conservative=False) == set()
    assert set(graph.graph(former,conservative=True)) == index.select(former) == {'one'}
    assert graph.snapshot()['invalidated_tasks'] == ['one']
    graph.update({},reviewed_tasks=['one'])
    assert not index.select(former)
    replacement = Change(('doc:replacement',),('AGENT',))
    assert index.select(replacement)==set(graph.graph(replacement))=={'one'}
    assert graph.graph(replacement)['one']['paths'][0]['edges'][0]['provenance']=='artifact:two'


def test_trace_projection_rejects_unknown_ids_and_arbitrary_text():
    _, _, versions = make()
    with pytest.raises(ValueError,match='Unregistered trace dependency'):
        observation('one',['tenant-other:secret'],versions,artifact='x',observed_at=NOW)
    with pytest.raises(ValueError,match='artifact identifier'):
        observation('one',[DOC],versions,artifact='body\ntext',observed_at=NOW)
    projected, = observation('one',[DOC,DOC],versions,artifact='receipt-1',observed_at=NOW)
    assert projected.prerequisite_version=='1' and projected.provenance=='receipt-1'


def test_invalid_binding_and_scope_fail_closed():
    with pytest.raises(ValueError,match='Invalid versioned dependency'):
        Binding(DOC,TOOL,'1','1','observed','source','2026-11-24')
    graph, _, _ = make()
    with pytest.raises(ValueError,match='Invalid change scope'):
        ReverseIndex(graph).select(Change((DOC,),()))


def test_isolated_task_root_has_equivalent_index_and_graph():
    graph = Dependencies([Task('only','RAG',(),'bounded')],[],{'task:only':'1'})
    change = Change(('task:only',),('RAG',))
    assert ReverseIndex(graph).select(change) == set(graph.graph(change)) == {'only'}


def test_receipt_projection_has_only_sha_and_registered_endpoints():
    from sourceroi.live.versioned_dependencies import observe_receipt
    _, _, versions = make()
    with pytest.raises(ValueError, match='SHA-256'):
        observe_receipt('one',[DOC],versions,receipt_sha256='authorization=secret',observed_at=NOW)
    projected, = observe_receipt('one',[DOC],versions,receipt_sha256='f'*64,observed_at=NOW)
    assert projected.provenance == 'sha256:'+'f'*64
    assert projected.consumer == 'task:one'


def test_posthoc_value_audit_distinguishes_format_from_changed_fact():
    from tools.summarize_versioned_efficiency import value_judgment
    task = {'metric':'attempts','expected':'13'}
    assert value_judgment({'raw':'{"fields":{"registered_attempts":13}}'},task) == 'correct'
    assert value_judgment({'raw':'{"fields":{"answer":14}}'},task) == 'incorrect_value'
    assert value_judgment({'raw':'{"fields":{"random":13}}'},task) == 'unresolved'
    assert value_judgment({'raw':'{"fields":{"answer":true}}'},task) == 'unresolved'


def test_inferred_dependency_is_retained_by_both_conservative_selectors():
    graph, _, versions = make()
    inferred = Binding(DOC,'task:two','1','1','inferred','heuristic:topic',NOW)
    graph.update(versions,add=[inferred])
    index = ReverseIndex(graph)
    change = Change(('doc:unrelated',),('AGENT','RAG'))
    assert not graph.graph(change)
    assert set(graph.graph(change,conservative=True)) == index.select(change) == {'two'}
