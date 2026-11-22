# Frozen public retrieval evaluation

The corrected policy was frozen before downloading this sample: **113 queries, 110 annotated, 3 with no registered reference; 999 documents, 1046 passages.** The 100 multi-document tasks contain publisher supporting-fact labels; single-document and unsupported-original-paragraph SQuAD cases remain separate. Corpus includes original distractor articles; all methods search the same pooled corpus, not isolated per-question gold contexts.

Public publisher-authored annotations come from [HotpotQA](https://hotpotqa.github.io/) and [SQuAD 2.0](https://huggingface.co/datasets/rajpurkar/squad_v2/blob/main/README.md), CC BY-SA 4.0 with attribution. Exact row windows and ordered eligibility rules were frozen before acquisition. Exclusions include known prior question IDs/strings, article titles, source-byte hashes, ALL downloaded previous-sprint rows and historical validation caches. Hotpot article families are disjoint across chosen tasks; at most two answerable and one unanswerable SQuAD question per new article. No retrieval outcomes or chunk-coverage filters chose tasks. A global-cap loop defect initially selected 117 queries; before retrieval evaluation, a recorded deterministic correction retained the first 100 Hotpot records and all SQuAD records (113 final queries). The original acquisition/freeze is preserved in `acquisition-initial-v1`; `acquisition-correction.json` binds the correction and unchanged policy. No new outcomes were available when the cap was corrected. Raw downloads, hashes/ETags, published spans and task IDs are preserved. URLs are content-addressed by saved response SHA, not claimed immutable upstream revisions.

These are newly acquired questions under the recorded local exposure audit. They use the same benchmark families as development: **not a new-domain test, external execution, customer study or independent semantic adjudication**. Unknown historical exposure and semantic near-duplicates cannot be ruled out. SQuAD unsupported labels concern the supplied paragraph; no global unsupported-answer correctness is inferred. Three timing passes are repetitions of the same sample, not three independent datasets.

| Method | Full references | Multi-doc full | Reference losses | Estimated tokens (all queries) | Mean wall s | Mean CPU s | Selector wall s | Failed batches |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| original | 69/110 | 59/100 | 0 | 63833 | 10.945 | 13.629 | 2.219 | 0 |
| top6 | 74/110 | 64/100 | 0 | 78815 | 10.891 | 13.635 | 2.196 | 0 |
| top7 | 79/110 | 69/100 | 0 | 94803 | 10.912 | 13.717 | 2.221 | 0 |
| top10 | 90/110 | 80/100 | 0 | 143604 | 10.998 | 13.745 | 2.214 | 0 |
| mmr5 | 67/110 | 57/100 | 4 | 64246 | 11.097 | 13.962 | 2.560 | 0 |
| title_rerank5 | 75/110 | 65/100 | 2 | 63945 | 11.341 | 14.297 | 2.598 | 0 |
| ranked_budget7 | 75/110 | 65/100 | 0 | 77814 | 10.819 | 13.439 | 2.196 | 0 |
| prf_budget7 | 76/110 | 66/100 | 0 | 77919 | 15.027 | 19.349 | 6.437 | 0 |
| linked5 | 90/110 | 80/100 | 1 | 63681 | 10.969 | 13.720 | 2.551 | 0 |
| protected5 | 90/110 | 80/100 | 0 | 63784 | 11.005 | 13.766 | 2.554 | 0 |


Primary equal-passage comparison: protected5 versus original, MMR and conventional title reranking, all at most five passages with identical eligible documents/question information. They share the same additive character cap settings; this is equal passage cap, not identical realized context characters. Legacy linked5 is an experimental historical comparator. Top6/7/10 and bounded ranked/PRF7 are larger-passage tradeoffs; top10 reaches 90/110 at 143604 estimated tokens. Corrected versus title-only: 90 versus 75 full tasks, 63784 versus 63945 estimated tokens. Report every method, including stronger conventional or legacy outcomes. Compared directly with top10, corrected retrieval has lower partial/full reference recall on 11 tasks and higher recall on 9; equal aggregate full-coverage counts do not imply per-question evidence equivalence. All comparator task IDs are retained in `pairwise-reference-comparison.json`.

Corrected versus original: +21 fully covered tasks, estimated body-token change -0.08%, mean wall change +0.54%. No new evidence-based policy tuning occurred after evaluation. Frozen acceptance: `{"beats_every_equal_five_baseline": true, "complete": true, "coverage_improved": true, "no_conflict_signal_losses": true, "no_relative_reference_losses": true, "passage_cap": true, "tokens_within_105_percent": true}`.

Reference recall is averaged over annotated queries only; multi-document full coverage requires all registered supporting quotes, not just presence of a document. Actual relevance precision remains unknown because positive supporting labels are not exhaustive relevance judgments. Relative losses include partial-reference decreases, not only newly incomplete tasks. Raw CSV includes mean recall, characters, passage counts, selector/total CPU, failures and evidence paths. Generated-answer accuracy, actual tokenizer/provider token usage, inference costs and developer-time savings remain UNKNOWN. Character estimates sum ceil(body characters/4); they exclude prompt scaffolding/completion.

Mean wall/CPU covers bounded four-query worker batches, ranking/selection, grading, serialization and supervision after a shared ingestion. Ingestion is shared and excluded; service/network/model time is excluded. Analytical caches cleared per method, OS caches warm, method order cyclic over three passes. Existing worker CPU/wall/RSS/output bounds were not changed. Before retrieval evaluation, the initial full regression suite exposed a scratch-cleanup inventory race (624 passed, one failure). The recorded execution amendment fixes only vanished-file accounting using one lstat; all quotas and other filesystem errors remain. The original failure and before/after runtime hashes are preserved. This applies equally to every benchmark method and changes no retrieval policy. Confidence sensitivity by 105 task/article groups: exploratory full-coverage delta interval [11.926605504587156, 26.85185185185185] percentage points; it is not population proof and did not select the policy.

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

## Workflow and security verification

Full final regression suite: **637 passed in 592.24s (0:09:52)**. Separately added corrected-policy feature/API integration suite: **10 passed in 16.74s**. The latter runs the existing eight-feature harness with the corrected opt-in setting, plus document/passage counterfactual and authenticated API/persisted-history checks. Synthetic HTTP responses are explicitly test stubs, not real model inference or answer-accuracy evidence.

Existing decision engine reexecuted 8 authored cases across original/corrected policies: 32/32 source actions match the frozen fixture expectations; changed original/corrected action cases []; 48/48 experiment verdicts tie conventional checks. Release authorization remains False. These fixtures test software behavior, not independently adjudicated recommendation accuracy. Full new-public decision-engine evaluation is not claimed; the shared fixture runner bounds that supplement to cohorts of at most 50 tasks and the new cohort exceeds it.

Source/document/passage exclusions, counterfactuals, monitoring/impact mapping, Data CI, SQLite, dashboard/core integration and authenticated API are covered by existing full tests and the corrected-policy supplement. No live browser usability study or deployment occurred. Parent/source-version checks, auth/roles, protected-regression policy and worker resource limits remain. Hard aggregate memory isolation and independent security/semantic acceptance remain pending. Real model generations 0; external spend $0; no push, release or automatic source modification.
