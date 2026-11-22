# Retrieval regression fix

Implemented an opt-in `title_bridge` mode `protected`; original retrieval remains the default. No new authority, inference, automatic source change, publication or release is granted.

Explicit local configuration for controlled evaluation:

```json
{"settings": {"retrieval_policy": {"name": "title_bridge", "mode": "protected", "k": 5, "base_k": 5, "growth": 0.25}}}
```

The documented question was about Brown State Fishing Lake and population. Original rank five, Brown County, Kansas, contained the registered population sentence. The question also matched the nested shorter title Fishing Lake, a different document. Legacy `replace` constructed original top four + first outside direct-title hit before its linked candidates, so the irrelevant shorter-title hit displaced the already useful complementary hop. The tail was itself linked from the principal source. This diagnosis uses exposed evidence; no IDs, titles, quotes or answers appear in the algorithm.

The smallest correction retains the original selection when its tail is already a question-title anchor or a title-linked hop. Otherwise the legacy replacement runs. Existing conflict/applicability retention, original object/source identities, five-passage cap and character cap remain. This is conservative lexical protection, not a guarantee that every remaining replacement is safe. Legacy `replace` remains available for exact historical reproduction.

One mechanism-based candidate was evaluated on BOTH exposed cohorts, then frozen before any new row acquisition. No losing candidates were discarded or selected after new results; legacy failures are preserved. Synthetic focused tests exercise a complementary tail, nested title collision, permitted unlinked replacement and immutable objects. Security and workflow checks are recorded separately below.

| Exposed development | Original | Legacy linked5 | Corrected protected5 | Baseline losses corrected | Estimated tokens original → corrected |
|---|---:|---:|---:|---:|---:|
| 96 annotated tasks | 70/96 | 85/96, one loss | 85/96 | 0 | 64915 → 64439 |
| 32 annotated + 3 unknown queries | 17/32 | 24/32 | 24/32 | 0 | 20705 → 20083 |

Both cohorts are now development material. The corrected 85/96 exchanges one recovered legacy loss for one legacy gain reverted to original partial coverage (`hotpot-5ae6050f55429929b0807a5e`: original 0.5, linked5 1.0, protected5 0.5). Thus zero ORIGINAL-baseline losses does not mean it preserves every legacy improvement. `development-per-task-differences.json` retains the exchange. New sample: 69/110 → 90/110; baseline reference losses 0. All frozen acceptance conditions passed: **True**. Default remains unchanged; any remaining failure blocks a claim of regression-free reliability.

Protocol `cea63938be10a82392cb5d02b402c025194bf216a264b0ce7f974fa1f5d0bea6`; source hashes, exact policies, acquisition rules, acceptance thresholds, public snapshots, failures and per-question observations are under `benchmarks/reliable-retrieval/sprint-v1`. Historical raw reports remain unchanged; previous README/resume metrics are archived under `before/`.

See [new public benchmark](RETRIEVAL_INDEPENDENT_BENCHMARK.md), [failure analysis](RETRIEVAL_FAILURE_ANALYSIS.md), and [resume metrics](SOURCEROI_RESUME_METRICS.md).

## Workflow and security verification

Full final regression suite: **637 passed in 592.24s (0:09:52)**. Separately added corrected-policy feature/API integration suite: **10 passed in 16.74s**. The latter runs the existing eight-feature harness with the corrected opt-in setting, plus document/passage counterfactual and authenticated API/persisted-history checks. Synthetic HTTP responses are explicitly test stubs, not real model inference or answer-accuracy evidence.

Existing decision engine reexecuted 8 authored cases across original/corrected policies: 32/32 source actions match the frozen fixture expectations; changed original/corrected action cases []; 48/48 experiment verdicts tie conventional checks. Release authorization remains False. These fixtures test software behavior, not independently adjudicated recommendation accuracy. Full new-public decision-engine evaluation is not claimed; the shared fixture runner bounds that supplement to cohorts of at most 50 tasks and the new cohort exceeds it.

Source/document/passage exclusions, counterfactuals, monitoring/impact mapping, Data CI, SQLite, dashboard/core integration and authenticated API are covered by existing full tests and the corrected-policy supplement. No live browser usability study or deployment occurred. Parent/source-version checks, auth/roles, protected-regression policy and worker resource limits remain. Hard aggregate memory isolation and independent security/semantic acceptance remain pending. Real model generations 0; external spend $0; no push, release or automatic source modification.
