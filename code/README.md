# Campaign budget agent — "Are the Campaigns Working?"

An LLM + VLM agent that decides, for each client request, which ads to fund, in which
placements (scopes) and how much, using only the evidence published by `as_of`. An OpenAI model
reads the request, chooses how the allocator should be constrained, reads the creatives (through
cached Gemini vision annotations), and writes the comparisons, creative briefs and rationale.
Deterministic tools do every calculation and verify whatever the model proposes.

## Setup

```bash
pip install -r code/requirements.txt          # requests, google-genai
cp code/.env.example code/.env                # then fill in the keys
#   OPENAI_API_KEY=...   planning agent
#   GROQ_API_KEY=...     optional: only to look up the earlier gpt-oss-120b verdicts (agreement check)
#   GEMINI_API_KEY=...   only to rebuild the cached vision annotations (build_annotations.py)
```

Python 3.11. The supplied `dataset/` folder must sit next to `code/` (the repository layout).

## Reproduce

```bash
python code/run_pipeline.py               # the whole submitted pipeline, one command:
```

1. `main.py`: agent over the 500 scored requests, writing `./output.csv` and `code/traces/scored/`.
   gpt-6-luna handles most cases; gpt-6.1-terra handles the 130 rule-heavy ones.
2. `evaluation/main.py --judge all`: evaluator plus the independent judge (gpt-5.6-luna, not an agent model).
3. `evaluation/select_reruns.py`: selects cases by rule. A case is flagged when the evaluator or
   judge failed it or found an unanswered ask, when it needed a validator repair, or (luna-run
   cases only) when its plan disagrees with the deterministic draft. Disagreement alone is never a
   failure. Selection is capped at `--max-usd` (default $1.60).
4. `main.py --rerun code/evaluation/rerun_cases.json`: flagged cases are re-run on
   gpt-6.1-terra with the evaluator's and judge's specific findings as feedback (for example
   "sub-question X unanswered"). A rerun replaces the original only if it checks out at least as
   well, judged by the same judge: evaluator verdict, validator errors, judge verdict, unanswered
   asks, evaluator findings, validator warnings. Agreement with the draft is not scored. Otherwise the original is kept and the outcome is logged in
   `traces/scored/_rerun_outcomes.json`.
5. `evaluation/main.py --judge all`: final `evaluation.md` and `usage_report.md`.
6. `evaluation/disagreement.py`: LLM-vs-deterministic report, including rerun outcomes.
7. `evaluation/validate_output.py`: contract check of `output.csv` (header, 500 case ids,
   compact single-line JSON arrays, `null` for pending, numbers for confirmed values, UTF-8/LF,
   budget reconciliation). It is read-only and never edits the file.

```bash
python code/main.py                       # step 1 alone (first-pass output.csv)
```

Other entry points:

```bash
python code/main.py --sample              # 37 sample requests -> code/cache/sample_output_pred.csv
python code/evaluation/sample_score.py    # field-by-field comparison with dataset/sample_output.csv
python code/main.py --no-llm              # deterministic engine only (ablation / fallback)
python code/main.py --provider gemini     # the same agent on Gemini
python code/build_annotations.py          # rebuild the one-time LLM/VLM annotations in code/annotations/
```

## How it works

```
request ─► retrieval tools ─► deterministic draft plan ─► LLM agent (schema-bound tool loop)
            (brief, scopes,      + suggested constraints      │  run_allocator / calculate /
             pooled metrics,       from labelled records      │  get_delivery / inspect_media /
             limits, creatives,                                │  test_feasibility
             A/B arms, video                                   ▼
             segments, VLM       constraint + quote verifiers ─► allocator ─► writer ─► validator
             compliance)                                                    (output row + trace)
```

1. **Retrieval tools** (`agent/tools.py`) are bound to one case and respect the cutoff: only
   records with `reported_on <= as_of` count, the latest snapshot per delivery wins, and a pending
   snapshot (`settles_on` set, count null) stays pending. Deliveries of the same ad in the same scope
   are pooled. Records published later are shown as `visible_at_cutoff: false`, so the agent can say
   when they land.
