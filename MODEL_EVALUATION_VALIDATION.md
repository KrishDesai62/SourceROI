# Standalone MODEL validation

The standalone adapter uses the existing authenticated private llama.cpp transport and emits `ModelResult` records. Each case includes the question and fixed source statements as user input. It performs no retrieval, and citation metrics are inapplicable. The comparison used two system prompts on a single Qwen2.5-1.5B-Instruct Q4_K_M revision, with temperature zero and seed 1729. The runner can accept an approved development revision using `--approved-revision`. The recorded run used four pending development cases.

| Measure | Baseline | Candidate |
|---|---:|---:|
| Exact match | 0/4 | 0/4 |
| Completed answer-only JSON object | 1/4 | 4/4 |
| Recorded abstentions | 0 | 0 |
| Measured input tokens | 506 | 546 |
| Measured output tokens | 164 | 95 |
| Mean request latency | 686.25 ms | 503.56 ms |

All eight requests reconciled, with zero HTTP failures, **1,311 tokens**, **6.23 s** elapsed and **$0** external spend. All four paired exact outcomes tied. The candidate returned one plausible correct pair with spacing around the separator that the frozen matcher rejects. That is a grading limitation and the original score remains preserved. The separate initial run reproduced the same per-arm usage and exact counts. Its elapsed time was 6.19 s. No uncertainty calibration or multi-model quality claim follows from four development items.

See the [results](benchmarks/p1-evaluation/MODEL/results.json), [frozen protocol](benchmarks/p1-evaluation/MODEL/protocol.json), and [initial run](benchmarks/p1-evaluation/MODEL-initial/results.json). Native request and response files retain the exact prompts, chosen output shape and usage. SourceROI uses the existing exact grader, with no differentiated detection established.
