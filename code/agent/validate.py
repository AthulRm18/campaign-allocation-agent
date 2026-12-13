"""Deterministic plan validation (used by the agent's self-check and by the evaluator).

Each check returns {"check", "level": error|warn, "detail"}; an empty list means clean.
"""
from __future__ import annotations

import json

from .data import DataStore
from .metrics import RequestSpec, case_metrics, visible_ad_limits

REQUIRED_JSON = ["allocations_json", "decision_metrics_json", "creative_recommendations_json",
                 "comparisons_json", "evidence_refs_json"]


def _load(v):
    return json.loads(v) if isinstance(v, str) else v


def validate_row(ds: DataStore, req: RequestSpec, row: dict, tools=None) -> list[dict]:
    issues: list[dict] = []

    def add(check, level, detail):
        issues.append({"check": check, "level": level, "detail": detail})

    # ---- schema
    for c in REQUIRED_JSON:
        try:
            v = _load(row[c])
        except Exception as e:  # noqa: BLE001
            add("schema", "error", f"{c} is not valid JSON: {e}")
            continue
        if not isinstance(v, list) or any(not isinstance(x, dict) for x in v):
            add("schema", "error", f"{c} must be an array of objects")
    try:
        allocs = _load(row["allocations_json"])
        unalloc = float(row["unallocated_budget_usd"])
    except Exception:  # noqa: BLE001
        return issues

    # ---- budget reconciliation
    total = sum(float(a["allocation_usd"]) for a in allocs)
    if abs(total + unalloc - req.budget_usd) > 0.011:
        add("budget", "error", f"allocations {total} + unallocated {unalloc} != budget {req.budget_usd}")
    if total > req.budget_usd + 0.011:
        add("budget", "error", "allocations exceed budget")
    if any(float(a["allocation_usd"]) <= 0 for a in allocs):
        add("budget", "error", "non-positive allocation")

    # ---- eligibility, caps, secondary limit
    scopes = {s["scope_id"]: s for s in ds.scopes_by_case.get(req.case_id, [])}
    metrics = {(m.ad_id, m.scope_id): m for m in (tools.metrics() if tools else case_metrics(ds, req))}
    per_scope: dict[str, float] = {}
    for a in allocs:
        ad, sid, amt = a["ad_variant_id"], a["scope"]["scope_id"], float(a["allocation_usd"])
        per_scope[sid] = per_scope.get(sid, 0) + amt
        s = scopes.get(sid)
        if s is None:
            add("eligibility", "error", f"{sid} is not a scope of {req.case_id}")
            continue
        if not s["eligible"]:
            add("eligibility", "error", f"{sid} is not eligible")
        adrec = ds.ads.get(ad)
        if not adrec or adrec["ad_source"] != "campaign" or adrec["campaign_id"] != req.campaign_id:
            add("eligibility", "error", f"{ad} is not a fundable campaign ad for {req.campaign_id}")
        m = metrics.get((ad, sid))
        if m is None:
            add("evidence", "error", f"no delivery evidence for {ad} in {sid} at cutoff")
            continue
        if m.sec_meets_limit is not True:
            add("secondary_limit", "error",
                f"{ad}@{sid} secondary {m.sec_status} {m.sec_value_pct} does not meet {req.secondary_operator}{req.secondary_limit_pct}")
        if m.outcome_status != "confirmed":
            add("evidence", "error", f"{ad}@{sid} primary outcome {m.outcome_status}")
        lim = visible_ad_limits(ds, req, sid).get(ad)
        if lim and lim["max_spend_usd"] is not None and amt > lim["max_spend_usd"] + 0.011:
            reason = (lim["reason"] or "").lower()
            if "indivisible" not in reason and "full" not in reason:
                add("caps", "error", f"{ad}@{sid} ${amt} exceeds ad limit {lim['limit_id']} ${lim['max_spend_usd']}")
    for sid, amt in per_scope.items():
        cap = scopes.get(sid, {}).get("max_spend_usd")
        if cap is not None and amt > cap + 0.011:
            add("caps", "error", f"{sid} total ${amt} exceeds scope cap ${cap}")

    # ---- decision metrics sanity
    try:
        for dm in _load(row["decision_metrics_json"]):
            sec = dm.get("secondary") or {}
            if sec.get("status") == "pending" and sec.get("meets_limit") is not None:
                add("metrics", "error", f"{dm.get('ad_variant_id')} pending secondary must have meets_limit null")
            if sec.get("status") == "confirmed" and sec.get("value") is None:
                add("metrics", "warn", f"{dm.get('ad_variant_id')} confirmed secondary without value")
    except Exception:  # noqa: BLE001
        pass

    # ---- comparisons
    try:
        for c in _load(row["comparisons_json"]):
            for k in ("status", "arms", "varied", "held_fixed"):
                if k not in c:
                    add("comparisons", "error", f"comparison missing {k}")
            if c.get("status") == "proposed" and not c.get("decision_rule"):
                add("comparisons", "warn", "proposed comparison without decision_rule")
            if c.get("status") == "analyzed" and not c.get("finding"):
                add("comparisons", "warn", "analyzed comparison without finding")
    except Exception:  # noqa: BLE001
        pass

    # ---- citations must exist and be visible by as_of
    try:
        from .writer import known_ids, visible_id
        if tools is not None:
            ids = known_ids(tools)
            for r in _load(row["evidence_refs_json"]):
                sid = r.get("source_id")
                if sid not in ids:
                    add("citations", "error", f"unknown source_id {sid}")
                elif not visible_id(tools, sid):
                    add("citations", "error", f"{sid} was published after the cutoff")
    except Exception:  # noqa: BLE001
        pass
    if not str(row.get("rationale") or "").strip():
        add("rationale", "error", "empty rationale")
    return issues
