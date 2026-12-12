"""Evaluate the actual offline Copilot QA against frozen public SEC-derived inputs."""
import argparse
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
import json
from pathlib import Path
import re
import resource
import statistics
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from examples.equity_copilot.bridge import connect_copilot, create_bridge, registered_id
from sourceroi.live.config import read_config
from sourceroi.live.data_ci import digest
from sourceroi.live.dependency_impact import Change, Task
from sourceroi.live.experiment import sha, write_once
from sourceroi.live.versioned_dependencies import Dependencies, ReverseIndex, observe_receipt

TICKERS=('AAPL','AMZN','COST','GOOGL','META','MSFT','NVDA','WMT')
TOPICS=('competition','foreign currency','supply chain','income taxes','operating cash flow','research and development')
AMOUNT=re.compile(r'\b(net sales|revenues?|operating cash flow|capital expenditures) (?:were|was|totaled) (\$\s*[0-9,.]+\s+(?:billion|million))\b',re.I)


def write_lines(path, rows):
    with path.open('x') as f:
        for row in rows:
            f.write(json.dumps(row,ensure_ascii=False)+'\n')


def short_quote(text, start, stop):
    return text[max(0,start-35):min(len(text),stop+60)]


def ref(row, quote):
    if quote not in row['text']:
        raise ValueError('Quote outside registered passage')
    start=row['text'].index(quote)
    return {'passage_id':registered_id(row)+'#chunk0','document_id':registered_id(row),
            'native_id':row['chunk_id'],'accession_number':row['accession_number'],
            'filing_date':row['filing_date'],'source_url':row['source_url'],'quote':quote,
            'start':start,'end':start+len(quote),'text_sha256':sha(row['text'].encode())}


def dataset(rows):
    tasks=[]
    for ticker in TICKERS:
        filings=sorted([row for row in rows if row['ticker']==ticker],
                       key=lambda r:(r['filing_date'],r['chunk_id']))
        dates=sorted({row['filing_date'] for row in filings})
        oldest,newest=dates[0],dates[-1]
        chosen=set()

        def add(name, question, as_of, refs, *, numeric=None):
            tasks.append({'id':f'{ticker}-{name}','ticker':ticker,'as_of':as_of,'question':question,
                          'reference':refs,'numeric':numeric,'status':'developer-registered; review pending',
                          'classification':'citation_and_literal_evidence' if refs else 'closed_snapshot_abstention'})

        for i,topic in enumerate(TOPICS):
            date_for_topic=(oldest,newest)[i%2]
            alternatives=[(row,re.search(re.escape(topic),row['text'],re.I)) for row in filings
                          if row['filing_date']==date_for_topic and row['chunk_id'] not in chosen]
            hit=next(((row,match) for row,match in alternatives if match),None)
            if not hit:
                # A genuine topic with a known literal occurrence, selected before running retrieval.
                hit=next(((row,match) for row in filings if row['filing_date']==date_for_topic
                          and row['chunk_id'] not in chosen for match in [re.search(
                              r'\b(?:competition|financial condition|liquidity|expenses|revenue|cash flows)\b',
                              row['text'],re.I)] if match),None)
            if hit:
                row,match=hit
                chosen.add(row['chunk_id'])
                add(f'topic-{i}',f'What did {ticker} disclose about {match[0].lower()} in the filing dated {date_for_topic}?',
                    date_for_topic,[ref(row,short_quote(row['text'],match.start(),match.end()))])
        numeric=next(((row,m) for row in reversed(filings) for m in [AMOUNT.search(row['text'])] if m),None)
        if numeric:
            row,m=numeric
            parts=m[2].replace('$','').replace(',','').split()
            dollars=str(Decimal(parts[0])*({'million':10**6,'billion':10**9}[parts[1].casefold()]))
            add('amount',f'What amount of {m[1].lower()} is stated in the filing dated {row["filing_date"]}?',
                row['filing_date'],[ref(row,m[0])],
                numeric={'reported_literal':m[2],'exact_decimal_usd':dollars,'rule':'literal USD million/billion scaling; no rounding'})
        cross=[]
        for filing_date in (oldest,newest):
            hit=next(((r,m) for r in filings if r['filing_date']==filing_date
                      for m in [re.search(r'\b(?:risk factors|competition|operations)\b',r['text'],re.I)] if m),None)
            if hit:
                row,m=hit
                cross.append(ref(row,short_quote(row['text'],m.start(),m.end())))
        if len(cross)==2:
            add('two-filings',f'What risk factors or operations did {ticker} disclose in filings dated {oldest} and {newest}?',
                newest,cross)
        cutoff=(date.fromisoformat(oldest)-timedelta(days=1)).isoformat()
        add('before-snapshot',f'What risk factors had {ticker} disclosed by {cutoff}?',cutoff,[])
    return tasks


