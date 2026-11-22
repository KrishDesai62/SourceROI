# Multi-system evaluation contracts

[`evaluation_contracts.py`](sourceroi/live/evaluation_contracts.py) defines a strict v1 evaluation project, baseline and candidate identities, task and protected-task IDs, budgets, optional quality/cost thresholds and the adapter protocol. Results distinguish fixture, imported and actual provenance and allow unknown token usage, latency or prices.

- **MODEL** records answer, execution status, identity and usage. RAG fields are rejected.
- **RAG** adds retrieved and cited passage identities; existing adapters and the engine remain the implementation for live RAG. The new diagnostic retains the existing detailed run record.
- **AGENT** adds run ID and bounded ordered steps with unique IDs, parent references, status, tool, knowledge identifiers and usage. Raw arguments and outputs are excluded and must stay at the trusted producer.

Validate incoming typed records with `TypeAdapter(EvaluationResult).validate_python(record)` and project configuration with `EvaluationProject.model_validate(config)`. The tests verify RAG-only fields, agent trace integrity, unknown usage and incompatible system/adapter selection. The contract is separate from existing SQLite run shapes and does not migrate or reinterpret history.

A browser project builder, trace capture at a real agent, tool isolation and redaction upstream of the contract, and standalone live model comparison belong to P1. A provenance enum alone supplies no attestation. Live RAG validation uses the native accounting and provenance chain reported in the [document evaluation report](DOCUMENT_AWARE_EVALUATION_REPORT.md).
