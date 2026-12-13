"""Agent tools: retrieval + calculation over the dataset.

Each tool returns plain JSON-able dicts with source IDs so the LLM can cite them. All
retrieval respects the request's ``as_of`` cutoff: records published later are either
omitted or explicitly flagged ``visible_at_cutoff: false`` (so the agent can explain why a
pending result cannot change today's booking).
"""
from __future__ import annotations

import ast
import operator as op
import re
from typing import Any

from . import annotations
from .data import DataStore
from .metrics import (AdScopeMetrics, RequestSpec, case_metrics, compute_ad_scope, r2,
                      visible_ad_limits, is_authoritative)
from .planner import Constraints, plan, PlanResult


def scope_label(s: dict) -> str:
    bits = [s.get("region") or s.get("country"), s.get("platform"), s.get("device"), s.get("os"),
            s.get("language"), s.get("age_band")]
    return " / ".join(str(b) for b in bits if b)


class CaseTools:
    """All tools bound to one request (case)."""

    def __init__(self, ds: DataStore, req: RequestSpec):
        self.ds, self.req = ds, req
        self.trace: list[dict] = []
        self.constraints = Constraints()
        self._metrics: list[AdScopeMetrics] | None = None
        self.plan_result: PlanResult | None = None
        self.llm_usage: list[dict] = []   # usage of LLM calls made inside tools (e.g. inspect_media)

    # ------------------------------------------------------------- bookkeeping
    def _log(self, name: str, args: dict, result: Any, by: str = "orchestrator"):
        summary = result if isinstance(result, (str, int, float)) else (
            f"{len(result)} items" if isinstance(result, list) else "ok")
        self.trace.append({"tool": name, "args": args, "called_by": by, "result_summary": summary})

    def metrics(self) -> list[AdScopeMetrics]:
        if self._metrics is None:
            self._metrics = case_metrics(self.ds, self.req, self.constraints.unit_values or None)
        return self._metrics

    # ------------------------------------------------------------- tools
    def get_request(self, by="orchestrator") -> dict:
        r = self.req
        out = {k: getattr(r, k) for k in r.__dataclass_fields__}
        self._log("get_request", {"case_id": r.case_id}, "ok", by)
        return out

    def get_campaign_brief(self, by="orchestrator") -> dict:
        text = self.ds.briefs.get(self.req.campaign_id, "")
        self._log("get_campaign_brief", {"campaign_id": self.req.campaign_id}, "ok", by)
        return {"campaign_id": self.req.campaign_id, "brief": text}

    def list_scopes(self, by="orchestrator") -> list[dict]:
        out = []
        for s in sorted(self.ds.scopes_by_case.get(self.req.case_id, []), key=lambda s: s["scope_id"]):
            out.append({
                "scope_id": s["scope_id"], "market": s["region"], "country": s["country"],
                "audience": s["audience"], "platform": s["platform"], "channel": s["channel"],
                "device": s["device"], "os": s["os"], "language": s["language"], "age_band": s["age_band"],
                "eligible": bool(s["eligible"]),
                "scope_cap_usd": s["max_spend_usd"],
            })
        self._log("list_scopes", {"case_id": self.req.case_id}, out, by)
        return out

    def query_performance(self, by="orchestrator") -> list[dict]:
        """Pooled per (ad, scope) performance visible at the cutoff, with source IDs."""
        out = []
        for m in self.metrics():
            out.append(self._metric_row(m))
        self._log("query_performance", {"as_of": self.req.as_of}, out, by)
        return out

    def _metric_row(self, m: AdScopeMetrics) -> dict:
        req = self.req
        row = {
            "ad_id": m.ad_id, "scope_id": m.scope_id, "deliveries": m.delivery_ids,
            "spend_usd": r2(m.spend_usd), "impressions": m.impressions, "clicks": m.clicks,
            "qualifying_outcomes": m.outcomes, "outcome_status": m.outcome_status,
            "outcome_report_ids": m.outcome_report_ids,
            "funnel_counts": m.funnel,
            "primary": {"name": m.primary_name, "value": r2(m.primary_value), "unit": m.primary_unit},
            "secondary": {"name": req.secondary_metric, "numerator": m.sec_numerator,
                          "denominator": m.sec_denominator, "value_pct": r2(m.sec_value_pct),
                          "status": m.sec_status, "settles_on": m.sec_pending_settles_on,
                          "window_days": m.sec_window_days, "operator": req.secondary_operator,
                          "limit_pct": req.secondary_limit_pct, "meets_limit": m.sec_meets_limit,
                          "report_ids": m.sec_report_ids},
        }
        # later reports that are NOT visible at cutoff (explains pending items)
        later = []
        for d in m.delivery_ids:
            for r in self.ds.secondary_by_delivery.get(d, []):
                if r["metric"] == req.secondary_metric and r["reported_on"] > req.as_of:
                    later.append({"report_id": r["report_id"], "reported_on": r["reported_on"],
                                  "visible_at_cutoff": False})
            for r in self.ds.outcomes_by_delivery.get(d, []):
                if r["event"] == req.success_event and r["reported_on"] > req.as_of:
                    later.append({"report_id": r["report_id"], "reported_on": r["reported_on"],
                                  "visible_at_cutoff": False})
        if later:
            row["reports_after_cutoff"] = later
        if m.notes:
            row["notes"] = m.notes
        return row

    def get_ad_limits(self, by="orchestrator") -> list[dict]:
        out = []
        for s in self.ds.scopes_by_case.get(self.req.case_id, []):
            current = visible_ad_limits(self.ds, self.req, s["scope_id"])
            for lim in self.ds.limits_by_scope.get(s["scope_id"], []):
                status = "in_force"
                if lim["reported_on"] > self.req.as_of:
                    status = "not_published_at_cutoff"
                elif lim["effective_on"] > self.req.as_of:
                    status = "not_yet_effective"
                elif current.get(lim["ad_id"], {}).get("limit_id") != lim["limit_id"]:
                    status = "superseded_by_later_limit"
                row = {k: lim[k] for k in ("limit_id", "scope_id", "ad_id", "max_spend_usd",
                                           "remaining_capacity", "effective_on", "reported_on", "reason")}
                row["status_at_cutoff"] = status
                lab = annotations.limit_label(lim["reason"])
                if lab:
                    # applies_to_current_booking is not shown: whether "the next flight" is the
                    # booking in question depends on the request, so the agent judges it per case.
                    row["reason_label"] = {k: v for k, v in lab.items()
                                           if k != "applies_to_current_booking" and v not in (None, "", [])}
                out.append(row)
        out.sort(key=lambda r: (r["scope_id"], r["ad_id"], r["effective_on"]))
        self._log("get_ad_limits", {"case_id": self.req.case_id}, out, by)
        return out

    def get_creatives(self, by="orchestrator") -> list[dict]:
        ad_ids = sorted({m.ad_id for m in self.metrics()} | set(self._referenced_ads()))
        out = []
        for a in ad_ids:
            ad = self.ds.ads.get(a)
            if not ad:
                continue
            row = {"ad_id": a, "brand": ad["brand"], "source": ad["ad_source"], "copy": ad["ad_copy"],
                   "cta": ad["cta"], "media_path": ad["media_path"] or None,
                   "media_type": _media_type(ad["media_path"])}
            notes = annotations.media_notes(ad["media_path"]) if ad["media_path"] else None
            if notes:
                row["media_notes"] = notes
            out.append(row)
        self._log("get_creatives", {"ads": ad_ids}, out, by)
        return out

    def creative_compliance(self, by="orchestrator") -> list[dict]:
        """VLM verdicts (precomputed, cached) on whether each candidate's served creative satisfies
        the signed creative requirement in force for its placement."""
        out = []
        cands = {(m.ad_id, m.scope_id) for m in self.metrics()}
        for s in sorted(self.ds.scopes_by_case.get(self.req.case_id, []), key=lambda s: s["scope_id"]):
            if not s["eligible"]:
                continue
            for ad_id, lim in sorted(visible_ad_limits(self.ds, self.req, s["scope_id"]).items()):
                lab = annotations.limit_label(lim["reason"]) or {}
                if not lab.get("creative_requirement") or (ad_id, s["scope_id"]) not in cands:
                    continue
                played = played_window(self.ds, self.req, ad_id, s["scope_id"])
                v = annotations.creative_compliance(self.ds.ads.get(ad_id, {}), lim["reason"], played) or {}
                out.append({"ad_id": ad_id, "scope_id": s["scope_id"], "limit_id": lim["limit_id"],
                            "played_window": played,
                            "requirement": lim["reason"], "satisfies": v.get("satisfies"),
                            "evidence": v.get("evidence"), "reference": v.get("reference"),
                            "media_kind": v.get("media_kind")})
        self._log("creative_compliance", {"case_id": self.req.case_id}, out, by)
        return out

    def _case_delivery_ids(self) -> list[str]:
        return [d for m in self.metrics() for d in m.delivery_ids]

    def _referenced_deliveries(self) -> list[str]:
        return sorted(set(re.findall(r"delivery_\d+", self.req.question)))

    def _referenced_ads(self) -> list[str]:
        ids = set(re.findall(r"\bad_\d+\b", self.req.question))
        for d in self._referenced_deliveries():
            if d in self.ds.deliveries:
                ids.add(self.ds.deliveries[d]["ad_id"])
        return sorted(ids)

    def get_ab_tests(self, by="orchestrator") -> list[dict]:
        dids = set(self._case_delivery_ids()) | set(self._referenced_deliveries())
        comps = sorted({r["comparison_id"] for d in dids for r in self.ds.ab_by_delivery.get(d, [])})
        out = []
        for cid in comps:
            arms = self.ds.ab_by_comparison[cid]
            visible = all(a["reported_on"] <= self.req.as_of for a in arms)
            arm_rows = []
            for arm_id in sorted({a["arm_id"] for a in arms}):
                recs = [a for a in arms if a["arm_id"] == arm_id]
                dls = [self.ds.deliveries[a["delivery_id"]] for a in recs if a["delivery_id"] in self.ds.deliveries]
                ad_ids = sorted({d["ad_id"] for d in dls})
                scope_ids = sorted({d["scope_id"] for d in dls})
                m = compute_ad_scope(self.ds, self.req, scope_ids[0] if scope_ids else "",
                                     ad_ids[0] if ad_ids else "", dls,
                                     self.constraints.unit_values.get(ad_ids[0]) if ad_ids else None)
                arm_rows.append({
                    "arm_id": arm_id, "delivery_ids": [a["delivery_id"] for a in recs], "ad_ids": ad_ids,
                    "scope_ids": scope_ids, "assignment_method": recs[0]["assignment_method"],
                    "changed_element": recs[0]["changed_element"], "held_fixed": recs[0]["held_fixed"],
                    "spend_usd": r2(m.spend_usd), "impressions": m.impressions, "clicks": m.clicks,
                    "qualifying_outcomes": m.outcomes, "outcome_status": m.outcome_status,
                    "outcome_report_ids": m.outcome_report_ids,
                    "primary": {"name": m.primary_name, "value": r2(m.primary_value)},
                    "secondary": {"numerator": m.sec_numerator, "denominator": m.sec_denominator,
                                  "value_pct": r2(m.sec_value_pct), "status": m.sec_status,
                                  "meets_limit": m.sec_meets_limit, "report_ids": m.sec_report_ids,
                                  "settles_on": m.sec_pending_settles_on},
                    "funnel_counts": m.funnel,
                })
            out.append({"comparison_id": cid, "reported_on": max(a["reported_on"] for a in arms),
                        "visible_at_cutoff": visible, "arms": arm_rows})
        self._log("get_ab_tests", {"deliveries": len(dids)}, out, by)
        return out

    def get_video_segments(self, by="orchestrator") -> list[dict]:
        dids = set(self._case_delivery_ids()) | set(self._referenced_deliveries())
        out = []
        for d in sorted(dids):
            segs = [s for s in self.ds.segments_by_delivery.get(d, []) if s["reported_on"] <= self.req.as_of]
            if not segs:
                continue
            dl = self.ds.deliveries.get(d, {})
            rows = []
            for s in segs:
                rows.append({
                    "segment_report_id": s["segment_report_id"],
                    "window": f"{_ts(s['segment_start_ms'])}–{_ts(s['segment_end_ms'])}",
                    "start_ms": s["segment_start_ms"], "end_ms": s["segment_end_ms"],
                    "playbacks_at_start": s["playbacks_at_start"], "playbacks_at_end": s["playbacks_at_end"],
                    "retention_pct": r2(100 * s["playbacks_at_end"] / s["playbacks_at_start"]) if s["playbacks_at_start"] else None,
                    "cta_clicks": s["cta_clicks"],
                    "cta_clicks_per_100_playbacks_at_start": r2(100 * s["cta_clicks"] / s["playbacks_at_start"])
                    if s["cta_clicks"] is not None and s["playbacks_at_start"] else None,
                })
            out.append({"delivery_id": d, "ad_id": dl.get("ad_id"), "scope_id": dl.get("scope_id"),
                        "segments": rows})
        self._log("get_video_segments", {"deliveries": len(dids)}, out, by)
        return out

    def get_delivery(self, delivery_id: str, by="orchestrator") -> dict:
        """Full record for one delivery (client or peer), incl. every visible report."""
        dl = self.ds.deliveries.get(delivery_id)
        if not dl:
            return {"error": f"unknown delivery {delivery_id}"}
        s = self.ds.scopes.get(dl["scope_id"], {})
        ad = self.ds.ads.get(dl["ad_id"], {})
        outs = []
        for r in sorted(self.ds.outcomes_by_delivery.get(delivery_id, []), key=lambda r: r["reported_on"]):
            outs.append({**{k: r[k] for k in ("report_id", "event", "stage", "count", "reported_on", "settles_on",
                                                 "measurement_definition")},
                         "visible_at_cutoff": r["reported_on"] <= self.req.as_of,
                         "authoritative": is_authoritative(r)})
        secs = [{**{k: r[k] for k in ("report_id", "metric", "numerator", "denominator", "window_days",
                                       "reported_on", "settles_on")},
                 "visible_at_cutoff": r["reported_on"] <= self.req.as_of}
                for r in sorted(self.ds.secondary_by_delivery.get(delivery_id, []), key=lambda r: r["reported_on"])]
        out = {"delivery": dl, "scope": {**s, "label": scope_label(s) if s else None,
                                          "belongs_to_this_case": s.get("case_id") == self.req.case_id},
               "ad": {"ad_id": ad.get("ad_id"), "brand": ad.get("brand"), "source": ad.get("ad_source"),
                      "copy": ad.get("ad_copy"), "cta": ad.get("cta"), "media_path": ad.get("media_path")},
               "outcome_reports": outs, "secondary_reports": secs}
        self._log("get_delivery", {"delivery_id": delivery_id}, "ok", by)
        return out

    def run_allocator(self, constraints: dict | None = None, by="orchestrator") -> dict:
        """Re-run the deterministic allocator with constraints extracted from the request."""
        c = Constraints.from_dict(constraints)
        if c.unit_values != self.constraints.unit_values:
            self._metrics = None
        self.constraints = c
        res = plan(self.ds, self.req, self.metrics(), c)
        self.plan_result = res
        out = plan_summary(res)
        self._log("run_allocator", {"constraints": constraints or {}}, out, by)
        return out

    # ------------------------------------------------------------- constraint verification
    def _grounding_text(self) -> str:
        parts = [self.req.question, self.ds.briefs.get(self.req.campaign_id, "")]
        for s in self.ds.scopes_by_case.get(self.req.case_id, []):
            for lim in self.ds.limits_by_scope.get(s["scope_id"], []):
                if lim["reported_on"] <= self.req.as_of:
                    parts.append(lim["reason"] or "")
                    parts.append(f"{lim['max_spend_usd']} {lim['remaining_capacity']}")
        return " ".join(parts)

    def _grounded_numbers(self) -> set[float]:
        nums = set()
        text = re.sub(r"\d{4}-\d{2}-\d{2}|\b[a-z][a-z-]*_\d+\b", " ", self._grounding_text())
        for x in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", text):
            try:
                nums.add(round(float(x.replace(",", "")), 2))
            except ValueError:
                pass
        words = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
                 "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fourteen": 14, "fifteen": 15, "twenty": 20,
                 "thirty": 30, "once": 1, "twice": 2, "single": 1, "both": 2, "pair": 2}
        for w in re.findall(r"[a-z]+", text.lower()):
            if w in words:
                nums.add(float(words[w]))
        r = self.req
        for v in (r.budget_usd, r.outcome_value_usd, r.incentive_cost_usd, r.secondary_limit_pct):
            if v is not None:
                nums.add(round(float(v), 2))
        for s in self.ds.scopes_by_case.get(r.case_id, []):
            if s["max_spend_usd"] is not None:
                nums.add(round(float(s["max_spend_usd"]), 2))
        return nums

    def verify_constraints(self, cons: dict | None) -> tuple[dict, list[str]]:
        """Deterministic guard on LLM-proposed constraints: every id must belong to this case and
        every number must be stated in the request, the brief or a limit record visible at the
        cutoff. Unverifiable entries are dropped (and reported) instead of changing the plan."""
        cons = dict(cons or {})
        dropped: list[str] = []
        nums = self._grounded_numbers()
        scope_ids = {s["scope_id"] for s in self.ds.scopes_by_case.get(self.req.case_id, [])}
        ad_ids = {m.ad_id for m in self.metrics()} | {a for a, ad in self.ds.ads.items()
                                                      if ad.get("campaign_id") == self.req.campaign_id}

        def num_ok(v) -> bool:
            try:
                return round(float(v), 2) in nums
            except (TypeError, ValueError):
                return False

        def keep_ids(key, valid):
            if key in cons and cons[key] is not None:
                good = [x for x in cons[key] if x in valid]
                bad = [x for x in cons[key] if x not in valid]
                if bad:
                    dropped.append(f"{key}: unknown ids {bad}")
                cons[key] = good
        keep_ids("excluded_scopes", scope_ids)
        keep_ids("allowed_scopes", scope_ids)
        keep_ids("excluded_ads", ad_ids)
        keep_ids("allowed_ads", ad_ids)
        keep_ids("excluded_pairs", {f"{a}@{s}" for a in ad_ids for s in scope_ids})
        for key in ("allowed_scopes", "allowed_ads"):
            if key in cons and cons[key] == []:
                dropped.append(f"{key}: empty after verification")
                cons.pop(key)
        if cons.get("min_outcomes") is not None and not num_ok(cons["min_outcomes"]):
            dropped.append(f"min_outcomes {cons['min_outcomes']} not stated in the request")
            cons.pop("min_outcomes")
        if cons.get("budget_override") is not None and not num_ok(cons["budget_override"]):
            dropped.append(f"budget_override {cons['budget_override']} not grounded")
            cons.pop("budget_override")
        sc = []
        for c in cons.get("shared_caps") or []:
            ok = isinstance(c, dict) and num_ok(c.get("cap_usd")) and all(a in ad_ids for a in c.get("ad_ids", []))
            (sc.append(c) if ok else dropped.append(f"shared_cap {c} not grounded"))
        if "shared_caps" in cons:
            cons["shared_caps"] = sc
        for key in ("scope_cap_overrides", "ad_cap_overrides", "unit_values"):
            d = cons.get(key) or {}
            good = {}
            for k, v in d.items():
                base = k.split("@")[0]
                if (base in ad_ids or base in scope_ids) and num_ok(v):
                    good[k] = v
                else:
                    dropped.append(f"{key}[{k}]={v} not grounded")
            if key in cons:
                cons[key] = good
        bl = []
        for b in cons.get("blocks") or []:
            ok = (isinstance(b, dict) and b.get("ad_id") in ad_ids and b.get("scope_id") in scope_ids
                  and num_ok(b.get("price_usd"))
                  and (b.get("unit_value_usd") is None or num_ok(b.get("unit_value_usd"))))
            (bl.append(b) if ok else dropped.append(f"block {b} not grounded"))
        if "blocks" in cons:
            cons["blocks"] = bl
        if dropped:
            self._log("verify_constraints", {"dropped": dropped}, "dropped", by="verifier")
        return cons, dropped

    def verify_quote(self, quote: dict | None) -> dict:
        """Keep only test-quote terms stated in the request or a visible record: numbers must be
        grounded and dates must appear (ISO or 'Month D') in the grounding text."""
        from datetime import date
        q = {k: v for k, v in (quote or {}).items() if v not in (None, "")}
        nums = self._grounded_numbers()
        text = self._grounding_text()
        if not re.search(r"per arm|each arm|for each arm|setup|quote|test slot|experiment|readout|per-arm", text, re.I):
            if q:
                self._log("verify_quote", {"dropped": sorted(q)}, "no test pricing stated", by="verifier")
            return {}
        clean = {}
        for k, v in q.items():
            if k in ("source_id", "arms"):
                clean[k] = v
            elif k in ("start_date", "result_needed_by"):
                try:
                    d = date.fromisoformat(str(v))
                except ValueError:
                    continue
                forms = {d.isoformat(), f"{d.strftime('%B')} {d.day}", f"{d.strftime('%b')} {d.day}"}
                if any(f in text for f in forms):
                    clean[k] = v
            else:
                try:
                    if round(float(v), 2) in nums or (k in ("setup_fee_usd", "review_days", "delivery_days") and float(v) == 0):
                        clean[k] = v
                except (TypeError, ValueError):
                    pass
        if len(clean) < len(q):
            self._log("verify_quote", {"dropped": sorted(set(q) - set(clean))}, "dropped", by="verifier")
        return clean

    def suggest_constraints(self, by="orchestrator") -> dict:
        """Candidate allocator constraints derived from the LLM-labelled limit records in force
        (signed indivisible blocks, signed contribution per outcome). The agent decides whether
        the request actually calls for them; nothing here is applied automatically."""
        eligible = {s["scope_id"] for s in self.ds.scopes_by_case.get(self.req.case_id, []) if s["eligible"]}
        blocks, unit_values, notes = [], {}, []
        for sid in sorted(eligible):
            for ad_id, lim in sorted(visible_ad_limits(self.ds, self.req, sid).items()):
                lab = annotations.limit_label(lim["reason"]) or {}
                kind = lab.get("kind")
                cpo = lab.get("contribution_per_outcome_usd")
                price = lab.get("block_price_usd")
                if cpo is not None:
                    unit_values[ad_id] = float(cpo)
                    notes.append(f"{lim['limit_id']}: signed contribution ${cpo} per outcome for {ad_id}")
                if kind in ("indivisible_block", "finance_terms") and price:
                    b = {"ad_id": ad_id, "scope_id": sid, "price_usd": float(price)}
                    if cpo is not None:
                        b["unit_value_usd"] = float(cpo)
                    blocks.append(b)
                    notes.append(f"{lim['limit_id']}: signed full-block price ${price} for {ad_id}@{sid}")
        excl = []
        for c in self.creative_compliance(by="suggest"):
            if c["satisfies"] is False:
                excl.append(f"{c['ad_id']}@{c['scope_id']}")
                notes.append(f"{c['limit_id']}: VLM finds {c['ad_id']}'s served creative fails the placement "
                             f"requirement ({c['evidence']})")
        out: dict[str, Any] = {"notes": notes}
        cons: dict[str, Any] = {}
        if excl:
            cons["excluded_pairs"] = excl
        if blocks:
            cons["blocks"] = blocks
            cons["max_blocks"] = 1
        if unit_values:
            cons["unit_values"] = unit_values
        if cons:
            out["constraints"] = cons
            # preview without disturbing the current plan state
            saved = (self.constraints, self._metrics, self.plan_result)
            c = Constraints.from_dict(cons)
            self.constraints, self._metrics = c, None
            res = plan(self.ds, self.req, self.metrics(), c)
            out["plan_if_applied"] = plan_summary(res)
            self.constraints, self._metrics, self.plan_result = saved
            self._metrics = None
        self._log("suggest_constraints", {}, out.get("constraints", "none"), by)
        return out

    def test_feasibility(self, quote: dict | None, available_usd: float | None = None, by="agent") -> dict:
        """Deterministic cost / timing check for a proposed A/B test.

        ``quote`` holds the terms the LLM read from the request or a signed quote:
        per_arm_media_usd, setup_fee_usd, arms (default 2), sample_per_arm, available_per_arm,
        delivered_per_arm_per_day, start_date (YYYY-MM-DD, day zero), review_days,
        result_needed_by (YYYY-MM-DD), source_id. Only stated fields should be passed.
        available_usd defaults to the budget left after the recommended rollout.
        """
        import math
        from datetime import date, timedelta
        q = self.verify_quote(quote)
        out: dict[str, Any] = {}
        if q.get("per_arm_media_usd") is None and not float(q.get("setup_fee_usd") or 0):
            # no grounded price: nothing to compute (leftover small numbers are not a quote)
            self._log("test_feasibility", {"quote": q}, "no grounded price", by)
            return out
        arms = int(q.get("arms") or 2)
        if available_usd is None:
            available_usd = self.plan_result.unallocated if self.plan_result else self.req.budget_usd
        if q.get("per_arm_media_usd") is not None or q.get("setup_fee_usd") is not None:
            per_arm = float(q.get("per_arm_media_usd") or 0)
            fee = float(q.get("setup_fee_usd") or 0)
            cost = round(arms * per_arm + fee, 2)
            out["estimated_cost_usd"] = int(cost) if cost == int(cost) else cost
            avail = round(float(available_usd), 2)
            out["available_for_test_usd"] = int(avail) if avail == int(avail) else avail
            out["fits_budget"] = cost <= avail + 1e-9
            if not out["fits_budget"]:
                out["budget_shortfall_usd"] = round(cost - avail, 2)
                out["affordable_per_arm_usd"] = round(max(0.0, avail - fee) / arms, 2)
            else:
                out["budget_left_after_test_usd"] = round(avail - cost, 2)
        if q.get("sample_per_arm") is not None:
            out["sample_size_per_arm"] = int(q["sample_per_arm"])
            if q.get("available_per_arm") is not None:
                out["sample_available_per_arm"] = int(q["available_per_arm"])
                out["sample_fits"] = int(q["sample_per_arm"]) <= int(q["available_per_arm"])
        try:
            if q.get("start_date"):
                start = date.fromisoformat(str(q["start_date"]))
                days = 0
                if q.get("delivered_per_arm_per_day") and q.get("sample_per_arm"):
                    days = math.ceil(int(q["sample_per_arm"]) / float(q["delivered_per_arm_per_day"]))
                    out["delivery_days"] = days
                elif q.get("delivery_days") is not None:
                    days = int(q["delivery_days"])
                    out["delivery_days"] = days
                review = int(q.get("review_days") or 0)
                ready = start + timedelta(days=days + review)
                out["test_start_date"] = start.isoformat()
                out["result_ready_on"] = ready.isoformat()
                if q.get("result_needed_by"):
                    out["result_needed_by"] = str(q["result_needed_by"])
                    out["fits_deadline"] = ready <= date.fromisoformat(str(q["result_needed_by"]))
        except ValueError as e:
            out["timing_error"] = str(e)
        if q.get("source_id"):
            out["quote_source_id"] = str(q["source_id"])
        self._log("test_feasibility", {"quote": q, "available_usd": available_usd}, out, by)
        return out

    def calculate(self, expression: str, by="agent") -> dict:
        try:
            val = _safe_eval(expression)
            res = {"expression": expression, "value": round(val, 6) if isinstance(val, float) else val}
        except Exception as e:  # noqa: BLE001
            res = {"expression": expression, "error": str(e)}
        self._log("calculate", {"expression": expression}, res.get("value", "error"), by)
        return res


