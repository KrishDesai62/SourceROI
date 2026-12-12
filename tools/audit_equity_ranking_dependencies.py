"""Record actual FTS5 statistics and rank dependency versions for the frozen Copilot snapshots."""
import argparse
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from examples.equity_copilot.bridge import load_receipt
from sourceroi.live.experiment import sha, write_once
from sourceroi.live.data_ci import digest
from sourceroi.live.retrieval_receipts import ranking_receipt


def audit(repo,run,out):
    records={}
    rerank=sha((repo/'src/rag/query_relevance.py').read_bytes())
    hybrid=sha((repo/'src/rag/hybrid.py').read_bytes())
    for directory in [run/'baseline',*sorted(run.glob('snapshot-*'))]:
        receipt,_,membership=load_receipt(directory)
        path=directory/'filings.sqlite'
        with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as conn:
            schema=conn.execute("SELECT sql FROM sqlite_master WHERE name='passages'").fetchone()[0]
            conn.execute('CREATE VIRTUAL TABLE temp.audit_vocab USING fts5vocab(main,passages,row)')
            stats=conn.execute('SELECT term,doc,cnt FROM temp.audit_vocab ORDER BY term').fetchall()
        records[directory.name]={'lexical':ranking_receipt(membership=membership,index_sha256=receipt['index_sha256'],
                schema={'fts5':schema,'sqlite':sqlite3.sqlite_version,'tokenizer':'sqlite-default unicode61'},
                statistics_sha256=digest(stats),filters=['ticker','filing_date','filing_type','section_title'],
                reranker_sha256=rerank),
            'distinct_fts_terms':len(stats),'term_occurrences':sum(row[2] for row in stats),
            'passages':len(membership),'hybrid_code_sha256':hybrid,
            'hybrid_contract':{'vectorizer':'TF-IDF word unigram/bigram','lsa_seed':0,'max_dimensions':64,
                               'reciprocal_rank_offset':60,'relative_weights':'equal, fixed by Copilot wrapper',
                               'semantic_similarity_floor':0.2}}
    write_once(out,records)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    for field in ('copilot','run','output'):ap.add_argument(field,type=Path)
    args=ap.parse_args()
    audit(args.copilot.resolve(),args.run.resolve(),args.output.resolve())
