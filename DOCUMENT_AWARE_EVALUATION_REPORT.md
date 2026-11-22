# Document-aware evaluation

The authoring pipeline generates extractive development questions from the actual configured sources. It extracts labeled fields and statement completions, with optional use-case keyword ranking and source priority. It deduplicates repeated values per document and round-robins across documents before filling the budget. Each draft records the expected text, status, topic, required extraction step, literal quote, exact extracted-text span, source and document IDs, document fingerprint, and available source applicability metadata. Page and section identifiers are recorded when identifiable from extracted markers.

Competing values on the same field or subject are flagged for review. The generator reports unsupported, empty, and retained table sources. Scanner failures surface as request errors. Generated drafts are not held-out acceptance cases. Pending and rejected cases are excluded from export. An approval checks the current snapshot, the evidence spans and the literal expected answer, and records a reviewer and rationale. The reviewer remains responsible for semantic adequacy, paraphrase acceptance and source applicability.

## Use the workflow

```sh
python -m sourceroi init --documents /path/to/documents --output /path/to/project
python -m sourceroi --project /path/to/project document-cases generate --budget 50 --use-case 'API authentication and retry limits'
python -m sourceroi --project /path/to/project document-cases show "$REVISION"
python -m sourceroi --project /path/to/project document-cases review "$REVISION" "$CASE" edit --reviewer reviewer --question 'What retry limit does the current API guide specify?'
python -m sourceroi --project /path/to/project document-cases review "$EDITED_REVISION" "$CASE" approve --reviewer reviewer --rationale 'Matched current guide and exact cited value'
python -m sourceroi --project /path/to/project document-cases export "$APPROVED_REVISION" > approved-cases.jsonl
```

The local dashboard's **Evaluation cases** panel exposes generation, evidence inspection, edit, approve, reject and JSONL export. Trusted CLI commands operate with the local workspace owner's authority. Provisioned HTTP workspaces require an operator or admin for generation and a reviewer or admin for review. A session supplies the reviewer identity.

| HTTP method | Path | Input |
|---|---|---|
| POST | `/api/v2/document-cases` | `{"budget": 50, "use_case": "API authentication", "priority_sources": ["api-docs"]}` |
| GET | `/api/v2/document-cases/{revision}` | Revision ID returned by generation or review |
| POST | `/api/v2/document-cases/{revision}/review` | `case_id`, `decision`, rationale and any edits |
| GET | `/api/v2/document-cases/{revision}/export` | Current-source approved cases |

Exported JSONL uses the existing registered benchmark schema. Register it under a new workspace benchmark path for normal RAG evaluation, or pass the approved revision to the dedicated bounded native runner.

## Actual RAG diagnostic

Four existing SourceROI engineering documents covering durable jobs, execution binding, production blockers, and backup/restore supplied the corpus. The first diagnostic exposed awkward general definition questions. Its original code and outputs are retained in [run v1](benchmarks/document-aware-evaluation/run-v1/results.json). A revised statement-completion rule produced eight drafts across four documents, with six literal-rule cases evaluated. These real document excerpts are previously unused in this authoring workflow and are internal engineering material.

Both arms used Qwen2.5-1.5B-Instruct Q4_K_M through the existing instrumented llama.cpp runtime, same prompt and deterministic decoding. The only experimental setting difference was five versus two retrieved passages. Both arms retrieved the registered quote for every case. There was no independent human approval of these six cases, so the run measures a literal-rule development diagnostic.

| Metric | Five passages | Two passages |
|---|---:|---:|
| Exact-match answers | 3/6 | 3/6 |
| Registered quote found in cited passages | 6/6 | 1/6 |
| Exact match with full cited quote coverage | 3/6 | 0/6 |
| Actual input tokens | 2,148 | 1,503 |
| Actual output tokens | 181 | 133 |
| Mean end-to-end task latency | 879.42 ms | 650.92 ms |

The paired comparison had zero exact gains or losses. The empirical bootstrap interval was [0, 0] points because every paired exact-match difference was zero. With six cases this establishes no equivalence outside the sample. The two-passage candidate used 30.2% fewer input tokens, but its citation coverage fell by five cases. Three answers in each arm gave a shortened form of the registered completion, such as “owner-only plaintext” with later qualifiers omitted. Claim-level semantic acceptance remains pending. The conventional evaluator scored both arms `BLOCK` on the same labels, responses and evidence. Runtime reconciled **12** generations and **3,965** tokens in **15.01 s** overall, with **$0** external spend. The first diagnostic adds 12 generations and 3,858 tokens at **$0**.

The [protocol](benchmarks/document-aware-evaluation/run-v2/protocol.json), [drafts](benchmarks/document-aware-evaluation/run-v2/drafts.json), [paired results](benchmarks/document-aware-evaluation/run-v2/results.json) and native request/response logs retain exact provenance.

```sh
workspace/design-partner/venv/bin/python tools/run_document_case_validation.py \
  benchmarks/document-aware-evaluation/engineering-docs \
  benchmarks/document-aware-evaluation/run-fresh \
  --authorization-basis "$SOURCEROI_FRESH_INFERENCE_AUTHORIZATION"
```

With a reviewed revision, add `--approved-revision "$APPROVED_REVISION"`. The runner requires the installed native certificate, a fresh output directory and actual local inference authorization.

The current rules cover literal lookups and completion. They do not construct independently verified multi-hop, numerical, temporal, table-cell, misleading-evidence or corpus-wide abstention cases. Keyword ranking and exact deduplication offer limited diversity. Date/provenance metadata is carried through, while determining currentness or adjudicating competing versions remains a review task.

## Verification

The focused test suite passed **67 tests in 9.41 s**. An installed headless Chrome fixture verified draft generation, visible evidence, editing, approval and the export payload through the running dashboard. Fixture reviewer identities exercised the controls without model execution. The [verification record](benchmarks/document-aware-evaluation/verification.json) binds both native runs and reports the historical artifact hash checks.

```sh
workspace/design-partner/venv/bin/python -m pytest -q tests/test_document_cases.py tests/test_api.py tests/test_identity_security.py tests/test_reliable_retrieval.py tests/test_model_evaluation.py
PYTHONPATH="$PWD" workspace/design-partner/venv/bin/python benchmarks/document-aware-evaluation/browser-smoke.py
```
