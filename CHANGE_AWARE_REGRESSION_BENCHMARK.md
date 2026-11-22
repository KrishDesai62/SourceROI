# Change-aware regression benchmark

All arms used Qwen2.5-1.5B-Instruct Q4_K_M, 12 frozen development questions, the original five-passage policy and the same required fields and grading. The candidate snapshot replaced two unique source statements in separate documents and appended unrelated archival metadata to a third. Developer-authored impact labels bind the replaced spans to four tasks and were frozen before selection. Neither selector received target task IDs or model outcomes. Both could access existing benchmark references. The conventional selector used references to the changed documents. SourceROI used its existing source-change planner.

| Candidate evaluation | Exhaustive | Conventional targeted | SourceROI targeted |
|---|---:|---:|---:|
| Tasks run | 12 | 9 | 9 |
| Observed regressions detected | 2 | 2 | 2 |
| Observed regressions missed | 0 | 0 | 0 |
| Regression false alarms | 0 | 0 | 0 |
| Selection precision against frozen affected-task labels | 4/12 | 4/9 | 4/9 |
| Selection recall | 4/4 | 4/4 | 4/4 |
| Actual candidate input/output tokens | 3,770 / 528 | 2,854 / 401 | 2,854 / 401 |
| Candidate session wall time | 12.84 s | 10.33 s | 9.70 s |

Exhaustive content fell from **6/12 to 4/12**, with no gains. Two previously correct answers followed corrupted source claims, one about accepting client-supplied reviewer names and one about committing CREATED and QUEUED together. The other two tasks with edited reference spans were already incorrect at baseline. The planner named the edited document for both observed regressions. That matches the controlled change on these two cases and does not independently prove causal impact diagnosis. Both targeted arms selected the same tasks and matched the exhaustive regression set.

Both targeted trials avoided **3 generations and 1,043 tokens**. Observed candidate-session savings were **2.51 s** conventional and **3.14 s** SourceROI. Session time includes local startup, retrieval, generation, and shutdown. It excludes input staging, source parsing before the session, and selection. The SourceROI planner including snapshot verification took **220.22 ms**. The conventional membership pass took **0.0105 ms** after a shared diff, so the two selection timings have different boundaries. One timed session per arm cannot establish a speed winner. The sample produced a detection and token tie.

The two document edits and unrelated appendix were applied only to experimental copies. Separate prompt and tool checks appear in the [MODEL and AGENT report](MODEL_AGENT_VALIDATION_REPORT.md). The trial lacks independent labels, repeat timing, multiple source-change scenarios, and cross-system targeting. The two-regression denominator is too small to infer a production miss rate.

[Protocol and exact edits](benchmarks/evaluation-reliability/run-v1/protocol.json) · [Impact and detected IDs](benchmarks/evaluation-reliability/run-v1/impact.json) · [Selection timing](benchmarks/evaluation-reliability/run-v1/selections.json)
