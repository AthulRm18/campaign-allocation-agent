"""Assemble one output.csv row from the final plan, the evidence and the LLM's narrative."""
from __future__ import annotations

import json
import re
from datetime import date

from .metrics import AdScopeMetrics, r2
from .planner import PlanResult, block_projection
from .tools import CaseTools

COLUMNS = ["case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json",
           "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale"]


def money(x: float):
    x = round(float(x), 2)
    return int(x) if abs(x - round(x)) < 1e-9 else x


def _fmt_date(d: str) -> str:
    try:
        dt = date.fromisoformat(d)
        return dt.strftime("%b %d").replace(" 0", " ")
    except Exception:  # noqa: BLE001
        return d


# ----------------------------------------------------------------------------- metrics
def decision_metrics(t: CaseTools, res: PlanResult) -> list[dict]:
    req, ds = t.req, t.ds
    eligible = {s["scope_id"] for s in ds.scopes_by_case.get(req.case_id, []) if s["eligible"]}
    funded = {(a.ad_id, a.scope_id) for a in res.allocations}
    block_prices = {(b["ad_id"], b["scope_id"]): b for b in t.constraints.blocks}
    rows = []
    for m in t.metrics():
        if m.scope_id not in eligible and (m.ad_id, m.scope_id) not in funded:
            continue
        if ds.ads.get(m.ad_id, {}).get("ad_source") != "campaign":
            continue
        rows.append(metric_entry(t, m, block_prices.get((m.ad_id, m.scope_id))))
    # funded pairs first, then by scope
    rows.sort(key=lambda r: (0 if (r["ad_variant_id"], r["scope"]["scope_id"]) in funded else 1,
                             r["scope"]["scope_id"], r["ad_variant_id"]))
    return rows


def metric_entry(t: CaseTools, m: AdScopeMetrics, block: dict | None = None) -> dict:
    req = t.req
    p_status = m.outcome_status if m.outcome_status in ("confirmed", "pending") else "unavailable"
    if p_status == "confirmed" and m.primary_value is None:
        p_status = "unavailable"
    unit = "count" if req.objective == "max_confirmed_outcomes" else "USD"
    pval = m.primary_value
    if pval is not None:
        pval = int(pval) if unit == "count" else r2(pval)
    entry = {
        "ad_variant_id": m.ad_id, "scope": {"scope_id": m.scope_id},
        "spend_usd": r2(m.spend_usd), "qualifying_outcomes": m.outcomes,
        "primary": {"name": req.objective, "unit": unit, "value": pval, "status": p_status},
        "secondary": {"name": req.secondary_metric, "unit": "percent", "value": r2(m.sec_value_pct),
                      "status": m.sec_status, "limit": req.secondary_limit_pct,
                      "operator": req.secondary_operator, "meets_limit": m.sec_meets_limit},
    }
    if m.sec_status == "confirmed":
        entry["secondary"]["numerator"] = m.sec_numerator
        entry["secondary"]["denominator"] = m.sec_denominator
    if m.sec_status == "pending" and m.sec_pending_settles_on:
        entry["secondary"]["expected_on"] = m.sec_pending_settles_on
    if block is not None:
        proj = block_projection(m, float(block["price_usd"]), req,
                                block.get("unit_value_usd", t.constraints.unit_values.get(m.ad_id)))
        proj.pop("score", None)
        entry["projection"] = {"block_price_usd": money(block["price_usd"]), **proj, "status": "projected"}
    if req.objective == "net_value" and m.unit_value_usd is not None:
        entry["unit_value_usd"] = m.unit_value_usd
    return entry


