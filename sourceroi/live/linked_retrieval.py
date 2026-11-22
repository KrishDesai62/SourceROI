"""Bounded question-only lexical reranking and title-link expansion.

These are retrieval heuristics, not fact/authority resolution. Original evidence
objects are returned unchanged. No annotations, expected answers or task IDs.
"""
from collections import Counter,defaultdict
import math
import re
from .retrieve import tokens,search,STOP


def normalized(text):return ' '.join(re.findall(r'[^\W_]+',text.casefold()))


def _base(ranked,cfg,policy):
    count=policy.get('base_k',int(cfg.get('settings',{}).get('max_chunks',5)))
    original=ranked[:count]
    cap=math.floor(sum(len(c['text']) for c in original)*(1+policy.get('growth',.25)))
    return original,cap


def _finish(question,original,proposed,cfg,policy,cap,trace):
    from .evidence_contract import precheck
    _,screen=precheck(question,original,cfg,None,cfg.get('_task_scope'))
    # Reranking must never hide an already detected disagreement or unknown
    # applicability. Append policies already retain the complete base prefix.
    if screen['potential_conflicts'] or screen['unknown_applicability_ids']:
        if policy.get('mode','append')!='append':proposed=list(original)
        trace['uncertain_original_retained']=True
    selected=[];seen=set();used=0
    for chunk in proposed:
        if chunk['id'] in seen:continue
        if len(selected)>=policy.get('k',5):break
        if used+len(chunk['text'])>cap:continue
        selected.append(chunk);seen.add(chunk['id']);used+=len(chunk['text'])
    return selected,{**trace,'original_ids':[c['id'] for c in original],
        'context_character_cap':cap,'potential_conflicts_preserved':screen['potential_conflicts'],
        'quality':'Lexical retrieval heuristic; no semantic verification or release authority'}


def title_bridge(question,ranked,pool,cfg,policy):
    original,cap=_base(ranked,cfg,policy)
    if not original:return [],{'original_ids':[],'linked_evidence':[],'potential_conflicts_preserved':[]}
    bydoc=defaultdict(list);order={c['id']:i for i,c in enumerate(pool)}
    for chunk in pool:bydoc[chunk['document_id']].append(chunk)
    scores={c['id']:c.get('score',0) for c in ranked}
    best={did:max(parts,key=lambda c:(scores.get(c['id'],0),-order[c['id']])) for did,parts in bydoc.items()}
    aliases={}
    ignored=STOP|{'who','which','where','when','does','did','both','other','current'}
    for did,chunk in best.items():
        title=chunk['title'];values={normalized(title),normalized(re.sub(r'\s*\([^)]*\)\s*$','',title))}
        aliases[did]=[v for v in values if len(v)>=4 and set(v.split())-ignored]
    question_text=' '+normalized(question)+' '
    anchors=[]
    for did,values in aliases.items():
        hit=max((v for v in values if ' '+v+' ' in question_text),key=len,default=None)
        if hit:anchors.append((did,hit))
    anchors.sort(key=lambda pair:(-len(pair[1].split()),-len(pair[1]),-scores.get(best[pair[0]]['id'],0),pair[0]))
    seed_ids=[did for did,_ in anchors[:2]] or list(dict.fromkeys(c['document_id'] for c in original))[:2]
    links={}
    for seed in seed_ids:
        text=' '+normalized(' '.join(c['text'] for c in bydoc[seed]))+' '
        for did,values in aliases.items():
            if did==seed:continue
            hit=max((v for v in values if ' '+v+' ' in text),key=len,default=None)
            if not hit:continue
            # Prefer specific multi-word entities over ubiquitous one-word places.
            specificity=len(hit.split())+min(len(hit),80)/80
            value=specificity+.2*scores.get(best[did]['id'],0)/max(1,ranked[0].get('score',1))
            if did not in links or value>links[did]['value']:
                links[did]={'document_id':did,'from_document':seed,'title_match':hit,'value':value,
                            'seed_chunk_ids':[c['id'] for c in bydoc[seed]]}
    original_docs={c['document_id'] for c in original}
    direct=[best[did] for did,_ in anchors if did not in original_docs]
    linked=[best[did] for did in sorted(links,key=lambda did:(-links[did]['value'],did)) if did not in original_docs]
    mode=policy.get('mode','append')
    if mode=='anchor':
        anchor_docs={did for did,_ in anchors}
        reranked=sorted(ranked,key=lambda c:(-(c.get('score',0)*(2.5 if c['document_id'] in anchor_docs else 1)),c['id']))
        proposed=reranked
    elif mode in ('replace','protected'):
        # A lower-ranked passage may already be the complementary title-linked
        # hop. Preserve it rather than trusting a different lexical title hit.
        # This is a question/source-only uncertainty guard, not proof that other
        # replacements preserve evidence. Keep legacy replace reproducible.
        protected_docs=set(links)|{did for did,_ in anchors}
        guarded=mode=='protected' and original[-1]['document_id'] in protected_docs
        proposed=original if guarded else original[:max(0,len(original)-1)]+direct[:1]+linked[:1]+original+ranked
    else:proposed=original+direct+linked
    return _finish(question,original,proposed,cfg,policy,cap,
        {'title_anchors':[{'document_id':d,'title_match':a} for d,a in anchors],
         'linked_evidence':list(links.values()),
         'replacement_guard':bool(mode=='protected' and original[-1]['document_id'] in (set(links)|{d for d,_ in anchors})),
         'expansion_method':'Exact normalized source-title mentions, not semantic links'})


