# Production hardening status

**NO-GO for a restricted external pilot.** The sprint provides real local development runs and an exact change-detection tie against conventional targeting. No approval or independently reviewed quality labels were obtained.

- Native configuration checks compare decoding settings, exact rendered evidence and request shape with recorded artifacts. Component grading rejects duplicate JSON keys and nonfinite values. Exact title aliases in the isolated agent map resolve only already permitted in-memory data. Tests retain invalid-tool and path denial checks.
- The new diagnostics use trusted local execution with the existing native certificate, private socket, frozen workspaces, attempt and time caps, and reconciliation. They introduce no browser execution endpoint, source mutation outside the experimental copies, or release approval.
- Existing authentication, workspace roles, bounded parsers, audit trails and offline durable jobs remain in place. Per-document entitlements, real multi-tenant isolation, enforced aggregate memory limits and durable inference cancellation remain external-pilot blockers.
- Source-bearing traces require access control, redaction and retention enforcement. Prompt rules identify source data as untrusted, but local diagnostics do not certify prompt-injection resistance. Sandbox and authority claims cover the existing private native runtime and fixed in-memory read tool only.
- The next milestone is an independently reviewed, versioned acceptance suite with repeatable changes that include both gains and regressions across document, retrieval, prompt, and tool inputs. Score named content and independently adjudicated citation entailment separately, then measure targeting miss rates against exhaustive runs.

## Reproduction

Run from the repository root with the installed dependencies and certified native runtime. Fresh inference requires explicit authorization and a fresh destination.

```sh
project=benchmarks/document-aware-evaluation/engineering-docs
python tools/run_reliability_benchmark.py "$project" /tmp/reliability --authorization-basis "$AUTHORIZATION"
python tools/run_catalog_agent_validation.py /tmp/catalog --authorization-basis "$AUTHORIZATION"
python tools/audit_prior_components.py /tmp/prior-overlay
python tools/replay_reliability_scores.py benchmarks/evaluation-reliability/run-v1 /tmp/reliability-scores.json
python -m pytest -q tests/test_evaluation_reliability.py tests/test_p1_evaluation.py tests/test_document_cases.py tests/test_reliable_retrieval.py tests/test_experiment_isolation.py tests/test_model_evaluation.py
```

The focused suite passed **57 tests in 5.81 s**. Across all attempts, including the initial denied agent requests and repeated RAG check, the new runs reconciled **103 model generations and 29,190 tokens**, with **$0 external spend**. The original retrieval setting and opt-in protected mode are unchanged.