def snapshot(root, rows, index_module, execution):
    root.mkdir()
    tickers=sorted({r['ticker'] for r in rows})
    for ticker in tickers:
        (root/'sources'/ticker.lower()).mkdir(parents=True)
    manifest={}
    for row in rows:
        if row['text']!=row['text'].strip() or len(row['text'])>6000:
            raise ValueError('Passage cannot be mapped losslessly to SourceROI fixed chunk')
        key=registered_id(row)
        if key in manifest:
            raise ValueError('Duplicated filing passage identity')
        folder,name=key.split('::')
        (root/'sources'/folder/name).write_text(row['text'])
        manifest[key]=sha(row['text'].encode())
    write_lines(root/'rows.jsonl',rows)
    index_module.build_index(root/'rows.jsonl',root/'filings.sqlite')
    write_once(root/'receipt.json',{'registered_manifest':manifest,'execution_identity':execution,
        'rows_sha256':sha((root/'rows.jsonl').read_bytes()),'index_sha256':sha((root/'filings.sqlite').read_bytes())})
    write_once(root/'project.json',{'id':'copilot-offline','benchmark':'benchmark.jsonl',
        'sources':[{'id':t.lower(),'path':'sources/'+t.lower()} for t in tickers],
        'model':{'name':'copilot-extractive','local_only':True,'base_url':'http://127.0.0.1:1/v1'},
        'agent':{'execution_identity':execution},'settings':{'chunk_chars':6000,'overlap_chars':0,'max_chunks':5}})
    (root/'benchmark.jsonl').touch(exist_ok=False)


def score(task,row,trace):
    hits={v['passage_id'] for v in trace['retrieved']}
    cited=set(row['citations'])
    references=task['reference']
    expected={r['passage_id'] for r in references}
    abstained=row['raw_response']['application_status']=='unavailable'
    evidence_ok=bool(expected) and expected<=cited
    strict=(not cited and abstained) if not expected else evidence_ok and not abstained
    return {'id':task['id'],'retrieved':trace['retrieved'],'answer':row['actual'],
        'citations':row['raw_response']['native_citations'],'citation_ids':row['citations'],
        'reference_retrieved':len(expected&hits) if expected else None,
        'reference_cited':len(expected&cited) if expected else None,'references_required':len(expected),
        'citation_ids_valid':not row['invalid_citations'],'date_and_ticker_valid':True,
        'abstained':abstained,'pass':strict,
        'numeric_evidence_usd':task['numeric']['exact_decimal_usd'] if task['numeric'] and evidence_ok else None,
        'direct_numeric_answer_correct':None,'semantic_grounding':None,
        'application_seconds':trace['application_seconds'],'index_seconds':trace['index_seconds'],
        'callback_total_ms':row['end_to_end_latency_ms']}


def evaluate(copilot, root, tasks, k, destination):
    started=time.perf_counter()
    cfg=read_config(root)
    callback,traces=create_bridge(copilot,root,{t['id']:t for t in tasks},max_citations=k)
    result=callback(cfg,[{'id':t['id'],'question':t['question']} for t in tasks])
    rows=[score(t,r,traces[t['id']]) for t,r in zip(tasks,result['tasks'],strict=True)]
    observed={'tasks':len(rows),'rows':rows,'wall_seconds':time.perf_counter()-started,
              'application_seconds':sum(r['application_seconds'] for r in rows),
              'generations':0,'input_tokens':0,'output_tokens':0,'external_spend_usd':0,
              'release_authorized':False}
    write_once(destination,observed)
    return observed


