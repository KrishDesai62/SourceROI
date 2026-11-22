# Real local AGENT validation

The tool loop used Qwen2.5-1.5B-Instruct Q4_K_M through the existing certified local runtime. The model saw two passage handles produced from each question's frozen evidence, chose requests and inspected returned text in subsequent turns. The tool reads only a fixed in-memory map. It cannot write files, launch commands, or access network or filesystem paths. The controller accepts the two supported shapes of the arguments and rejects malformed requests, unknown tools and unknown handles. A final answer is accepted only after both passages have been read.

The bounded comparison used two engineering-document tasks from the advanced composer. A controlled candidate tool failure returned a temporary error on the first read of passage A on the first task. The task-success check requires both successful evidence reads and the frozen exact answer.

| Measure | Baseline | Candidate |
|---|---:|---:|
| Task success | 0/2 | 1/2 |
| Finished with both passages read | 2/2 | 2/2 |
| Successful tool executions | 4 | 4 |
| Injected tool errors | 0 | 1 |
| Denied tool attempts | 0 | 0 |
| Measured input tokens | 2,101 | 2,535 |
| Measured output tokens | 155 | 183 |
| Mean workflow latency | 2,273.61 ms | 2,662.05 ms |

The candidate retried the failed read, read the other passage, and returned an exact answer on the affected task. One pair gained and none regressed. The extra retry changed model context, so the gain is an observation about this interaction. It supplies no evidence that worse tool availability improves quality. Successful reads were one per required passage in each final arm. The reported trace uses tool allowlist outcomes and deterministic answers; trajectory optimality and semantic quality were not adjudicated.

The final run reconciled **13 generations**, **4,974 tokens**, **11.34 s**, zero failed HTTP requests and **$0** external spend. The [first diagnostic](benchmarks/p1-evaluation/AGENT-initial/results.json) preserved 10 denied requests when the model used a nested argument shape unsupported by that first controller. The initial run reconciled 14 generations and 4,936 tokens. A deterministic safety test separately rejects an attempted delete and path-like handle and verifies that the injected error is consumed once. No real destructive operation is configured.

The [results](benchmarks/p1-evaluation/AGENT/results.json) retain per-step arguments, tool outcomes, timing, usage and source references. The typed shared record omits raw tool arguments and outputs. The trusted local diagnostic separately stores the full source-bearing trace and has no classified-data redaction assurance.