# ----------------------------------------------------------------------------- evidence
def core_evidence(t: CaseTools, res: PlanResult) -> list[dict]:
    req, ds = t.req, t.ds
    refs = [{"source_id": req.case_id,
             "detail": f"{_objective_text(req)} Budget ${money(req.budget_usd)}; {req.secondary_metric} "
                       f"{req.secondary_operator} {req.secondary_limit_pct:g}%; evidence cutoff {_fmt_date(req.as_of)}."}]
    eligible = [s for s in sorted(ds.scopes_by_case.get(req.case_id, []), key=lambda s: s["scope_id"]) if s["eligible"]]
    by_scope: dict[str, list[AdScopeMetrics]] = {}
    for m in t.metrics():
        by_scope.setdefault(m.scope_id, []).append(m)
    funded = {(a.ad_id, a.scope_id): a for a in res.allocations}
    for s in eligible:
        cap = s["max_spend_usd"]
        refs.append({"source_id": s["scope_id"],
                     "detail": f"Eligible placement in {s['region']} ({s['platform']} {s['os'] or ''}, {s['audience']}). "
                               + (f"Spend cap ${money(cap)}." if cap is not None else "No scope-level cap.")})
        for m in sorted(by_scope.get(s["scope_id"], []), key=lambda m: m.ad_id):
            if ds.ads.get(m.ad_id, {}).get("ad_source") != "campaign":
                continue
            for rid in m.outcome_report_ids[:2]:
                refs.append({"source_id": rid, "detail": f"{s['region']} {m.ad_id}: "
                             + (f"{m.outcomes} qualifying outcomes on ${money(m.spend_usd)} spend."
                                if m.outcome_status == "confirmed" else f"qualifying outcome {m.outcome_status}.")})
            for rid in m.sec_report_ids[:2]:
                if m.sec_status == "confirmed":
                    d = f"{req.secondary_metric} {m.sec_numerator} of {m.sec_denominator} ({r2(m.sec_value_pct)}%) over {m.sec_window_days} days."
                elif m.sec_status == "pending":
                    d = f"{req.secondary_metric} pending at cutoff; expected {_fmt_date(m.sec_pending_settles_on or '')}."
                else:
                    d = f"{req.secondary_metric} unavailable at cutoff."
                refs.append({"source_id": rid, "detail": d})
            if (m.ad_id, m.scope_id) in funded:
                for did in m.delivery_ids[:2]:
                    dl = ds.deliveries[did]
                    refs.append({"source_id": did, "detail": f"{m.ad_id} ran in {s['region']} on {_fmt_date(dl['delivery_date'])}: "
                                 f"${money(dl['spend_usd'])} spent, {dl['impressions']:,} impressions, {dl['clicks']:,} clicks."})
    from .metrics import visible_ad_limits
    case_ads = {m.ad_id for m in t.metrics()}
    for s in eligible:
        for ad_id, lim in sorted(visible_ad_limits(ds, req, s["scope_id"]).items()):
            if ad_id not in case_ads:
                continue
            cap = (f"${money(lim['max_spend_usd'])} max spend" if lim["max_spend_usd"] is not None
                   else f"{lim['remaining_capacity']} units of capacity")
            refs.append({"source_id": lim["limit_id"],
                         "detail": f"{ad_id} in {s['region']}: {cap} in force at cutoff. {lim['reason'][:110]}"})
    return refs


def _objective_text(req) -> str:
    ev = req.success_event.replace("_", " ")
    return {"cost_per_outcome": f"Lower cost per {ev}.",
            "max_confirmed_outcomes": f"Maximize confirmed {ev}.",
            "net_value": f"Maximize net value from {ev}."}.get(req.objective, req.objective)


def known_ids(t: CaseTools) -> set[str]:
    ds = t.ds
    ids = {t.req.case_id, t.req.campaign_id}
    ids |= set(ds.scopes) | set(ds.deliveries) | set(ds.ads)
    ids |= {r["report_id"] for r in ds.outcomes} | {r["report_id"] for r in ds.secondary}
    ids |= {r["limit_id"] for r in ds.ad_limits} | {r["comparison_id"] for r in ds.ab_tests}
    ids |= {r["segment_report_id"] for r in ds.video_segments}
    ids |= {f"{r['comparison_id']}/{r['arm_id']}" for r in ds.ab_tests}
    return ids


def visible_id(t: CaseTools, sid: str) -> bool:
    """True if the source exists and was published by the cutoff (citations must be visible)."""
    d = _date_index(t.ds).get(sid)
    return d is None or d <= t.req.as_of


_DATE_IDX = None