def select(tasks, previous, before, after, scenario, k):
    t0=time.perf_counter()
    previous_rows={r['id']:r for r in previous['rows']}
    versions={'passage:'+key:sha(row['text'].encode()) for key,row in before.items()}
    versions.update({'filing:'+r['accession_number']:r['document_sha256'] for r in before.values()})
    versions.update({'task:'+t['id']:digest(t) for t in tasks})
    registry=[Task(t['id'],'RAG',(),'incomplete' if not previous_rows[t['id']]['retrieved'] else 'bounded')
              for t in tasks]
    from datetime import datetime,timezone
    stamp=datetime.now(timezone.utc).isoformat()
    bindings=[]
    for t in tasks:
        observed=previous_rows[t['id']]
        trace_keys={'passage:'+p['native_id'] for p in observed['retrieved']}| {
                    'filing:'+p['accession_number'] for p in observed['retrieved']}
        bindings.extend(observe_receipt(t['id'],trace_keys,versions,
                        receipt_sha256=digest(observed),observed_at=stamp))
    graph=Dependencies(registry,bindings,versions)
    index=ReverseIndex(graph)
    keys={key for key in before.keys()|after.keys() if before.get(key)!=after.get(key)}
    roots=tuple(sorted({'passage:'+key for key in keys}|{
        'filing:'+(before.get(key) or after[key])['accession_number'] for key in keys}))
    touched={(before.get(key) or after[key])['ticker'] for key in keys}
    graph.update({'passage:'+key:sha(after[key]['text'].encode()) if key in after else 'removed' for key in keys})
    direct={t['id'] for t in tasks if t['ticker'] in touched or scenario=='top-k'}
    # FTS5 ranks with statistics from the complete indexed corpus. A ticker filter does not isolate stats.
    change=Change(roots,('RAG',),global_change=bool(keys) or scenario=='top-k')
    equivalence=index.select(change)
    explanation=graph.decision(change)
    assert equivalence==set(explanation['selected'])
    trace_only=set(graph.graph(Change(roots,('RAG',)),conservative=True))
    return {'direct':sorted(direct),'reverse_index':sorted(equivalence),'source_roi':sorted(explanation['selected']),
            'trace_only_replay':sorted(trace_only),'changed_tickers':sorted(touched),
            'changed_passages':len(keys),'versioned_state':graph.snapshot(),'decision':explanation,
            'selection_seconds':time.perf_counter()-t0,'global_reason':'FTS5 corpus statistics or global citation cap',
            'citation_cap':k}


