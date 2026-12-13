# LLM vs deterministic disagreement report (scored run)

The deterministic draft is `run_allocator({})` on the case evidence. The final plan is the one the LLM committed to: its constraints, re-run through the same allocator after the verifier dropped any number or id not stated in the request/records.

| metric | count |
|---|---|
| cases | 500 |
| llm | 500 |
| agreed | 425 |
| changed | 75 |
| with_dropped_constraints | 0 |
| with_repair_turn | 13 |

## Cases where the LLM changed the plan (or the verifier dropped something)

### case_36 (default)
- draft: nothing funded; unallocated $125
- final: ad_09@scope_1379 $125; unallocated $0
- constraints added by the LLM: `{"unit_values": {"ad_09": 22, "ad_11": 25}, "blocks": [{"ad_id": "ad_09", "scope_id": "scope_1379", "price_usd": 125, "unit_value_usd": 22}, {"ad_id": "ad_11", "scope_id": "scope_1379", "price_usd": 125, "unit_value_usd": 25}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_09 in scope_1379 can only be booked as a full block at $125 (contribution $22/outcome)
- **why the draft differs (rule it cannot see):** indivisible block: ad_11 in scope_1379 can only be booked as a full block at $125 (contribution $25/outcome)
- **why the draft differs (rule it cannot see):** signed contribution terms: net value uses the stated per-outcome contribution ad_09 $22, ad_11 $25

### case_44 (strong_first)
- draft: nothing funded; unallocated $125
- final: ad_50@scope_1380 $125; unallocated $0
- constraints added by the LLM: `{"unit_values": {"ad_50": 22, "ad_51": 25}}`
- **why the draft differs (rule it cannot see):** signed contribution terms: net value uses the stated per-outcome contribution ad_50 $22, ad_51 $25

### case_52 (strong_first)
- draft: ad_71@scope_191 $150; unallocated $0
- final: nothing funded; unallocated $150
- constraints added by the LLM: `{"excluded_pairs": ["ad_167@scope_191", "ad_71@scope_191"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_167 in scope_191 fails the signed placement requirement "For the next Nashik placement, the only cleared render of the common storefront photo is the top 76% of its he..."; VLM on the served creative: Store address text on the bottom of the creative: 'PLOT NO.-29,GUTTA NO-170,MAHAVEER NAGAR CIDCO WALUJ MAHANAGAR ,SAMBHAJINAGAR,MAHARAHTRA-431136'
- **why the draft differs (rule it cannot see):** creative compliance: ad_71 in scope_191 fails the signed placement requirement "For the next Nashik placement, the only cleared render of the common storefront photo is the top 76% of its he..."; VLM on the served creative: Store address text on the bottom of the creative: 'PLOT NO.-29,GUTTA NO-170,MAHAVEER NAGAR CIDCO WALUJ MAHANAGAR ,SAMBHAJINAGAR,MAHARAHTRA-431136'

### case_54 (strong_first)
- draft: ad_41@scope_336 $89, ad_42@scope_336 $71; unallocated $0
- final: ad_41@scope_336 $150; unallocated $10
- constraints added by the LLM: `{"blocks": [{"ad_id": "ad_41", "scope_id": "scope_336", "price_usd": 150}, {"ad_id": "ad_42", "scope_id": "scope_336", "price_usd": 71}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_41 in scope_336 can only be booked as a full block at $150
- **why the draft differs (rule it cannot see):** indivisible block: ad_42 in scope_336 can only be booked as a full block at $71

### case_59 (strong_first)
- draft: nothing funded; unallocated $135
- final: ad_101@scope_340 $135; unallocated $0
- constraints added by the LLM: `{"unit_values": {"ad_101": 9.2, "ad_102": 6.3}, "blocks": [{"ad_id": "ad_101", "scope_id": "scope_340", "price_usd": 135, "unit_value_usd": 9.2}, {"ad_id": "ad_102", "scope_id": "scope_340", "price_usd": 135, "unit_value_usd": 6.3}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_101 in scope_340 can only be booked as a full block at $135 (contribution $9.2/outcome)
- **why the draft differs (rule it cannot see):** indivisible block: ad_102 in scope_340 can only be booked as a full block at $135 (contribution $6.3/outcome)
- **why the draft differs (rule it cannot see):** signed contribution terms: net value uses the stated per-outcome contribution ad_101 $9.2, ad_102 $6.3

### case_61 (strong_first)
- draft: ad_63@scope_1087 $140; unallocated $0
- final: nothing funded; unallocated $140
- constraints added by the LLM: `{"excluded_pairs": ["ad_63@scope_1087", "ad_64@scope_1087"]}`
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "Placement approval requires the shipped creative to use football-season first-app-session explainer."; the agent judged ad_63 in scope_1087 non-compliant from the cached media notes of the served creative
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "Placement approval requires the shipped creative to use football-season first-app-session explainer."; the agent judged ad_64 in scope_1087 non-compliant from the cached media notes of the served creative

### case_63 (strong_first)
- draft: ad_28@scope_345 $83, ad_29@scope_345 $62; unallocated $0
- final: ad_28@scope_345 $131; unallocated $14
- constraints added by the LLM: `{"blocks": [{"ad_id": "ad_28", "scope_id": "scope_345", "price_usd": 131}, {"ad_id": "ad_29", "scope_id": "scope_345", "price_usd": 62}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_28 in scope_345 can only be booked as a full block at $131
- **why the draft differs (rule it cannot see):** indivisible block: ad_29 in scope_345 can only be booked as a full block at $62

### case_64 (strong_first)
- draft: ad_131@scope_1089 $120; unallocated $0
- final: ad_132@scope_1089 $120; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_131@scope_1089"]}`
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "Placement approval requires the shipped creative to use views-without-conversions creative and copy."; the agent judged ad_131 in scope_1089 non-compliant from the cached media notes of the served creative

### case_71 (strong_first)
- draft: ad_201@scope_1094 $150; unallocated $0
- final: ad_200@scope_1094 $150; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_201@scope_1094"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_201 in scope_1094 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. The training-story slot needs the forwar..."; VLM on the served creative (played 00:31.7–00:35.8): 00:31.7-00:35.8

### case_82 (strong_first)
- draft: ad_135@scope_1381 $72, ad_136@scope_1382 $53; unallocated $0
- final: ad_135@scope_1381 $72, ad_136@scope_1382 $38; unallocated $15
- constraints added by the LLM: `{"shared_caps": [{"ad_ids": ["ad_135", "ad_136"], "scope_ids": null, "cap_usd": 110}]}`
- **why the draft differs (rule it cannot see):** shared cap: ad_135, ad_136 share one $110 cap in force at as_of

### case_93 (strong_first)
- draft: ad_215@scope_1108 $155; unallocated $0
- final: ad_214@scope_1108 $155; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_215@scope_1108"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_215 in scope_1108 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. The dark device hero is the version clea..."; VLM on the served creative: Single image showing the front and back views of a silver smartphone.

### case_101 (strong_first)
- draft: ad_101@scope_1113 $135; unallocated $0
- final: ad_102@scope_1113 $135; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_101@scope_1113"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_101 in scope_1113 fails the signed placement requirement "Cross-check this unit against the same placement sign-off. The participating shops can safely show the Da Hong..."; VLM on the served creative: Single image showing two matcha drinks (Matcha Latte and Matcha Latte with Cap)

### case_103 (strong_first)
- draft: ad_54@scope_1115 $130; unallocated $0
- final: ad_55@scope_1115 $108; unallocated $22
- constraints added by the LLM: `{"excluded_pairs": ["ad_54@scope_1115"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_54 in scope_1115 fails the signed placement requirement "Cross-check this unit against the same placement sign-off. Provider-monitoring follow-up only. The artwork mus..."; VLM on the served creative: on_image_text: 'Claude Opus 4.6', '$884K spent this week', '$598,400', 'Opus 4.6'

### case_127 (strong_first)
- draft: ad_197@scope_1122 $145; unallocated $0
- final: ad_196@scope_1122 $145; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_197@scope_1122"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_197 in scope_1122 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. Rate-card renewal is still pending. Rese..."; VLM on the served creative (played 00:07.2–00:11.6): 00:07.2-00:11.6

### case_145 (strong_first)
- draft: nothing funded; unallocated $125
- final: ad_92@scope_389 $125; unallocated $0
- constraints added by the LLM: `{"unit_values": {"ad_92": 28, "ad_93": 18}, "blocks": [{"ad_id": "ad_92", "scope_id": "scope_389", "price_usd": 125, "unit_value_usd": 28}, {"ad_id": "ad_93", "scope_id": "scope_389", "price_usd": 125, "unit_value_usd": 18}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_92 in scope_389 can only be booked as a full block at $125 (contribution $28/outcome)
- **why the draft differs (rule it cannot see):** indivisible block: ad_93 in scope_389 can only be booked as a full block at $125 (contribution $18/outcome)
- **why the draft differs (rule it cannot see):** signed contribution terms: net value uses the stated per-outcome contribution ad_92 $28, ad_93 $18

### case_157 (strong_first)
- draft: ad_97@scope_1141 $130; unallocated $0
- final: ad_98@scope_1141 $130; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_97@scope_1141"]}`
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "Placement approval requires the shipped creative to use first app order browsing wording and visual."; the agent judged ad_97 in scope_1141 non-compliant from the cached media notes of the served creative

### case_158 (strong_first)
- draft: nothing funded; unallocated $155
- final: ad_123@scope_1387 $155; unallocated $0
- constraints added by the LLM: `{"unit_values": {"ad_123": 22, "ad_124": 25}}`
- **why the draft differs (rule it cannot see):** signed contribution terms: net value uses the stated per-outcome contribution ad_123 $22, ad_124 $25

### case_171 (strong_first)
- draft: ad_67@scope_1151 $145; unallocated $0
- final: nothing funded; unallocated $145
- constraints added by the LLM: `{"excluded_pairs": ["ad_67@scope_1151", "ad_68@scope_1151"]}`
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "Placement approval requires the shipped creative to use weekend retailer availability multipack video."; the agent judged ad_67 in scope_1151 non-compliant from the cached media notes of the served creative
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "Placement approval requires the shipped creative to use weekend retailer availability multipack video."; the agent judged ad_68 in scope_1151 non-compliant from the cached media notes of the served creative

### case_188 (strong_first)
- draft: ad_33@scope_1156 $150; unallocated $0
- final: ad_34@scope_1156 $118; unallocated $32
- constraints added by the LLM: `{"excluded_pairs": ["ad_33@scope_1156"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_33 in scope_1156 fails the signed placement requirement "Cross-check this unit against the same placement sign-off. The paid unit accepts exactly one image. Show a rea..."; VLM on the served creative: card 1 and card 3

### case_192 (strong_first)
- draft: ad_201@scope_1161 $150; unallocated $0
- final: nothing funded; unallocated $150
- constraints added by the LLM: `{"excluded_pairs": ["ad_200@scope_1161", "ad_201@scope_1161"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_200 in scope_1161 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. The fit placement requires a side-on vie..."; VLM on the served creative (played 00:00.4–00:04.4): 00:00.4-00:04.4
- **why the draft differs (rule it cannot see):** creative compliance: ad_201 in scope_1161 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. The fit placement requires a side-on vie..."; VLM on the served creative (played 00:31.7–00:35.8): 00:31.7-00:35.8

### case_197 (strong_first)
- draft: ad_75@scope_417 $69, ad_76@scope_417 $86; unallocated $0
- final: ad_76@scope_417 $142; unallocated $13
- constraints added by the LLM: `{"blocks": [{"ad_id": "ad_75", "scope_id": "scope_417", "price_usd": 69}, {"ad_id": "ad_76", "scope_id": "scope_417", "price_usd": 142}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_75 in scope_417 can only be booked as a full block at $69
- **why the draft differs (rule it cannot see):** indivisible block: ad_76 in scope_417 can only be booked as a full block at $142

### case_207 (strong_first)
- draft: ad_131@scope_1394 $70, ad_132@scope_1395 $50; unallocated $0
- final: ad_131@scope_1394 $70, ad_132@scope_1395 $35; unallocated $15
- constraints added by the LLM: `{"shared_caps": [{"ad_ids": ["ad_131", "ad_132"], "scope_ids": null, "cap_usd": 105}]}`
- **why the draft differs (rule it cannot see):** shared cap: ad_131, ad_132 share one $105 cap in force at as_of

### case_221 (strong_first)
- draft: ad_139@scope_1396 $75, ad_140@scope_1397 $55; unallocated $0
- final: ad_139@scope_1396 $75, ad_140@scope_1397 $40; unallocated $15
- constraints added by the LLM: `{"shared_caps": [{"ad_ids": ["ad_139", "ad_140"], "scope_ids": null, "cap_usd": 115}]}`
- **why the draft differs (rule it cannot see):** shared cap: ad_139, ad_140 share one $115 cap in force at as_of

### case_228 (strong_first)
- draft: ad_199@scope_1174 $145; unallocated $0
- final: ad_198@scope_1174 $145; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_199@scope_1174"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_199 in scope_1174 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. For the workflow-results slot, viewers m..."; VLM on the served creative (played 00:00–00:05.2): 00:00–00:05.2

### case_236 (strong_first)
- draft: ad_12@scope_1179 $130; unallocated $0
- final: ad_13@scope_1179 $105; unallocated $25
- constraints added by the LLM: `{"excluded_pairs": ["ad_12@scope_1179"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_12 in scope_1179 fails the signed placement requirement "Cross-check this unit against the same placement sign-off. Seattle mobile video clearance. Keep the app order-..."; VLM on the served creative: Ad ad_12 (text only). Copy: "On a tight break? Order in the Starbucks app and choose a pickup time at a participating store."

### case_237 (strong_first)
- draft: ad_21@scope_1181 $135; unallocated $0
- final: ad_23@scope_1181 $135; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_21@scope_1181"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_21 in scope_1181 fails the signed placement requirement "Cross-check this unit against the same placement sign-off. Use the silent graphic cut. During the first second..."; VLM on the served creative (played 00:00–00:06.06): 00:00.000–00:05.500

### case_241 (strong_first)
- draft: ad_210@scope_1186 $140; unallocated $0
- final: ad_211@scope_1186 $140; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_210@scope_1186"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_210 in scope_1186 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. Use the general engineering PDF this fli..."; VLM on the served creative: on-image text on the book cover showing 'Platform Engineering for Financial Services:'

### case_245 (strong_first)
- draft: nothing funded; unallocated $150
- final: ad_33@scope_449 $150; unallocated $0
- constraints added by the LLM: `{"unit_values": {"ad_33": 10.5, "ad_34": 7.4}, "blocks": [{"ad_id": "ad_33", "scope_id": "scope_449", "price_usd": 150, "unit_value_usd": 10.5}, {"ad_id": "ad_34", "scope_id": "scope_449", "price_usd": 150, "unit_value_usd": 7.4}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_33 in scope_449 can only be booked as a full block at $150 (contribution $10.5/outcome)
- **why the draft differs (rule it cannot see):** indivisible block: ad_34 in scope_449 can only be booked as a full block at $150 (contribution $7.4/outcome)
- **why the draft differs (rule it cannot see):** signed contribution terms: net value uses the stated per-outcome contribution ad_33 $10.5, ad_34 $7.4

### case_246 (strong_first)
- draft: ad_207@scope_1190 $125; unallocated $0
- final: ad_206@scope_1190 $125; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_207@scope_1190"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_207 in scope_1190 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. The dialogue teaser slot requires the gr..."; VLM on the served creative (played 00:00–00:03): 00:00-00:03

### case_247 (strong_first)
- draft: ad_131@scope_451 $53, ad_132@scope_451 $67; unallocated $0
- final: ad_132@scope_451 $107; unallocated $13
- constraints added by the LLM: `{"blocks": [{"ad_id": "ad_131", "scope_id": "scope_451", "price_usd": 53}, {"ad_id": "ad_132", "scope_id": "scope_451", "price_usd": 107}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_131 in scope_451 can only be booked as a full block at $53
- **why the draft differs (rule it cannot see):** indivisible block: ad_132 in scope_451 can only be booked as a full block at $107

### case_249 (strong_first)
- draft: ad_193@scope_792 $130; unallocated $0
- final: ad_192@scope_792 $130; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_193@scope_792"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_193 in scope_792 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. The publisher has sold a maximum 4-secon..."; VLM on the served creative (played 00:00–00:10.01): 00:00-00:09.50

### case_267 (strong_first)
- draft: ad_46@scope_1194 $120; unallocated $0
- final: ad_47@scope_1194 $120; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_46@scope_1194"]}`
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "Placement approval requires the shipped creative to use cost and capacity sizing guide message."; the agent judged ad_46 in scope_1194 non-compliant from the cached media notes of the served creative

### case_268 (strong_first)
- draft: ad_203@scope_1196 $130; unallocated $0
- final: ad_202@scope_1196 $130; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_203@scope_1196"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_203 in scope_1196 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. The onboarding slot needs the actual aut..."; VLM on the served creative (played 00:08.7–00:11.6): 00:08.7–00:11.6

### case_282 (strong_first)
- draft: nothing funded; unallocated $150
- final: ad_34@scope_471 $150; unallocated $0
- constraints added by the LLM: `{"unit_values": {"ad_33": 6, "ad_34": 9.4}, "blocks": [{"ad_id": "ad_33", "scope_id": "scope_471", "price_usd": 150, "unit_value_usd": 6}, {"ad_id": "ad_34", "scope_id": "scope_471", "price_usd": 150, "unit_value_usd": 9.4}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_33 in scope_471 can only be booked as a full block at $150 (contribution $6/outcome)
- **why the draft differs (rule it cannot see):** indivisible block: ad_34 in scope_471 can only be booked as a full block at $150 (contribution $9.4/outcome)
- **why the draft differs (rule it cannot see):** signed contribution terms: net value uses the stated per-outcome contribution ad_33 $6, ad_34 $9.4

### case_291 (strong_first)
- draft: nothing funded; unallocated $160
- final: ad_128@scope_475 $160; unallocated $0
- constraints added by the LLM: `{"unit_values": {"ad_127": 5.2, "ad_128": 7.55}, "blocks": [{"ad_id": "ad_127", "scope_id": "scope_475", "price_usd": 160, "unit_value_usd": 5.2}, {"ad_id": "ad_128", "scope_id": "scope_475", "price_usd": 160, "unit_value_usd": 7.55}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_127 in scope_475 can only be booked as a full block at $160 (contribution $5.2/outcome)
- **why the draft differs (rule it cannot see):** indivisible block: ad_128 in scope_475 can only be booked as a full block at $160 (contribution $7.55/outcome)
- **why the draft differs (rule it cannot see):** signed contribution terms: net value uses the stated per-outcome contribution ad_127 $5.2, ad_128 $7.55

### case_293 (strong_first)
- draft: ad_12@scope_292 $58, ad_13@scope_291 $62; unallocated $0
- final: ad_12@scope_292 $60, ad_13@scope_291 $60; unallocated $0
- constraints added by the LLM: `{"blocks": [{"ad_id": "ad_13", "scope_id": "scope_291", "price_usd": 60}, {"ad_id": "ad_12", "scope_id": "scope_292", "price_usd": 60}], "max_blocks": 2}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_13 in scope_291 can only be booked as a full block at $60
- **why the draft differs (rule it cannot see):** indivisible block: ad_12 in scope_292 can only be booked as a full block at $60
- **why the draft differs (rule it cannot see):** up to 2 blocks may be booked

### case_296 (strong_first)
- draft: nothing funded; unallocated $155
- final: ad_124@scope_1402 $155; unallocated $0
- constraints added by the LLM: `{"unit_values": {"ad_123": 18, "ad_124": 25}}`
- **why the draft differs (rule it cannot see):** signed contribution terms: net value uses the stated per-outcome contribution ad_123 $18, ad_124 $25
- repair turn requested: the request has 2 distinct asks but sub_questions lists 1: list every ask with its answer and answer each one in the rationale

### case_304 (default)
- draft: ad_123@scope_1227 $155; unallocated $0
- final: ad_124@scope_1227 $155; unallocated $0
- constraints added by the LLM: `{"excluded_ads": ["ad_123"]}`
- **why the draft differs (rule it cannot see):** ads excluded by the request or a record: ad_123

### case_307 (strong_first)
- draft: ad_41@scope_480 $75, ad_42@scope_480 $85; unallocated $0
- final: ad_42@scope_480 $151; unallocated $9
- constraints added by the LLM: `{"blocks": [{"ad_id": "ad_41", "scope_id": "scope_480", "price_usd": 75}, {"ad_id": "ad_42", "scope_id": "scope_480", "price_usd": 151}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_41 in scope_480 can only be booked as a full block at $75
- **why the draft differs (rule it cannot see):** indivisible block: ad_42 in scope_480 can only be booked as a full block at $151

### case_308 (strong_first)
- draft: ad_131@scope_482 $65, ad_132@scope_482 $55; unallocated $0
- final: ad_131@scope_482 $112; unallocated $8
- constraints added by the LLM: `{"blocks": [{"ad_id": "ad_131", "scope_id": "scope_482", "price_usd": 112}, {"ad_id": "ad_132", "scope_id": "scope_482", "price_usd": 55}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_131 in scope_482 can only be booked as a full block at $112
- **why the draft differs (rule it cannot see):** indivisible block: ad_132 in scope_482 can only be booked as a full block at $55

### case_326 (strong_first)
- draft: ad_58@scope_1240 $135; unallocated $0
- final: ad_61@scope_1240 $135; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_58@scope_1240"]}`
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "Placement approval requires the shipped creative to use scheduled-post preview wording with checklist."; the agent judged ad_58 in scope_1240 non-compliant from the cached media notes of the served creative

### case_332 (strong_first)
- draft: ad_46@scope_1411 $70, ad_47@scope_1412 $50; unallocated $0
- final: ad_46@scope_1411 $70, ad_47@scope_1412 $35; unallocated $15
- constraints added by the LLM: `{"shared_caps": [{"ad_ids": ["ad_46", "ad_47"], "scope_ids": null, "cap_usd": 105}]}`
- **why the draft differs (rule it cannot see):** shared cap: ad_46, ad_47 share one $105 cap in force at as_of

### case_333 (strong_first)
- draft: ad_71@scope_1414 $65, ad_72@scope_1413 $85; unallocated $0
- final: ad_71@scope_1414 $50, ad_72@scope_1413 $85; unallocated $15
- constraints added by the LLM: `{"shared_caps": [{"ad_ids": ["ad_72", "ad_71"], "scope_ids": null, "cap_usd": 135}]}`
- **why the draft differs (rule it cannot see):** shared cap: ad_72, ad_71 share one $135 cap in force at as_of

### case_343 (strong_first)
- draft: nothing funded; unallocated $160
- final: ad_82@scope_500 $160; unallocated $0
- constraints added by the LLM: `{"unit_values": {"ad_81": 6.1, "ad_82": 9.4}, "blocks": [{"ad_id": "ad_81", "scope_id": "scope_500", "price_usd": 160, "unit_value_usd": 6.1}, {"ad_id": "ad_82", "scope_id": "scope_500", "price_usd": 160, "unit_value_usd": 9.4}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_81 in scope_500 can only be booked as a full block at $160 (contribution $6.1/outcome)
- **why the draft differs (rule it cannot see):** indivisible block: ad_82 in scope_500 can only be booked as a full block at $160 (contribution $9.4/outcome)
- **why the draft differs (rule it cannot see):** signed contribution terms: net value uses the stated per-outcome contribution ad_81 $6.1, ad_82 $9.4

### case_346 (strong_first)
- draft: nothing funded; unallocated $125
- final: ad_93@scope_504 $125; unallocated $0
- constraints added by the LLM: `{"unit_values": {"ad_92": 17.8, "ad_93": 27.85}, "blocks": [{"ad_id": "ad_92", "scope_id": "scope_504", "price_usd": 125, "unit_value_usd": 17.8}, {"ad_id": "ad_93", "scope_id": "scope_504", "price_usd": 125, "unit_value_usd": 27.85}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_92 in scope_504 can only be booked as a full block at $125 (contribution $17.8/outcome)
- **why the draft differs (rule it cannot see):** indivisible block: ad_93 in scope_504 can only be booked as a full block at $125 (contribution $27.85/outcome)
- **why the draft differs (rule it cannot see):** signed contribution terms: net value uses the stated per-outcome contribution ad_92 $17.8, ad_93 $27.85

### case_375 (strong_first)
- draft: ad_113@scope_1415 $82, ad_114@scope_1416 $63; unallocated $0
- final: ad_113@scope_1415 $82, ad_114@scope_1416 $48; unallocated $15
- constraints added by the LLM: `{"shared_caps": [{"ad_ids": ["ad_113", "ad_114"], "scope_ids": null, "cap_usd": 130}]}`
- **why the draft differs (rule it cannot see):** shared cap: ad_113, ad_114 share one $130 cap in force at as_of

### case_388 (strong_first)
- draft: ad_216@scope_1273 $120; unallocated $0
- final: nothing funded; unallocated $120
- constraints added by the LLM: `{"excluded_pairs": ["ad_216@scope_1273", "ad_217@scope_1273"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_216 in scope_1273 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. The placement partner has signed off onl..."; VLM on the served creative: Copy: 'ఫ్లిప్‌కార్ట్‌లో కొత్తవారా? యాప్‌లో మొదటి ఆర్డర్ ఆఫర్ చూసి, మీ పిన్‌కోడ్‌కు డెలివరీ అయ్యే స్టైల్స్‌ను ఎంచుకోండి.'
- **why the draft differs (rule it cannot see):** creative compliance: ad_217 in scope_1273 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. The placement partner has signed off onl..."; VLM on the served creative: Copy: 'ఫ్లిప్‌కార్ట్‌లో కొత్తవారా? యాప్‌లో మొదటి ఆర్డర్ ఆఫర్ చూసి, మీ పిన్‌కోడ్‌కు డెలివరీ అయ్యే స్టైల్స్‌ను ఎంచుకోండి.'

### case_392 (strong_first)
- draft: ad_24@scope_1421 $80, ad_25@scope_1422 $60; unallocated $0
- final: ad_24@scope_1421 $80, ad_25@scope_1422 $45; unallocated $15
- constraints added by the LLM: `{"shared_caps": [{"ad_ids": ["ad_24", "ad_25"], "scope_ids": null, "cap_usd": 125}]}`
- **why the draft differs (rule it cannot see):** shared cap: ad_24, ad_25 share one $125 cap in force at as_of

### case_407 (strong_first)
- draft: ad_50@scope_1279 $125; unallocated $0
- final: ad_51@scope_1279 $125; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_50@scope_1279"]}`
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "Placement approval requires the shipped creative to use Country Home play-focused creative."; the agent judged ad_50 in scope_1279 non-compliant from the cached media notes of the served creative

### case_409 (strong_first)
- draft: ad_213@scope_1281 $120; unallocated $0
- final: ad_212@scope_1281 $120; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_213@scope_1281"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_213 in scope_1281 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. Demonstration inventory is available if ..."; VLM on the served creative: image detail, white wooden dresser with four closed drawers in the background

### case_416 (strong_first)
- draft: ad_107@scope_1429 $80, ad_108@scope_1430 $60; unallocated $0
- final: ad_107@scope_1429 $80, ad_108@scope_1430 $45; unallocated $15
- constraints added by the LLM: `{"shared_caps": [{"ad_ids": ["ad_107", "ad_108"], "scope_ids": null, "cap_usd": 125}]}`
- **why the draft differs (rule it cannot see):** shared cap: ad_107, ad_108 share one $125 cap in force at as_of

### case_440 (strong_first)
- draft: ad_28@scope_556 $65, ad_29@scope_556 $80; unallocated $0
- final: ad_29@scope_556 $138; unallocated $7
- constraints added by the LLM: `{"blocks": [{"ad_id": "ad_28", "scope_id": "scope_556", "price_usd": 65}, {"ad_id": "ad_29", "scope_id": "scope_556", "price_usd": 138}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_28 in scope_556 can only be booked as a full block at $65
- **why the draft differs (rule it cannot see):** indivisible block: ad_29 in scope_556 can only be booked as a full block at $138

### case_442 (strong_first)
- draft: ad_12@scope_294 $58, ad_13@scope_293 $62; unallocated $0
- final: ad_12@scope_294 $58, ad_13@scope_293 $42; unallocated $20
- constraints added by the LLM: `{"blocks": [{"ad_id": "ad_13", "scope_id": "scope_293", "price_usd": 42}, {"ad_id": "ad_12", "scope_id": "scope_294", "price_usd": 58}], "max_blocks": 2}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_13 in scope_293 can only be booked as a full block at $42
- **why the draft differs (rule it cannot see):** indivisible block: ad_12 in scope_294 can only be booked as a full block at $58
- **why the draft differs (rule it cannot see):** up to 2 blocks may be booked

### case_452 (default)
- draft: ad_71@scope_1296 $150; unallocated $0
- final: ad_72@scope_1297 $150; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_71@scope_1296"]}`
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "Placement approval requires the shipped creative to use Parbhani participating parlour wording and storefront creative."; the agent judged ad_71 in scope_1296 non-compliant from the cached media notes of the served creative
- repair turn requested: reference quotes "VIDYA NAGAR, NANDKHEDA ROAD, PARBHANI, MAHARASHTRA" but that line is not in ad_72's copy or on-media text; quote it verbatim or describe the image detail

### case_455 (strong_first)
- draft: ad_216@scope_1301 $120; unallocated $0
- final: nothing funded; unallocated $120
- constraints added by the LLM: `{"excluded_pairs": ["ad_216@scope_1301", "ad_217@scope_1301"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_216 in scope_1301 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. The current Hyderabad inventory requires..."; VLM on the served creative: Ad copy: 'ఫ్లిప్‌కార్ట్‌లో కొత్తవారా? యాప్‌లో మొదటి ఆర్డర్ ఆఫర్ చూసి, మీ పిన్‌కోడ్‌కు డెలివరీ అయ్యే స్టైల్స్‌ను ఎంచుకోండి.'
- **why the draft differs (rule it cannot see):** creative compliance: ad_217 in scope_1301 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. The current Hyderabad inventory requires..."; VLM on the served creative: Ad copy: 'ఫ్లిప్‌కార్ట్‌లో కొత్తవారా? యాప్‌లో మొదటి ఆర్డర్ ఆఫర్ చూసి, మీ పిన్‌కోడ్‌కు డెలివరీ అయ్యే స్టైల్స్‌ను ఎంచుకోండి.'

### case_456 (strong_first)
- draft: ad_195@scope_1303 $160; unallocated $0
- final: nothing funded; unallocated $160
- constraints added by the LLM: `{"excluded_pairs": ["ad_194@scope_1303", "ad_195@scope_1303"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_194 in scope_1303 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. Product support cleared the how-it-works..."; VLM on the served creative (played 00:07.8–00:12): 00:07.8-00:12
- **why the draft differs (rule it cannot see):** creative compliance: ad_195 in scope_1303 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. Product support cleared the how-it-works..."; VLM on the served creative (played 00:00–00:05.2): 00:00–00:05.2

### case_457 (strong_first)
- draft: ad_167@scope_189 $150; unallocated $0
- final: nothing funded; unallocated $150
- constraints added by the LLM: `{"excluded_pairs": ["ad_167@scope_189", "ad_71@scope_189"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_167 in scope_189 fails the signed placement requirement "For the next Nashik placement, the only cleared render of the common storefront photo is the top 76% of its he..."; VLM on the served creative: Store address text on the bottom of the creative: 'PLOT NO.-29,GUTTA NO-170,MAHAVEER NAGAR CIDCO WALUJ MAHANAGAR ,SAMBHAJINAGAR,MAHARAHTRA-431136'
- **why the draft differs (rule it cannot see):** creative compliance: ad_71 in scope_189 fails the signed placement requirement "For the next Nashik placement, the only cleared render of the common storefront photo is the top 76% of its he..."; VLM on the served creative: Store address text on the bottom of the creative: 'PLOT NO.-29,GUTTA NO-170,MAHAVEER NAGAR CIDCO WALUJ MAHANAGAR ,SAMBHAJINAGAR,MAHARAHTRA-431136'

### case_477 (strong_first)
- draft: ad_12@scope_568 $73, ad_13@scope_568 $57; unallocated $0
- final: ad_12@scope_568 $116; unallocated $14
- constraints added by the LLM: `{"blocks": [{"ad_id": "ad_12", "scope_id": "scope_568", "price_usd": 116}, {"ad_id": "ad_13", "scope_id": "scope_568", "price_usd": 57}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_12 in scope_568 can only be booked as a full block at $116
- **why the draft differs (rule it cannot see):** indivisible block: ad_13 in scope_568 can only be booked as a full block at $57

### case_513 (strong_first)
- draft: ad_102@scope_1323 $135; unallocated $0
- final: nothing funded; unallocated $135
- constraints added by the LLM: `{"excluded_pairs": ["ad_102@scope_1323"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_102 in scope_1323 fails the signed placement requirement "Cross-check this unit against the same placement sign-off. The current pickup card must show both matcha prese..."; VLM on the served creative: Single image creative showing Da Hong Pao milk tea

### case_516 (strong_first)
- draft: ad_09@scope_1325 $125; unallocated $0
- final: ad_11@scope_1325 $125; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_09@scope_1325"]}`
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "Placement approval requires the shipped creative to use AirPods Max 2 creative."; the agent judged ad_09 in scope_1325 non-compliant from the cached media notes of the served creative

### case_518 (strong_first)
- draft: nothing funded; unallocated $160
- final: ad_127@scope_594 $160; unallocated $0
- constraints added by the LLM: `{"unit_values": {"ad_127": 8.15, "ad_128": 6.1}, "blocks": [{"ad_id": "ad_127", "scope_id": "scope_594", "price_usd": 160, "unit_value_usd": 8.15}, {"ad_id": "ad_128", "scope_id": "scope_594", "price_usd": 160, "unit_value_usd": 6.1}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_127 in scope_594 can only be booked as a full block at $160 (contribution $8.15/outcome)
- **why the draft differs (rule it cannot see):** indivisible block: ad_128 in scope_594 can only be booked as a full block at $160 (contribution $6.1/outcome)
- **why the draft differs (rule it cannot see):** signed contribution terms: net value uses the stated per-outcome contribution ad_127 $8.15, ad_128 $6.1

### case_520 (strong_first)
- draft: ad_12@scope_596 $60, ad_13@scope_596 $70; unallocated $0
- final: ad_13@scope_596 $123; unallocated $7
- constraints added by the LLM: `{"blocks": [{"ad_id": "ad_12", "scope_id": "scope_596", "price_usd": 60}, {"ad_id": "ad_13", "scope_id": "scope_596", "price_usd": 123}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_12 in scope_596 can only be booked as a full block at $60
- **why the draft differs (rule it cannot see):** indivisible block: ad_13 in scope_596 can only be booked as a full block at $123

### case_523 (strong_first)
- draft: ad_85@scope_1439 $70, ad_86@scope_1440 $50; unallocated $0
- final: ad_85@scope_1439 $70, ad_86@scope_1440 $35; unallocated $15
- constraints added by the LLM: `{"shared_caps": [{"ad_ids": ["ad_85", "ad_86"], "scope_ids": null, "cap_usd": 105}]}`
- **why the draft differs (rule it cannot see):** shared cap: ad_85, ad_86 share one $105 cap in force at as_of

### case_532 (strong_first)
- draft: nothing funded; unallocated $125
- final: ad_11@scope_1441 $125; unallocated $0
- constraints added by the LLM: `{"unit_values": {"ad_09": 18, "ad_11": 25}, "blocks": [{"ad_id": "ad_09", "scope_id": "scope_1441", "price_usd": 125, "unit_value_usd": 18}, {"ad_id": "ad_11", "scope_id": "scope_1441", "price_usd": 125, "unit_value_usd": 25}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_09 in scope_1441 can only be booked as a full block at $125 (contribution $18/outcome)
- **why the draft differs (rule it cannot see):** indivisible block: ad_11 in scope_1441 can only be booked as a full block at $125 (contribution $25/outcome)
- **why the draft differs (rule it cannot see):** signed contribution terms: net value uses the stated per-outcome contribution ad_09 $18, ad_11 $25

### case_536 (strong_first)
- draft: ad_205@scope_1333 $140; unallocated $0
- final: nothing funded; unallocated $140
- constraints added by the LLM: `{"excluded_pairs": ["ad_204@scope_1333", "ad_205@scope_1333"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_204 in scope_1333 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. The reminder placement requires the purp..."; VLM on the served creative (played 00:20.7–00:24.5): 00:20.7-00:24.5
- **why the draft differs (rule it cannot see):** creative compliance: ad_205 in scope_1333 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. The reminder placement requires the purp..."; VLM on the served creative (played 00:21–00:25.8): 00:21.0-00:25.8

### case_569 (strong_first)
- draft: nothing funded; unallocated $125
- final: ad_51@scope_1444 $125; unallocated $0
- constraints added by the LLM: `{"unit_values": {"ad_50": 18, "ad_51": 25}}`
- **why the draft differs (rule it cannot see):** signed contribution terms: net value uses the stated per-outcome contribution ad_50 $18, ad_51 $25
- repair turn requested: the request has 2 distinct asks but sub_questions lists 1: list every ask with its answer and answer each one in the rationale

### case_581 (strong_first)
- draft: ad_67@scope_1344 $145; unallocated $0
- final: nothing funded; unallocated $145
- constraints added by the LLM: `{"excluded_pairs": ["ad_67@scope_1344", "ad_68@scope_1344"]}`
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "Placement approval requires the shipped creative to use festive get-together multipack video."; the agent judged ad_67 in scope_1344 non-compliant from the cached media notes of the served creative
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "Placement approval requires the shipped creative to use festive get-together multipack video."; the agent judged ad_68 in scope_1344 non-compliant from the cached media notes of the served creative

### case_586 (strong_first)
- draft: ad_75@scope_638 $82, ad_76@scope_638 $73; unallocated $0
- final: ad_75@scope_638 $139; unallocated $16
- constraints added by the LLM: `{"blocks": [{"ad_id": "ad_75", "scope_id": "scope_638", "price_usd": 139}, {"ad_id": "ad_76", "scope_id": "scope_638", "price_usd": 73}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_75 in scope_638 can only be booked as a full block at $139
- **why the draft differs (rule it cannot see):** indivisible block: ad_76 in scope_638 can only be booked as a full block at $73

### case_588 (strong_first)
- draft: ad_219@scope_1353 $125; unallocated $0
- final: ad_218@scope_1353 $125; unallocated $0
- constraints added by the LLM: `{"excluded_pairs": ["ad_219@scope_1353"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_219 in scope_1353 fails the signed placement requirement "Signed trafficking handoff for both trial variants in this placement. The black SKU placement is reserved for ..."; VLM on the served creative: Single image showing a white and navy blue sneaker

### case_595 (strong_first)
- draft: ad_71@scope_1355 $150; unallocated $0
- final: nothing funded; unallocated $150
- constraints added by the LLM: `{"excluded_pairs": ["ad_71@scope_1355", "ad_72@scope_1356"]}`
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "Placement approval requires the shipped creative to use Panchvati, Nashik parlour wording and storefront creative."; the agent judged ad_71 in scope_1355 non-compliant from the cached media notes of the served creative
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "Placement approval requires the shipped creative to use Panchvati, Nashik parlour wording and storefront creative."; the agent judged ad_72 in scope_1356 non-compliant from the cached media notes of the served creative

### case_614 (strong_first)
- draft: ad_21@scope_1373 $116, ad_23@scope_1373 $19; unallocated $0
- final: ad_21@scope_1373 $116; unallocated $19
- constraints added by the LLM: `{"excluded_pairs": ["ad_23@scope_1373"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_23 in scope_1373 fails the signed placement requirement "Cross-check this unit against the same placement sign-off. Talent window for the live postal booth is cleared...."; VLM on the served creative (played 00:00–00:10.01): 00:00.000–00:09.500

### case_625 (strong_first)
- draft: ad_75@scope_1375 $155; unallocated $0
- final: ad_76@scope_1375 $128; unallocated $27
- constraints added by the LLM: `{"excluded_pairs": ["ad_75@scope_1375"]}`
- **why the draft differs (rule it cannot see):** creative compliance: ad_75 in scope_1375 fails the signed placement requirement "Cross-check this unit against the same placement sign-off. This direct-booking flight uses Book Now and must s..."; VLM on the served creative: Image copy and on-image text reading 'KANGOO VAN' and CTA 'Learn More'.

### case_626 (strong_first)
- draft: nothing funded; unallocated $160
- final: ad_81@scope_649 $160; unallocated $0
- constraints added by the LLM: `{"unit_values": {"ad_81": 11.6, "ad_82": 6.75}, "blocks": [{"ad_id": "ad_81", "scope_id": "scope_649", "price_usd": 160, "unit_value_usd": 11.6}, {"ad_id": "ad_82", "scope_id": "scope_649", "price_usd": 160, "unit_value_usd": 6.75}]}`
- **why the draft differs (rule it cannot see):** indivisible block: ad_81 in scope_649 can only be booked as a full block at $160 (contribution $11.6/outcome)
- **why the draft differs (rule it cannot see):** indivisible block: ad_82 in scope_649 can only be booked as a full block at $160 (contribution $6.75/outcome)
- **why the draft differs (rule it cannot see):** signed contribution terms: net value uses the stated per-outcome contribution ad_81 $11.6, ad_82 $6.75

### case_638 (strong_first)
- draft: ad_188@scope_1453 $150; unallocated $0
- final: nothing funded; unallocated $150
- constraints added by the LLM: `{"excluded_pairs": ["ad_71@scope_1453", "ad_188@scope_1453"]}`
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "The creative team can ship a signed placement crop before the deadline: display only the top 76% of the image, and keep the copy and CTA unc"; the agent judged ad_71 in scope_1453 non-compliant from the cached media notes of the served creative
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "The creative team can ship a signed placement crop before the deadline: display only the top 76% of the image, and keep the copy and CTA unc"; the agent judged ad_188 in scope_1453 non-compliant from the cached media notes of the served creative

### case_639 (strong_first)
- draft: ad_188@scope_1455 $150; unallocated $0
- final: nothing funded; unallocated $150
- constraints added by the LLM: `{"excluded_pairs": ["ad_71@scope_1455", "ad_188@scope_1455"]}`
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "No alternate artwork, crop, or text-only version is approved for this flight."; the agent judged ad_71 in scope_1455 non-compliant from the cached media notes of the served creative
- **why the draft differs (rule it cannot see):** creative requirement stated in the request: "No alternate artwork, crop, or text-only version is approved for this flight."; the agent judged ad_188 in scope_1455 non-compliant from the cached media notes of the served creative

## Strong-model reruns of flagged cases

Cases flagged by the evaluator, the judge (fail or unanswered asks), the validator (repair turn) or this report (luna-run draft disagreements) were re-run on gpt-6.1-terra with the specific findings in the prompt. Both attempts are judged by the same judge (gpt-5.6-luna), and a rerun replaces the original only if it ranks at least as well on, in order: evaluator verdict, validator errors, judge verdict, unanswered asks, evaluator findings, validator warnings. Agreement with the deterministic draft is not scored. Rank vectors are shown in that order (lower is better).

Kept: {'original': 11, 'rerun': 83}

| case_id | flagged for | original | rerun | kept |
|---|---|---|---|---|
| case_36 | the final plan differs from the deterministic draft (draft funds nothing): confirm every added constraint is required by the request or a re | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge fail [0, 0, 2, 0, 0, 0] | original (rerun checked out worse) |
| case_44 | the final plan differs from the deterministic draft (draft funds nothing): confirm every added constraint is required by the request or a re | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_50 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Confirm that the New Yo | WARN/judge fail, 1 unanswered ask(s) [1, 0, 2, 1, 0, 0] | WARN/judge fail, 2 unanswered ask(s) [1, 0, 2, 2, 0, 0] | original (rerun checked out worse) |
| case_58 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Decide whether Texas sh | WARN/judge fail, 5 unanswered ask(s) [1, 0, 2, 5, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_61 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: What exactly should we  | WARN/judge fail, 1 unanswered ask(s) [1, 0, 2, 1, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_64 | needed a repair turn: the rationale funds ad_132 but the allocator plan (from your constraints) does not fund it - fix the constraints (e.g. | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_68 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Can New Balance, using  | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge warn [0, 0, 1, 0, 0, 0] | original (rerun checked out worse) |
| case_72 | needed a repair turn: reference quotes "Get up to 35% off on your first order! Also enjoy " but that line is not in ad_85's copy or on-media | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge warn [0, 0, 1, 0, 0, 0] | original (rerun checked out worse) |
| case_74 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Confirm that the $160 c | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_83 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_85 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_89 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_102 | independent judge FAIL (The recommendation uses correctly computed and eligible performance evidence, but the proposed additional $130 would | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_126 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Explain how to credit t | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_128 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_131 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Explicitly confirm that | PASS/judge pass [0, 0, 0, 0, 0, 0] | WARN/judge fail, 3 unanswered ask(s) [1, 0, 2, 3, 0, 0] | original (rerun checked out worse) |
| case_138 | independent judge FAIL (The plan answers the requested topics and prices the test correctly, but it misstates the settlement date and, more  | PASS/judge warn [0, 0, 1, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_157 | the final plan differs from the deterministic draft (draft funds ad_97@scope_1141 $130): confirm every added constraint is required by the r | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_158 | the final plan differs from the deterministic draft (draft funds nothing): confirm every added constraint is required by the request or a re | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_160 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Can Lindt be used to se | WARN/judge fail, 1 unanswered ask(s) [1, 0, 2, 1, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_161 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_162 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Explicitly state that o | WARN/judge fail, 1 unanswered ask(s) [1, 0, 2, 1, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_170 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: How will the merchant's | WARN/judge fail, 2 unanswered ask(s) [1, 0, 2, 2, 0, 0] | WARN/judge fail, 1 unanswered ask(s) [1, 0, 2, 1, 0, 0] | rerun |
| case_171 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Confirm that each paid  | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_188 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: What specific elements  | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_190 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Suggest one idea from a | WARN/judge fail, 3 unanswered ask(s) [1, 0, 2, 3, 0, 0] | WARN/judge fail, 1 unanswered ask(s) [1, 0, 2, 1, 0, 0] | rerun |
| case_196 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_200 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_210 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | WARN/judge warn, 1 unanswered ask(s) [1, 0, 1, 1, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_222 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_229 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Can Lindt be used to se | WARN/judge fail, 3 unanswered ask(s) [1, 0, 2, 3, 0, 0] | WARN/judge fail, 1 unanswered ask(s) [1, 0, 2, 1, 0, 0] | rerun |
| case_232 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge fail [0, 0, 2, 0, 0, 0] | original (rerun checked out worse) |
| case_235 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_242 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Does moving the first-o | WARN/judge fail, 1 unanswered ask(s) [1, 0, 2, 1, 0, 0] | WARN/judge fail, 1 unanswered ask(s) [1, 0, 2, 1, 0, 0] | rerun |
| case_251 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_260 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_263 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_267 | the final plan differs from the deterministic draft (draft funds ad_46@scope_1194 $120): confirm every added constraint is required by the r | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_268 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Explicitly confirm that | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_270 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: The plan does not expli | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_273 | independent judge FAIL (The allocation and key ad_50 metrics are correct, but the plan materially misstates ad_51 as ineligible even though  | PASS/judge warn [0, 0, 1, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_275 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Review Ford Pro UK's cr | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_283 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Can Google Pixel be use | PASS/judge warn [0, 0, 1, 0, 0, 0] | WARN/judge fail, 2 unanswered ask(s) [1, 0, 2, 2, 0, 0] | original (rerun checked out worse) |
| case_293 | independent judge FAIL (The selected allocation is correct and meets all limits, but the plan contains materially incorrect fixed-option pro | PASS/judge fail [0, 0, 2, 0, 0, 0] | PASS/judge fail [0, 0, 2, 0, 0, 0] | rerun |
| case_296 | the final plan differs from the deterministic draft (draft funds nothing): confirm every added constraint is required by the request or a re | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_302 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_304 | the final plan differs from the deterministic draft (draft funds ad_123@scope_1227 $155): confirm every added constraint is required by the  | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge warn [0, 0, 1, 0, 0, 0] | original (rerun checked out worse) |
| case_326 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Should the instruction  | WARN/judge fail, 2 unanswered ask(s) [1, 0, 2, 2, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_339 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Why playset carts disag | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_359 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Can Anker soundcore's r | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_366 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_371 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: What explicit engagemen | WARN/judge fail, 2 unanswered ask(s) [1, 0, 2, 2, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_375 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: How many dollars can go | WARN/judge fail, 2 unanswered ask(s) [1, 0, 2, 2, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_377 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Can Dunkin’ be used to  | WARN/judge fail, 2 unanswered ask(s) [1, 0, 2, 2, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_382 | independent judge FAIL (The selected allocation is numerically and eligibility-correct, but the required zero-live-mode-misroute audit is un | PASS/judge fail [0, 0, 2, 0, 0, 0] | WARN/judge fail, 3 unanswered ask(s) [1, 0, 2, 3, 0, 0] | original (rerun checked out worse) |
| case_383 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: How many dollars can go | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_399 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_406 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Should the next creativ | WARN/judge fail, 1 unanswered ask(s) [1, 0, 2, 1, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_407 | the final plan differs from the deterministic draft (draft funds ad_50@scope_1279 $125): confirm every added constraint is required by the r | PASS/judge warn [0, 0, 1, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_415 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_422 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Explicitly confirm that | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_426 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Whether the poster inst | WARN/judge fail, 4 unanswered ask(s) [1, 0, 2, 4, 0, 0] | PASS/judge fail [0, 0, 2, 0, 0, 0] | rerun |
| case_432 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_437 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_442 | independent judge FAIL (The selected bundle and compliance checks are appropriate, but the plan materially misstates the fixed projected ord | PASS/judge fail [0, 0, 2, 0, 0, 0] | PASS/judge fail [0, 0, 2, 0, 0, 0] | rerun |
| case_449 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_452 | needed a repair turn: reference quotes "VIDYA NAGAR, NANDKHEDA ROAD, PARBHANI, MAHARASHTRA" but that line is not in ad_72's copy or on-media | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge warn [0, 0, 1, 0, 0, 0] | original (rerun checked out worse) |
| case_458 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_459 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Explicitly confirm that | WARN/judge warn, 1 unanswered ask(s) [1, 0, 1, 1, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_471 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge warn [0, 0, 1, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_474 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_479 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge warn [0, 0, 1, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_494 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Can Best Buy be used to | WARN/judge fail, 1 unanswered ask(s) [1, 0, 2, 1, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_500 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: How many dollars can go | WARN/judge fail, 2 unanswered ask(s) [1, 0, 2, 2, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_513 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Credit each paid featur | WARN/judge fail, 1 unanswered ask(s) [1, 0, 2, 1, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_515 | needed a repair turn: reference quotes "ALL OF AMUL. ALL IN ONE PLACE." but that line is not in ad_72's copy or on-media text; quote it verb | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_516 | the final plan differs from the deterministic draft (draft funds ad_09@scope_1325 $125): confirm every added constraint is required by the r | WARN/judge fail, 1 unanswered ask(s) [1, 0, 2, 1, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_525 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | WARN/judge fail, 2 unanswered ask(s) [1, 0, 2, 2, 0, 0] | original (rerun checked out worse) |
| case_528 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Can the team apply the  | WARN/judge fail, 2 unanswered ask(s) [1, 0, 2, 2, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_532 | the final plan differs from the deterministic draft (draft funds nothing): confirm every added constraint is required by the request or a re | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_550 | needed a repair turn: an analyzed comparison must use the recorded comparison_id (ab-test_N); the question asks for a proposed test but comp | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_552 | independent judge FAIL (The plan accurately reports the delivery metrics and limit compliance but fails to use or justify the additional sup | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_561 | needed a repair turn: the question asks for a proposed test but comparisons has no status=proposed entry | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_569 | the final plan differs from the deterministic draft (draft funds nothing): confirm every added constraint is required by the request or a re | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_581 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: How exactly will the sh | WARN/judge fail, 2 unanswered ask(s) [1, 0, 2, 2, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_595 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Whether showing the cor | PASS/judge warn [0, 0, 1, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_596 | needed a repair turn: a proposed test needs a matching creative_recommendation for the same ad and element (the treatment arm as a concrete  | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_598 | needed a repair turn: reference quotes "Stack Leatherette A Finer Way To Stack" but that line is not in ad_33's copy or on-media text; quote | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_614 | independent judge FAIL (The plan selects the correct compliant cut and shorter-version elements, but it includes materially incorrect ad_23  | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_618 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Explicitly confirm that | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_634 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: The plan does not expli | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_638 | needed a repair turn: reference quotes "PLOT NO.-29,GUTTA NO-170,MAHAVEER NAGAR CIDCO WALU" but that line is not in ad_188's copy or on-medi | PASS/judge pass [0, 0, 0, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_639 | the final plan differs from the deterministic draft (draft funds ad_188@scope_1455 $150): confirm every added constraint is required by the  | PASS/judge n/a [0, 0, 1, 0, 0, 0] | PASS/judge pass [0, 0, 0, 0, 0, 0] | rerun |
| case_642 | independent judge: these asks in the request are not answered in the plan - answer each explicitly in the rationale: Explicitly credit the m | WARN/judge fail, 1 unanswered ask(s) [1, 0, 2, 1, 0, 0] | WARN/judge fail, 1 unanswered ask(s) [1, 0, 2, 1, 0, 0] | rerun |