def _date_index(ds) -> dict:
    global _DATE_IDX
    if _DATE_IDX is None:
        idx = {}
        for r in ds.outcomes:
            idx[r["report_id"]] = r["reported_on"]
        for r in ds.secondary:
            idx[r["report_id"]] = r["reported_on"]
        for r in ds.ad_limits:
            idx[r["limit_id"]] = r["reported_on"]
        for r in ds.video_segments:
            idx[r["segment_report_id"]] = r["reported_on"]
        for r in ds.ab_tests:
            idx[r["comparison_id"]] = max(idx.get(r["comparison_id"], ""), r["reported_on"])
        _DATE_IDX = idx
    return _DATE_IDX


def merge_evidence(t: CaseTools, core: list[dict], notes: list[dict], extra_ids: list[str]) -> list[dict]:
    ids = known_ids(t)
    out, seen = [], set()
    # LLM notes first for ids it explains; keep core detail otherwise
    note_map = {}
    for n in notes or []:
        sid = str(n.get("source_id", "")).strip()
        if sid in ids and visible_id(t, sid) and n.get("detail"):
            note_map.setdefault(sid, str(n["detail"]).strip())
    for r in core:
        sid = r["source_id"]
        if sid in seen:
            continue
        seen.add(sid)
        out.append({"source_id": sid, "detail": note_map.pop(sid, r["detail"])})
    for sid, detail in note_map.items():
        if sid not in seen:
            seen.add(sid)
            out.append({"source_id": sid, "detail": detail})
    for sid in extra_ids:
        if sid in ids and sid not in seen:
            seen.add(sid)
            out.append({"source_id": sid, "detail": "Cited in the comparison / creative analysis."})
    return out


# ----------------------------------------------------------------------------- llm parts
FILE_REF = re.compile(r"(?:\bmedia/\S+|\S+\.(?:mp4|mov|webm|jpe?g|png|gif|webp)\b|\bMEDIA_\d+\b(?:\s*(?:copy line|notes?|timeline)?\s*:?)?|media_notes)", re.I)
TIMESTAMP = re.compile(r"(\d{1,2}):(\d{2}(?:\.\d+)?)")
QUOTED = re.compile(r"[\"\u201c\u2018']([^\"\u201d\u2019']{6,})[\"\u201d\u2019']")


def _norm(x: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\u201c\u201d\u2018\u2019\"']", "", x or "")).strip().lower()


def _ad_texts(t: CaseTools, ad_id: str | None) -> tuple[str, float | None]:
    """All verbatim text a reference may quote for this ad (copy, CTA, on-media text) + video duration."""
    from . import annotations
    texts, dur = [], None
    ads = [ad_id] if ad_id in t.ds.ads else [c["ad_id"] for c in t.get_creatives(by="validator")]
    for a in ads:
        ad = t.ds.ads.get(a) or {}
        texts += [ad.get("ad_copy") or "", ad.get("cta") or ""]
        notes = annotations.media_notes(ad.get("media_path")) if ad.get("media_path") else None
        if isinstance(notes, dict):
            texts.append(json.dumps(notes, ensure_ascii=False))
            if a == ad_id and isinstance(notes.get("duration_s"), (int, float)):
                dur = float(notes["duration_s"])
    return _norm(" ".join(texts)), dur


def reference_problems(t: CaseTools, recs) -> list[str]:
    """Narrative validator: a creative reference must be a timestamp window (inside the video), a
    verbatim copy / on-media line, or an image detail - never a file name or internal pointer."""
    probs = []
    for r in recs or []:
        if not isinstance(r, dict):
            continue
        ref = str(r.get("reference") or "")
        ad = r.get("ad_variant_id")
        if FILE_REF.search(ref):
            probs.append(f"reference '{ref[:60]}' names a file/internal pointer: use the timestamp window, the image "
                         f"detail or the verbatim copy line instead")
            continue
        text, dur = _ad_texts(t, ad)
        for mm, ss in TIMESTAMP.findall(ref):
            secs = int(mm) * 60 + float(ss)
            if dur is not None and secs > dur + 0.5:
                probs.append(f"reference timestamp {mm}:{ss} is past the end of {ad}'s {dur}s video")
        for q in QUOTED.findall(ref):
            if ad is not None and _norm(q) not in text and len(q) > 12:
                probs.append(f"reference quotes \"{q[:50]}\" but that line is not in {ad}'s copy or on-media text; "
                             f"quote it verbatim or describe the image detail")
        if ad is not None and not ref.strip() and t.ds.ads.get(ad, {}).get("media_path"):
            probs.append(f"creative recommendation for {ad} has no reference: give the timestamp window, image "
                         f"detail or verbatim copy line it changes")
    return probs


