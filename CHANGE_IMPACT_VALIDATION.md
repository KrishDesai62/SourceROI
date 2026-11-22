# Change-impact validation

The agent diagnostic binds the controlled fault to a frozen task ID, source manifest, model revision and tool settings. A separate targeted execution reran the bound task in both arms. The exhaustive baseline ran two tasks per arm, including one control unaffected by the explicit fault. This verifies a selector for a known dependency. It does not validate learned impact selection or exhaustive equivalence.

| Measurement | Exhaustive | Targeted |
|---|---:|---:|
| Task-arm evaluations | 4 | 2 |
| Actual model generations | 13 | 7 |
| Measured model tokens | 4,974 | 2,584 |
| Runtime including native startup | 11.34 s | 6.04 s |
| Regressions found | 0 | 0 |

The targeted run avoided **6 generations and 2,390 tokens**, finished **5.30 s** sooner in this observed pair, and reproduced the selected task outcome. It missed zero observed regressions because the exhaustive run had zero regressions. The trial cannot estimate sensitivity to real regressions. There was no separate overhead repetition, operator timing, or independently labeled impact validation. A conventional exhaustive evaluation using the same deterministic success rule makes the same assessment. The selector is based on the declared fault predicate, which either workflow could use.

The RAG passage cap and MODEL prompt comparisons ran independently with frozen configurations and case-level pairs. Cross-system targeting for changes to a document, model or prompt, independent diagnosis accuracy, and a broader regression sample remain unfinished.

See the [exhaustive result](benchmarks/p1-evaluation/AGENT/results.json) and [targeted result](benchmarks/p1-evaluation/AGENT-targeted/results.json).