2. **One-time LLM/VLM annotations** (`build_annotations.py`, cached in `annotations/`):
   * `media_notes.json`: Gemini watches every video (timestamped timeline, on-screen text, when
     the product first appears) and reads every image or carousel.
   * `limit_reasons.json` / `measurement_definitions.json`: Gemini labels the free-text limit
     reasons (signed block price, contribution terms, test quotes, creative requirements) and
     outcome definitions (signed reconciliation vs. dashboard export or planning deck).
   * `creative_compliance.json`: the VLM checks each served creative against the signed
     placement requirement in force, such as "exactly one image" or "4-second slot showing the
     order-ahead message". Videos are judged on the portion that **actually played** in that
     placement (bounds from the video-segment reports). The model lists must / must-not /
     allowed conditions, and code derives the verdict.
3. **Deterministic draft**: the allocator (`agent/planner.py`) ranks the (ad, eligible scope)
   pairs whose primary metric is settled and whose secondary metric settled within the limit.
   It fills each with min(remaining budget, scope cap, ad-specific limit in force, shared cap).
   Unallocated = budget − allocations. On the 37 worked samples this reproduces every
   allocation and unallocated amount and all 270 decision-metric pairs.
4. **LLM agent** (`agent/agent.py`, prompts in `agent/prompts.py`, OpenAI client in
   `agent/llm_openai.py`). It gets a compact evidence pack (only this case's request, brief,
   scopes, pooled performance at the cutoff, limits in force, A/B arms, video segments,
   compliance verdicts, and creatives with their cached media notes, identical media described
   once and no file paths), the draft and the suggested constraints. It decides which request-specific rules apply
   (shared caps effective at `as_of`, indivisible blocks with projected outcomes, signed
   contribution terms, minimum-outcome gates, creative exclusions, conditional tests) and
   expresses them as allocator constraints. It then writes the comparisons, creative
   recommendations, evidence notes and rationale. Most cases take one model call, at most three.
   Every answer is bound to a strict JSON schema (`agent/schema.py`, OpenAI structured outputs),
   so there are no broken-JSON retries. Rule-heavy cases (block bookings, contribution terms,
   shared caps, priced tests: 91 of 500) go to `gpt-6.1-terra`, the rest to `gpt-6-luna`.
   Model choice: four candidates were probed on the same hard cases; the cheapest current-gen
   model wrote the most accurate rationales, and the stronger tier adds insight on the rule
   cases at about 9x the price (see `evaluation/usage_report.md`).
