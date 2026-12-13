# LLM vs deterministic disagreement report (sample run)

The deterministic draft is `run_allocator({})` on the case evidence. The final plan is the one the LLM committed to: its constraints, re-run through the same allocator after the verifier dropped any number or id not stated in the request/records.

| metric | count |
|---|---|
| cases | 37 |
| llm | 37 |
| agreed | 37 |
| changed | 0 |
| with_dropped_constraints | 0 |
| with_repair_turn | 0 |
| draft_matches_expected | 37 |
| final_matches_expected | 37 |
| both match | 37 |

## Cases where the LLM changed the plan (or the verifier dropped something)

None.
