# Token usage and cost report

Three providers were used, each for a different job:

| Provider | Role | Billing |
|---|---|---|
| OpenAI API | planning agent for every request (final `output.csv`) | paid; cost below = API-reported tokens x list price |
| Google Gemini API | one-time vision / labelling pass over the 80 creatives and free-text records, cached in `code/annotations/` and reused by every request | free tier: actual charge $0, list-price estimate shown |
| Groq API | independent LLM judge inside the evaluator | free tier: actual charge $0, list-price estimate shown |

Prices are USD per 1M tokens (standard tier). OpenAI reasoning tokens are billed as output and are included in the output column.

## 1. Planning agent - final full run (every call behind the submitted output.csv)

Read from the per-case traces of the submitted run: one record per model call behind a submitted row, plus the first attempts of cases that were re-run on the strong model after evaluation (traces kept in `traces/scored/superseded/`). A response reused from the disk cache keeps the tokens and cost of the live call that produced it.

| Model | Calls | Input tokens | of which cached | Output tokens | of which reasoning | Cost (USD) | Price in / cached / out |
|---|---:|---:|---:|---:|---:|---:|---|
| gpt-6-luna | 452 | 2,818,698 | 1,945,174 | 364,963 | 92,714 | 0.2893 | $0.1 / $0.01 / $0.5 |
| gpt-6.1-terra | 396 | 2,738,522 | 2,028,520 | 254,318 | 27,656 | 2.0830 | $1.0 / $0.05 / $5.0 |
| **Total** | **848** | **5,557,220** | | **619,281** | | **2.3723** | |

Calls by purpose: agent_turn=668, agent_turn (superseded first attempt)=180

### Per-request averages (final run)

- Requests: **500**; model route: {'strong_first': 191, 'default': 309}
- Model calls per request: **1.70**
- Tokens per request: **12,353** (input 11,114, output 1,239)
- Cost: **$2.3723** total, **$0.00474** per request

## 2. One-time preprocessing - Gemini vision and labelling (reused by every request)

All calls made to build `code/annotations/` (media notes for 80 creatives incl. video timelines and carousels, creative-compliance checks, limit-reason and measurement labels), re-runs included. Made on the free tier, so the actual charge was $0; the cost column is the list-price estimate. The agent never re-runs vision: it reads these cached annotations.

| Model | Calls | Input tokens | of which cached | Output tokens | of which reasoning | Cost (USD) | Price in / cached / out |
|---|---:|---:|---:|---:|---:|---:|---|
| gemini-3-flash-preview | 10 | 21,037 | 0 | 20,525 | 12,719 | 0.0721 | $0.5 / - / $3.0 |
| gemini-3.1-flash-lite | 59 | 130,974 | 0 | 33,827 | 0 | 0.0835 | $0.25 / - / $1.5 |
| gemini-3.5-flash | 19 | 34,758 | 0 | 75,536 | 41,972 | 0.2440 | $0.5 / - / $3.0 |
| gemini-3.5-flash-lite | 204 | 679,509 | 0 | 27,082 | 0 | 0.2105 | $0.25 / - / $1.5 |
| **Total** | **292** | **866,278** | | **156,970** | | **0.6101** | |

Calls by purpose: creative_compliance=204, media_annotation=78, limit_reason_labels=7, measurement_labels=3

## 3a. Evaluator - LLM judge (OpenAI gpt-5.6-luna, the judge of record)

A different model from the agent models. Includes the judge probes, the 500-case pass, the retries of truncated replies and the judging of every rerun and its original. Billed under the same hard cap as the agent.

| Model | Calls | Input tokens | of which cached | Output tokens | of which reasoning | Cost (USD) | Price in / cached / out |
|---|---:|---:|---:|---:|---:|---:|---|
| gpt-4.1-mini | 16 | 14,350 | 0 | 3,252 | 0 | 0.0109 | $0.4 / $0.1 / $1.6 |
| gpt-4o-mini | 32 | 63,152 | 0 | 5,090 | 0 | 0.0125 | $0.15 / $0.075 / $0.6 |
| gpt-5.6-luna | 738 | 2,363,938 | 40,429 | 541,284 | 294,010 | 1.1151 | $0.2 / $0.02 / $1.2 |
| **Total** | **786** | **2,441,440** | | **549,626** | | **1.1385** | |

