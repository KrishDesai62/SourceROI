# P0 sprint results

Added document-specific case authoring and review in CLI, API and dashboard. The implementation reuses SourceROI snapshots, typed task fields, isolated ingestion, run history, authenticated workspace policy, grade functions and supervised llama.cpp execution. Added v1 contracts for MODEL, RAG and AGENT while exercising only RAG with a real model in this sprint.

The revised RAG diagnostic generated eight drafts across four real engineering documents and ran six cases in both arms. Exact-match accuracy tied at 3/6. Cited quote coverage dropped from 6/6 to 1/6 when narrowing retrieval, despite lower measured input and output tokens. Both arms blocked under the conventional evaluator. SourceROI has no demonstrated regression-detection advantage in this diagnostic.

Approval and export were exercised using fixture reviewer identities plus real source parsing. The real Qwen cases remain development diagnostics pending actual human review. The current P0 scope ships two conservative authoring categories. Full task-category breadth, semantic review, a customer-owned acceptance corpus, standalone model comparison, real agent evaluation, and production isolation remain open.

Next priority is to obtain reviewer-approved cases from an authorized real workflow, especially questions that require multiple passages or explicit source versions, then run agreed paired acceptance criteria. Keep the two-passage candidate out of defaults and leave `title_bridge/protected` opt-in.

See the [experiment and reproduction commands](DOCUMENT_AWARE_EVALUATION_REPORT.md), [architecture](SOURCEROI_ARCHITECTURE.md), [adapter design](MULTI_SYSTEM_EVALUATION_DESIGN.md), and [pilot blockers](PRODUCTION_READINESS_GAPS.md).