def played_window(ds: DataStore, req: RequestSpec, ad_id: str, scope_id: str) -> str | None:
    """Bounds of the footage that actually played for this ad in this placement, from the
    video-segment reports visible at the cutoff (None if no segment report)."""
    starts, ends = [], []
    for d in ds.deliveries_by_scope.get(scope_id, []):
        if d["ad_id"] != ad_id or d["delivery_date"] > req.as_of:
            continue
        for sg in ds.segments_by_delivery.get(d["delivery_id"], []):
            if sg["reported_on"] <= req.as_of:
                starts.append(sg["segment_start_ms"])
                ends.append(sg["segment_end_ms"])
    if not starts:
        return None
    return f"{_ts(min(starts))}–{_ts(max(ends))}"


def plan_summary(res: PlanResult) -> dict:
    return {
        "allocations": [{"ad_id": a.ad_id, "scope_id": a.scope_id, "allocation_usd": a.amount,
                         "bound_by": a.binding} for a in res.allocations],
        "unallocated_budget_usd": res.unallocated,
        "budget_usd": res.budget,
        "rejected": [{"ad_id": m.ad_id, "scope_id": m.scope_id, "reason": why} for m, why in res.rejected],
        "remaining_scope_room": {k: (None if v >= 1e8 else v) for k, v in res.scope_room_after.items()},
        "fill_log": res.log,
    }


def _media_type(path: str | None) -> str | None:
    if not path:
        return "text_only"
    if len([x for x in path.splitlines() if x.strip()]) > 1:
        return "carousel"
    return "video" if path.lower().endswith((".mp4", ".mov", ".webm")) else "image"


def _ts(ms: int) -> str:
    s = ms / 1000.0
    m = int(s // 60)
    sec = s - 60 * m
    return f"{m:02d}:{sec:05.2f}".rstrip("0").rstrip(".") if sec % 1 else f"{m:02d}:{int(sec):02d}"


_OPS = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.FloorDiv: op.floordiv,
        ast.Mod: op.mod, ast.Pow: op.pow, ast.USub: op.neg, ast.UAdd: op.pos}
_FUNCS = {"min": min, "max": max, "round": round, "abs": abs, "floor": lambda x: int(x // 1),
          "ceil": lambda x: -int(-x // 1), "sum": sum}


def _safe_eval(expr: str):
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS:
            return _FUNCS[n.func.id](*[ev(a) for a in n.args])
        if isinstance(n, (ast.List, ast.Tuple)):
            return [ev(e) for e in n.elts]
        raise ValueError("unsupported expression")
    return ev(ast.parse(expr, mode="eval"))
