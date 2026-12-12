import pytest

from sourceroi.live.dependency_impact import Change, Edge, ImpactGraph, Task, conventional


def test_cross_system_cycle_provenance_and_direct_comparator():
    tasks = [Task('answer','AGENT',('tool:lookup',),'bounded'),
             Task('other','RAG',('doc:manual',),'bounded')]
    edges = [Edge('doc:api','schema:lookup','configured','manifest-v1'),
             Edge('schema:lookup','tool:lookup','observed','trace-v1'),
             Edge('tool:lookup','schema:lookup','inferred','hypothesis-v1')]
    change = Change(('doc:api',),('AGENT','RAG'))
    result = ImpactGraph(tasks,edges).select(change)
    assert set(result['selected']) == {'answer'} and not result['release_authorized']
    path, = result['selected']['answer']['paths']
    assert path['root'] == 'doc:api'
    assert [edge['confidence'] for edge in path['edges']] == ['configured','observed','configured']
    assert not conventional(tasks,change)


def test_global_and_missing_history_are_conservative():
    tasks = [Task('model','MODEL',(),'bounded'),Task('rag','RAG',(),'missing')]
    graph = ImpactGraph(tasks,[])
    assert set(graph.select(Change(('model:weights',),('MODEL','RAG'),True))['selected']) == {'model','rag'}
    assert set(graph.select(Change(('doc:other',),('MODEL','RAG')))['selected']) == {'rag'}
    assert conventional(tasks,Change(('doc:other',),('MODEL','RAG'))) == {'rag'}


def test_graph_requires_provenance_and_valid_scope():
    with pytest.raises(ValueError,match='provenance'):
        ImpactGraph([], [Edge('doc:x','doc:y','observed','')])
    with pytest.raises(ValueError,match='scope'):
        ImpactGraph([], []).select(Change(('x',),()))
