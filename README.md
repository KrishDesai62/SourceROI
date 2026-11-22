# SourceROI

SourceROI helps AI teams determine which knowledge to **keep, remove or update**, and inspect its effect on registered agent evidence, reliability and cost checks before release.

A Python/FastAPI/SQLite platform with versioned retrieval, source/document/passage ablations, Data CI, change-impact analysis, reviewed evaluation maintenance and traceable knowledge decisions. CLI, authenticated loopback API and dashboard share the same core. The default workspace is empty; tests/examples include explicitly labeled synthetic fixtures and published-data benchmarks.

**Current scope: controlled local beta.** General native/model execution is disabled in the staged target. Independent security/semantic review, hard aggregate memory isolation and production acceptance remain pending. No customer adoption, verified model accuracy, customer ROI or generalized competitive superiority is claimed.

## Latest local verification

Corrected opt-in retrieval was frozen before acquiring **113 new public queries (110 annotated)**. Original full registered-reference coverage **69/110 → 90/110**, at most five passages. Estimated body context tokens **63833 → 63784 (-0.08%)**. Baseline-reference losses **0**. Generated-answer correctness and actual model-token/cost savings remain UNKNOWN.

Equal-five conventional title reranking reaches 75/110; MMR 67/110. Larger top10 reaches 90/110 with 143604 estimated tokens. Mean supervised batch evaluation wall 10.945s original → 11.005s corrected; selection overhead and CPU are reported. These questions are disjoint from audited prior records but retain familiar benchmark families, not independent customer or new-domain validation.

The rank-five regression is fixed on both exposed development cohorts: 70/96 → 85/96 and 17/32 → 24/32, zero original-baseline losses. Corrected policy gives up one legacy gain while recovering the known loss. **Default remains unchanged**; frozen new-sample acceptance all-pass: **True**. No retrieval metric grants release authority.

Full regression: 637 passed in 592.24s (0:09:52). Corrected-policy workflow/API supplement: 10 passed in 16.74s. No real generations, paid calls, uploads of customer data, public deployment, automatic source changes or GitHub pushes.

Historical planner pipeline: 47.217s → 8.326s (82.37%) on three controlled changes, three matched repeats; conventional targeting remains faster at 6.959s. This is a separate local computational benchmark, not developer-time or model-cost saving.

[Regression fix](RETRIEVAL_REGRESSION_FIX_REPORT.md) · [New public benchmark](RETRIEVAL_INDEPENDENT_BENCHMARK.md) · [Comparison CSV](RETRIEVAL_COMPETITIVE_COMPARISON.csv) · [Failures](RETRIEVAL_FAILURE_ANALYSIS.md) · [Supported resume metrics](SOURCEROI_RESUME_METRICS.md) · [Historical retrieval study](RETRIEVAL_IMPROVEMENT_REPORT.md)

## Model-agnostic answer evaluation

SourceROI supports the existing chat-completions, restriction-bound HTTP-agent v2 and trusted Python callback interfaces. Qwen is an optional existing baseline. New offline paired plans bind model revision, prompt/configuration, question/source versions and original/protected/conventional retrieval arms. POST `/api/v2/model-evaluations/prepare` prepares a plan only; history displays explicit unknown results. External-agent arbitrary title-policy enforcement and real paired dispatch remain gated work.

PENDING: full regression suite in progress. Fixed offline fixtures validated accounting, failures, identity drift and citation handling; no new real answer-quality or model-token saving was measured. Real inference remains disabled pending security/execution review and fresh authorization. The prior retrieval measurements above remain historical evidence, not generated-answer accuracy.

[Architecture](MODEL_AGNOSTIC_ARCHITECTURE_REPORT.md) · [Paired benchmark status](RAG_ANSWER_QUALITY_BENCHMARK.md) · [Comparison CSV](MODEL_COMPARISON_RESULTS.csv) · [Usage/cost distinctions](TOKEN_AND_COST_VALIDATION.md) · [Execution blockers and next step](END_TO_END_VALIDATION_STATUS.md)

## Architecture and trust boundaries

```mermaid
flowchart LR
    S[Source documents and registered tasks] --> P[Trusted parent: identity, snapshots, budgets, review]
    P --> W[Bounded parser and analytical workers]
    W --> R[Versioned retrieval, coverage, diffs and experiments]
    R --> P
    P --> D[SQLite immutable experiment history]
    D --> U[CLI, authenticated FastAPI and dashboard]
    U --> H[Human review and separately gated release]
```

