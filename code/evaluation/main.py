"""Evaluator for the campaign agent.

    python code/evaluation/main.py                    # evaluate the scored run (output.csv + traces/scored)
    python code/evaluation/main.py --judge 60         # + LLM-as-judge on 60 cases (stratified)
    python code/evaluation/main.py --judge all

Per case it reviews three layers, reading the agent trace and the submitted row:
  Evidence  - right brief / scopes / performance / limits / A/B / referenced records retrieved,
              every citation exists and was published by as_of.
  Reasoning - decision metrics recomputed independently from raw records match the row;
              analyzed comparisons use recorded arms; proposed tests carry a decision rule
              (primary + secondary) and cost/timing fields when the request prices a test.
  Decision  - allocations reproduce from the engine with the agent's constraints, respect
              eligibility, scope caps, ad limits, budget reconciliation and the secondary limit;
              constraint changes vs the draft are surfaced for review.
Writes evaluation/evaluation.md and evaluation/usage_report.md.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_DIR))

from agent.data import DataStore, REPO_ROOT  # noqa: E402
from agent.llm import Gemini, usage_summary, PRICES  # noqa: E402
from agent.metrics import RequestSpec, case_metrics, r2  # noqa: E402
from agent.planner import plan, Constraints  # noqa: E402
from agent.prompts import JUDGE_SYSTEM, JUDGE_SYSTEM_V1  # noqa: E402
from agent.tools import CaseTools  # noqa: E402
from agent.validate import validate_row  # noqa: E402
from evaluation.sample_score import score as sample_score  # noqa: E402

EVAL_DIR = CODE_DIR / "evaluation"
PRICE_RE = re.compile(r"\$\d+(?:\.\d+)?\s*(?:of media\s*)?(?:per|for each|each)\s*arm|per arm|setup|fee", re.I)
CONDITIONAL_RE = re.compile(r"\bonly if\b|\bunless\b|\bprovided that\b|\bas long as\b|\bconditional\b", re.I)
DECLINE_RE = re.compile(r"\b(?:do not|don't|not yet|defer|hold off on|no follow-up|skip|without proposing|"
                        r"cannot (?:yet )?(?:recommend|propose))\b[^.]{0,80}\b(?:test|propos)|"
                        r"\btest\b[^.]{0,60}\b(?:is not (?:yet )?(?:triggered|warranted|justified)|stays on hold|waits)", re.I)
TEST_ASK_RE = re.compile(r"propose|follow-up (?:a/b |creative |copy )?(?:test|experiment|comparison)|recommend a .*test|test the|draft a controlled test|sketch the two-arm|how would you test|specify the comparison", re.I)


def load_rows(path: Path) -> dict[str, dict]:
    return {r["case_id"]: r for r in csv.DictReader(open(path, encoding="utf-8"))}


def review_case(ds: DataStore, req_row: dict, row: dict, trace: dict | None) -> dict:
    req = RequestSpec.from_row(req_row)
    t = CaseTools(ds, req)
    checks = {"evidence": [], "reasoning": [], "decision": []}

    def flag(layer, level, msg):
        checks[layer].append((level, msg))

    # ---------------- evidence: what was retrieved
    tools_called = Counter(c["tool"] for c in (trace or {}).get("tool_calls", []))
    for needed in ("get_campaign_brief", "list_scopes", "query_performance", "get_ad_limits"):
        if not tools_called.get(needed):
            flag("evidence", "error", f"tool {needed} not called")
    refs = set(re.findall(r"delivery_\d+", req.question))
    got = {c["args"].get("delivery_id") for c in (trace or {}).get("tool_calls", []) if c["tool"] == "get_delivery"}
    for d in refs - got:
        flag("evidence", "error", f"referenced {d} was not retrieved")
    ab = t.get_ab_tests(by="evaluator")
    if ab and not tools_called.get("get_ab_tests"):
        flag("evidence", "error", "A/B tests exist but were not retrieved")

    # ---------------- decision + citations: deterministic validator (independent recomputation)
    parsed = {k: (json.loads(v) if k.endswith("_json") else v) for k, v in row.items()}
    for iss in validate_row(ds, req, parsed, t):
        layer = "evidence" if iss["check"] in ("citations", "evidence") else (
            "reasoning" if iss["check"] in ("metrics", "comparisons") else "decision")
        flag(layer, iss["level"], f"{iss['check']}: {iss['detail']}")

    # reproduce the allocation from the engine with the agent's constraints
    cons = (trace or {}).get("final_constraints") or {}
    res = plan(ds, req, case_metrics(ds, req, cons.get("unit_values") or None), Constraints.from_dict(cons))
    want = sorted((a.ad_id, a.scope_id, round(a.amount, 2)) for a in res.allocations)
    have = sorted((a["ad_variant_id"], a["scope"]["scope_id"], round(float(a["allocation_usd"]), 2))
                  for a in parsed["allocations_json"])
    if want != have:
        flag("decision", "error", f"allocation does not reproduce from evidence+constraints: {have} vs {want}")
    draft = (trace or {}).get("draft_plan", {})
    dkey = sorted((a["ad_id"], a["scope_id"], a["allocation_usd"]) for a in draft.get("allocations", []))
    if trace and dkey != sorted((a, s, v) for a, s, v in have):
        active = {k: v for k, v in cons.items() if v not in (None, [], {}, 1, True)}
        # informational only: applying a rule the draft cannot see is not a failure, so this never
        # affects the verdict, the rerun ranking or the rerun selection
        flag("decision", "info", f"agent changed the draft allocation via constraints {json.dumps(active)[:200]}")

    # ---------------- reasoning: metrics recomputed from raw records
    mets = {(m.ad_id, m.scope_id): m for m in case_metrics(ds, req, cons.get("unit_values") or None)}
    for dm in parsed["decision_metrics_json"]:
        m = mets.get((dm.get("ad_variant_id"), (dm.get("scope") or {}).get("scope_id")))
        if m is None:
            continue
        if m.sec_value_pct is not None and dm["secondary"]["value"] is not None and abs(r2(m.sec_value_pct) - dm["secondary"]["value"]) > 0.011:
            flag("reasoning", "error", f"secondary for {m.ad_id}@{m.scope_id} mismatches records")
        if m.primary_value is not None and dm["primary"]["value"] is not None and abs(r2(m.primary_value) - float(dm["primary"]["value"])) > 0.011:
            flag("reasoning", "error", f"primary for {m.ad_id}@{m.scope_id} mismatches records")
    comps = parsed["comparisons_json"]
    if TEST_ASK_RE.search(req.question) and not any(c.get("status") == "proposed" for c in comps):
        rat = row.get("rationale") or ""
        if CONDITIONAL_RE.search(req.question) and DECLINE_RE.search(rat):
            pass   # conditional test ("only if ...") explicitly declined/deferred in the rationale
        else:
            flag("reasoning", "warn", "question asks for a test but none was proposed")
    for c in comps:
        if c.get("status") == "proposed":
            rule = (c.get("decision_rule") or "").lower()
            if req.secondary_metric.split("_")[0] not in rule and "limit" not in rule and "%" not in rule \
                    and "secondary" not in rule and "stay" not in rule:
                flag("reasoning", "warn", "proposed test decision_rule does not reference the secondary limit")
            if PRICE_RE.search(req.question + " " + " ".join(l["reason"] for l in ds.limits_by_scope.get("", []))):
                for k in ("estimated_cost_usd", "available_for_test_usd", "fits_budget"):
                    if k not in c:
                        flag("reasoning", "warn", f"priced test without {k}")
        if c.get("status") == "analyzed":
            ids = {a["comparison_id"] for a in ab}
            if c.get("comparison_id") not in ids:
                flag("reasoning", "error", f"analyzed comparison {c.get('comparison_id')} not retrieved for this case")
    if trace and trace.get("status") != "llm":
        flag("reasoning", "warn", f"narrative produced without LLM ({trace.get('status')})")

    verdict = "PASS"
    if any(l == "error" for layer in checks.values() for l, _ in layer):
        verdict = "FAIL"
    elif any(l == "warn" for layer in checks.values() for l, _ in layer):
        verdict = "WARN"
    return {"case_id": req.case_id, "verdict": verdict, "checks": checks,
            "allocations": have, "unallocated": parsed["unallocated_budget_usd"],
            "steps": f"tools={dict(tools_called)}; llm_turns={len((trace or {}).get('llm_turns', []))}"}


def judge_payload(ds, req_row: dict, row: dict, trace: dict) -> str:
    """The judge sees the same evidence pack the agent saw at the cutoff (request, brief, scopes,
    pooled performance, limits, creatives with cached media notes, A/B results, video segments, VLM
    compliance, referenced deliveries), plus the draft, the agent's constraints and the submitted row."""
    from agent.agent import build_pack, llm_pack
    t = CaseTools(ds, RequestSpec.from_row(req_row))
    pack = llm_pack(build_pack(t))
    plan = {k: (json.loads(v) if k.endswith("_json") else v) for k, v in row.items() if k != "evidence_refs_json"}
    payload = {"evidence_pack_at_cutoff": pack,
               "draft_allocation": (trace or {}).get("draft_plan", {}).get("allocations"),
               "agent_constraints": {k: v for k, v in ((trace or {}).get("final_constraints") or {}).items()
                                     if v not in (None, [], {}, 1, True)},
               "agent_plan": plan}
    return json.dumps(payload, ensure_ascii=False, default=str, separators=(",", ":"))[:60000]