5. **Verification**: every number in a proposed constraint or test quote must appear in the
   request, the brief or a limit record visible at the cutoff, and every id must belong to the
   case. Anything else is dropped and logged in the trace. Test cost, budget fit, sample fit
   and result date come from `test_feasibility`, never from model arithmetic. The writer
   recomputes all metrics. Consistency checks (for example, the rationale funds an ad the plan
   doesn't, or a priced test lacks its quote) trigger one repair turn. A narrative validator
   checks creative references: a timestamp must fall inside the video, a quoted line must
   appear verbatim in the copy or on-media text, and file names / internal pointers are
   rejected (repair turn) and stripped at write time.

### How comparisons are used

* **Completed A/B tests**: both arms are rebuilt from their own delivery records (spend,
  qualifying outcomes, primary metric, secondary counts and status). The finding states which
  arms meet the limit and what is pending. A single element gets credit only when the test
  isolates it; otherwise the result is reported for the whole ad as tested.
* **Proposed tests** vary one element, list what stays fixed, and give a decision rule naming
  the primary and secondary results that would switch the plan. When the request or a signed
  quote prices the test, `estimated_cost_usd` (both arms + fees), `available_for_test_usd`
  (budget left after the recommended rollout), `fits_budget`, and the result date /
  `fits_deadline` are computed deterministically. A proposed test never changes today's
  allocation.
* **Peer ads** are benchmarks only and never fundable.

## Evaluator (`evaluation/main.py`)

For every scored case it reads the agent trace and the output row, then reviews three layers:

* **Evidence**: the brief, scopes, performance, limits, A/B tests and referenced deliveries were
  retrieved; every citation exists and was published by `as_of`.
* **Reasoning**: decision metrics are recomputed independently from raw records; analyzed
  comparisons use recorded arms; proposed tests carry a decision rule that names the secondary
  limit, plus cost fields when the request prices the test.
* **Decision**: the allocation reproduces from evidence + constraints and respects eligibility,
  scope caps, ad limits, the secondary limit and budget reconciliation. Constraint changes
  against the draft are surfaced.
* **LLM judge**: one consistent judge for every case, `gpt-5.6-luna` (a different model from the
  agent's gpt-6-luna / gpt-6.1-terra), with its own rubric. It sees the same evidence pack the agent
  saw, scores evidence, reasoning and decision, lists every ask in the request that the plan leaves
  unanswered (each becomes a reasoning warning), and can downgrade a deterministic PASS. The judge
  was first Groq `openai/gpt-oss-120b`; its free 200K-tokens/day quota ran out after 144 cases, and
  small models (gpt-4.1-mini, gpt-4o-mini) passed every probe case, so the judge was switched. The
  144 gpt-oss-120b verdicts are kept only as a cross-provider agreement check in `evaluation.md`.
* **Sub-question check (agent side)**: the model lists every distinct ask in the request with its
  answer (`sub_questions`); code checks the count against the asks in the request and that each
  answer appears in the rationale, and requests a repair turn otherwise.

It writes `evaluation/evaluation.md` (one verdict per scored `case_id`) and
`evaluation/usage_report.md` (per provider and model: calls, input / cached / output tokens and
cost of the run that produced `output.csv`, the one-time Gemini vision pass, the judge and
all OpenAI development spend). `evaluation/disagreement.py` writes
`evaluation/disagreement_<run>.md`: where the LLM's final plan differs from the deterministic
draft, which constraints it added, what the verifier dropped, and on the sample set which side
matched the worked answer.

## Nondeterminism, cost and reproducibility

* In the original checkout, re-running `run_pipeline.py` reuses the cached responses
  (`code/cache/`, not shipped in `code.zip`), so it reproduces the submitted `output.csv` at no cost.
  From `code.zip` alone the run is cold and calls the models again (about $3.50-4 at list price for
  the agent, judge and reruns). A cold run (empty cache) can word some rationales differently, and so
  can flag a slightly different rerun set; the allocations themselves are fixed by the allocator.
* The judge (gpt-5.6-luna, a reasoning model) is not fully repeatable: of the 44 originals it
  failed in the main pass, 24 failed again when re-judged for the rerun comparison. Reruns are
  therefore kept only when the evaluator checks, the validator and the judge together rank them
  at least as well, and judge verdicts are reported as a signal, not ground truth.
* `python code/main.py --no-llm` (deterministic engine only) is a reproducible, zero-cost ablation:
  37/37 sample allocations, but 30/37 on comparison status and creative recommendations (the LLM
  pipeline: 37/37).
* Every model response is cached on disk by a hash of the full request (`code/cache/openai`,
  not shipped), and every case the LLM finished is cached by `case_id`
  (`code/cache/rows/<run>/<model>/`). An interrupted run resumes without re-billing finished
  cases (`--fresh` ignores the case cache).
* **Cost guard**: every OpenAI response's usage is priced and added to a persistent ledger
  (`code/cache/openai_ledger.json`). A call is refused if spend + its worst-case cost would
  pass `CAMPAIGN_USD_CAP` (default $4.50). The run then stops cleanly, keeps every finished case,
  and writes no partial CSV unless `--allow-partial` is given.
* Prompt caching: the static system prompt and response schema come first and are byte-identical
  on every call, so OpenAI discounts that prefix (about half of the input tokens are served
  from its cache).
* Vision is never re-run by the agent: it reads `code/annotations/` (built once with Gemini).
* All allocations, metrics and test feasibility numbers are deterministic given the constraints
  the model chose; only the wording, and the choice of constraints, depend on the model.
* Costs: see `evaluation/usage_report.md`.
* Overfitting audit: no logic is keyed to case ids, ad ids, brands or sample question wording.
  The style examples in the prompt use placeholders, and the question-phrase checks were pruned
  of every alternative that fired only on sample questions (coverage on the 500 scored
  questions is unchanged).

## Layout

```
run_pipeline.py            one command for the whole submitted pipeline
main.py                    run the agent over a request file (--rerun for flagged cases)
agent/                     data, metrics, planner, tools, agent loop, prompts, writer, validator, LLM clients
annotations/               cached LLM/VLM annotations used at run time
build_annotations.py       rebuilds annotations/
evaluation/                evaluator, judge, rerun selection, disagreement report, output contract
                           check, sample scorer, evaluation.md, usage_report.md
traces/scored/             one JSON trace per scored case (tool calls, LLM turns, verifier drops)
```