The worker processes untrusted source data under existing CPU/wall/output/fd bounds and sampled RSS supervision. Parent-side identity/version/intent checks retain security and review authority. Workers cannot issue approvals. Current sampled RSS and two-slot admission do not prove a hard aggregate memory boundary; platform security remains subject to independent review.

The eight established paths remain: dataset evaluation; source/document/passage valuation; context/cost policy studies; Data CI; intent-aware changes; reviewable evaluation maintenance; fact/source-to-task impact mapping; diagnosis and isolated repair. The Knowledge Decision Engine joins explicit alternatives and versions into persisted KEEP/REMOVE/UPDATE/REVIEW proposals. REMOVE is a reviewable workload-conditioned proposal, not permission to delete. Fixtures/retrieval observations never authorize ACCEPT or model generation.

## Local setup

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m sourceroi --project workspace auth-init
python -m sourceroi --project workspace auth-add-user --user owner --role admin
python -m sourceroi --project workspace serve --require-auth
```

The user command prompts for a password without echo. Open `http://127.0.0.1:8765`. Keep the service on loopback. Provision identities for each workspace; do not disable authentication against an existing provisioned store. Actual model studies require the separate reviewed execution gate and fresh explicit inference/budget authorization; setup does not grant it.

To copy authorized local documents into a new workspace:

```sh
python -m sourceroi init --documents /path/to/documents --output myworkspace
```

Add independently checked JSONL task definitions with expected outputs and source reference quotes. Sources/configuration/tasks are frozen before comparisons. Missing labels, uncertain execution, protected evidence losses and missing semantic approval remain explicit. Provider usage/cost categories stay unknown when not genuinely measured; character estimates are never substituted for total LLM tokens.

## Reproduce the offline retrieval benchmark

```sh
python tools/reliable_retrieval_sprint.py develop --output NEW_DIR
python tools/reliable_retrieval_sprint.py freeze --output NEW_DIR
python tools/acquire_reliable_qa.py --output NEW_DIR
python tools/correct_reliable_acquisition.py --output NEW_DIR
python tools/reliable_retrieval_sprint.py evaluate --output NEW_DIR
python tools/reliable_retrieval_sprint.py decisions --output NEW_DIR
python -m pytest -q tests/test_reliable_workflow.py > NEW_DIR/tests-workflow.txt
python tools/replay_reliable_retrieval.py --source NEW_DIR --output NEW_DIR/offline-replay
python -m pytest -q > NEW_DIR/tests-full.txt
python tools/report_reliable_retrieval.py --output NEW_DIR
```

Create NEW_DIR first; acquisition/evaluation output subdirectories must be fresh. Use the existing configured Python environment (locally `workspace/design-partner/venv/bin/python`). For exact offline reproduction, retain the bundled `new-evaluation/corpus` and evaluation-freeze, omit acquisition, and run `evaluate` into a fresh output copied with the protocol and bundled evaluation. This replays the same questions and adds zero independent samples. Frozen code hashes must match. Supervised parsing/analysis requires supported process visibility; do not bypass worker bounds. `execution-commands.txt` records the actual run. Wall times naturally vary.

## Historical evidence and limits

Historical source-pruning excluded 376/496 documents using all registered annotations; it is in-sample and failed the development-only transfer check. The previous token sprint preserved incomplete 70/96 retrieval coverage with a 1.47% estimate reduction, and the conventional selector used less context. An older 52.6% total-token reduction had inadequate absolute answer quality and is not a quality-preserving saving. None is relabeled as a new result.

[Phase 3 closure](PHASE3_CLOSURE_REPORT.md) · [Phase 4 validation](PHASE4_PRODUCT_VALIDATION.md) · [Eight-feature matrix](EIGHT_FEATURE_CLOSURE_MATRIX.md) · [Security boundaries](CLOSURE_SECURITY_MATRIX.md) · [Empirical results](SOURCEROI_EMPIRICAL_RESULTS.md) · [Token optimization](TOKEN_OPTIMIZATION_RESULTS.md)

Code license: MIT. Public benchmark text/annotations retain their original CC BY-SA 4.0 attribution and license. The previous README and before-change implementation are preserved under `benchmarks/retrieval-quality/before/`; historical reports/raw results remain unchanged. Documentation changes are local and have not been pushed.

### Document evaluation drafts

Generate development questions from registered workspace documents with `python -m sourceroi --project /path/to/project document-cases generate` or the dashboard's **Evaluation cases** panel. Drafts retain source versions and literal spans. Reviewers can edit, approve or reject cases, and export approved cases as benchmark JSONL. See the [document evaluation report](DOCUMENT_AWARE_EVALUATION_REPORT.md) for commands, measured local RAG results and limitations.