def judge_payload_v1(ds, req_row: dict, row: dict, trace: dict) -> str:
    """The compact payload the Groq gpt-oss-120b judge saw (kept only to look up its cached verdicts)."""
    req = RequestSpec.from_row(req_row)
    t = CaseTools(ds, req)
    perf = [{"ad": m.ad_id, "scope": m.scope_id, "eligible": bool(ds.scopes[m.scope_id]["eligible"]),
             "cap": ds.scopes[m.scope_id]["max_spend_usd"], "spend": r2(m.spend_usd), "outcomes": m.outcomes,
             "outcome_status": m.outcome_status, "primary": r2(m.primary_value), "sec_pct": r2(m.sec_value_pct),
             "sec_status": m.sec_status, "meets": m.sec_meets_limit}
            for m in t.metrics() if ds.ads.get(m.ad_id, {}).get("ad_source") == "campaign"][:14]
    lims = [{"limit": l["limit_id"], "ad": l["ad_id"], "scope": l["scope_id"], "max": l["max_spend_usd"],
             "status": l["status_at_cutoff"], "reason": (l["reason"] or "")[:160]}
            for l in t.get_ad_limits(by="judge") if l["status_at_cutoff"] == "in_force"][:8]
    comp = [{"ad": c["ad_id"], "scope": c["scope_id"], "satisfies": c["satisfies"], "evidence": (c["evidence"] or "")[:160]}
            for c in t.creative_compliance(by="judge")]
    plan = {k: (json.loads(v) if k.endswith("_json") else v) for k, v in row.items()
            if k not in ("decision_metrics_json", "evidence_refs_json")}
    for c in plan.get("comparisons_json", []):
        c.pop("arm_results", None)
    payload = {"request": {k: req_row[k] for k in ("question", "as_of", "budget_usd", "objective", "success_event",
                                                   "outcome_value_usd", "incentive_cost_usd", "secondary_metric",
                                                   "secondary_operator", "secondary_limit_pct")},
               "evidence_at_cutoff": {"performance": perf, "limits_in_force": lims, "creative_compliance": comp},
               "draft_allocation": (trace or {}).get("draft_plan", {}).get("allocations"),
               "agent_constraints": {k: v for k, v in ((trace or {}).get("final_constraints") or {}).items()
                                     if v not in (None, [], {}, 1, True)},
               "agent_plan": plan}
    return json.dumps(payload, ensure_ascii=False, default=str, separators=(",", ":"))[:16000]


