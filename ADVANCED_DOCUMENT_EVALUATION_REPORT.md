# Advanced document evaluation

SourceROI now offers an opt-in advanced authoring mode alongside the existing literal generator. It derives ordered, two-part lookups from distinct passages in the same document and exact signed differences from two uniquely named rows in a common numeric table column. The pair demands two evidence reads for a fully grounded result. It is a compositional lookup and does not establish a semantic dependency between the statements.

The generator binds its operands and verification rule to the case revision, retains literal evidence with document version and offsets, and leaves every case pending. Approval rechecks the source snapshot, passage spans and derived answer. Table arithmetic accepts bounded plain decimal values and skips fragmented or ambiguous tables. The full literal table is retained as evidence. Semantic sufficiency, table units and acceptance of paraphrases remain review decisions.

Use `document-cases generate --advanced`, POST `/api/v2/document-cases` with `{"advanced": true}`, or select the advanced option in the existing dashboard. The existing edit, approve and export endpoints serve generated development cases. The tests verify distinct evidence spans, exact subtraction, successful fixture approval and rejection of a tampered expected answer.

## Real RAG evaluation

Source material comprised the repository's durable jobs design, authenticated execution binding, production blocker audit and backup/restore guide. Four generated two-part drafts entered two frozen comparisons on the same Qwen2.5-1.5B-Instruct Q4_K_M weights. The model and the five- and two-passage caps were held constant within each comparison. Human case approval and independently adjudicated semantics remain pending.

| Measure | Compact IDs, five | Compact IDs, two | Full IDs, five | Full IDs, two |
|---|---:|---:|---:|---:|
| Exact answer | 0/4 | 0/4 | 0/4 | 0/4 |
| Complete valid response | 4/4 | 4/4 | 3/4 | 4/4 |
| All reference quotes retrieved | 4/4 | 3/4 | 4/4 | 3/4 |
| All reference quotes cited | 4/4 | 2/4 | 0/4 | 1/4 |
| Measured input tokens | 1,741 | 1,204 | 2,167 | 1,263 |
| Measured output tokens | 113 | 101 | 219 | 273 |
| Mean end-to-end task latency | 913.38 ms | 723.00 ms | 1,417.65 ms | 1,332.65 ms |

Both comparisons saw zero exact gains and losses. The compact-ID prompt asked for a shortest answer and the model typically returned one of the two requested values. Removing that instruction together with compact IDs yielded no exact gains and made citation performance less reliable on this sample. The full-ID run's protocol model field retained the compact setting by mistake. The native request messages, which contain full passage IDs, are the execution record. The runner now records the configuration it dispatches.

The existing conventional evaluator blocked both arms in both comparisons. Citation figures measure registered quote coverage. No semantic entailment estimate was produced. The RAG diagnostics reconciled **16 actual generations**, **7,081 tokens** and **$0** of external spend. Full output and protocols are in the [compact-ID run](benchmarks/p1-evaluation/RAG-initial/results.json) and [full-ID run](benchmarks/p1-evaluation/RAG/results.json).

The sprint did not implement semantic multi-hop chaining, temporal or contradiction adjudication, source applicability decisions, verified corpus-level unanswerability, or customer task scenarios. The two implemented draft categories remain opt-in.
