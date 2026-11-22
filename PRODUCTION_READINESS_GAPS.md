# Production readiness gaps

**NO-GO for an external pilot.** This sprint validates local authoring and a small engineering RAG diagnostic. Independent semantic judgments, customer impact and safe knowledge-removal outcomes remain open.

| Gap | Current boundary | Needed evidence |
|---|---|---|
| Evaluation quality | Literal case templates, human review gate and development-only export | Adjudicated cases across domains, held-out acceptance cohort, corpus-wide abstention checks and authoring precision |
| Aggregate memory | Existing worker supervision, operation caps and sampled resource checks | Enforced aggregate process/container limits and overload/recovery tests on the deployment platform |
| Auth and document access | Local workspace trust, staged role/CSRF controls and project-root paths | Per-document entitlements, tenant-scoped storage and isolation, retention and deletion policy |
| Durable native generation | Private supervised runtime with scoped permits and reconciled usage. Durable jobs currently handle approved offline operations | Durable inference reservation, cancellation, reconciliation and repeat-safe handling of unknown side effects |
| Agent tools | Typed trace contract with raw inputs excluded | Isolated real agent integration, denied actions, failure injection and trace provenance |
| Network and dependency security | Existing endpoint restrictions, isolated parsers and local service boundary | Independent threat review, credential and retention controls, current dependency audit, prompt-injection and SSRF acceptance |
| Differentiation | Conventional checks agree on observed RAG verdicts | Same-input targeted vs. exhaustive change tests with measured miss rates, model calls, timing and operator effort |

Release and automatic source modification remain disabled in the new workflow. The original retrieval configuration remains default.
