"""LLM-versus-deterministic disagreement report.

For every case trace it compares the deterministic draft (run_allocator with no constraints) with
the plan the LLM agent finally committed to, lists the constraints the LLM added, the constraints
the verifier dropped as ungrounded, and repair turns. When worked answers exist (sample run) it
also says which side matched them.

    python code/evaluation/disagreement.py --traces code/traces/sample --expected dataset/sample_output.csv
    python code/evaluation/disagreement.py --traces code/traces/scored
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent.parent
REPO = CODE_DIR.parent
DEFAULT_CONS = {"excluded_scopes": [], "excluded_ads": [], "excluded_pairs": [], "allowed_scopes": None,
                "allowed_ads": None, "min_outcomes": None, "shared_caps": [], "scope_cap_overrides": {},
                "ad_cap_overrides": {}, "unit_values": {}, "budget_override": None, "blocks": [],
                "max_blocks": 1, "require_positive_net": True}


def _key_draft(plan: dict) -> tuple:
    return tuple(sorted((a["ad_id"], a["scope_id"], round(float(a["allocation_usd"]), 2))
                        for a in plan.get("allocations", [])))


def _key_out(allocs) -> tuple:
    if isinstance(allocs, str):
        allocs = json.loads(allocs or "[]")
    return tuple(sorted((a["ad_variant_id"], a["scope"]["scope_id"], round(float(a["allocation_usd"]), 2))
                        for a in allocs or []))


def _fmt(key: tuple) -> str:
    return ", ".join(f"{a}@{s} ${v:g}" for a, s, v in key) or "nothing funded"


_CACHE: dict = {}


def rule_reasons(t: dict, added: dict) -> list[str]:
    """One line per rule the deterministic draft cannot see, from the constraints the LLM applied
    (each was verified against the request / records before it could change the plan)."""
    comp = {}
    if added.get("excluded_pairs"):
        # the cached VLM compliance verdicts the agent saw (deterministic from annotations + records)
        import sys
        sys.path.insert(0, str(CODE_DIR))
        from agent.data import DataStore
        from agent.metrics import RequestSpec
        from agent.tools import CaseTools
        if "ds" not in _CACHE:
            _CACHE["ds"] = DataStore()
            _CACHE["req"] = {r["case_id"]: r for r in _CACHE["ds"].load_requests("marketing_requests.csv")}
            _CACHE["req"].update({r["case_id"]: r for r in _CACHE["ds"].load_requests("sample_marketing_requests.csv")})
        row = _CACHE["req"].get(t["case_id"])
        if row:
            for x in CaseTools(_CACHE["ds"], RequestSpec.from_row(row)).creative_compliance(by="report"):
                comp[f"{x.get('ad_id')}@{x.get('scope_id')}"] = x
    out = []
    for pair in added.get("excluded_pairs") or []:
        x = comp.get(pair)
        if not x:
            m = re.search(r"[^.?!]*\b(?:requires?|required|approval|approved|signed)\b[^.?!]*[.?!]", t.get("question") or "")
            src = f"stated in the request: \"{m.group(0).strip()[:140]}\"" if m else "from an approval record"
            out.append(f"creative requirement {src}; the agent judged {pair.replace('@', ' in ')} non-compliant from the "
                       f"cached media notes of the served creative")
            continue
        req = re.sub(r"\s+", " ", x.get("requirement") or "").strip()
        ev = re.sub(r"\s+", " ", x.get("evidence") or "").strip()
        sents = [z for z in re.split(r"(?<=[.!?])\s+", ev) if z and not z.lower().startswith(("the placement note", "the note"))]
        finding = (x.get("reference") or "") if x.get("reference") else (sents[-1] if sents else "")
        out.append(f"creative compliance: {pair.replace('@', ' in ')} fails the signed placement requirement"
                   + (f" \"{req[:110]}{'...' if len(req) > 110 else ''}\"" if req else "")
                   + (f"; VLM on the served creative{' (played ' + x['played_window'] + ')' if x.get('played_window') else ''}: "
                      f"{finding[:150]}" if finding else ""))
    for b in added.get("blocks") or []:
        out.append(f"indivisible block: {b.get('ad_id')} in {b.get('scope_id')} can only be booked as a full block at "
                   f"${b.get('price_usd'):g}" + (f" (contribution ${b['unit_value_usd']:g}/outcome)"
                                                if b.get("unit_value_usd") is not None else ""))
    for c in added.get("shared_caps") or []:
        out.append(f"shared cap: {', '.join(c.get('ad_ids') or [])} share one ${c.get('cap_usd'):g} cap in force at as_of")
    if added.get("unit_values"):
        out.append("signed contribution terms: net value uses the stated per-outcome contribution "
                   + ", ".join(f"{k} ${v:g}" for k, v in added["unit_values"].items()))
    for k, label in (("allowed_scopes", "only the approved placements may be booked"),
                     ("allowed_ads", "only the approved creatives may run"),
                     ("excluded_scopes", "placements excluded by the request"),
                     ("excluded_ads", "ads excluded by the request or a record")):
        if added.get(k):
            out.append(f"{label}: {', '.join(added[k])}")
    if added.get("min_outcomes") is not None:
        out.append(f"minimum-outcome gate: at least {added['min_outcomes']} confirmed outcomes required")
    for k, label in (("scope_cap_overrides", "scope cap stated in the request/record"),
                     ("ad_cap_overrides", "ad limit stated in the request/record")):
        for key, v in (added.get(k) or {}).items():
            out.append(f"{label}: {key} ${v:g}")
    if added.get("budget_override") is not None:
        out.append(f"budget stated in the request: ${added['budget_override']:g}")
    if added.get("max_blocks") not in (None, 1):
        out.append(f"up to {added['max_blocks']} blocks may be booked")
    if added.get("require_positive_net") is False:
        out.append("request accepts a non-positive net value")
    return out or ["no added constraint: difference comes from the allocator re-run on the agent's final constraints"]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--traces", default=str(CODE_DIR / "traces" / "scored"))
    ap.add_argument("--expected", help="CSV with worked answers (sample_output.csv)")
    ap.add_argument("--out", help="markdown path (default evaluation/disagreement_<run>.md)")
    args = ap.parse_args(argv)
    tdir = Path(args.traces)
    expected = {}
    if args.expected:
        expected = {r["case_id"]: r for r in csv.DictReader(open(args.expected, encoding="utf-8"))}

    rows, stats = [], Counter()
    _traces: dict[str, dict] = {}
    for f in sorted(tdir.glob("case_*.json"), key=lambda p: int(p.stem.split("_")[1])):
        t = json.loads(f.read_text(encoding="utf-8"))
        cid = t["case_id"]
        _traces[cid] = t
        draft, final = _key_draft(t["draft_plan"]), _key_out(t["final_plan"]["allocations"])
        d_un = round(float(t["draft_plan"]["unallocated_budget_usd"]), 2)
        f_un = round(float(t["final_plan"]["unallocated_budget_usd"]), 2)
        changed = (draft, d_un) != (final, f_un)
        added = {k: v for k, v in (t.get("final_constraints") or {}).items() if DEFAULT_CONS.get(k, None) != v}
        dropped = t.get("dropped_constraints") or []
        llm = t.get("status") == "llm"
        stats["cases"] += 1
        stats["llm" if llm else "no_llm"] += 1
        stats["changed" if changed else "agreed"] += 1
        stats["with_dropped_constraints"] += bool(dropped)
        stats["with_repair_turn"] += bool(t.get("repair_request"))
        verdict = ""
        if cid in expected:
            exp = (_key_out(expected[cid]["allocations_json"]), round(float(expected[cid]["unallocated_budget_usd"]), 2))
            dm, fm = (draft, d_un) == exp, (final, f_un) == exp
            stats["draft_matches_expected"] += dm
            stats["final_matches_expected"] += fm
            verdict = {(True, True): "both match", (False, True): "LLM fixed the draft",
                       (True, False): "LLM broke the draft", (False, False): "neither matches"}[(dm, fm)]
            stats[verdict] += 1
        if changed or dropped or verdict in ("LLM broke the draft", "neither matches"):
            rows.append((cid, t.get("model_route"), draft, d_un, final, f_un, added, dropped, verdict,
                         t.get("repair_request")))

    run = tdir.name
    out = Path(args.out) if args.out else CODE_DIR / "evaluation" / f"disagreement_{run}.md"
    L = [f"# LLM vs deterministic disagreement report ({run} run)", "",
         "The deterministic draft is `run_allocator({})` on the case evidence. The final plan is the one the "
         "LLM committed to: its constraints, re-run through the same allocator after the verifier dropped any "
         "number or id not stated in the request/records.", "",
         "| metric | count |", "|---|---|"]
    for k in ("cases", "llm", "no_llm", "agreed", "changed", "with_dropped_constraints", "with_repair_turn",
              "draft_matches_expected", "final_matches_expected", "both match", "LLM fixed the draft",
              "LLM broke the draft", "neither matches"):
        if k in stats or k in ("cases", "agreed", "changed"):
            L.append(f"| {k} | {stats.get(k, 0)} |")
    L += ["", "## Cases where the LLM changed the plan (or the verifier dropped something)", ""]
    if not rows:
        L.append("None.")
    for cid, route, draft, d_un, final, f_un, added, dropped, verdict, repair in rows:
        L += [f"### {cid} ({route}){' - ' + verdict if verdict else ''}",
              f"- draft: {_fmt(draft)}; unallocated ${d_un:g}",
              f"- final: {_fmt(final)}; unallocated ${f_un:g}",
              f"- constraints added by the LLM: `{json.dumps(added, ensure_ascii=False)}`" if added else
              "- constraints added by the LLM: none"]
        if final != draft or f_un != d_un:
            L += [f"- **why the draft differs (rule it cannot see):** {r}" for r in rule_reasons(_traces[cid], added)]
        if dropped:
            L.append(f"- dropped by the verifier (ungrounded): {'; '.join(dropped)[:400]}")
        if repair:
            L.append(f"- repair turn requested: {'; '.join(repair)[:300]}")
        L.append("")
    ro = tdir / "_rerun_outcomes.json"
    if ro.exists():
        outs = json.loads(ro.read_text(encoding="utf-8"))
        kept = Counter(v["kept"].split(" ")[0] for v in outs.values())
        L += ["## Strong-model reruns of flagged cases", "",
              "Cases flagged by the evaluator, the judge (fail or unanswered asks), the validator (repair turn) "
              "or this report (luna-run draft disagreements) were re-run on gpt-6.1-terra with the specific "
              "findings in the prompt. Both attempts are judged by the same judge (gpt-5.6-luna), and a rerun "
              "replaces the original only if it ranks at least as well on, in order: evaluator verdict, validator "
              "errors, judge verdict, unanswered asks, evaluator findings, validator warnings. Agreement with the "
              "deterministic draft is not scored. Rank vectors are shown in that order (lower is better).", "",
              f"Kept: {dict(kept)}", "", "| case_id | flagged for | original | rerun | kept |", "|---|---|---|---|---|"]
        for cid, v in sorted(outs.items(), key=lambda kv: int(kv[0].split("_")[1])):
            rr = v.get("rerun") or {}
            L.append(f"| {cid} | {'; '.join(v['notes'])[:140].replace('|', '/')} | {v['original']['verdict']} "
                     f"{v['original']['rank']} | {rr.get('verdict', '-')} {rr.get('rank', '')} | {v['kept']} |")
        L.append("")
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(json.dumps(dict(stats), indent=1))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
