"""Pick the scored cases to re-run on the strong model, by rule, from the evaluator's results and
the agent traces (no hand-picking). A case is flagged when:

  1. the judge's verdict is "fail" or the evaluator raised a warn/error check (priority 1),
  2. it needed a validator repair (a repair turn was requested, or validation errors remain), or
  3. the LLM's final plan disagrees with the deterministic draft AND the case ran on the default
     model (a strong-model second opinion; terra-on-terra reruns are skipped).
Disagreeing with the draft is not a failure by itself and never counts as an evaluator issue.

Each flagged case carries the findings as review notes, which main.py --rerun feeds back to the
model. Cases are prioritised in that order and capped by --max-usd at a per-case estimate.
Cases that were already re-run are never flagged again.

    python code/evaluation/select_reruns.py [--max-usd 1.6] [--per-case-usd 0.0133]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent.parent
EVAL_DIR = CODE_DIR / "evaluation"


def _alloc_key_draft(plan: dict) -> tuple:
    return (tuple(sorted((a["ad_id"], a["scope_id"], round(float(a["allocation_usd"]), 2))
                         for a in plan.get("allocations", []))), round(float(plan.get("unallocated_budget_usd", 0)), 2))


def _alloc_key_final(plan: dict) -> tuple:
    allocs = plan.get("allocations") or []
    if isinstance(allocs, str):
        allocs = json.loads(allocs)
    return (tuple(sorted((a["ad_variant_id"], a["scope"]["scope_id"], round(float(a["allocation_usd"]), 2))
                         for a in allocs)), round(float(plan.get("unallocated_budget_usd", 0)), 2))


def select(traces_dir: Path, results_path: Path, max_usd: float, per_case: float) -> dict[str, list[str]]:
    res = json.loads(results_path.read_text(encoding="utf-8"))
    reviews, judge = res.get("reviews", {}), res.get("judge", {}) or {}
    flagged: dict[str, tuple[int, list[str]]] = {}

    def add(cid, prio, note):
        p, notes = flagged.get(cid, (9, []))
        flagged[cid] = (min(p, prio), notes + [note])

    for f in traces_dir.glob("case_*.json"):
        cid = f.stem
        t = json.loads(f.read_text(encoding="utf-8"))
        if t.get("rerun_notes"):
            continue                                    # already re-run once
        rv = reviews.get(cid) or {}
        issues = [f"{lvl}: {m}" for items in rv.get("checks", {}).values() for lvl, m in items
                  if lvl in ("error", "warn") and "changed the draft allocation" not in m   # never an issue
                  and not m.startswith("judge: ")]                                        # noted with the judge below
        if issues:
            add(cid, 0, "evaluator " + "; ".join(issues[:3]))
        j = judge.get(cid)
        if isinstance(j, dict):
            unans = [str(x) for x in j.get("unanswered_sub_questions") or [] if str(x).strip()]
            if unans:
                add(cid, 0, "independent judge: these asks in the request are not answered in the plan - "
                            "answer each explicitly in the rationale: " + " | ".join(unans)[:500])
            if j.get("verdict") == "fail":
                issues = [f"{k}: {j[k].get('issue')}" for k in ("evidence", "reasoning", "decision")
                          if isinstance(j.get(k), dict) and j[k].get("issue") and j[k].get("score", 5) <= 3]
                add(cid, 0, "independent judge FAIL (" + str(j.get("summary", ""))[:200] + "): "
                            + "; ".join(issues)[:500])
        if t.get("repair_request"):
            add(cid, 1, "needed a repair turn: " + "; ".join(t["repair_request"])[:300])
        errs = [f"{v.get('check')}: {v.get('detail')}" for v in t.get("validation") or [] if v.get("level") == "error"]
        if errs:
            add(cid, 1, "validator errors: " + "; ".join(map(str, errs))[:300])
        # disagreement alone is not a failure: only luna-run cases get a strong-model second opinion
        if (t.get("status") == "llm" and t.get("model_route") != "strong_first"
                and _alloc_key_draft(t["draft_plan"]) != _alloc_key_final(t["final_plan"])):
            add(cid, 2, "the final plan differs from the deterministic draft (draft funds "
                        + (", ".join(f"{a}@{s} ${v:g}" for a, s, v in _alloc_key_draft(t["draft_plan"])[0]) or "nothing")
                        + "): confirm every added constraint is required by the request or a record")
    order = sorted(flagged, key=lambda c: (flagged[c][0], int(c.split("_")[1])))
    cap = int(max_usd // per_case) if per_case > 0 else len(order)
    return {c: flagged[c][1] for c in order[:cap]}, len(order)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--traces", default=str(CODE_DIR / "traces" / "scored"))
    ap.add_argument("--results", default=str(EVAL_DIR / "evaluation_results.json"))
    ap.add_argument("--out", default=str(EVAL_DIR / "rerun_cases.json"))
    ap.add_argument("--max-usd", type=float, default=1.6)
    ap.add_argument("--per-case-usd", type=float, default=0.0133,
                    help="estimated cost per rerun: strong-model attempt + judging it")
    args = ap.parse_args(argv)
    sel, n = select(Path(args.traces), Path(args.results), args.max_usd, args.per_case_usd)
    Path(args.out).write_text(json.dumps(sel, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"flagged {n} cases, selected {len(sel)} within ${args.max_usd:.2f} -> {args.out}")


if __name__ == "__main__":
    main()
