# SourceROI real-model answer validation

**NO-GO for a limited external pilot. Keep `title_bridge/protected` opt-in.** The corrected policy recovered more registered evidence, but publisher exact-match answers moved from **35/110 (31.82%) to 36/110 (32.73%)**. Two answers improved and one regressed. The paired gain was **+0.91 percentage points** with a 95% question-family bootstrap interval of **−1.85 to +4.42 points**.

## Experiment

The previously exposed retrieval-acceptance cohort comprised 110 publisher-annotated HotpotQA and SQuAD questions and three SQuAD questions labeled unanswerable in their original paragraphs. Both arms replayed the original frozen passage IDs in order against the same versioned, pooled corpus, with a five-passage limit. The three paragraph-unanswerable cases were generated and recorded separately because their publisher labels do not establish unanswerability against the pooled corpus. The corpus, task, model, native runtime, and passage-selection identities are in the [run protocol](benchmarks/real-model-answer-validation/run-v1/protocol.json). The [frozen source provenance](benchmarks/reliable-retrieval/sprint-v1/new-evaluation/download-manifest.json) records acquisition details.

Both arms used Qwen2.5-1.5B-Instruct Q4_K_M in the instrumented llama.cpp b12345 runtime through SourceROI's existing chat adapter. The adapter used identical system instructions, numbered passage citations, the same abstention instruction, JSON-object output, temperature 0, seed 1729, disabled prompt caching, and a 96-token output limit. Arm order alternated by question. The run used 15 bounded native sessions with single-use authorization and no retries. All 74 pairs whose ordered selections were identical returned byte-identical model responses.

The accuracy endpoint uses normalized exact matching against publisher answers and supplied alternatives. Confidence bounds resample whole registered question families with 10,000 draws. They describe uncertainty on this exposed cohort. The run did not acquire a separate cohort. Existing benchmark material was exposed and independent semantic reviewers were unavailable for adjudication.

## Measured results

| Metric | Original | Protected |
|---|---:|---:|
| Exact-match correct | 35/110 (31.82%) | 36/110 (32.73%) |
| Exact-match correct and all registered quotes cited | 14/110 (12.73%) | 19/110 (17.27%) |
| Unique citations containing a registered quote, annotated questions | 111/255 (43.53%) | 120/273 (43.96%) |
| Unique citations resolving to a supplied passage, all questions | 242/265 (91.32%) | 256/280 (91.43%) |
| Actual input tokens, 113 requests per arm | 88,879 | 89,017 |
| Actual output tokens, 113 requests per arm | 3,062 | 3,102 |
| Mean chat request latency | 1,238.68 ms | 1,241.52 ms |
| Median chat request latency | 1,196.77 ms | 1,208.56 ms |

The 95% paired interval for the change in exact match plus full cited-reference coverage was **+0.91 to +8.93 percentage points**. This secondary endpoint verifies registered quote presence in the cited passages. Semantic grounded-correct rate, citation precision, and hallucination rate remain unknown. In the 110 annotated pairs, 34 answers matched both times and 73 missed both times. The paired latency difference was **+2.84 ms** per request (95% interval **−11.22 to +16.85 ms**). The input and output increases were **138** and **40** tokens overall, respectively.

The 15 native sessions reconciled **226 generations**, **184,060 total measured tokens**, and **zero failed requests**. The execution phase took **299.57 s**, including model startups and accounting, of which **288.33 s** was supervised runtime across sessions. Request latency excludes retrieval and model startup. External API spending was **$0**. The [machine-readable summary](benchmarks/real-model-answer-validation/run-v1/summary.json) records native reconciliation, uncertainty and denominators.

## Failure analysis

Evidence availability and answer exactness diverged. The corrected policy retrieved every registered quote on **90/110** questions, up from **69/110**. With all registered quotes present, **42/69** original answers and **56/90** corrected answers still missed exact match. With incomplete references, the respective figures were **33/41** and **18/20**. These are diagnostic groups. Incomplete annotations do not rule out adequate alternate evidence, and a full-coverage mismatch can reflect model behavior or a limitation of exact matching.

