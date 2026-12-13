"""Deterministic budget allocator.

Greedy, verifiable fill:
1. Candidates = (campaign ad, eligible scope) pairs whose primary metric is confirmed and
   usable and whose secondary metric is confirmed and meets the client's limit.
2. Rank candidates by the objective's efficiency score (best first).
3. Give each candidate min(remaining budget, remaining scope cap, remaining ad limit,
   remaining shared cap). A scope's remaining room flows to its next-best passing ad.
4. unallocated = budget - sum(allocations).

The LLM agent may pass ``constraints`` it extracted from the request text (e.g. minimum
outcome counts, shared caps, excluded markets, unit values) – the allocator itself never
parses free text.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .data import DataStore
from .metrics import AdScopeMetrics, RequestSpec, visible_ad_limits


@dataclass
class Constraints:
    excluded_scopes: list[str] = field(default_factory=list)
    excluded_ads: list[str] = field(default_factory=list)
    excluded_pairs: list[str] = field(default_factory=list)  # "ad_id@scope_id" (e.g. creative fails that placement's sign-off)
    allowed_scopes: list[str] | None = None           # restrict to these scopes if given
    allowed_ads: list[str] | None = None              # e.g. placement approval requires a creative
    min_outcomes: int | None = None                   # "require at least N confirmed outcomes"
    shared_caps: list[dict] = field(default_factory=list)  # [{"ad_ids":[..], "scope_ids":[..]|None, "cap_usd":x}]
    scope_cap_overrides: dict[str, float] = field(default_factory=dict)
    ad_cap_overrides: dict[str, float] = field(default_factory=dict)  # "ad_id" or "ad_id@scope_id"
    unit_values: dict[str, float] = field(default_factory=dict)        # per-ad contribution for net_value
    budget_override: float | None = None
    # Indivisible bookings: choose at most `max_blocks` complete blocks at their signed price.
    blocks: list[dict] = field(default_factory=list)  # [{"ad_id","scope_id","price_usd","unit_value_usd"?}]
    max_blocks: int = 1
    require_positive_net: bool = True

    @classmethod
    def from_dict(cls, d: dict | None) -> "Constraints":
        d = dict(d or {})
        known = {k: d[k] for k in cls.__dataclass_fields__ if k in d and d[k] is not None}
        return cls(**known)


@dataclass
class Allocation:
    ad_id: str
    scope_id: str
    amount: float
    binding: str          # what stopped the fill: budget | scope_cap | ad_limit | shared_cap


@dataclass
class PlanResult:
    allocations: list[Allocation]
    unallocated: float
    budget: float
    candidates: list[AdScopeMetrics]
    rejected: list[tuple[AdScopeMetrics, str]]
    scope_room_after: dict[str, float]
    limits_used: dict[str, dict]
    log: list[str]


def _floor_money(x: float) -> float:
    x = round(x, 2)
    return float(int(x)) if abs(x - round(x)) < 1e-9 else x


def eligibility_reason(ds: DataStore, req: RequestSpec, m: AdScopeMetrics, c: Constraints,
                       limits: dict[str, dict], for_block: bool = False) -> str | None:
    """Return why a pair cannot be funded, or None if it is a valid candidate."""
    scope = ds.scopes[m.scope_id]
    ad = ds.ads.get(m.ad_id, {})
    if ad.get("ad_source") != "campaign":
        return "peer ad (benchmark only, not fundable)"
    if ad.get("campaign_id") and ad["campaign_id"] != req.campaign_id:
        return "ad belongs to another campaign"
    if not scope["eligible"]:
        return "scope not eligible"
    cap = c.scope_cap_overrides.get(m.scope_id, scope["max_spend_usd"])
    if cap is not None and cap <= 0:
        return "scope has no spend room ($0 cap)"
    if m.scope_id in c.excluded_scopes:
        return "scope excluded by request"
    if c.allowed_scopes is not None and m.scope_id not in c.allowed_scopes:
        return "scope outside the markets named in the request"
    if m.ad_id in c.excluded_ads:
        return "ad excluded by request"
    if f"{m.ad_id}@{m.scope_id}" in c.excluded_pairs:
        return "served creative does not satisfy this placement's signed requirement"
    if c.allowed_ads is not None and m.ad_id not in c.allowed_ads:
        return "ad not approved for this placement"
    lim = limits.get(m.ad_id)
    if lim is not None and lim["max_spend_usd"] is not None and lim["max_spend_usd"] <= 0:
        return f"ad-specific limit {lim['limit_id']} is $0"
    if lim is not None and lim["max_spend_usd"] is None and (lim["remaining_capacity"] or 0) <= 0:
        return f"ad-specific limit {lim['limit_id']} has no remaining capacity"
    if m.outcome_status != "confirmed":
        return f"primary outcome {m.outcome_status}"
    if for_block:
        if not m.outcomes:
            return "no settled qualifying outcomes to project from"
    elif m.rank_score is None:
        return "primary metric unavailable (no qualifying outcomes)"
    if not for_block and req.objective == "net_value" and (m.primary_value is None):
        return "net value unavailable (no unit value)"
    if c.min_outcomes is not None and (m.outcomes or 0) < c.min_outcomes:
        return f"only {m.outcomes} confirmed outcomes (< {c.min_outcomes} required)"
    if m.sec_status == "pending":
        return f"secondary metric pending (settles {m.sec_pending_settles_on})"
    if m.sec_status != "confirmed" or m.sec_meets_limit is None:
        return "secondary metric unavailable at cutoff"
    if not m.sec_meets_limit:
        return (f"secondary {m.sec_value_pct:.2f}% fails {req.secondary_operator} "
                f"{req.secondary_limit_pct:g}% limit")
    return None


def plan(ds: DataStore, req: RequestSpec, metrics: list[AdScopeMetrics],
         constraints: Constraints | dict | None = None) -> PlanResult:
    c = constraints if isinstance(constraints, Constraints) else Constraints.from_dict(constraints)
    if c.blocks:
        return plan_blocks(ds, req, metrics, c)
    budget = c.budget_override if c.budget_override is not None else req.budget_usd
    log: list[str] = []
    limits_by_scope = {s["scope_id"]: visible_ad_limits(ds, req, s["scope_id"])
                       for s in ds.scopes_by_case.get(req.case_id, [])}
    cands, rejected = [], []
    for m in metrics:
        why = eligibility_reason(ds, req, m, c, limits_by_scope.get(m.scope_id, {}))
        (rejected.append((m, why)) if why else cands.append(m))
    cands.sort(key=lambda m: (-m.rank_score, m.scope_id, m.ad_id))

    scope_room = {}
    for s in ds.scopes_by_case.get(req.case_id, []):
        cap = c.scope_cap_overrides.get(s["scope_id"], s["max_spend_usd"])
        # NULL cap on an eligible scope = no scope-level cap (ad limits / budget govern)
        scope_room[s["scope_id"]] = (float(cap) if cap is not None else 1e9) if s["eligible"] else 0.0
    shared_room = [dict(sc, room=float(sc["cap_usd"])) for sc in c.shared_caps]
    remaining = float(budget)
    allocs: list[Allocation] = []
    limits_used = {}
    for m in cands:
        if remaining <= 0:
            break
        room = scope_room.get(m.scope_id, 0.0)
        binds = {"budget": remaining, "scope_cap": room}
        lim = limits_by_scope.get(m.scope_id, {}).get(m.ad_id)
        override = c.ad_cap_overrides.get(f"{m.ad_id}@{m.scope_id}", c.ad_cap_overrides.get(m.ad_id))
        if override is not None:
            binds["ad_limit"] = float(override)
        elif lim is not None:
            limits_used[f"{m.ad_id}@{m.scope_id}"] = lim
            if lim["max_spend_usd"] is not None:
                binds["ad_limit"] = float(lim["max_spend_usd"])
            elif lim["remaining_capacity"] is not None and m.outcomes:
                # fulfilment capacity in units -> spend at the observed cost per outcome
                cpo = m.spend_usd / m.outcomes
                binds["ad_limit"] = math.floor(lim["remaining_capacity"] * cpo)
        for sc in shared_room:
            if m.ad_id in sc.get("ad_ids", []) and (not sc.get("scope_ids") or m.scope_id in sc["scope_ids"]):
                binds[f"shared_cap"] = min(binds.get("shared_cap", 1e18), sc["room"])
        amount = _floor_money(max(0.0, min(binds.values())))
        if amount <= 0:
            log.append(f"skip {m.ad_id}@{m.scope_id}: no room ({binds})")
            continue
        binding = min(binds, key=lambda k: binds[k])
        allocs.append(Allocation(m.ad_id, m.scope_id, amount, binding))
        remaining = round(remaining - amount, 2)
        scope_room[m.scope_id] = round(room - amount, 2)
        for sc in shared_room:
            if m.ad_id in sc.get("ad_ids", []) and (not sc.get("scope_ids") or m.scope_id in sc["scope_ids"]):
                sc["room"] = round(sc["room"] - amount, 2)
        log.append(f"fund {m.ad_id}@{m.scope_id} ${amount:g} (bound by {binding})")
    unalloc = _floor_money(round(budget - sum(a.amount for a in allocs), 2))
    return PlanResult(allocs, unalloc, float(budget), cands, rejected, scope_room, limits_used, log)


def block_projection(m: AdScopeMetrics, price: float, req: RequestSpec, unit_value: float | None) -> dict:
    """Project whole outcomes for a block: floor(price / historical spend * historical outcomes)."""
    proj = math.floor(price / m.spend_usd * m.outcomes + 1e-9) if m.spend_usd and m.outcomes is not None else None
    out = {"projected_outcomes": proj}
    if proj is not None:
        if req.objective == "net_value":
            v = unit_value if unit_value is not None else req.outcome_value_usd
            inc = req.incentive_cost_usd or 0.0
            if v is not None:
                out["projected_net_value_usd"] = round(proj * (v - inc) - price, 2)
                out["score"] = out["projected_net_value_usd"]
        elif req.objective == "max_confirmed_outcomes":
            out["score"] = proj
        else:
            out["projected_cost_per_outcome"] = round(price / proj, 2) if proj else None
            out["score"] = -(price / proj) if proj else None
    return out


def plan_blocks(ds: DataStore, req: RequestSpec, metrics: list[AdScopeMetrics], c: Constraints) -> PlanResult:
    budget = c.budget_override if c.budget_override is not None else req.budget_usd
    by_pair = {(m.ad_id, m.scope_id): m for m in metrics}
    limits_by_scope = {s["scope_id"]: visible_ad_limits(ds, req, s["scope_id"])
                       for s in ds.scopes_by_case.get(req.case_id, [])}
    log, cands, rejected = [], [], []
    for b in c.blocks:
        m = by_pair.get((b["ad_id"], b["scope_id"]))
        if m is None:
            log.append(f"block {b} has no matching delivery evidence")
            continue
        # a block's own signed price replaces the ad-limit check; keep every other rule
        lims = {k: v for k, v in limits_by_scope.get(m.scope_id, {}).items() if k != m.ad_id}
        why = eligibility_reason(ds, req, m, c, lims, for_block=True)
        price = float(b["price_usd"])
        if why is None and price > budget + 1e-9:
            why = f"block price ${price:g} exceeds budget ${budget:g}"
        uv = b.get("unit_value_usd", c.unit_values.get(m.ad_id))
        proj = block_projection(m, price, req, uv)
        if why is None and proj.get("score") is None:
            why = "projection unavailable"
        if why is None and req.objective == "net_value" and c.require_positive_net and proj["score"] <= 0:
            why = f"projected net value ${proj['score']:g} is not positive"
        log.append(f"block {m.ad_id}@{m.scope_id} ${price:g}: {proj}" + (f" REJECT: {why}" if why else ""))
        (rejected.append((m, why)) if why else cands.append((proj["score"], m, price)))
    cands.sort(key=lambda t: (-t[0], t[1].scope_id, t[1].ad_id))
    allocs, remaining = [], float(budget)
    for score, m, price in cands[: c.max_blocks]:
        if price <= remaining + 1e-9:
            allocs.append(Allocation(m.ad_id, m.scope_id, _floor_money(price), "block_price"))
            remaining = round(remaining - price, 2)
            log.append(f"book block {m.ad_id}@{m.scope_id} ${price:g}")
    unalloc = _floor_money(round(budget - sum(a.amount for a in allocs), 2))
    return PlanResult(allocs, unalloc, float(budget), [t[1] for t in cands], rejected, {}, {}, log)