def _row_variants(row: dict) -> list[dict]:
    """The same submitted row as read from output.csv (all strings) and as held in memory by the rerun
    step (numeric unallocated amount): both serialise to different judge payloads."""
    out = [row]
    u = row.get("unallocated_budget_usd")
    if isinstance(u, str):
        try:
            f = float(u)
            out.append({**row, "unallocated_budget_usd": int(f) if f.is_integer() else f})
        except ValueError:
            pass
    elif isinstance(u, (int, float)):
        out.append({**row, "unallocated_budget_usd": str(u)})
    return out


def _cached_verdict(ds, llm, system, build, req_row, row, trace, cid, kw):
    """Reuse a verdict the same judge already gave for this exact row (e.g. during the rerun
    comparison) before making a new call."""
    for variant in _row_variants(row):
        content = build(ds, req_row, variant, trace)
        for max_out in (4000, 1200):
            try:
                res = llm.generate(system=system, contents=[content], tag="judge", case_id=cid,
                                   max_output_tokens=max_out, cache_only=True, **kw)
            except Exception:  # noqa: BLE001
                continue
            if isinstance(res.get("json"), dict) and "verdict" in res["json"]:
                return res
    return None


def judge_cases(ds, llm, reqs, rows, traces, case_ids, model=None, v1=False):
    out = {}
    for cid in case_ids:
        tr = traces.get(cid) or {}
        try:
            kw = {"model": model} if model else {}
            build, system = (judge_payload_v1, JUDGE_SYSTEM_V1) if v1 else (judge_payload, JUDGE_SYSTEM)
            content = build(ds, reqs[cid], rows[cid], tr)
            res = None if v1 else _cached_verdict(ds, llm, system, build, reqs[cid], rows[cid], tr, cid, kw)
            if res is None:
                res = llm.generate(system=system, contents=[content], tag="judge", case_id=cid,
                                   max_output_tokens=1200, **kw)
            if not (isinstance(res.get("json"), dict) and "verdict" in res["json"]) and not v1:
                # reasoning used up the output budget before the verdict: one retry with more room
                res = llm.generate(system=system, contents=[content], tag="judge", case_id=cid,
                                   max_output_tokens=4000, **kw)
            out[cid] = dict(res["json"]) if isinstance(res["json"], dict) else {"error": "non-object judge output"}
            out[cid]["judge_model"] = res.get("judge_model") or res.get("model")
        except Exception as e:  # noqa: BLE001
            out[cid] = {"error": str(e)[:200]}
    return out


