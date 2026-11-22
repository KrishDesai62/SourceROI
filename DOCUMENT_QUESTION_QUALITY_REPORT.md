# Document question quality

Advanced authoring now supports an explicit two-step link across documents. It recognizes CSV tables with `lookup_key,next_key` and `next_key,lookup_value`. The first lookup identifies the key needed for the second. Duplicate, missing and ambiguous links produce no dependent draft. Questions retain both table spans, source versions, the join recipe, named expected fields and pending review. Approval rechecks the frozen evidence and parses both tables again to verify the join. The previous two-part lookups remain available and are still described as compositional.

The local diagnostics used two corpora:

- The four versioned SourceROI engineering documents supplied eight literal and four compositional tasks. Baseline RAG content accuracy was **6/12** and field accuracy **10/16**, with **12/12** retrieved and replayed cited quote coverage. The two-passage catalogue links were not represented in this source-change experiment.
- A separate catalogue projected reconciled RAG, MODEL and AGENT run records into CSVs, with provenance and hashes. It supplied three dependent lookups, two table differences and one developer-authored absent-key case. Catalogue RAG answered **3/6** completely, including **2/3** dependent lookups, **0/2** arithmetic items and **1/1** scoped absence check. It matched **6/9** fields. The replay recognized valid numbered IDs on **6/6** while the strict output format passed **0/6**. All required quotes were cited on **4/5** evidence-bearing cases. Citation entailment remains unreviewed.

Both six-request catalogue RAG runs reconciled **1,479 tokens each**, with **$0** external spend. The corrected run took about **7.04 s** and averaged roughly **0.7 s** per request. The unanswerable item tests absence in the explicit generated catalogue only. It does not certify general unanswerability. No cases were independently approved or held out.

Use `document-cases generate --advanced` or the existing dashboard toggle. Verified catalogue join and arithmetic cases can be exported for development after approval. General prose multi-hop authoring, version applicability and independent contradiction adjudication remain open. The changed source snapshots in the benchmark validate controlled regressions, rather than implementing those authoring features.

[Catalogue provenance](benchmarks/evaluation-reliability/catalog-v2/catalog-provenance.json) · [Catalogue protocol](benchmarks/evaluation-reliability/catalog-v2/protocol.json) · [Catalogue results](benchmarks/evaluation-reliability/catalog-v2/rag/results.json)
