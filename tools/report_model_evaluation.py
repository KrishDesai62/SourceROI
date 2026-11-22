"""Render model-evaluation engineering evidence; real answers remain unknown."""
import argparse,json,sys,re,csv,shutil
from pathlib import Path
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.benchmark_token_optimization import ROOT,read,save,sha


def report(out):
    status=read(out/'status.json');plan=read(out/'protocol.json');fixture=read(out/'fixture-report.json');real=read(out/'blocked-qwen-plan.json')
    for name,h in plan['implementation_sha256'].items():assert sha(ROOT/'sourceroi/live'/(name+'.py'))==h
    tests=(out/'tests-full.txt').read_text() if (out/'tests-full.txt').exists() else ''
    last=tests.strip().splitlines()[-1] if tests.strip() else ''
    verification=last if re.fullmatch(r'\d+ passed in .+',last) else 'PENDING: full regression suite in progress'
    focused=(out/'tests-focused.txt').read_text().strip().splitlines()[-1]
    counts=Counter(r['status'] for r in fixture['records'])
    publics={}
    for arm in real['arms']:
        r=read(out/('public-retrieval-'+arm+'.json'));publics[arm]={'tasks':len(r['rows']),'full_reference_coverage':sum(v['reference_coverage']==1 for v in r['rows']),
            'unknown_reference':sum(v['reference_coverage'] is None for v in r['rows']),'estimated_context_tokens':sum(v['estimated_context_tokens'] for v in r['rows']),
            'wall_seconds':r['wall_ms']/1000,'cpu_seconds':r['cpu_seconds'],'errors':r['errors']}
    summary={'status':status,'fixture_execution_states':dict(counts),'public_development':publics,'full_tests':verification,'focused_tests':focused,
        'paired_fixture_gains':sum(p['gained'] for p in fixture['pairs']),'paired_fixture_losses':sum(p['lost'] for p in fixture['pairs']),
        'actual_answer_accuracy':None,'semantic_judgments_received':0,'actual_token_savings':None,'release_authorized':False}
    path=out/'summary-derived.json'
    if path.exists():path.unlink() # Derived report only; immutable raw files are never rewritten.
    save(path,summary)
    def write(name,text):(ROOT/name).write_text(text.strip()+'\n')
    commands='''```sh
python tools/benchmark_model_evaluation.py --output NEW_DIRECTORY
python tools/prepare_model_evaluation_data.py --output NEW_DIRECTORY/future-exclusions.json
python -m pytest -q tests/test_model_evaluation.py > NEW_DIRECTORY/tests-focused.txt
python -m pytest -q > NEW_DIRECTORY/tests-full.txt
python tools/report_model_evaluation.py --output NEW_DIRECTORY
```

Use a fresh directory and the existing configured environment (locally `workspace/design-partner/venv/bin/python`). No model server, weights, credentials or remote provider is needed. Existing supported worker process visibility is required; no sandbox/resource limit may be bypassed. The blocked Qwen plan reads the existing local native certificate for a configured model hash; it never consumes or reuses an inference permit. If that historical certificate is absent, prepare a descriptor with a genuine immutable model revision before attempting a real-model plan; do not invent one. Source snapshots and exact commands are retained in the canonical evidence directory.
'''
    footer=f'''\nVerification: **{verification}**; focused contract tests **{focused}**. Evidence: `{out.relative_to(ROOT)}`. Source hashes, raw records, failed/incomplete cases, CSV, fixture attempts, exposure exclusions, pending review packets and initial preparation/failure evidence are retained. No real generations, spending, weight downloads, deployment, automatic source changes or GitHub pushes.\n'''
    write('MODEL_AGNOSTIC_ARCHITECTURE_REPORT.md',f'''# Model-agnostic evaluation architecture

SourceROI does not require Qwen. Reused the existing `provider.run_chat` chat-completions interface, `run_external` restriction-bound HTTP v2 contract, `adapter.callback_for` Python integration, objective graders, bounded retrieval workers, SQLite history, authenticated FastAPI, dashboard and separate native/durable/semantic authority controls. This is an incremental evaluation layer, not another inference runtime.

Implemented `model_evaluation.py`: explicit model name/revision/provider/runtime/adapter identity; immutable plan/source/task/prompt/configuration hashes; four-arm paired plans; standardized response, citation, status and accounting records; exact paired gains/losses; pending blinded packet export. Model identity is CONFIGURED or adapter-asserted, not externally runtime-attested. Mutable revisions such as main/latest are refused. Provider adapters retain separately reported total tokens; engine task history now preserves that total and configured revision without asserting it was independently observed.

| Interface | Genuine support | This sprint's verification |
|---|---|---|
| Chat-completions compatible backend | Existing model-name-independent provider; llama.cpp request formatting retained | Fixed private transport fixture, including Qwen-style JSON schema, seed and disabled prompt cache; no runtime |
| Qwen2.5-1.5B via instrumented llama.cpp | Existing historically reconciled bounded smoke and single-use native gates | Configured SHA-bound blocked plan; no new inference or permit reuse |
| HTTP agent v2 | Existing manifest/version, model/prompt/retrieval identity and exact restriction acknowledgments | Deterministic HTTP adapter response fixture; no external endpoint contacted |
| Python callback | Existing trusted callback bridge with observed manifest, version, traces and identity | Three callback fixture tasks plus identity/manifest-drift negatives |
| Second real model / hosted providers | Not connected or validated; compatible future configuration only | No second weights, credentials, paid calls or cross-model empirical comparison |

The new POST `/api/v2/model-evaluations/prepare` only creates an offline plan, under existing operator/admin, login and CSRF checks. It accepts no execute/provider-response/approval shortcut. Plans and fixture reports use the existing runs SQLite table and history UI, with explicit unknown answer-quality/token-savings labels. There is no new response-upload route, model launcher, arbitrary callback registry or permit issuer. The platform's actual generation routes remain restricted.

Paired built-in retrieval is prepared for the existing chat path. HTTP/callback adapters own their retrieval: protocol v2 does NOT currently advertise arbitrary title-linked policy enforcement. External paired execution needs a separately reviewed capability/identity acknowledgment and execution gate; a prepared plan is not proof of that capability. The pure record normalizer is a trusted-Python accounting function, not a verifier of a dishonest application's claims or proof of generation authority.

Existing source/document/passage ablation, knowledge recommendations, impact mapping, Data CI and dashboard/core paths are retained. This layer cannot alter release decisions or convert fixture correctness to model accuracy. Durable provider reservations, cancellation/fencing and immutable semantic review remain in their existing subsystems; wiring a real paired dispatcher into those gates is deliberately unfinished while execution is prohibited.
'''+footer)
    table='| Arm | Exposed development queries | Full reference coverage | Unknown reference | Estimated context tokens | Actual answers |\n|---|---:|---:|---:|---:|---|\n'
    for a,r in publics.items():table+=f"| {a} | {r['tasks']} | {r['full_reference_coverage']} | {r['unknown_reference']} | {r['estimated_context_tokens']} | BLOCKED / UNKNOWN |\n"
    write('RAG_ANSWER_QUALITY_BENCHMARK.md',f'''# Paired RAG answer-quality benchmark status

**No new actual answer-quality experiment executed.** The permitted engineering slice is complete; real-model comparison is BLOCKED. Historical weak real-model experiments and the reconciled two-call Qwen accounting smoke remain historical, not answer-quality evidence for corrected retrieval.

Frozen development protocol: original, protected5, conventional title rerank5 and larger-context top10; identical question/source versions, model descriptor, system template, generation parameters and accounting rules within a model. Only retrieval policy differs. Fixture protocol `{plan['id']}`; blocked Qwen development protocol `{real['id']}`. Exact code, task, corpus, model-revision, configuration and template hashes are in saved plans. Model descriptor configured revision is not proof of a running runtime's revision. Any second model needs its own frozen protocol and separate results.

Executed {status['fixture_records']} fixed-fixture records over {status['fixture_tasks']} authored tasks and four arms. Fixture states: `{json.dumps(dict(counts),sort_keys=True)}`; {status['fixture_transport_attempts']} deterministic transport attempts, zero real generations. A cancellation before dispatch makes no attempt; failures/truncations remain unknown and are not retried. Fixture paired gains/losses: {summary['paired_fixture_gains']}/{summary['paired_fixture_losses']}; these are protocol mechanics, not scientific model performance. Expected values are authored development labels. Fixture logic sees question/context, not the expected-answer field. All actual correctness/usage/cost fields in CSV remain null.

Also executed retrieval-only preparation on **11 previously exposed public tasks**: first four multi-document, first four single-document and first three unknown-reference tasks from the prior 113-query corpus; all 999 documents retained. This deterministic category prefix is development material, not a new independent cohort. Its results must not replace the stronger prior 110-annotated-task result.

{table}

Historical retrieval raw-count audit confirms 69/110 → 90/110, 63833 → 63784 character-based token estimates across 113 queries, zero original-baseline losses, at most five passages; title rerank 75/110 and top10 90/110 at 143604 estimates. These remain **reference coverage, not generated-answer accuracy**. The corrected policy stays opt-in; default unchanged.

Objective exact/QA grading is represented separately from citation integrity and semantic support. Incomplete/failed/cancelled outputs cannot count as correct; missing pair members make comparison INCONCLUSIVE. Citations must belong to selected version-bound passages; citation integrity alone never establishes entailment. Semantic correctness, unsupported claims, independently reviewed multi-hop reasoning and unanswerable-answer accuracy remain UNKNOWN. The original SQuAD impossible label is paragraph-local, not a claim about the whole mixed corpus.

Blinded packet export contains question, answer and actual selected evidence, with arm/model mapping kept separately (private mapping mode 0600). Packets are PENDING, derived solely from fixed fixtures; no human judgments were fabricated or imported. Existing authenticated semantic review is not bypassed. A separate review workflow with verified independent reviewers, full claims and source/version binding is still required; export alone is not completed independent validation.

`MODEL_COMPARISON_RESULTS.csv` has 40 fixture records and 44 BLOCKED real-model task/arm rows. Actual correctness and actual provider tokens are distinct from fixture exact checks and fixture counters. Every failure is retained; no accuracy is inferred from evidence coverage. Conventional fixture comparisons tie; no real answer/cost advantage is established.

{commands}
'''+footer)
    write('TOKEN_AND_COST_VALIDATION.md',f'''# Token and cost validation

| Quantity | Meaning | Current evidence |
|---|---|---|
| Estimated context tokens | Sum ceil(selected passage body characters/4), excluding prompt scaffolding and completion | Measured offline, labeled estimate |
| Actual tokenizer context | Counts from an already approved tokenizer | UNKNOWN; no tokenizer/server started |
| Reported prompt/completion/total | Provider/application counters; reported total remains separate from sum-derived total | No new real provider usage |
| Fixture counters | Deliberately fixed 100 prompt / 10 completion / 110 total where present | Stored only in fixture_counters, never actual usage |
| Derived total | Prompt + completion only when both known | Unknown if either absent; inconsistent reported total rejected |
| Rate-based cost estimate | Actual reported counts times configured rates | Arithmetic tested; distinct from actual billed USD |
| Actual inference cost | Genuine provider billing / verified cost evidence | UNKNOWN, not fabricated as $0 |
| External spending this sprint | Paid calls actually made | $0; none made |
| Latency | Supervised retrieval time or fixture transport wall time | Not real LLM latency |

Zero external spend is not evidence that an unexecuted model comparison costs zero. Missing usage stays null, including failed/incomplete/cancelled cases. Booleans, negative usage and contradictory totals are rejected by the common record contract. The provider adapters retain raw reported totals; existing native accounting remains the source of native reconciliation, not this record normalizer.

No real token savings, acceptable-answer-quality cost reduction or model efficiency advantage was verified. Prior 52.6% token reduction failed its answer-quality requirement; marginal 1.5% context reduction and 63833 → 63784 estimates must not be recycled as proven real-model savings. All four retrieval arms' development context estimates and wall/CPU overhead are in raw public-retrieval files. Fixture end-to-end tool wall time is {status['wall_seconds']:.3f}s, including local retrieval, fake transport, grading and serialization; it is not model inference time or developer time saved.
'''+footer)
    write('END_TO_END_VALIDATION_STATUS.md',f'''# End-to-end validation status

| Work | Status |
|---|---|
| Model-neutral identity, paired protocol, record/usage validation | Implemented and fixture tested |
| Existing llama.cpp/Qwen-compatible request | Preserved; deterministic transport test only this sprint |
| Existing HTTP-v2 / Python callback contracts | Tested with explicit fixtures |
| Four-arm retrieval on 11 exposed public tasks | Executed offline; raw evidence retained |
| Real Qwen paired answers | BLOCKED; no inference authorized |
| Second real model | NOT CONFIGURED; no download or connection assumed |
| Actual answer improvement / real token savings | UNKNOWN |
| Independent blinded semantic judgments | PENDING; export scaffold only, zero received |
| Release authorization / default promotion | NOT AUTHORIZED |

The new workflow always denies real dispatch. A configured model/revision or offline plan cannot grant a permit; consumed historical native authorization cannot be reused. The existing hard aggregate-memory boundary and independent security assessment remain unresolved. Sampled RSS/two-slot admission is not a hard aggregate memory guarantee. Authentication, role/CSRF checks, source/version eligibility, worker supervision and existing strict release policies remain unchanged.

Next concrete step: complete the separately reviewed security/execution gate, verify the exact selected runtime/model build, obtain fresh explicit bounded inference authorization, and connect the frozen paired dispatcher to existing durable per-attempt reservations/native permits/reconciliation with zero retries after uncertainty. Only then freeze actual model/prompt/parameters and public acquisition windows, apply `future-exclusions.json`, acquire new publisher-authored tasks without outcome filtering, and run matched original/protected retrieval under the SAME model. Keep second-model results separate. Independently administered or externally reviewed semantic acceptance remains distinct from self-run public QA.

Future data preparation audited {len(read(out/'future-exclusions.json')['task_ids'])} exposed task IDs, {len(read(out/'future-exclusions.json')['question_strings'])} question strings, {len(read(out/'future-exclusions.json')['titles'])} titles and {len(read(out/'future-exclusions.json')['document_sha256'])} source hashes. It includes previously downloaded rejected rows. No new independent questions were acquired; no source or outcome labels were rewritten.

{commands}
'''+footer)
    prior=(out/'before/SOURCEROI_RESUME_METRICS.md').read_text()
    write('SOURCEROI_RESUME_METRICS.md',prior+f'''\n## Model-agnostic evaluation infrastructure sprint\n\nImplemented frozen model/revision-bound paired plans and standardized answer/citation/usage/status records around existing chat, HTTP-v2 and Python callback interfaces. New offline engineering evidence: 40 fixture records across four retrieval arms, three callback fixture tasks, 44 retrieval-prepared public development task/arm cases, and negative identity/accounting/auth/failure tests. These counts are test workload, not model accuracy, real token savings, customer adoption or independent validation.\n\nNo stronger empirical answer/cost metric was established; retain the preceding 69/110 → 90/110 retrieval result, 75.8% in-sample ablation, 9/9 controlled Data CI detections and measured planner timing with their original qualifications. No second real model was evaluated. The earlier four resume bullets remain supported; a qualitative engineering addition, if space permits: “Built model-neutral paired-evaluation contracts with revision-bound provenance, strict usage accounting and authenticated offline comparison plans.”\n'''+footer)
    readme=ROOT/'README.md';text=readme.read_text();marker='## Architecture and trust boundaries'
    addition=f'''## Model-agnostic answer evaluation\n\nSourceROI supports the existing chat-completions, restriction-bound HTTP-agent v2 and trusted Python callback interfaces. Qwen is an optional existing baseline. New offline paired plans bind model revision, prompt/configuration, question/source versions and original/protected/conventional retrieval arms. POST `/api/v2/model-evaluations/prepare` prepares a plan only; history displays explicit unknown results. External-agent arbitrary title-policy enforcement and real paired dispatch remain gated work.\n\n{verification}. Fixed offline fixtures validated accounting, failures, identity drift and citation handling; no new real answer-quality or model-token saving was measured. Real inference remains disabled pending security/execution review and fresh authorization. The prior retrieval measurements above remain historical evidence, not generated-answer accuracy.\n\n[Architecture](MODEL_AGNOSTIC_ARCHITECTURE_REPORT.md) · [Paired benchmark status](RAG_ANSWER_QUALITY_BENCHMARK.md) · [Comparison CSV](MODEL_COMPARISON_RESULTS.csv) · [Usage/cost distinctions](TOKEN_AND_COST_VALIDATION.md) · [Execution blockers and next step](END_TO_END_VALIDATION_STATUS.md)\n\n'''
    start=text.find('## Model-agnostic answer evaluation')
    if start>=0:text=text[:start]+text[text.index(marker,start):]
    text=text.replace(marker,addition+marker);readme.write_text(text)
    print(json.dumps(summary,indent=2))

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);report(ap.parse_args().output.resolve())