JUDGE_MODEL = os.environ.get("CAMPAIGN_JUDGE_OPENAI_MODEL", "gpt-5.6-luna")
XCHECK_MODEL = "openai/gpt-oss-120b"   # earlier Groq verdicts, used only as an agreement check


def make_judge(model: str | None = None):
    """The one judge used for every scored case and for rerun decisions: a small OpenAI model from a
    different family than the agent models (gpt-6-luna / gpt-6.1-terra), billed under the same $ cap."""
    from agent.llm_openai import OpenAIChat
    return OpenAIChat(model=model or JUDGE_MODEL)


def unanswered(j) -> list[str]:
    u = j.get("unanswered_sub_questions") if isinstance(j, dict) else None
    return [str(x) for x in u if str(x).strip()] if isinstance(u, list) else []


def apply_judge(review: dict, j) -> None:
    """Fold the judge into the case verdict: every ask it finds unanswered is a reasoning warning, and a
    judge fail turns a PASS into WARN (the deterministic layers stay authoritative for FAIL)."""
    for ask in unanswered(j):
        review["checks"]["reasoning"].append(("warn", f"judge: sub-question unanswered: {ask[:140]}"))
    if unanswered(j) and review["verdict"] == "PASS":
        review["verdict"] = "WARN"
    if isinstance(j, dict) and j.get("verdict") == "fail" and review["verdict"] == "PASS":
        review["verdict"] = "WARN"


def cross_provider_check(ds, reqs, rows, traces, judged):
    """Agreement between the main judge and the gpt-oss-120b (Groq) verdicts produced earlier for the
    same payloads. Cache only: no new Groq calls, never used for decisions."""
    from agent.llm_groq import Groq
    ids = [c for c, j in judged.items() if isinstance(j, dict) and "verdict" in j]
    ref = judge_cases(ds, Groq(model=XCHECK_MODEL, cache_only=True), reqs, rows, traces, ids, v1=True)
    pairs = [(judged[c]["verdict"], ref[c]["verdict"]) for c in ids if "verdict" in ref.get(c, {})]
    if not pairs:
        return None
    return {"n": len(pairs), "agree": sum(a == b for a, b in pairs),
            "fail_agree": sum(a == b == "fail" for a, b in pairs),
            "matrix": Counter(f"{a}/{b}" for a, b in pairs)}


def stratified(case_ids, reqs, n):
    by_obj = {}
    for c in case_ids:
        by_obj.setdefault(reqs[c]["objective"], []).append(c)
    pick, i = [], 0
    while len(pick) < min(n, len(case_ids)):
        for lst in by_obj.values():
            if i < len(lst) and len(pick) < n:
                pick.append(lst[i])
        i += 1
    return pick


def trace_usage(traces: dict) -> list[dict]:
    """Token usage of every model call behind the submitted rows, read from the per-case traces
    (cached responses keep the usage of the live call that produced them)."""
    recs = []
    for cid, tr in traces.items():
        for turn in tr.get("llm_turns", []):
            u = dict(turn.get("usage") or {})
            if u:
                u.update(model=turn.get("model", u.get("model")), tag="agent_turn", case_id=cid,
                         cached=bool(turn.get("cached")))
                recs.append(u)
        for u in tr.get("extra_llm_usage", []) or []:
            recs.append({**u, "case_id": cid})
    return recs


PREPROCESS_TAGS = {"media_annotation", "creative_compliance", "limit_reason_labels", "measurement_labels"}
PREPROCESS_USAGE = CODE_DIR / "annotations" / "_usage.jsonl"
JUDGE_USAGE = EVAL_DIR / "judge_usage.jsonl"


def export_judge_usage() -> list[dict]:
    """Every judge call made for this submission (probes, the main pass, rerun comparisons, and the
    earlier Groq gpt-oss-120b calls), copied from the local usage log into evaluation/judge_usage.jsonl."""
    log = CODE_DIR / "cache" / "usage.jsonl"
    if not log.exists():
        return []
    recs = [json.loads(l) for l in open(log, encoding="utf-8") if l.strip()]
    recs = [r for r in recs if r.get("tag") == "judge"]
    if recs:
        JUDGE_USAGE.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
    return recs


def export_preprocess_usage() -> list[dict]:
    """Copy the one-time Gemini annotation calls out of the local usage log (cache/ is not shipped)
    into annotations/_usage.jsonl, which ships with the annotations it produced."""
    log = CODE_DIR / "cache" / "usage.jsonl"
    if log.exists():
        recs = [json.loads(l) for l in open(log, encoding="utf-8") if l.strip()]
        pre = [{**r, "provider": "gemini"} for r in recs if r.get("tag") in PREPROCESS_TAGS]
        if pre:
            PREPROCESS_USAGE.write_text("".join(json.dumps(r) + "\n" for r in pre), encoding="utf-8")
    return [json.loads(l) for l in open(PREPROCESS_USAGE, encoding="utf-8")] if PREPROCESS_USAGE.exists() else []


