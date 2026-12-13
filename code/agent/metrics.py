"""Deterministic evidence + metric computation for one request.

Rules (derived from the problem statement and verified against the worked samples):
* Only records with ``reported_on <= as_of`` are visible. For each delivery/event the
  latest visible snapshot wins.
* A snapshot with ``settles_on`` set and a null count is *pending*.
* Deliveries of the same ad in the same scope are pooled (sum spend, outcomes,
  numerators, denominators).
* cost_per_outcome = spend / qualifying outcomes (unavailable when outcomes == 0).
* net_value = outcomes * (unit value - incentive) - spend.
* max_confirmed_outcomes reports the outcome count; ranking uses outcomes per dollar.
* secondary rate = numerator / denominator * 100; compared with operator/limit.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import Any

from .data import DataStore


def _f(x):
    if x is None or x == "":
        return None
    try:
        return float(x)
    except ValueError:
        return None


def r2(x):
    return None if x is None else round(float(x) + 0.0, 2)


@dataclass
class RequestSpec:
    case_id: str
    campaign_id: str
    question: str
    as_of: str
    decision_deadline: str
    budget_usd: float
    objective: str
    success_event: str
    outcome_value_usd: float | None
    incentive_cost_usd: float | None
    secondary_metric: str
    secondary_operator: str
    secondary_limit_pct: float

    @classmethod
    def from_row(cls, r: dict) -> "RequestSpec":
        return cls(
            case_id=r["case_id"], campaign_id=r["campaign_id"], question=r["question"],
            as_of=r["as_of"], decision_deadline=r["decision_deadline"],
            budget_usd=_f(r["budget_usd"]) or 0.0, objective=r["objective"],
            success_event=r["success_event"], outcome_value_usd=_f(r["outcome_value_usd"]),
            incentive_cost_usd=_f(r["incentive_cost_usd"]),
            secondary_metric=r["secondary_metric"], secondary_operator=r["secondary_operator"] or "<=",
            secondary_limit_pct=_f(r["secondary_limit_pct"]) or 0.0,
        )


_NON_AUTHORITATIVE = re.compile(
    r"operational dashboard|dashboard placeholder|planning deck|provisional browser|includes repeated|"
    r"rolling 14-day|not the signed", re.I)


def is_authoritative(report: dict) -> bool:
    """Default (deterministic) check; LLM annotations in annotations.py can override it."""
    from . import annotations
    md = report.get("measurement_definition")
    if not md:
        return True
    if report.get("count") is None and report.get("settles_on"):
        return True  # a pending snapshot is a status, not a definition problem: it must stay visible
    ann = annotations.measurement_label(md)
    if ann is not None:
        return bool(ann.get("authoritative", True))
    return not _NON_AUTHORITATIVE.search(md)


def latest_visible(reports: list[dict], as_of: str) -> dict | None:
    vis = [r for r in reports if r["reported_on"] <= as_of and is_authoritative(r)]
    if not vis:
        return None
    return max(vis, key=lambda r: (r["reported_on"], r.get("report_id", "")))


def future_reports(reports: list[dict], as_of: str) -> list[dict]:
    return [r for r in reports if r["reported_on"] > as_of]


@dataclass
class AdScopeMetrics:
    ad_id: str
    scope_id: str
    delivery_ids: list[str]
    spend_usd: float
    impressions: int
    clicks: int
    outcomes: int | None
    outcome_status: str            # confirmed | pending | unavailable
    outcome_report_ids: list[str]
    funnel: dict[str, Any]         # event -> count (visible)
    sec_numerator: int | None
    sec_denominator: int | None
    sec_status: str                # confirmed | pending | unavailable
    sec_value_pct: float | None
    sec_meets_limit: bool | None
    sec_report_ids: list[str]
    sec_window_days: int | None
    sec_pending_settles_on: str | None
    primary_name: str
    primary_value: float | None
    primary_unit: str
    rank_score: float | None       # higher is better
    unit_value_usd: float | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def compare(value: float, op: str, limit: float) -> bool:
    v, l = round(value, 6), round(limit, 6)
    if op == "<=":
        return v <= l
    if op == ">=":
        return v >= l
    if op == "<":
        return v < l
    if op == ">":
        return v > l
    raise ValueError(op)


def compute_ad_scope(ds: DataStore, req: RequestSpec, scope_id: str, ad_id: str,
                     deliveries: list[dict], unit_value: float | None = None) -> AdScopeMetrics:
    as_of = req.as_of
    spend = sum(d["spend_usd"] for d in deliveries)
    imps = sum(d["impressions"] for d in deliveries)
    clicks = sum(d["clicks"] for d in deliveries)
    outcomes, o_status, o_ids, funnel, notes = 0, "confirmed", [], {}, []
    n_num, n_den, s_status, s_ids, s_window, s_settle = 0, 0, "confirmed", [], None, None
    for d in deliveries:
        reps = ds.outcomes_by_delivery.get(d["delivery_id"], [])
        prim = latest_visible([r for r in reps if r["event"] == req.success_event], as_of)
        if prim is None:
            o_status = "unavailable"
        else:
            o_ids.append(prim["report_id"])
            if prim["count"] is None:
                o_status = "pending" if o_status != "unavailable" else o_status
            elif outcomes is not None:
                outcomes += prim["count"]
        for ev in {r["event"] for r in reps if r["event"] != req.success_event}:
            fr = latest_visible([r for r in reps if r["event"] == ev], as_of)
            if fr is not None and fr["count"] is not None:
                funnel[ev] = funnel.get(ev, 0) + fr["count"]
        sreps = [r for r in ds.secondary_by_delivery.get(d["delivery_id"], []) if r["metric"] == req.secondary_metric]
        sec = latest_visible(sreps, as_of)
        if sec is None:
            s_status = "unavailable"
        else:
            s_ids.append(sec["report_id"])
            s_window = sec["window_days"]
            if sec["numerator"] is None:
                if s_status != "unavailable":
                    s_status = "pending"
                s_settle = sec["settles_on"]
            else:
                n_num += sec["numerator"]
                n_den += sec["denominator"] or 0
    if o_status != "confirmed":
        outcomes_v = None if o_status != "confirmed" and outcomes == 0 else outcomes
    else:
        outcomes_v = outcomes
    sec_val = None
    meets = None
    if s_status == "confirmed":
        if n_den > 0:
            sec_val = n_num / n_den * 100
            meets = compare(sec_val, req.secondary_operator, req.secondary_limit_pct)
        else:
            s_status = "unavailable"

    # primary metric
    pname, unit = req.objective, "USD"
    pval, score = None, None
    if req.objective == "net_value":
        v = unit_value if unit_value is not None else req.outcome_value_usd
        inc = req.incentive_cost_usd or 0.0
        if o_status == "confirmed" and v is not None:
            pval = outcomes * (v - inc) - spend
            score = pval / spend if spend else None
    elif req.objective == "max_confirmed_outcomes":
        unit = "count"
        if o_status == "confirmed":
            pval = outcomes
            score = outcomes / spend if spend else None
    else:  # cost_per_outcome (default)
        pname = "cost_per_outcome"
        if o_status == "confirmed" and outcomes > 0:
            pval = spend / outcomes
            score = -pval
        elif o_status == "confirmed" and outcomes == 0:
            notes.append("zero qualifying outcomes: cost per outcome undefined")
    return AdScopeMetrics(
        ad_id=ad_id, scope_id=scope_id, delivery_ids=[d["delivery_id"] for d in deliveries],
        spend_usd=spend, impressions=imps, clicks=clicks,
        outcomes=outcomes_v if o_status == "confirmed" else None, outcome_status=o_status,
        outcome_report_ids=o_ids, funnel=funnel,
        sec_numerator=n_num if s_status == "confirmed" else None,
        sec_denominator=n_den if s_status in ("confirmed", "pending") else None,
        sec_status=s_status, sec_value_pct=sec_val, sec_meets_limit=meets, sec_report_ids=s_ids,
        sec_window_days=s_window, sec_pending_settles_on=s_settle,
        primary_name=pname, primary_value=pval, primary_unit=unit, rank_score=score,
        unit_value_usd=unit_value if unit_value is not None else req.outcome_value_usd, notes=notes,
    )


def case_metrics(ds: DataStore, req: RequestSpec, unit_values: dict[str, float] | None = None,
                 include_ineligible: bool = True) -> list[AdScopeMetrics]:
    """Metrics for every (campaign ad, scope) pair with visible deliveries in this case."""
    out = []
    for s in sorted(ds.scopes_by_case.get(req.case_id, []), key=lambda s: s["scope_id"]):
        if not include_ineligible and not s["eligible"]:
            continue
        by_ad: dict[str, list[dict]] = {}
        for d in ds.deliveries_by_scope.get(s["scope_id"], []):
            if d["delivery_date"] > req.as_of:
                continue
            by_ad.setdefault(d["ad_id"], []).append(d)
        for ad_id, dls in by_ad.items():
            uv = (unit_values or {}).get(ad_id)
            out.append(compute_ad_scope(ds, req, s["scope_id"], ad_id, dls, uv))
    return out


def visible_ad_limits(ds: DataStore, req: RequestSpec, scope_id: str) -> dict[str, dict]:
    """Latest ad-specific limit per ad in a scope that is effective and reported by as_of."""
    best: dict[str, dict] = {}
    for lim in ds.limits_by_scope.get(scope_id, []):
        if lim["reported_on"] > req.as_of or lim["effective_on"] > req.as_of:
            continue
        cur = best.get(lim["ad_id"])
        if cur is None or (lim["effective_on"], lim["reported_on"], lim["limit_id"]) > (
                cur["effective_on"], cur["reported_on"], cur["limit_id"]):
            best[lim["ad_id"]] = lim
    return best