def run(copilot,out):
    start=time.perf_counter()
    out.mkdir(parents=True,exist_ok=False)
    _,idx=connect_copilot(copilot)
    source=copilot/'data/processed/research/retrieval_chunks.jsonl'
    all_rows=[json.loads(line) for line in source.read_text().splitlines()]
    rows=[r for r in all_rows if r['ticker'] in TICKERS]
    tasks=dataset(rows)
    latest=max(r['filing_date'] for r in rows if r['ticker']=='AAPL')
    oldest=min(r['filing_date'] for r in rows if r['ticker']=='AMZN')
    excluded=[r for r in rows if r['ticker']=='AAPL' and r['filing_date']==latest]
    baseline=[r for r in rows if r not in excluded]
    removed=[r for r in rows if r['ticker']=='AMZN' and r['filing_date']==oldest]
    other=next(r['ticker'] for r in all_rows if r['ticker'] not in TICKERS)
    unrelated=[r for r in all_rows if r['ticker']==other]
    execution={'model':'none-extractive','prompt':'none','retrieval':'copilot-fts5-bm25-and-evidence-rerank'}
    files=('src/agents/qa_agent.py','src/rag/local_index.py','src/rag/query_relevance.py')
    spec={'tasks':tasks,'source_sha256':sha(source.read_bytes()),'tickers':TICKERS,
          'corpus_totals':{'passages':len(all_rows),'filings':len({r['accession_number'] for r in all_rows}),
                           'companies':len({r['ticker'] for r in all_rows})},
          'application_hashes':{f:sha((copilot/f).read_bytes()) for f in files},
          'changes':[{'name':'add-aapl','latest':latest,'authentic_rows':len(excluded)},
                     {'name':'remove-amzn','date':oldest,'experimental_removed_rows':len(removed)},
                     {'name':'add-unrelated','ticker':other,'authentic_rows':len(unrelated)},
                     {'name':'top-k','baseline':3,'candidate':1,'independent':True}],
          'selected_targeted_trials':['add-aapl','remove-amzn'],
          'scoring':'frozen passage/quote support; closed-snapshot abstention; exact Decimal unit scaling',
          'authority':'local development, no independent review','retrieval':execution,'release_authorized':False}
    write_once(out/'protocol.json',{'id':digest(spec),**spec})
    write_lines(out/'tasks.jsonl',tasks)
    root=out/'baseline'
    snapshot(root,baseline,idx,execution)
    first=evaluate(copilot,root,tasks,3,out/'baseline-results.json')
    previous_rows,previous_result=baseline,first
    versions={}
    for name,source_rows,k in [('add-aapl',rows,3),('remove-amzn',[r for r in rows if r not in removed],3),
               ('add-unrelated',[r for r in rows if r not in removed]+unrelated,3),('top-k',baseline,1)]:
        beginning=time.perf_counter()
        prior_rows,prior=(baseline,first) if name=='top-k' else (previous_rows,previous_result)
        target=out/('snapshot-'+name)
        snapshot(target,source_rows,idx,execution)
        selection=select(tasks,prior,{r['chunk_id']:r for r in prior_rows},
                         {r['chunk_id']:r for r in source_rows},name,k)
        write_once(out/(name+'-selection.json'),selection)
        exhaustive=evaluate(copilot,target,tasks,k,out/(name+'-exhaustive.json'))
        old={r['id']:r['pass'] for r in prior['rows']}
        new={r['id']:r['pass'] for r in exhaustive['rows']}
        loss={q for q in old if old[q] and not new[q]}
        gains={q for q in old if not old[q] and new[q]}
        strategies={}
        for method in ('direct','reverse_index','source_roi','trace_only_replay'):
            ids=set(selection[method])
            strategies[method]={'tasks':len(ids),'detected':sorted(loss&ids),'missed':sorted(loss-ids),
                                'excluded':sorted(set(old)-ids)}
        measured=None
        if name in spec['selected_targeted_trials']:
            ids=set(selection['direct'])
            measured=evaluate(copilot,target,[t for t in tasks if t['id'] in ids],k,out/(name+'-direct-actual.json'))
            outcomes={r['id']:r['pass'] for r in measured['rows']}
            if any(new[q]!=v for q,v in outcomes.items()):
                raise ValueError('Targeted execution did not reproduce exhaustive outcomes')
        versions[name]={'regressions':sorted(loss),'improvements':sorted(gains),'strategies':strategies,
                        'wall_seconds':time.perf_counter()-beginning,'direct_actual_wall_seconds':
                            measured['wall_seconds'] if measured else None,'exhaustive_wall_seconds':exhaustive['wall_seconds'],
                        'direct_actual_application_seconds':measured['application_seconds'] if measured else None,
                        'exhaustive_application_seconds':exhaustive['application_seconds'],
                        'selection_seconds':selection['selection_seconds'],
                        'pass_count':sum(new.values())}
        write_once(out/(name+'-metrics.json'),versions[name])
        previous_rows,previous_result=source_rows,exhaustive
        print(name,len(loss),len(gains),flush=True)
    narrow=tasks[:12]
    repeated=evaluate(copilot,root,narrow,3,out/'repeat.json')
    originals={r['id']:r for r in first['rows']}
    assert all(row['answer']==originals[row['id']]['answer'] for row in repeated['rows'])
    write_once(out/'summary.json',{'versions':versions,'tasks':len(tasks),
        'baseline_passes':sum(r['pass'] for r in first['rows']),'repeat_identical':len(narrow),
        'elapsed_seconds':time.perf_counter()-start,'driver_peak_rss_bytes_macos':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'generations':0,'input_tokens':0,'output_tokens':0,'external_spend_usd':0,'release_authorized':False})


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('copilot',type=Path)
    ap.add_argument('output',type=Path)
    args=ap.parse_args()
    run(args.copilot.resolve(),args.output.resolve())