Calls by purpose: judge=786

## 3b. Evaluator - earlier Groq judge (openai/gpt-oss-120b; now an agreement check only)

Second provider, free tier (actual charge $0; cost column is a list-price estimate). Its 200K tokens/day quota ran out after 144 cases; those verdicts are kept only for the cross-provider agreement check in evaluation.md.

| Model | Calls | Input tokens | of which cached | Output tokens | of which reasoning | Cost (USD) | Price in / cached / out |
|---|---:|---:|---:|---:|---:|---:|---|
| groq/openai/gpt-oss-120b | 145 | 149,243 | 0 | 93,904 | 0 | 0.0787 | $0.15 / - / $0.6 |
| groq/openai/gpt-oss-20b | 3 | 2,493 | 0 | 1,813 | 0 | 0.0007 | $0.075 / - / $0.3 |
| groq/qwen/qwen3.8-27b | 24 | 25,302 | 0 | 6,477 | 0 | 0.0000 | $0.0 / - / $0.0 |
| **Total** | **172** | **177,038** | | **102,194** | | **0.0795** | |

Calls by purpose: judge=172

## Overall totals (all providers)

| Provider (role) | Calls | Input tokens | Output tokens | Total tokens | List-price cost (USD) | Actual charge (USD) |
|---|---:|---:|---:|---:|---:|---:|
| OpenAI (agent, final run) | 848 | 5,557,220 | 619,281 | 6,176,501 | 2.3723 | 2.3723 |
| Gemini (one-time vision/labelling) | 292 | 866,278 | 156,970 | 1,023,248 | 0.6101 | 0.0000 |
| OpenAI (evaluator judge) | 786 | 2,441,440 | 549,626 | 2,991,066 | 1.1385 | 1.1385 |
| Groq (earlier judge, agreement check) | 172 | 177,038 | 102,194 | 279,232 | 0.0795 | 0.0000 |
| **All** | **2098** | **9,041,976** | **1,428,071** | **10,470,047** | **4.2003** | **3.5108** |

Per request over the 500 scored requests (all providers, one-time preprocessing amortised): **20,940 tokens**, **$0.00840** at list price, **$0.00702** actually charged.

## 4. All OpenAI spend during development (ledger)

Every live OpenAI response, including model probes, the 37-case sample pilots and the final run, is priced and added to a persistent ledger with a hard stop at $4.50 (raised from $4.00 to $4.50 with the user's approval for the judge switch).

Note: the ledger prices calls at the published list prices. After the last rerun comparison the OpenAI account itself returned `insufficient_quota` with the ledger at $3.85 of the $5.00 credit, so the amount actually billed may differ from these list-price figures (the billing dashboard is authoritative). No call was lost: every result the final report uses was already cached.

| Model | Calls | Input tokens | Cached | Output tokens | Cost (USD) |
|---|---:|---:|---:|---:|---:|
| gpt-4.1-mini | 19 | 48,221 | 14,976 | 5,485 | 0.0236 |
| gpt-4o-mini | 32 | 63,152 | 0 | 5,090 | 0.0125 |
| gpt-5.4-mini | 3 | 33,962 | 14,080 | 3,819 | 0.0332 |
| gpt-5.6-luna | 746 | 2,433,773 | 78,962 | 548,446 | 1.1307 |
| gpt-6-luna | 599 | 4,235,794 | 2,725,005 | 468,021 | 0.4123 |
| gpt-6.1-terra | 423 | 2,934,021 | 2,150,935 | 269,150 | 2.2363 |
| **Total** | **1822** | | | | **3.8486** |

## 5. Earlier agent development runs on Gemini (free tier, not used for the final output)

394 calls, 2,758,287 input and 248,761 output tokens ({'gemini-3.5-flash': 3, 'gemini-3-flash-preview': 3, 'gemini-3.1-flash-lite': 130, 'gemini-3.5-flash-lite': 258}); actual charge $0.