def _price_row(model: str) -> tuple[float, float | None, float]:
    from agent.llm import _price_key
    from agent.llm_openai import OPENAI_PRICES
    for k in sorted(OPENAI_PRICES, key=len, reverse=True):
        if model.startswith(k):
            return OPENAI_PRICES[k]
    pin, pout = PRICES.get(_price_key(model), (0.0, 0.0))
    return pin, None, pout


def usage_report(n_requests: int, traces: dict, preprocess: list[dict], judge: list[dict],
                 superseded: dict | None = None) -> str:
    recs = trace_usage(traces) + [{**r, "tag": "agent_turn (superseded first attempt)"}
                                  for r in trace_usage(superseded or {})]
    lines = ["# Token usage and cost report", "",
             "Three providers were used, each for a different job:", "",
             "| Provider | Role | Billing |", "|---|---|---|",
             "| OpenAI API | planning agent for every request (final `output.csv`) | paid; cost below = API-reported tokens x list price |",
             "| Google Gemini API | one-time vision / labelling pass over the 80 creatives and free-text records, cached in `code/annotations/` and reused by every request | free tier: actual charge $0, list-price estimate shown |",
             "| Groq API | independent LLM judge inside the evaluator | free tier: actual charge $0, list-price estimate shown |",
             "", "Prices are USD per 1M tokens (standard tier). OpenAI reasoning tokens are billed as output and "
             "are included in the output column.", ""]

    def table(title, records, note=""):
        lines.append(f"## {title}")
        lines.append("")
        if note:
            lines.extend([note, ""])
        if not records:
            lines.extend(["_No model calls recorded._", ""])
            return 0, 0, 0, 0.0
        by: dict[str, Counter] = {}
        for r in records:
            b = by.setdefault(r.get("model", "?"), Counter())
            b["calls"] += 1
            b["in"] += r.get("input_tokens", 0)
            b["cached"] += r.get("cached_tokens", 0)
            b["out"] += r.get("output_tokens", 0) + r.get("thinking_tokens", 0)
            b["reason"] += r.get("reasoning_tokens", 0) + r.get("thinking_tokens", 0)
        lines.append("| Model | Calls | Input tokens | of which cached | Output tokens | of which reasoning | Cost (USD) | Price in / cached / out |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|---|")
        tc = ti = to = 0
        tcost = 0.0
        for m, b in sorted(by.items()):
            pin, pc, pout = _price_row(m)
            cost = ((b["in"] - b["cached"]) * pin + b["cached"] * (pc if pc is not None else pin) + b["out"] * pout) / 1e6
            lines.append(f"| {m} | {b['calls']} | {b['in']:,} | {b['cached']:,} | {b['out']:,} | {b['reason']:,} | "
                         f"{cost:.4f} | ${pin} / {'$' + str(pc) if pc is not None else '-'} / ${pout} |")
            tc += b["calls"]; ti += b["in"]; to += b["out"]; tcost += cost
        lines.append(f"| **Total** | **{tc}** | **{ti:,}** | | **{to:,}** | | **{tcost:.4f}** | |")
        lines.append("")
        tags = Counter(r.get("tag", "?") for r in records)
        lines.extend(["Calls by purpose: " + ", ".join(f"{k}={v}" for k, v in tags.most_common()), ""])
        return tc, ti, to, tcost

    totals = []
    tc, ti, to, tcost = table("1. Planning agent - final full run (every call behind the submitted output.csv)", recs,
                              "Read from the per-case traces of the submitted run: one record per model call behind "
                              "a submitted row, plus the first attempts of cases that were re-run on the strong model "
                              "after evaluation (traces kept in `traces/scored/superseded/`). A response reused from "
                              "the disk cache keeps the tokens and cost of the live call that produced it.")
    n = max(n_requests, 1)
    routes = Counter(t.get("model_route", "?") for t in traces.values())
    lines += ["### Per-request averages (final run)", "",
              f"- Requests: **{n_requests}**; model route: {dict(routes)}",
              f"- Model calls per request: **{tc / n:.2f}**",
              f"- Tokens per request: **{(ti + to) / n:,.0f}** (input {ti / n:,.0f}, output {to / n:,.0f})",
              f"- Cost: **${tcost:.4f}** total, **${tcost / n:.5f}** per request", ""]
    totals.append(("OpenAI (agent, final run)", tc, ti, to, tcost, tcost))
    p_tot = table("2. One-time preprocessing - Gemini vision and labelling (reused by every request)", preprocess,
          "All calls made to build `code/annotations/` (media notes for 80 creatives incl. video timelines and "
          "carousels, creative-compliance checks, limit-reason and measurement labels), re-runs included. "
          "Made on the free tier, so the actual charge was $0; the cost column is the list-price estimate. "
          "The agent never re-runs vision: it reads these cached annotations.")
    totals.append(("Gemini (one-time vision/labelling)",) + tuple(p_tot) + (0.0,))
    j_gq = [r for r in judge if str(r.get("model", "")).startswith("groq/") or r.get("provider") == "groq"]
    j_oa = [r for r in judge if r not in j_gq]
    if j_oa:
        t = table("3a. Evaluator - LLM judge (OpenAI gpt-5.6-luna, the judge of record)", j_oa,
                  "A different model from the agent models. Includes the judge probes, the 500-case pass, the "
                  "retries of truncated replies and the judging of every rerun and its original. Billed under "
                  "the same hard cap as the agent.")
        totals.append(("OpenAI (evaluator judge)",) + tuple(t) + (t[3],))
    if j_gq:
        t = table("3b. Evaluator - earlier Groq judge (openai/gpt-oss-120b; now an agreement check only)", j_gq,
                  "Second provider, free tier (actual charge $0; cost column is a list-price estimate). Its "
                  "200K tokens/day quota ran out after 144 cases; those verdicts are kept only for the "
                  "cross-provider agreement check in evaluation.md.")
        totals.append(("Groq (earlier judge, agreement check)",) + tuple(t) + (0.0,))
    lines += ["## Overall totals (all providers)", "",
              "| Provider (role) | Calls | Input tokens | Output tokens | Total tokens | List-price cost (USD) | Actual charge (USD) |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for name, c, i, o, est, actual in totals:
        lines.append(f"| {name} | {c} | {i:,} | {o:,} | {i + o:,} | {est:.4f} | {actual:.4f} |")
    C, I, O, E, A = (sum(x[k] for x in totals) for k in (1, 2, 3, 4, 5))
    lines += [f"| **All** | **{C}** | **{I:,}** | **{O:,}** | **{I + O:,}** | **{E:.4f}** | **{A:.4f}** |", "",
              f"Per request over the {n_requests} scored requests (all providers, one-time preprocessing amortised): "
              f"**{(I + O) / n:,.0f} tokens**, **${E / n:.5f}** at list price, **${A / n:.5f}** actually charged.", ""]
    ledger = CODE_DIR / "cache" / "openai_ledger.json"
    if ledger.exists():
        d = json.loads(ledger.read_text(encoding="utf-8"))
        lines += ["## 4. All OpenAI spend during development (ledger)", "",
                  "Every live OpenAI response, including model probes, the 37-case sample pilots and the final "
                  f"run, is priced and added to a persistent ledger with a hard stop at ${__import__('agent.llm_openai', fromlist=['USD_CAP']).USD_CAP:.2f} "
                  "(raised from $4.00 to $4.50 with the user's approval for the judge switch).", "",
                  "Note: the ledger prices calls at the published list prices. After the last rerun comparison the "
                  f"OpenAI account itself returned `insufficient_quota` with the ledger at ${d['spent_usd']:.2f} of the "
                  "$5.00 credit, so the amount actually billed may differ from these list-price figures (the billing "
                  "dashboard is authoritative). No call was lost: every result the final report uses was already cached.", "",
                  "| Model | Calls | Input tokens | Cached | Output tokens | Cost (USD) |", "|---|---:|---:|---:|---:|---:|"]
        for m, b in sorted(d["by_model"].items()):
            lines.append(f"| {m} | {b['calls']} | {b['input_tokens']:,} | {b['cached_tokens']:,} | {b['output_tokens']:,} | {b['cost_usd']:.4f} |")
        lines += [f"| **Total** | **{d['calls']}** | | | | **{d['spent_usd']:.4f}** |", ""]
    log = CODE_DIR / "cache" / "usage.jsonl"
    if log.exists():
        dev = [json.loads(l) for l in open(log, encoding="utf-8") if l.strip()]
        dev = [r for r in dev if r.get("provider", "gemini") == "gemini" and r.get("tag") in ("agent_turn", "inspect_media")]
        if dev:
            lines += ["## 5. Earlier agent development runs on Gemini (free tier, not used for the final output)", "",
                      f"{len(dev)} calls, {sum(r.get('input_tokens', 0) for r in dev):,} input and "
                      f"{sum(r.get('output_tokens', 0) + r.get('thinking_tokens', 0) for r in dev):,} output tokens "
                      f"({dict(Counter(r['model'] for r in dev))}); actual charge $0.", ""]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default=str(REPO_ROOT / "output.csv"))
    ap.add_argument("--traces", default=str(CODE_DIR / "traces" / "scored"))
    ap.add_argument("--judge", default="0", help="number of cases for LLM judge, or 'all'")
    ap.add_argument("--judge-model", default=None)
    ap.add_argument("--judge-provider", default="auto", help="groq | gemini | auto (groq if GROQ_API_KEY set)")
    args = ap.parse_args(argv)

    ds = DataStore()
    reqs = {r["case_id"]: r for r in ds.load_requests("marketing_requests.csv")}
    rows = load_rows(Path(args.output))
    tdir = Path(args.traces)
    traces = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in tdir.glob("case_*.json")}

    header_ok = list(next(csv.reader(open(args.output, encoding="utf-8")))) == [
        "case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json",
        "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale"]
    missing = sorted(set(reqs) - set(rows))
    extra = sorted(set(rows) - set(reqs))

    reviews = {cid: review_case(ds, reqs[cid], rows[cid], traces.get(cid)) for cid in reqs if cid in rows}

    judged, xcheck = {}, None
    if args.judge != "0":
        llm = make_judge(args.judge_model)
        if llm.available:
            ids = list(reviews) if args.judge == "all" else stratified(list(reviews), reqs, int(args.judge))
            judged = judge_cases(ds, llm, reqs, rows, traces, ids)
            export_judge_usage()
            for cid, j in judged.items():
                apply_judge(reviews[cid], j)
            xcheck = cross_provider_check(ds, reqs, rows, traces, judged)
    # sample-set accuracy (development check against worked plans)
    sample_pred = CODE_DIR / "cache" / "sample_output_pred.csv"
    samp = sample_score(sample_pred, ds.dir / "sample_output.csv") if sample_pred.exists() else None
    mc_path = EVAL_DIR / "model_comparison.json"
    model_cmp = json.loads(mc_path.read_text(encoding="utf-8")) if mc_path.exists() else None

    vc = Counter(r["verdict"] for r in reviews.values())
    L = ["# Evaluation report", "",
         "Generated by `python code/evaluation/main.py` over the final scored run "
         f"(`output.csv`, traces in `code/traces/scored/`).", "",
         "## Run-level checks", "",
         f"- Header matches contract: **{header_ok}**",
         f"- Rows: **{len(rows)}** / requests: **{len(reqs)}**; missing: {missing or 'none'}; unexpected: {extra or 'none'}",
         f"- Verdicts: **PASS {vc.get('PASS', 0)} · WARN {vc.get('WARN', 0)} · FAIL {vc.get('FAIL', 0)}**",
         f"- Narrative source: {dict(Counter(t.get('status', '?')[:20] for t in traces.values()))}", ""]
    cats = Counter()
    for r in reviews.values():
        for layer, items in r["checks"].items():
            for lvl, msg in items:
                cats[(layer, lvl, re.sub(r"(ad|scope|delivery|case)_\d+", r"\1_N", msg)[:90])] += 1
    if cats:
        L += ["### Most frequent findings", "", "| Layer | Level | Finding | Cases |", "|---|---|---|---:|"]
        for (layer, lvl, msg), n in cats.most_common(15):
            L.append(f"| {layer} | {lvl} | {msg.replace('|', '/')} | {n} |")
        L.append("")
    if samp:
        L += ["## Development check against the 37 worked sample plans", "",
              "The same agent was run on `sample_marketing_requests.csv` and compared field by field with "
              "`sample_output.csv`:", ""]
        L += [f"- {k.replace('_', ' ')}: **{v}**" for k, v in samp["summary"].items()]
        L.append("")
    if model_cmp:
        L += ["## Model comparison (sample set)", "", "| Configuration | " + " | ".join(model_cmp["metrics"]) + " |",
              "|---|" + "---|" * len(model_cmp["metrics"])]
        for name, vals in model_cmp["rows"].items():
            L.append(f"| {name} | " + " | ".join(str(vals.get(m, "")) for m in model_cmp["metrics"]) + " |")
        L.append("")
    if judged:
        sc = {k: [j[k]["score"] for j in judged.values() if isinstance(j, dict) and isinstance(j.get(k), dict) and "score" in j[k]]
              for k in ("evidence", "reasoning", "decision")}
        L += [f"## LLM-as-judge ({getattr(llm, 'model', 'llm')}, independent model family and prompt)", "",
              "One consistent judge for every scored case: an OpenAI model that is not one of the agent "
              "models (gpt-6-luna / gpt-6.1-terra), with its own rubric prompt. It sees the same evidence pack "
              "the agent saw, lists every ask in the request that the plan leaves unanswered (each becomes a "
              "reasoning warning), and its verdicts feed the rerun decisions.", "",
              "**Why the judge changed during the run.** The first judge was Groq `openai/gpt-oss-120b` (free, "
              "a second provider). Its free tier allows 200K tokens per day, which ran out after 144 cases, so "
              "most remaining cases got errors instead of verdicts. A fallback chain across other Groq models "
              "would have mixed judges, so one consistent judge was chosen by probe on 16 cases (8 that "
              "gpt-oss-120b warned on, 8 it passed): gpt-4.1-mini passed all 16 and gpt-4o-mini caught 2 of 8; "
              "with the full evidence pack gpt-4o-mini still passed all 16, so the small models could not "
              "separate good plans from flawed ones. The earlier payload had also been cut to about 900 tokens "
              "for Groq's per-minute limit, which made judges flag cited facts as unsupported; the judge now gets "
              "the full evidence pack and a rubric that asks it to recompute numbers and not to treat a "
              "difference from the draft as an error. gpt-5.6-luna then passed 13 of 16 and flagged 3 real "
              "gaps (unanswered sub-questions), at about $0.0015 per case.", "",
              f"Judged **{len(judged)}** cases. Mean scores (1-5): "
              + ", ".join(f"{k} {sum(v) / len(v):.2f}" for k, v in sc.items() if v), "",
              f"Judge verdicts: {dict(Counter(j.get('verdict', 'error') for j in judged.values() if isinstance(j, dict)))}", ""]
        outc_p = CODE_DIR / "traces" / "scored" / "_rerun_outcomes.json"
        sel_p = EVAL_DIR / "rerun_cases.json"
        if outc_p.exists() and sel_p.exists():
            outc = json.loads(outc_p.read_text(encoding="utf-8"))
            sel = json.loads(sel_p.read_text(encoding="utf-8"))
            jf = [c for c, n in sel.items() if c in outc and any(x.startswith("independent judge FAIL") for x in n)]
            again = sum(1 for c in jf if "judge fail" in outc[c].get("original", {}).get("verdict", ""))
            kept = Counter("rerun" if v.get("kept") == "rerun" else "original" for v in outc.values())
            L += ["### Reruns and judge consistency", "",
                  f"{len(outc)} flagged cases were re-run on gpt-6.1-terra with the evaluator's and judge's findings "
                  f"in the prompt; {kept.get('rerun', 0)} reruns were kept and {kept.get('original', 0)} originals "
                  "were kept because the rerun checked out worse (details in `disagreement_scored.md`).", "",
                  f"The judge is not fully repeatable: of the {len(jf)} originals it failed in the main pass, "
                  f"{again} got a fail again when re-judged for the rerun comparison. That is why a rerun is kept "
                  "only when the evaluator checks, the validator and the judge together rank it at least as well, "
                  "and why judge verdicts are a signal here, not ground truth.", ""]
        if xcheck:
            L += ["### Cross-provider agreement check", "",
                  f"Before the switch to a single judge, Groq `{XCHECK_MODEL}` judged {xcheck['n']} of these same "
                  "case payloads (its free daily token quota ran out after that). It is used only as an agreement "
                  "check, never for decisions.", "",
                  f"- Verdict agreement: **{xcheck['agree']}/{xcheck['n']} ({xcheck['agree'] / xcheck['n']:.0%})**",
                  f"- Both judges say fail: {xcheck['fail_agree']}",
                  "- Main judge / gpt-oss-120b: " + ", ".join(f"{k} {v}" for k, v in sorted(xcheck['matrix'].items())), ""]
    L += ["## Per-case verdicts", "",
          "One verdict per scored `case_id`. Steps = tools the agent called and number of LLM turns.", "",
          "| case_id | Verdict | Allocation | Unallocated | Evidence | Reasoning | Decision | Judge | Steps |",
          "|---|---|---|---:|---|---|---|---|---|"]

    def cell(items):
        if not items:
            return "ok"
        return "; ".join(f"{l}: {m}" for l, m in items)[:220].replace("|", "/")
    for cid in reqs:
        r = reviews.get(cid)
        if not r:
            L.append(f"| {cid} | FAIL | missing row | | | | | | |")
            continue
        alloc = ", ".join(f"{a}@{s} ${v:g}" for a, s, v in r["allocations"]) or "none"
        j = judged.get(cid)
        jtxt = (f"{j.get('verdict')}: {str(j.get('summary', ''))[:80]}" if isinstance(j, dict) and "verdict" in j else "")
        L.append(f"| {cid} | {r['verdict']} | {alloc} | {r['unallocated']} | {cell(r['checks']['evidence'])} | "
                 f"{cell(r['checks']['reasoning'])} | {cell(r['checks']['decision'])} | {jtxt.replace('|', '/')} | {r['steps'][:120]} |")
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    (EVAL_DIR / "evaluation.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (EVAL_DIR / "evaluation_results.json").write_text(json.dumps({"reviews": reviews, "judge": judged}, indent=1, default=str), encoding="utf-8")

    judge_recs = [json.loads(l) for l in open(JUDGE_USAGE, encoding="utf-8")] if JUDGE_USAGE.exists() else []
    sup = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (tdir / "superseded").glob("case_*.json")}
    usage = usage_report(len(reqs), traces, export_preprocess_usage(), judge_recs, sup)
    (EVAL_DIR / "usage_report.md").write_text(usage + "\n", encoding="utf-8")
    print(f"verdicts: {dict(vc)}; wrote {EVAL_DIR / 'evaluation.md'} and usage_report.md")


if __name__ == "__main__":
    main()
