# P1 production readiness gaps

**NO-GO for an external pilot.** RAG, MODEL and AGENT all ran against the certified local runtime. The diagnostics used developer-derived labels, one model revision, small samples, and fixed read-only tools. Independent semantic adjudication, customer validation and safe removal evidence remain open.

- **Quality and authoring.** Expand reviewed multi-source reasoning, version applicability, contradiction and corpus-level abstention cases, then exercise a genuinely independent criterion set. Establish a pair-answer contract that separates each value and scores formatting independently of content. Evaluate citation entailment alongside IDs and quote coverage.
- **Change impact.** The targeted trial used an explicit controlled dependency and contained zero regressions. A verified selector needs missed-regression measurements against exhaustive testing on diverse observed changes.
- **Authority and isolation.** The bounded agent controller exposes only an in-memory read tool. General tool integration still needs sandboxing, independently validated permissions, trace redaction, and durable execution ownership. Existing private runtime and isolated parsing do not establish aggregate process memory enforcement, multi-tenant isolation or release safety.
- **Operations.** Extend structured trace review, project adapters, cancellation, immutable provenance and independent security verification before customer use. The local dashboard displays reconciled diagnostics from existing Run History, including frozen configurations and traces. It does not dispatch these three experiments or provide live progress.
- **History.** Registration is a trusted local workspace action. It verifies native reconciliation and snapshot binding but is not an external attestation of every derived judgment. Source-bearing traces require a restricted workspace and retention controls.

The original retrieval policy remains default, protected retrieval remains opt-in, and no run grants release or source-modification authority.

## Reproduction

From the repository root, use the existing Python environment and native certificate. Each fresh run requires explicit authorization and a fresh output path.

```sh
project=benchmarks/document-aware-evaluation/engineering-docs
python tools/run_p1_validation.py RAG "$project" /tmp/p1-rag --authorization-basis "$AUTHORIZATION"
python tools/run_p1_validation.py MODEL "$project" /tmp/p1-model --authorization-basis "$AUTHORIZATION"
python tools/run_p1_validation.py AGENT "$project" /tmp/p1-agent --authorization-basis "$AUTHORIZATION"
python tools/run_p1_validation.py AGENT "$project" /tmp/p1-targeted --targeted-against /tmp/p1-agent --authorization-basis "$AUTHORIZATION"
python tools/register_p1_history.py "$project" /tmp/p1-agent
python -m pytest -q tests/test_p1_evaluation.py tests/test_document_cases.py tests/test_experiment_isolation.py tests/test_model_evaluation.py tests/test_reliable_retrieval.py
```

The focused suite passed **53 tests in 5.47 s**. JavaScript syntax and repository whitespace checks passed. See the [P1 verification record](benchmarks/p1-evaluation/verification.json) for native reconciliation, provenance, and amounts across all diagnostic attempts.
