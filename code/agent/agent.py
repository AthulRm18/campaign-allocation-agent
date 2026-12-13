"""Campaign-planning agent: retrieval tools -> deterministic draft -> LLM ReAct loop ->
validation/repair -> output row + trace."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from . import annotations
from .data import DataStore
from .llm import LLMUnavailable, STRONG_MODELS
from .llm_openai import BudgetExceeded
from .schema import AGENT_SCHEMA, normalize_response
from .metrics import RequestSpec
from .prompts import AGENT_SYSTEM, MEDIA_QA_PROMPT, MEDIA_SYSTEM
from .tools import CaseTools
from .validate import validate_row
from .writer import FILE_REF, build_row, reference_problems

MAX_TURNS = 2  # at most 3 model calls per case; most cases finish in one
TEST_WORDS = re.compile(r"\b(test|experiment|a/b|comparison|follow-up|arm)\b", re.I)
SHARED_CAP = re.compile(r"shared cap|covers ad_\d+ and ad_\d+ together", re.I)
PRICED_TEST = re.compile(r"per arm|each arm|setup fee|signed quote", re.I)
CONDITIONAL = re.compile(r"\bonly if\b|\bunless\b|\bprovided that\b|\bas long as\b|\bconditional\b", re.I)
CREATIVE_WORDS = re.compile(r"\b(creative|opening|timestamp|image|copy|headline|cta|video|cut|render|frame|idea|brief|visible)\b", re.I)


def build_pack(t: CaseTools) -> dict:
    pack = {
        "request": t.get_request(),
        "brief": t.get_campaign_brief()["brief"],
        "scopes": t.list_scopes(),
        "performance": t.query_performance(),
        "ad_limits": t.get_ad_limits(),
        "creatives": t.get_creatives(),
        "ab_tests": t.get_ab_tests(),
        "video_segments": t.get_video_segments(),
        "creative_compliance": t.creative_compliance(),
    }
    refs = t._referenced_deliveries()
    if refs:
        pack["referenced_deliveries"] = [t.get_delivery(d) for d in refs]
    return pack


def _ts(x) -> str:
    s = str(x or "")
    return s[:-4] if s.endswith(".000") else s


def compact_notes(notes: dict | None) -> dict | None:
    """Token-lean view of a cached VLM annotation: merged timeline windows as one line each,
    timestamped notable details, no file names, no fields that repeat the timeline."""
    if not isinstance(notes, dict):
        return None
    out: dict = {}
    for k in ("summary", "duration_s", "opening_scene", "product_first_visible_s", "composition",
              "on_image_text", "products", "setting", "cta_visible", "differences_between_cards"):
        if notes.get(k) not in (None, "", []):
            out[k] = notes[k]
    tl = [e for e in notes.get("timeline") or [] if isinstance(e, dict)]
    if tl:
        merged: list[dict] = []
        for e in tl:
            txt, vis, aud = e.get("on_screen_text"), e.get("visual"), e.get("audio")
            if merged and merged[-1]["text"] == txt and merged[-1]["visual"] == vis:
                merged[-1]["end"] = e.get("end")
                continue
            merged.append({"start": e.get("start"), "end": e.get("end"), "text": txt, "visual": vis, "audio": aud})
        lines, prev_audio = [], None
        for m in merged:
            parts = [f"{_ts(m['start'])}-{_ts(m['end'])}"]
            if m["text"]:
                parts.append(f'text "{m["text"]}"')
            if m["visual"]:
                parts.append(str(m["visual"]))
            if m["audio"] and m["audio"] != prev_audio:
                parts.append(f"audio: {m['audio']}")
            prev_audio = m["audio"]
            lines.append(" | ".join(parts))
        out["timeline"] = lines
    cards = notes.get("cards")
    if isinstance(cards, list):
        out["cards"] = [" | ".join(str(c.get(k)) for k in ("card", "description", "on_image_text", "notable_details")
                                   if isinstance(c, dict) and c.get(k)) for c in cards]
    nd = notes.get("notable_details")
    if isinstance(nd, list):
        out["notable_details"] = [f"{_ts(d.get('timestamp'))} {d.get('detail')}".strip() if isinstance(d, dict) else str(d)
                                  for d in nd]
    elif nd:
        out["notable_details"] = nd
    return out


def llm_pack(pack: dict) -> dict:
    """The evidence pack as sent to the model: identical media described once, no file paths."""
    p = dict(pack)
    media_ids: dict[str, str] = {}
    media: dict[str, dict] = {}
    creatives = []
    for c in pack.get("creatives") or []:
        row = {k: c.get(k) for k in ("ad_id", "source", "copy", "cta", "media_type")}
        path = c.get("media_path")
        if path and c.get("media_notes"):
            if path not in media_ids:
                media_ids[path] = f"MEDIA_{len(media_ids) + 1}"
                media[media_ids[path]] = compact_notes(c["media_notes"])
            row["media_notes"] = media_ids[path]
        creatives.append(row)
    p["creatives"] = creatives
    if media:
        p["media_notes"] = media
    return p


def _compact(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str)


class CampaignAgent:
    def __init__(self, ds: DataStore, llm=None, trace_dir: Path | None = None):
        self.ds, self.llm, self.trace_dir = ds, llm, trace_dir
        self.rerun_notes: dict[str, list[str]] = {}   # case_id -> review findings on a previous attempt

    # ------------------------------------------------------------------ tools exposed to LLM
    def _exec_tool(self, t: CaseTools, call: dict) -> dict:
        name, args = call.get("name"), call.get("args") or {}
        try:
            if name == "run_allocator":
                cons, dropped = t.verify_constraints(args.get("constraints") or {})
                out = t.run_allocator(cons, by="agent")
                if dropped:
                    out["dropped_unverified_constraints"] = dropped
                return out
            if name == "test_feasibility":
                return t.test_feasibility(args.get("quote") or {}, by="agent")
            if name == "calculate":
                return t.calculate(str(args.get("expression", "")), by="agent")
            if name == "get_delivery":
                return t.get_delivery(str(args.get("delivery_id", "")), by="agent")
            if name == "inspect_media":
                return self._inspect_media(t, str(args.get("ad_id", "")), str(args.get("question", "")))
            return {"error": f"unknown tool {name}"}
        except Exception as e:  # noqa: BLE001
            return {"error": f"{type(e).__name__}: {e}"}

    def _inspect_media(self, t: CaseTools, ad_id: str, question: str) -> dict:
        ad = self.ds.ads.get(ad_id)
        if not ad or not ad["media_path"]:
            res = {"ad_id": ad_id, "answer": "text-only ad (no attached media)", "copy": ad and ad["ad_copy"]}
        else:
            notes = annotations.media_notes(ad["media_path"])
            res = {"ad_id": ad_id, "media_type": "carousel" if "\n" in ad["media_path"] else None,
                   "cached_notes": compact_notes(notes)}
            if question and self.llm and self.llm.available and getattr(self.llm, "supports_vision", True):
                from .media import media_parts
                try:
                    parts = media_parts(self.ds, ad["media_path"])
                    out = self.llm.generate(system=MEDIA_SYSTEM, contents=parts + [MEDIA_QA_PROMPT.format(question=question)],
                                            tag="inspect_media", case_id=t.req.case_id, max_output_tokens=1024)
                    res["vlm_answer"] = out.get("json")
                    t.llm_usage.append({**out["usage"], "tag": "inspect_media", "cached": out["cached"]})
                except Exception as e:  # noqa: BLE001
                    res["vlm_error"] = str(e)[:200]
        t._log("inspect_media", {"ad_id": ad_id, "question": question}, "ok", by="agent")
        return res

    # ------------------------------------------------------------------ main entry
    def run(self, row: dict) -> tuple[dict, dict]:
        t0 = time.time()
        req = RequestSpec.from_row(row)
        t = CaseTools(self.ds, req)
        pack = build_pack(t)
        draft = t.run_allocator({})
        trace = {"case_id": req.case_id, "question": req.question, "as_of": req.as_of,
                 "draft_plan": draft, "llm_turns": [], "status": "deterministic_only"}
        final = None
        if self.llm is not None and self.llm.available:
            try:
                final = self._llm_loop(t, pack, draft, trace)
                trace["status"] = "llm"
            except BudgetExceeded:
                raise                       # stop the run cleanly; never fall back silently
            except LLMUnavailable as e:
                trace["status"] = f"llm_unavailable: {str(e)[:200]}"
            except Exception as e:  # noqa: BLE001
                trace["status"] = f"llm_error: {type(e).__name__}: {str(e)[:200]}"
        res = t.plan_result
        out_row = build_row(t, res, final, pack["ab_tests"])
        issues = validate_row(self.ds, req, out_row, t)
        trace["validation"] = issues
        trace["final_constraints"] = t.constraints.__dict__
        trace["final_plan"] = {"allocations": out_row["allocations_json"],
                               "unallocated_budget_usd": out_row["unallocated_budget_usd"]}
        trace["tool_calls"] = t.trace
        trace["extra_llm_usage"] = t.llm_usage
        trace["answer"] = out_row.pop("_answer", None)
        trace["seconds"] = round(time.time() - t0, 2)
        if self.trace_dir:
            self.trace_dir.mkdir(parents=True, exist_ok=True)
            (self.trace_dir / f"{req.case_id}.json").write_text(
                json.dumps(trace, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        return out_row, trace

    def _llm_loop(self, t: CaseTools, pack: dict, draft: dict, trace: dict) -> dict | None:
        hints = []
        if TEST_WORDS.search(t.req.question):
            hints.append("The question mentions a test/comparison: report completed comparisons and/or propose one as asked.")
        if CREATIVE_WORDS.search(t.req.question):
            hints.append("The question touches the creative: cite the exact timestamp, image detail or copy line.")
        notes = self.rerun_notes.get(t.req.case_id)
        if notes:
            trace["rerun_notes"] = notes
            hints.append("A REVIEWER CHECKED A PREVIOUS ATTEMPT AT THIS CASE and raised: " + " | ".join(notes)
                         + " Re-derive the plan from the evidence: keep what is supported, fix what the review "
                           "found, and change a constraint only if the request or a record requires it.")
        sugg = t.suggest_constraints()
        sugg_txt = ""
        if sugg.get("constraints"):
            sugg_txt = ("\n\nSUGGESTED CONSTRAINTS derived from labelled limit records and the VLM creative "
                        "compliance check (apply blocks/unit_values ONLY if the request calls for full-block "
                        "bookings / signed contribution terms; apply excluded_pairs when the served creative "
                        "really fails the placement requirement in force):\n" + _compact(sugg))
        user0 = ("EVIDENCE PACK (tool results; media_notes MEDIA_n are cached VLM annotations of the served media):\n"
                 + _compact(llm_pack(pack)) + "\n\nDRAFT PLAN (run_allocator with {}):\n"
                 + _compact(draft) + sugg_txt + ("\n\nNOTES: " + " ".join(hints) if hints else "")
                 + "\n\nAnswer the client's question. Return the JSON object.")
        contents = [{"role": "user", "content": user0}]
        # rule-heavy cases (block bookings, contribution terms, shared caps, priced tests) try the
        # full flash models first; everything else goes to the lite workhorse model
        # rule-heavy: block bookings, contribution terms, creative-placement compliance, shared caps,
        # priced tests and conditional ("only if") tests go to the stronger model
        rule_heavy = bool(sugg.get("constraints") or pack.get("creative_compliance")
                          or SHARED_CAP.search(t.req.question) or PRICED_TEST.search(t.req.question)
                          or CONDITIONAL.search(t.req.question) or notes)
        prefer = STRONG_MODELS if rule_heavy else None
        model = getattr(self.llm, "strong_model", None) if rule_heavy else None
        trace["model_route"] = "strong_first" if rule_heavy else "default"
        final = None
        seen = {_alloc_key(draft)}          # allocations the model has already been shown
        if sugg.get("plan_if_applied"):
            seen.add(_alloc_key(sugg["plan_if_applied"]))
        repaired = False
        for turn in range(MAX_TURNS + 1):
            out = self.llm.generate(system=AGENT_SYSTEM, contents=contents, tag="agent_turn",
                                    case_id=t.req.case_id, max_output_tokens=8000, thinking_budget=2048,
                                    prefer=prefer, model=model, schema=AGENT_SCHEMA)
            js = normalize_response(out.get("json") or {})
            trace["llm_turns"].append({"turn": turn, "model": out["model"], "cached": out["cached"],
                                       "usage": out["usage"], "response": js})
            contents.append({"role": "assistant", "content": out["text"]})
            calls = [c for c in (js.get("tool_calls") or []) if isinstance(c, dict)][:6]
            if calls and turn < MAX_TURNS:
                results = []
                for c in calls:
                    r = self._exec_tool(t, c)
                    if c.get("name") == "run_allocator" and "allocations" in r:
                        seen.add(_alloc_key(r))
                    results.append({"tool": c.get("name"), "args": c.get("args"), "result": r})
                contents.append({"role": "user", "content": "TOOL RESULTS:\n" + _compact(results)
                                 + "\nContinue; return the JSON object."})
                continue
            final = js.get("final") if isinstance(js.get("final"), dict) else None
            if final is None:
                contents.append({"role": "user", "content": "Return the final JSON now (tool_calls [] and a filled 'final')."})
                continue
            # verify the constraints against the request / records, then make sure the allocation
            # used is the one implied by the final constraints
            cons, dropped = t.verify_constraints(final.get("constraints") or {})
            if dropped:
                trace.setdefault("dropped_constraints", []).extend(dropped)
            final["constraints"] = cons
            res = t.run_allocator(cons, by="orchestrator_final")
            if _alloc_key(res) not in seen and turn < MAX_TURNS:
                seen.add(_alloc_key(res))
                contents.append({"role": "user", "content": "Your final constraints produce this allocation (it differs "
                                 "from what you described):\n" + _compact(res)
                                 + "\nRevise the final JSON so rationale/evidence match it."})
                continue
            # light self-check -> one repair turn
            problems = _narrative_problems(t, final)
            if problems and not repaired and turn < MAX_TURNS:
                repaired = True
                trace["repair_request"] = problems
                contents.append({"role": "user", "content": "Reviewer found issues: " + "; ".join(problems)
                                 + ". Fix them and return the full final JSON."})
                continue
            break
        if final is not None and t.plan_result is None:
            t.run_allocator(final.get("constraints") or {}, by="orchestrator_final")
        return final


def _alloc_key(plan: dict) -> tuple:
    return tuple(sorted((a["ad_id"], a["scope_id"], a["allocation_usd"]) for a in plan.get("allocations", [])))


ASK_RX = re.compile(r"\b(?:tell me|confirm|suggest|write|draft|identify|calculate|compare|say whether|state whether|explain|show (?:me|how|whether)|list|flag|"
                    r"give (?:me|us)|let me know|recommend|propose|specify|report)\b", re.I)
STOP = set("that this with from what which when where would should could their there about have does will your "
           "into than then them they were been also only just more most such each other ad_".split())


def count_asks(question: str) -> int:
    """Distinct asks in a request: each question sentence, plus imperative sentences without a '?'."""
    sents = [x.strip() for x in re.split(r"(?<=[.?!])\s+", question or "") if x.strip()]
    return sum(1 for x in sents if x.endswith("?") or ASK_RX.search(x)) or 1


def _content(text: str) -> tuple[set, set]:
    t = (text or "").lower()
    nums = set(re.findall(r"\d+(?:\.\d+)?", t.replace(",", "")))
    words = {w for w in re.findall(r"[a-z][a-z\-]{3,}", t) if w not in STOP}
    return words, nums


def sub_question_problems(question: str, final: dict) -> list[str]:
    """Every ask in the request must be enumerated in sub_questions and answered in the rationale."""
    subs = [x for x in final.get("sub_questions") or [] if isinstance(x, dict) and (x.get("ask") or "").strip()]
    n = count_asks(question)
    probs = []
    if len(subs) < n:
        probs.append(f"the request has {n} distinct asks but sub_questions lists {len(subs)}: list every ask "
                     "with its answer and answer each one in the rationale")
    rw, rn = _content(final.get("rationale") or "")
    for x in subs:
        ans = (x.get("answer") or "").strip()
        if not ans:
            probs.append(f"sub-question unanswered: '{x['ask'][:120]}'")
            continue
        aw, an = _content(ans)
        covered = (an & rn) if an else (len(aw & rw) >= max(1, len(aw) // 3))
        if not covered:
            probs.append(f"the rationale does not answer the sub-question '{x['ask'][:120]}' (your answer: "
                         f"'{ans[:120]}'): add it to the rationale")
    return probs


def _narrative_problems(t: CaseTools, final: dict) -> list[str]:
    probs = sub_question_problems(t.req.question, final)
    if not (final.get("rationale") or "").strip():
        probs.append("rationale is empty")
    funded = {a.ad_id for a in (t.plan_result.allocations if t.plan_result else [])}
    for c in final.get("comparisons") or []:
        if not isinstance(c, dict):
            continue
        if c.get("status") == "proposed" and not (c.get("decision_rule") or "").strip():
            probs.append("a proposed comparison lacks a decision_rule naming primary and secondary results")
        if c.get("status") == "analyzed" and not str(c.get("comparison_id", "")).startswith("ab-test_"):
            probs.append("an analyzed comparison must use the recorded comparison_id (ab-test_N)")
    q = t.req.question.lower()
    if re.search(r"propose|recommend a (?:follow-up |future )?(?:a/b |creative |text-only )?test|follow-up a/b test|"
                 r"\b(?:specify|draft|sketch|outline|design)\b (?:a |an |the )?(?:follow-up |controlled |two-arm |new )?"
                 r"(?:a/b )?(?:test|experiment|comparison)|how would you test|justify switching|would justify|"
                 r"recommend an a/b|what a/b test|test (?:the second|a new|that)", q):
        declined = CONDITIONAL.search(t.req.question) and re.search(
            r"\b(?:do not|don't|not yet|defer|hold off on|no follow-up|skip|cannot (?:yet )?(?:recommend|propose))\b"
            r"[^.]{0,80}\b(?:test|propos)", final.get("rationale") or "", re.I)
        if not declined and not any(isinstance(c, dict) and c.get("status") == "proposed"
                                    for c in final.get("comparisons") or []):
            probs.append("the question asks for a proposed test but comparisons has no status=proposed entry "
                         "(if the request makes the test conditional and the condition is not met, say so in the "
                         "rationale instead)")
    if re.search(r"report both completed arms|(?:completed|finished) (?:a/b )?(?:test|comparison)\b(?!-mode)|a/b report|"
                 r"credits a single creative edit", q):
        if not any(isinstance(c, dict) and c.get("status") == "analyzed" for c in final.get("comparisons") or []) and t.get_ab_tests(by="validator"):
            probs.append("the question refers to a completed comparison but no status=analyzed entry was given")
    if re.search(r"\b(?:write|draft|recommend|suggest)\b[^.]{0,60}\b(?:sentence|line|headline|copy|caption|opening|"
                 r"edit|cut|still|brief|new creative)\b|creative brief", q):
        if not final.get("creative_recommendations"):
            probs.append("the question asks for a concrete creative edit/line: add a creative_recommendation with the exact "
                         "new line or shot, the element, the reference (timestamp / verbatim copy line) and the evidence")
    if (any(isinstance(c, dict) and c.get("status") == "proposed" for c in final.get("comparisons") or [])
            and not final.get("creative_recommendations")):
        probs.append("a proposed test needs a matching creative_recommendation for the same ad and element (the treatment "
                     "arm as a concrete edit: exact new line or shot, reference timestamp / copy line, evidence)")
    probs += reference_problems(t, final.get("creative_recommendations"))
    rat = final.get("rationale") or ""
    if FILE_REF.search(rat):
        probs.append("the rationale names a file or internal pointer (MEDIA_1, media/...): describe the creative instead")
    for ad in set(re.findall(r"\bad_\d+\b", rat)):
        if ad not in t.ds.ads:
            probs.append(f"rationale cites unknown {ad}")
    res = t.plan_result
    funded_ads = {a.ad_id for a in res.allocations} if res else set()
    for ad in set(re.findall(r"\b(?:[Uu]se|[Ff]und|[Bb]ook|[Aa]llocate \$?\d+ to|[Kk]eep funding)\s+(ad_\d+)", rat)):
        if ad not in funded_ads:
            probs.append(f"the rationale funds {ad} but the allocator plan (from your constraints) does not fund it - "
                         f"fix the constraints (e.g. unit_values, blocks, excluded_pairs, shared_caps) or the rationale")
    if res is not None and not res.allocations and re.search(r"\b(?:[Uu]se|[Ff]und|[Bb]ook)\s+ad_", rat):
        probs.append("the plan funds nothing but the rationale recommends funding")
    if (t.req.objective == "net_value" and t.req.outcome_value_usd is None and res is not None
            and not res.allocations and not (final.get("constraints") or {}).get("unit_values")
            and re.search(r"contribution|per qualifying|per order|per unit", q)):
        probs.append("net_value request without a unit value in the request row: pass the stated contribution per "
                     "outcome as constraints.unit_values (and blocks if it is a full-block booking)")
    if re.search(r"\$\d+(?:\.\d+)? of media (?:per|for each) arm|per arm|for each arm|setup fee|signed quote", q):
        quotes = [c.get("test_quote") for c in final.get("comparisons") or []
                  if isinstance(c, dict) and c.get("status") == "proposed" and isinstance(c.get("test_quote"), dict)]
        if not quotes:
            probs.append("the request prices the test: add test_quote (per_arm_media_usd, setup_fee_usd, and any stated "
                         "sample/date terms with source_id) to the proposed comparison")
        elif not any(t.verify_quote(qt).get("per_arm_media_usd") is not None for qt in quotes):
            probs.append("test_quote.per_arm_media_usd must be the per-arm media price STATED in the request or signed "
                         "quote (e.g. 'at least $N of media per arm' -> N), never the balance divided by the arms; "
                         "only include terms that are written in the request/records")
    return probs