def prf_budget(question,ranked,pool,cfg,policy):
    """Competent conventional pseudo-relevance feedback, same additive budget."""
    original,cap=_base(ranked,cfg,policy)
    if not original:return [],{'potential_conflicts_preserved':[]}
    bags=[Counter(tokens(c['text'])) for c in pool];df=Counter(t for bag in bags for t in bag)
    query=set(tokens(question));feedback=Counter(t for c in original[:2] for t in tokens(c['text']) if t not in query and t.isalpha() and len(t)>3)
    terms=sorted(feedback,key=lambda t:(-feedback[t]*math.log(1+len(pool)/max(1,df[t])),t))[:8]
    expanded=search(' '.join([question]+terms),pool,k=min(100,len(pool)))
    qscore={c['id']:c.get('score',0)/max(1,ranked[0].get('score',1)) for c in ranked}
    escore={c['id']:c.get('score',0)/max(1,expanded[0].get('score',1)) for c in expanded} if expanded else {}
    candidates={c['id']:c for c in ranked+expanded}
    reranked=sorted(candidates.values(),key=lambda c:(-(qscore.get(c['id'],0)+.35*escore.get(c['id'],0)),c['id']))
    return _finish(question,original,original+reranked,cfg,policy,cap,{'feedback_terms':terms,'expansion_method':'Conventional IDF-weighted pseudo-relevance feedback'})


def mmr(question,ranked,pool,cfg,policy):
    original,cap=_base(ranked,cfg,policy);selected=[]
    signatures={c['id']:set(tokens(c['text'])) for c in ranked};remaining=list(ranked)
    weight=policy.get('relevance_weight',.7);maximum=max(1,ranked[0].get('score',1)) if ranked else 1
    while remaining and len(selected)<policy.get('k',5):
        def utility(chunk):
            words=signatures[chunk['id']]
            similarity=max((len(words&signatures[c['id']])/max(1,len(words|signatures[c['id']])) for c in selected),default=0)
            return weight*chunk.get('score',0)/maximum-(1-weight)*similarity
        best=max(remaining,key=lambda c:(utility(c),c['id']));selected.append(best);remaining.remove(best)
    return _finish(question,original,selected,cfg,{**policy,'mode':'rerank'},cap,{'expansion_method':'Conventional maximal marginal relevance'})


def ranked_budget(question,ranked,pool,cfg,policy):
    original,cap=_base(ranked,cfg,policy)
    return _finish(question,original,original+ranked,cfg,policy,cap,{'expansion_method':'Conventional ranked fill under identical additive character budget'})
