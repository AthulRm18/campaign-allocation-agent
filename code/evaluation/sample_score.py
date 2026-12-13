"""Field-level comparison of predicted plans against the worked sample plans."""
from __future__ import annotations

import csv
import json
from pathlib import Path


def _load(path: Path) -> dict[str, dict]:
    return {r["case_id"]: r for r in csv.DictReader(open(path, encoding="utf-8"))}


def _alloc_set(cell: str):
    return sorted((a["ad_variant_id"], a["scope"]["scope_id"], round(float(a["allocation_usd"]), 2))
                  for a in json.loads(cell))


def _metric_map(cell: str):
    out = {}
    for m in json.loads(cell):
        if "ad_variant_id" not in m:
            continue
        key = (m["ad_variant_id"], m["scope"]["scope_id"])
        p, s = m.get("primary") or {}, m.get("secondary") or {}
        out[key] = (p.get("value"), p.get("status"), s.get("value"), s.get("status"), s.get("meets_limit"))
    return out


def _close(a, b):
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    try:
        return abs(float(a) - float(b)) <= 0.011
    except (TypeError, ValueError):
        return a == b


def score(pred_path: Path, exp_path: Path) -> dict:
    pred, exp = _load(pred_path), _load(exp_path)
    per_case, agg = {}, {"alloc_exact": 0, "unalloc_exact": 0, "metric_pairs": 0, "metric_pairs_ok": 0,
                         "evidence_recall_sum": 0.0, "cmp_status_ok": 0, "creative_presence_ok": 0, "n": 0}
    for cid, e in exp.items():
        p = pred.get(cid)
        if p is None:
            per_case[cid] = {"missing": True}
            continue
        agg["n"] += 1
        a_ok = _alloc_set(p["allocations_json"]) == _alloc_set(e["allocations_json"])
        u_ok = _close(p["unallocated_budget_usd"], e["unallocated_budget_usd"])
        pm, em = _metric_map(p["decision_metrics_json"]), _metric_map(e["decision_metrics_json"])
        ok_pairs = sum(1 for k, v in em.items() if k in pm and all(_close(x, y) for x, y in zip(pm[k], v)))
        e_ids = {r["source_id"] for r in json.loads(e["evidence_refs_json"])}
        p_ids = {r["source_id"] for r in json.loads(p["evidence_refs_json"])}
        recall = len(e_ids & p_ids) / len(e_ids) if e_ids else 1.0
        e_cmp = sorted(c.get("status") for c in json.loads(e["comparisons_json"]))
        p_cmp = sorted(c.get("status") for c in json.loads(p["comparisons_json"]))
        e_cr, p_cr = len(json.loads(e["creative_recommendations_json"])) > 0, len(json.loads(p["creative_recommendations_json"])) > 0
        agg["alloc_exact"] += a_ok
        agg["unalloc_exact"] += u_ok
        agg["metric_pairs"] += len(em)
        agg["metric_pairs_ok"] += ok_pairs
        agg["evidence_recall_sum"] += recall
        agg["cmp_status_ok"] += e_cmp == p_cmp
        agg["creative_presence_ok"] += e_cr == p_cr
        per_case[cid] = {"alloc_ok": a_ok, "unalloc_ok": u_ok, "metrics_ok": f"{ok_pairs}/{len(em)}",
                         "evidence_recall": round(recall, 2), "missing_refs": sorted(e_ids - p_ids)[:8],
                         "cmp_expected": e_cmp, "cmp_pred": p_cmp, "creative_expected": e_cr, "creative_pred": p_cr}
    n = max(agg["n"], 1)
    summary = {
        "cases": agg["n"],
        "allocation_exact_match": f"{agg['alloc_exact']}/{agg['n']}",
        "unallocated_exact_match": f"{agg['unalloc_exact']}/{agg['n']}",
        "decision_metric_pairs_match": f"{agg['metric_pairs_ok']}/{agg['metric_pairs']}",
        "mean_evidence_recall": round(agg["evidence_recall_sum"] / n, 3),
        "comparison_status_match": f"{agg['cmp_status_ok']}/{agg['n']}",
        "creative_presence_match": f"{agg['creative_presence_ok']}/{agg['n']}",
    }
    return {"summary": summary, "per_case": per_case}


if __name__ == "__main__":
    import sys
    root = Path(__file__).resolve().parents[2]
    pred = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "code" / "cache" / "sample_output_pred.csv"
    res = score(pred, root / "dataset" / "sample_output.csv")
    print(json.dumps(res["summary"], indent=1))
    if "-v" in sys.argv:
        for cid, v in res["per_case"].items():
            print(cid, v)
