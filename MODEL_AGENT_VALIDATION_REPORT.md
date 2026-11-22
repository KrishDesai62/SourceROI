# Real MODEL and AGENT validation

The standalone MODEL trial used six engineering-document tasks with identical supplied text, no retrieval, and two prompts on one Qwen2.5-1.5B-Instruct Q4_K_M revision. Both prompts matched **2/6** complete answers and **3/8** fields, with zero content improvements or regressions. Valid format rose from **0/6 to 3/6**. The baseline used **561 input / 186 output tokens** and averaged **494.30 ms** per request. The candidate used **681 input / 150 output** and averaged **444.00 ms**. Session wall time was **4.39 s** and **4.11 s**, respectively. All 12 requests reconciled with zero HTTP failures. These are prompt comparisons, and content judgments follow the frozen literal labels.

The read-only AGENT trial used two dependent questions from the reconciled run catalogue. The agent called the existing in-memory read tool, inspected its output, and continued to a named-field answer. In the first run it requested filenames instead of A/B. The controller denied all **24** requests. The follow-up allowed only exact registered table titles as aliases for the same two permitted handles. It kept filesystem paths and unknown tools invalid.

| Follow-up agent metric | Baseline | Candidate |
|---|---:|---:|
| Full task success | 2/2 | 0/2 |
| Correct fields | 4/4 | 1/4 |
| Both tables successfully read | 2/2 | 2/2 |
| Completed format | 2/2 | 2/2 |
| Temporary tool errors | 0 | 1 |
| Denied requests | 0 | 0 |
| Actual input/output tokens | 1,301 / 108 | 1,566 / 124 |
| Mean workflow latency | 1,475.90 ms | 1,700.91 ms |

Each changed task was a regression. For the first, the tool returned a deliberately corrupted count and the model repeated **99** instead of **8**. For the second, the model retried the transient error and read both tables, then returned the wrong values. Tool recovery and task success are separate metrics. The follow-up reconciled **13 generations**, **3,099 tokens**, **7.70 s** wall time, and zero HTTP failures. The two agent variants are development diagnostics. No unrestricted agent or external tool was exercised, and higher-level semantic review remains unknown.

[MODEL baseline](benchmarks/evaluation-reliability/run-v1/model-0/results.json) · [MODEL candidate](benchmarks/evaluation-reliability/run-v1/model-1/results.json) · [Agent initial](benchmarks/evaluation-reliability/catalog-v1/agent-results.json) · [Agent follow-up](benchmarks/evaluation-reliability/catalog-v2/agent-results.json)