def _strip_file_refs(x):
    if not isinstance(x, str):
        return x
    y = re.sub(r"\s{2,}", " ", FILE_REF.sub("", x)).strip(" :;,-")
    return y or None


NO_EDIT_LEAD = re.compile(r"^\s*(?:keep|retain|leave|continue|reuse|use|run|fund|book|make no|no change|do not change)\b", re.I)
CHANGE_MARK = re.compile(r"\b(?:replace|open(?:s|ing)? (?:with|on)|lead with|add|swap the|change the|test|cut|trim|"
                         r"rewrite|remove|shorten|reframe|crop|new (?:line|shot|still|version|headline|caption)|"
                         r"two-cup|single-cup|instead of the (?:line|shot|opening))\b|[\"\u201c]", re.I)


def is_non_edit(rec: dict) -> bool:
    """A 'recommendation' that keeps a creative as is, or just funds another existing ad, is a
    funding decision (it belongs in the allocation), not a creative edit."""
    pc = str(rec.get("proposed_change") or "")
    return bool(NO_EDIT_LEAD.search(pc)) and not CHANGE_MARK.search(pc)


def clean_creatives(t: CaseTools, recs) -> list[dict]:
    out = []
    for r in recs or []:
        if not isinstance(r, dict) or not r.get("element") or not r.get("proposed_change"):
            continue
        if is_non_edit(r):
            t._log("drop_non_edit_creative", {"proposed_change": str(r["proposed_change"])[:200]}, "dropped", by="writer")
            continue
        ad = r.get("ad_variant_id")
        if ad is not None and ad not in t.ds.ads:
            ad = None
        e = {"ad_variant_id": ad, "element": str(r["element"]), "proposed_change": str(r["proposed_change"]),
             "reference": _strip_file_refs(r.get("reference"))}   # last guard: no file names / pointers
        if r.get("reason"):
            e["reason"] = str(r["reason"])
        if r.get("source_id"):
            e["source_id"] = str(r["source_id"])
        out.append(e)
    return out


def clean_comparisons(t: CaseTools, comps, ab_pack: list[dict]) -> list[dict]:
    by_id = {c["comparison_id"]: c for c in ab_pack}
    out = []
    for c in comps or []:
        if not isinstance(c, dict):
            continue
        status = c.get("status")
        e = {"status": status if status in ("analyzed", "proposed") else "proposed"}
        cid = c.get("comparison_id")
        if e["status"] == "analyzed":
            if cid not in by_id:
                continue
            e["comparison_id"] = cid
            e["arms"] = [str(a) for a in (c.get("arms") or [a["arm_id"] for a in by_id[cid]["arms"]])]
        else:
            e["comparison_id"] = None
            e["arms"] = [str(a) for a in (c.get("arms") or [])][:4]
        e["varied"] = [str(v) for v in _as_list(c.get("varied"))]
        e["held_fixed"] = [str(v) for v in _as_list(c.get("held_fixed"))]
        if not e["held_fixed"]:
            if e["status"] == "analyzed" and cid in by_id:
                e["held_fixed"] = [h.strip() for h in re.split(r"[.;]", by_id[cid]["arms"][0].get("held_fixed") or "") if h.strip()][:6]
            if not e["held_fixed"]:
                varied = " ".join(e["varied"]).lower()
                e["held_fixed"] = [x for x in ("audience", "placement", "offer", "CTA", "copy", "spend per arm")
                                   if x.lower() not in varied]
        if e["status"] == "analyzed":
            e["finding"] = str(c.get("finding") or "")
            e["arm_results"] = [{
                "arm_id": a["arm_id"], "ad_ids": a["ad_ids"], "delivery_ids": a["delivery_ids"],
                "spend_usd": a["spend_usd"], "qualifying_outcomes": a["qualifying_outcomes"],
                "primary": a["primary"], "secondary_pct": a["secondary"]["value_pct"],
                "secondary_status": a["secondary"]["status"], "meets_limit": a["secondary"]["meets_limit"],
            } for a in by_id[cid]["arms"]]
        else:
            e["decision_rule"] = str(c.get("decision_rule") or "")
            for k in ("test_scope", "metric_to_judge", "sample_size_per_arm"):
                if c.get(k) is not None:
                    e[k] = c[k]
            # Cost / timing fields are never taken from the LLM's own arithmetic: they are
            # computed by the deterministic test_feasibility tool from the quote terms it
            # extracted. No stated price / date -> no cost / deadline fields.
            quote = c.get("test_quote") if isinstance(c.get("test_quote"), dict) else None
            if quote:
                feas = t.test_feasibility(quote, by="writer")
                feas.pop("quote_source_id", None)
                e.update(feas)
                if feas and quote.get("source_id"):
                    e["quote_source_id"] = str(quote["source_id"])
        out.append(e)
    return out


