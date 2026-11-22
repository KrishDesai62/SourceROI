"""Mechanism tests for complementary tail protection, without benchmark labels."""
from copy import deepcopy
from sourceroi.live.linked_retrieval import title_bridge
from sourceroi.live.policies import validate_policy


def rows():
    def c(i,title,text):
        return {'id':f's::{i}#chunk0','document_id':f's::{i}','source_id':'s','title':title,'text':text,'score':10-i}
    return [c(0,'Amber Harbor Lake','Amber Harbor Lake is in Cedar District. Harbor Lake also has visitor facilities.'),
            c(1,'West Lake','West Lake visitor facilities and fishing.'),
            c(2,'East Lake','East Lake visitor facilities and fishing.'),
            c(3,'North Lake','North Lake visitor facilities and fishing.'),
            c(4,'Cedar District','The district population is 842.'),
            c(5,'Harbor Lake','Harbor Lake has visitor facilities.')]


def test_complementary_tail_survives_nested_title_candidate():
    pool=rows();before=deepcopy(pool);q='What is the population of the district containing Amber Harbor Lake?'
    cfg={'sources':[{'id':'s'}],'settings':{'max_chunks':5}}
    common={'name':'title_bridge','k':5,'base_k':5,'growth':.25}
    legacy,_=title_bridge(q,pool,pool,cfg,{**common,'mode':'replace'})
    fixed,trace=title_bridge(q,pool,pool,cfg,{**common,'mode':'protected'})
    assert pool[4]['id'] not in {c['id'] for c in legacy}
    assert [c['id'] for c in fixed]==[c['id'] for c in pool[:5]]
    assert trace['replacement_guard'] and len(fixed)==5
    assert pool==before


def test_guard_still_allows_unlinked_tail_replacement():
    pool=rows();pool[0]['text']='Amber Harbor Lake was designed by Cedar District. Harbor Lake has visitor facilities.'
    pool[4]['title']='Unrelated Directory'
    cfg={'sources':[{'id':'s'}],'settings':{'max_chunks':5}}
    selected,trace=title_bridge('Where is Amber Harbor Lake?',pool,pool,cfg,
        {'name':'title_bridge','mode':'protected','k':5,'base_k':5,'growth':.25})
    assert not trace['replacement_guard']
    assert pool[5]['id'] in {c['id'] for c in selected}
    assert len(selected)<=5
    assert sum(len(c['text']) for c in selected)<=trace['context_character_cap']


def test_new_mode_is_opt_in_and_validated():
    validate_policy({'name':'title_bridge','mode':'protected','k':5,'base_k':5,'growth':.25})
    pool=rows();cfg={'sources':[{'id':'s'}],'settings':{'max_chunks':5}}
    for mode in ['replace','protected']:
        selected,_=title_bridge('Amber Harbor Lake?',pool,pool,cfg,{'name':'title_bridge','mode':mode,'k':5,'base_k':5,'growth':.25})
        assert all(c is next(p for p in pool if p['id']==c['id']) for c in selected)