- **Coverage improved on 23 questions.** Two exact matches were gained, five answers stayed exact, fifteen stayed inexact, and one regressed. In the Sam Duckworth question, the answer moved from “2006” to the published “January 2004.” In the Camel Up and Outrage! question, it moved from a response about public opposition to “A board game,” which matched the label.
- **Reasoning and entity selection remained problems.** For the Cooking Light and Vibe comparison, the model still said “No” after registered coverage reached 100%, versus the published “yes.” For the Shep Meyers question, full coverage coincided with a regression from the published answer “Shep Meyers” to “Coleman Hawkins.” The case shows an answer regression under the corrected passage selection. An independent reviewer would be needed to assign a precise causal mechanism.
- **Exact-match disagreements need adjudication.** “Xcel Energy” versus “Xcel Energy Inc.” and “Madrid” versus “the autonomous community of Madrid” both failed the frozen matcher. They are review candidates. No labels were changed after inference.
- **Citation validity and evidence coverage are distinct.** The evaluation resolves every cited passage ID and checks whether the cited passages contain any or all registered quotes. Records leave semantic support and unsupported claims unscored pending claim-level review.
- **Abstention was rare.** The original arm abstained on 0/110 publisher-answerable questions and the corrected arm on 1/110, with half of the registered evidence retrieved for that question. Both answered all three paragraph-unanswerable questions. A pooled-corpus adjudication is required to determine whether those six responses should have abstained.

See the [per-question results](benchmarks/real-model-answer-validation/run-v1/per-question.json) for raw answers, citations, reference answers, failure categories, retrieved passages, and usage. The [paired results](benchmarks/real-model-answer-validation/run-v1/pairs.json) show which passages were added and removed. The [blinded review packet](benchmarks/real-model-answer-validation/run-v1/review-packet.json) omits arm labels. Keep the mapping separate from reviewers.

## Conventional evaluation

The existing conventional evaluator saw the same registered labels, generated answers, and selected passages. It found the same two exact-match improvements and one regression. Across the **220 annotated arm records**, SourceROI's deterministic block checks and the conventional evaluator agreed on **220/220**. They flagged **96/110** original and **91/110** corrected records. The three paragraph-only cases per arm were excluded from this agreement calculation because their publisher labels apply to a different scope.

The paired records expose passage additions and removals, and the conventional checks show the supplied citation and source-version outcomes. The benchmark varied retrieval against a fixed corpus and had no independently labeled source interventions or operator timing. The results establish a tie on measured regression detection. Source-impact diagnosis and workflow advantages remain unmeasured.

## Reproduction and verification

From the repository root, use the existing environment with SourceROI's dependencies. To re-score the captured outputs into a fresh directory without dispatching another generation, run:

```sh
workspace/design-partner/venv/bin/python -m tools.summarize_real_model_answers \
  benchmarks/real-model-answer-validation/run-v1 /tmp/sourceroi-answer-replay
```

For a new native run, use a fresh destination and supply fresh, actual user authorization. The runner checks the existing native certificate and retains per-session requests, raw responses, and reconciliations.

```sh
workspace/design-partner/venv/bin/python tools/validate_real_model_answers.py \
  run benchmarks/real-model-answer-validation/run-v2 \
  --authorization-basis "$SOURCEROI_FRESH_INFERENCE_AUTHORIZATION"
```

Verification covered the default retrieval setting, protected opt-in behavior, native accounting and isolation, and the existing workflow. The focused suite passed **73 tests in 17.31 s**. The tracked diff matched the pre-run snapshot and all **2,247** files checked against the frozen retrieval evidence manifest matched their SHA-256 values. Run records retain release authorization and automatic application as false. All source fingerprints matched the frozen manifest. See the [verification record](benchmarks/real-model-answer-validation/run-v1/verification.json).

## Remaining pilot blockers

- Independently adjudicate semantic answer correctness, claim support, citation entailment, and pooled-corpus abstentions. Report reviewer agreement and resolve disagreements before estimating grounded-correct or hallucination rates.
- Use an untouched, representative cohort and predefine minimum quality, regression, citation, and abstention thresholds. Include known unanswerable questions at the corpus or task scope being evaluated.
- Clear the outstanding runtime isolation and independent security acceptance gates before external data or access.
- Validate any claimed source-impact or evaluation-workflow advantage using independently labeled interventions or a measured operator study.
