# Campaign Allocation Agent

My solution to **HackerRank Orchestrate, December-26 edition: "Are the Campaigns Working?"**, a 24-hour hackathon for building AI agents.

The agent reads a marketing client's brief, ad performance up to a cutoff date, signed placement rules and the ad creatives (images and videos). For each of 500 requests it recommends which ads to fund, where, and how to split the budget. It can also recommend a creative edit or a test, and it leaves unsupported spend unallocated.

## How it works

1. **Tools** fetch the evidence for one request: the brief, eligible placements, performance reports up to the cutoff, limits, A/B tests and creative details.
2. **Vision (one-time pass):** Gemini watched or read all 88 images and videos and wrote timestamped notes. It also checked 85 creatives against their signed placement rules.
3. **LLM plan:** OpenAI models (gpt-6-luna, with gpt-6.1-terra for rule-heavy cases) decide which rules apply, call an allocation tool, and write comparisons, creative recommendations and a rationale. A strict JSON schema shapes the output.
4. **Code verification:** every number in the plan must exist in the records, and code recomputes all spend. A validator triggers one repair turn if something is off.
5. **Evaluator:** deterministic checks on evidence, reasoning and decision, plus an independent LLM judge (gpt-5.6-luna).
6. **Reruns:** flagged cases are re-run with the judge's findings, and the better plan is kept.

Results:
- **Sample matches:** all 37 worked samples match (allocations, unallocated budget, all 270 metrics).
- **Evaluator:** 487 PASS, 13 WARN, 0 FAIL on the 500 scored cases.
- **Judge:** 456 pass, 32 warn, 12 fail.
- **Cost:** about $3.85 for the whole run, under a hard spending cap enforced in code.

The full design, evaluator and cost notes are in [code/README.md](code/README.md). The reports are in [code/evaluation/](code/evaluation/), and one trace per scored case is in [code/traces/scored/](code/traces/scored/).

## Repository layout

```
code/                 agent, tools, prompts, evaluator, cached vision notes, scored traces
  agent/              tools, LLM loop, schema, prompts, verifiers
  annotations/        cached Gemini notes for every image/video + placement checks
  evaluation/         evaluator, judge, reports (evaluation.md, usage_report.md, disagreement report)
  traces/scored/      one trace per scored case
output.csv            the submitted predictions (500 rows)
```

## Running it

The challenge dataset belongs to HackerRank and isn't included here. To run the agent:

1. Clone the [starter repo](https://github.com/interviewstreet/hackerrank-orchestrate-december26).
2. Put its `dataset/` folder next to `code/`, or set `CAMPAIGN_DATASET_DIR` to its path.
3. Copy `code/.env.example` to `code/.env` and add your API keys.
4. Follow the setup steps in [code/README.md](code/README.md).

```bash
pip install -r code/requirements.txt
python code/main.py --no-llm --sample   # free: deterministic engine only, scored against the 37 worked samples
python code/run_pipeline.py             # full run (needs OPENAI_API_KEY; about $3.50-4)
```