def _as_list(x):
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


def fallback_rationale(t: CaseTools, res: PlanResult) -> str:
    req = t.req
    if not res.allocations:
        why = "; ".join(sorted({w for _, w in res.rejected}))[:220]
        return (f"Hold the ${money(req.budget_usd)}: no eligible ad has settled evidence that meets the "
                f"{req.secondary_metric} limit at the {req.as_of} cutoff ({why}).")
    parts = []
    by = {(m.ad_id, m.scope_id): m for m in t.metrics()}
    for a in res.allocations:
        m = by.get((a.ad_id, a.scope_id))
        sc = t.ds.scopes[a.scope_id]["region"]
        pv = f"{m.primary_name.replace('_', ' ')} {r2(m.primary_value)}" if m and m.primary_value is not None else ""
        parts.append(f"${money(a.amount)} to {a.ad_id} in {sc} ({pv}, secondary {r2(m.sec_value_pct) if m else '?'}%)")
    s = "Fund " + "; ".join(parts) + f". ${money(res.unallocated)} stays unallocated where caps or evidence run out."
    return s


_CREATIVE_Q = re.compile(r"\b(copy|wording|message|headline|cta|creative|still|image|video|opening|sentence|"
                         r"line|render|caption|crop|frame|shot|angle|idea)\b", re.I)


def _delivery_detail(t: CaseTools, did: str) -> str:
    dl = t.ds.deliveries[did]
    sc = t.ds.scopes.get(dl["scope_id"], {})
    return (f"{dl['ad_id']} ran in {sc.get('region', dl['scope_id'])} on {_fmt_date(dl['delivery_date'])}. "
            f"${money(dl['spend_usd'])} spent, {dl['impressions']:,} impressions, {dl['clicks']:,} clicks.")


