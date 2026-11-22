# Evaluation correctness audit

Replayed all **32** native responses from the four earlier 0/4 RAG and MODEL comparisons. The new overlay binds each response to its native artifact hash and retains the historical score. It grades named fields independently, separates format and completion from content, and records citation schema, resolvable IDs and registered quote coverage independently. Semantic grounding remains unknown. An unassigned free-text answer remains unmapped unless it exactly identifies one field. This avoids counting attribution uncertainty as a confirmed incorrect fact.

| Earlier comparison | Replayed whole-answer content | Matched fields | Readout |
|---|---:|---:|---|
| Compact-ID RAG, five and two passages | 0/4 per arm | 3/8 per arm | Both arms generally returned one value. The two-passage run omitted a required quote on one case. |
| Full-ID RAG, five and two passages | 0/4 per arm | 3/8 per arm | The baseline had all registered quotes. Two baseline responses had absent or invalid IDs. The two-passage arm omitted required evidence on one case. |
| Initial and follow-up MODEL, each | 0/4 baseline, 1/4 candidate | 2/8 per arm | The candidate's `VERIFIED|Preliminary/conditional` matched both values despite failing the earlier separator-sensitive grade. |

The two MODEL content passes repeat the same task across two runs. They are one distinct formatting failure under the old score. The other 30 historical responses did not establish complete content. Both RAG arms had questions combining two independent requests, including one asking for an entire lifecycle sequence while also requesting short values. A provider instruction asked for the shortest phrase in compact-ID mode. These are identifiable evaluation design risks. The raw responses do not establish independent semantic fault attribution, unsupported-claim rates, or reasoning causality. Long clause-level expected text, extra framing, and question ambiguity remain reviewer items. The overlay preserves the per-field unmapped cases for that review.

The [historical overlay](benchmarks/evaluation-reliability/audit-v2/historical-overlay.json) and [protocol addendum](benchmarks/evaluation-reliability/audit-v2/protocol-addendum.json) come from native request/response reconciliation. The full-ID metadata addendum records the actual noncompact setting, and the MODEL addendum records its actual 150-token limit. Original metadata and scores remain intact. Prospective validation checks model, request settings, rendered evidence IDs and text. The P1 runner also checks its result-bound request hash against the native body.

The new grader rejects duplicate object keys and nonfinite values, and supports exact decimal comparisons for arithmetic. The string citation schema remains strict. Exact numbered integer aliases can still resolve to genuine passages in the separate ID check. The [RAG replay](benchmarks/evaluation-reliability/rag-replay.json) records that interpretation alongside the original stricter result, with overall schema failures preserved. The dedicated reliability runner uses the new grading. Legacy engine grades retain their original semantics.

```sh
python tools/audit_prior_components.py /tmp/sourceROI-audit
python tools/replay_reliability_scores.py benchmarks/evaluation-reliability/run-v1 /tmp/sourceROI-scores.json
```