def support_evidence(t: CaseTools, res: PlanResult, final: dict, creatives: list[dict], comps: list[dict],
                     ab_pack: list[dict]) -> list[dict]:
    """Citations for what the narrative discusses beyond the funded pairs: the deliveries of
    alternatives it names, deliveries the request points to, creatives whose copy/media matter,
    comparison arms and video segments."""
    ds, req = t.ds, t.req
    out: list[dict] = []
    text = " ".join([final.get("rationale") or "", json.dumps(comps, ensure_ascii=False),
                     json.dumps(creatives, ensure_ascii=False), final.get("analysis") or ""])
    mentioned = set(re.findall(r"\bad_\d+\b", text))
    funded = {(a.ad_id, a.scope_id) for a in res.allocations}
    case_scopes = {s["scope_id"] for s in ds.scopes_by_case.get(req.case_id, [])}
    for did in t._referenced_deliveries():
        if did in ds.deliveries:
            out.append({"source_id": did, "detail": _delivery_detail(t, did)
                        + ("" if ds.deliveries[did]["scope_id"] in case_scopes and
                           ds.scopes[ds.deliveries[did]["scope_id"]]["eligible"] else " Not an eligible scope for this booking.")})
    for m in t.metrics():
        if m.ad_id in mentioned and (m.ad_id, m.scope_id) not in funded and ds.ads.get(m.ad_id, {}).get("ad_source") == "campaign":
            for did in m.delivery_ids[:2]:
                out.append({"source_id": did, "detail": _delivery_detail(t, did)})
    creative_ads = {c["ad_variant_id"] for c in creatives if c.get("ad_variant_id")}
    if creatives or _CREATIVE_Q.search(req.question):
        creative_ads |= {a.ad_id for a in res.allocations}
        creative_ads |= {a for a in mentioned if a in ds.ads}
    for ad_id in sorted(creative_ads):
        ad = ds.ads.get(ad_id)
        if not ad:
            continue
        kind = "carousel" if len((ad["media_path"] or "").splitlines()) > 1 else (
            "video" if (ad["media_path"] or "").endswith(".mp4") else ("image" if ad["media_path"] else "text only"))
        out.append({"source_id": ad_id, "detail": f"{ad['brand']} {ad['ad_source']} ad ({kind}). Copy: "
                    f"“{(ad['ad_copy'] or '').strip()[:160]}” CTA: {ad['cta']}."})
    by_cmp = {c["comparison_id"]: c for c in ab_pack}
    for c in comps:
        ab = by_cmp.get(c.get("comparison_id"))
        if not ab:
            continue
        for arm in ab["arms"]:
            pv = arm["primary"]["value"]
            sec = arm["secondary"]
            detail = (f"{c['comparison_id']} {arm['arm_id']} ({', '.join(arm['ad_ids'])}): ${money(arm['spend_usd'])} spend, "
                      f"{arm['qualifying_outcomes']} qualifying outcomes"
                      + (f", {req.objective.replace('_', ' ')} {pv}" if pv is not None else "")
                      + (f"; secondary {sec['value_pct']}% ({sec['numerator']} of {sec['denominator']})"
                         if sec["status"] == "confirmed" else f"; secondary {sec['status']}") + ".")
            for did in arm["delivery_ids"][:2]:
                out.append({"source_id": did, "detail": detail})
    seg_ids = {s["segment_report_id"]: (v, s) for v in t.get_video_segments(by="writer") for s in v["segments"]}
    cited_segs = set(re.findall(r"video-segment_\d+", text))
    for sid in sorted(cited_segs):
        if sid in seg_ids:
            v, s = seg_ids[sid]
            out.append({"source_id": sid, "detail": f"{v['ad_id']} {s['window']}: {s['playbacks_at_start']} playbacks at start, "
                        f"{s['playbacks_at_end']} at end, {s['cta_clicks']} CTA clicks "
                        f"({s['cta_clicks_per_100_playbacks_at_start']} per 100 starts)."})
    return out


def build_row(t: CaseTools, res: PlanResult, final: dict | None, ab_pack: list[dict]) -> dict:
    final = final or {}
    allocs = [{"ad_variant_id": a.ad_id, "scope": {"scope_id": a.scope_id}, "allocation_usd": money(a.amount)}
              for a in res.allocations]
    creatives = clean_creatives(t, final.get("creative_recommendations"))
    comps = clean_comparisons(t, final.get("comparisons"), ab_pack)
    extra = [c["comparison_id"] for c in comps if c.get("comparison_id")]
    extra += [c["source_id"] for c in creatives if c.get("source_id")]
    extra += [c["quote_source_id"] for c in comps if c.get("quote_source_id")]
    support = support_evidence(t, res, final, creatives, comps, ab_pack)
    refs = merge_evidence(t, core_evidence(t, res) + support, final.get("evidence_notes") or [], extra)
    rationale = (final.get("rationale") or "").strip() or fallback_rationale(t, res)
    dm = decision_metrics(t, res)
    answer = final.get("answer")
    return {
        "case_id": t.req.case_id,
        "allocations_json": allocs,
        "unallocated_budget_usd": money(res.unallocated),
        "decision_metrics_json": dm,
        "creative_recommendations_json": creatives,
        "comparisons_json": comps,
        "evidence_refs_json": refs,
        "rationale": re.sub(r"\s+", " ", rationale),
        "_answer": answer if isinstance(answer, dict) else None,
    }


def to_csv_row(row: dict) -> dict:
    out = {}
    for c in COLUMNS:
        v = row[c]
        out[c] = json.dumps(v, ensure_ascii=False, separators=(",", ":")) if c.endswith("_json") else v
    return out
