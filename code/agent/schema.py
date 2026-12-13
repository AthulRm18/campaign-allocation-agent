"""Structured-output contract for one agent turn.

OpenAI strict JSON-schema mode needs closed objects (every key required, no free-form maps),
so maps such as unit_values are sent as [{"key", "usd"}] lists and tool arguments are flat
nullable fields. `normalize_response` turns a schema-shaped answer back into the dict shape the
verifier / allocator / writer use, and leaves an already-dict-shaped answer (Gemini JSON mode)
untouched, so every provider goes through the same downstream code.
"""
from __future__ import annotations

from typing import Any


def _nullable(t: str) -> dict:
    return {"type": [t, "null"]}


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_STR_LIST = {"type": "array", "items": {"type": "string"}}
_KEY_USD = {"type": "array", "items": _obj({"key": {"type": "string"}, "usd": {"type": "number"}})}

CONSTRAINTS = _obj({
    "excluded_scopes": _STR_LIST,
    "excluded_ads": _STR_LIST,
    "excluded_pairs": _STR_LIST,
    "allowed_scopes": _STR_LIST,
    "allowed_ads": _STR_LIST,
    "min_outcomes": _nullable("integer"),
    "shared_caps": {"type": "array", "items": _obj({
        "ad_ids": _STR_LIST, "scope_ids": _STR_LIST, "cap_usd": {"type": "number"}})},
    "scope_cap_overrides": _KEY_USD,
    "ad_cap_overrides": _KEY_USD,
    "unit_values": _KEY_USD,
    "budget_override": _nullable("number"),
    "blocks": {"type": "array", "items": _obj({
        "ad_id": {"type": "string"}, "scope_id": {"type": "string"},
        "price_usd": {"type": "number"}, "unit_value_usd": _nullable("number")})},
    "max_blocks": _nullable("integer"),
    "require_positive_net": _nullable("boolean"),
})

QUOTE = _obj({
    "per_arm_media_usd": _nullable("number"),
    "setup_fee_usd": _nullable("number"),
    "arms": _nullable("integer"),
    "sample_per_arm": _nullable("number"),
    "available_per_arm": _nullable("number"),
    "delivered_per_arm_per_day": _nullable("number"),
    "start_date": _nullable("string"),
    "review_days": _nullable("number"),
    "result_needed_by": _nullable("string"),
    "source_id": _nullable("string"),
})

TOOL_CALL = _obj({
    "name": {"type": "string", "enum": ["run_allocator", "calculate", "get_delivery",
                                        "inspect_media", "test_feasibility"]},
    "constraints": {"anyOf": [{"$ref": "#/$defs/constraints"}, {"type": "null"}]},
    "expression": _nullable("string"),
    "delivery_id": _nullable("string"),
    "ad_id": _nullable("string"),
    "question": _nullable("string"),
    "quote": {"anyOf": [{"$ref": "#/$defs/quote"}, {"type": "null"}]},
})

FINAL = _obj({
    "constraints": {"$ref": "#/$defs/constraints"},
    "creative_recommendations": {"type": "array", "items": _obj({
        "ad_variant_id": _nullable("string"), "element": {"type": "string"},
        "proposed_change": {"type": "string"}, "reference": _nullable("string"),
        "reason": {"type": "string"}, "source_id": _nullable("string")})},
    "comparisons": {"type": "array", "items": _obj({
        "status": {"type": "string", "enum": ["analyzed", "proposed"]},
        "comparison_id": _nullable("string"),
        "arms": _STR_LIST, "varied": _STR_LIST, "held_fixed": _STR_LIST,
        "finding": _nullable("string"), "decision_rule": _nullable("string"),
        "test_quote": {"anyOf": [{"$ref": "#/$defs/quote"}, {"type": "null"}]}})},
    "evidence_notes": {"type": "array", "items": _obj({
        "source_id": {"type": "string"}, "detail": {"type": "string"}})},
    "answer": {"type": "array", "items": _obj({
        "name": {"type": "string"}, "value": {"type": ["number", "string", "null"]}})},
    "sub_questions": {"type": "array", "items": _obj({
        "ask": {"type": "string"}, "answer": {"type": "string"}})},
    "rationale": {"type": "string"},
})

AGENT_SCHEMA = {
    "type": "object",
    "properties": {
        "analysis": {"type": "string"},
        "tool_calls": {"type": "array", "items": TOOL_CALL},
        "final": {"anyOf": [{"$ref": "#/$defs/final"}, {"type": "null"}]},
    },
    "required": ["analysis", "tool_calls", "final"],
    "additionalProperties": False,
    "$defs": {"constraints": CONSTRAINTS, "quote": QUOTE, "final": FINAL},
}


# ---------------------------------------------------------------------- normalisation
def _drop_nulls(d: dict) -> dict:
    return {k: v for k, v in d.items() if v is not None}


def _kv_to_dict(v: Any) -> dict:
    if isinstance(v, dict):
        return v
    out = {}
    for item in v or []:
        if isinstance(item, dict) and item.get("key") is not None and item.get("usd") is not None:
            out[str(item["key"])] = item["usd"]
    return out


def normalize_constraints(c: Any) -> dict:
    if not isinstance(c, dict):
        return {}
    out: dict = {}
    for k in ("excluded_scopes", "excluded_ads", "excluded_pairs", "allowed_scopes", "allowed_ads"):
        if c.get(k):                       # empty list = "not used" (an empty allow-list would block all)
            out[k] = list(c[k])
    for k in ("min_outcomes", "budget_override", "max_blocks", "require_positive_net"):
        if c.get(k) is not None:
            out[k] = c[k]
    caps = []
    for s in c.get("shared_caps") or []:
        if isinstance(s, dict):
            s = dict(s)
            if not s.get("scope_ids"):
                s["scope_ids"] = None
            caps.append(s)
    if caps:
        out["shared_caps"] = caps
    for k in ("scope_cap_overrides", "ad_cap_overrides", "unit_values"):
        d = _kv_to_dict(c.get(k))
        if d:
            out[k] = d
    blocks = [_drop_nulls(b) for b in c.get("blocks") or [] if isinstance(b, dict)]
    if blocks:
        out["blocks"] = blocks
    return out


def _tool_args(call: dict) -> dict:
    if isinstance(call.get("args"), dict):          # legacy {"name", "args"} shape
        return call["args"]
    name = call.get("name")
    if name == "run_allocator":
        return {"constraints": call.get("constraints") or {}}
    if name == "calculate":
        return {"expression": call.get("expression") or ""}
    if name == "get_delivery":
        return {"delivery_id": call.get("delivery_id") or ""}
    if name == "inspect_media":
        return {"ad_id": call.get("ad_id") or "", "question": call.get("question") or ""}
    if name == "test_feasibility":
        return {"quote": _drop_nulls(call.get("quote") or {})}
    return {}


def normalize_response(js: Any) -> dict:
    if not isinstance(js, dict):
        return {}
    out = dict(js)
    calls = []
    for c in js.get("tool_calls") or []:
        if isinstance(c, dict):
            args = _tool_args(c)
            if c.get("name") == "run_allocator":
                args = {"constraints": normalize_constraints(args.get("constraints"))}
            calls.append({"name": c.get("name"), "args": args})
    out["tool_calls"] = calls
    f = js.get("final")
    if isinstance(f, dict):
        f = dict(f)
        f["constraints"] = normalize_constraints(f.get("constraints"))
        f["creative_recommendations"] = [_drop_nulls(x) for x in f.get("creative_recommendations") or []
                                         if isinstance(x, dict)]
        comps = []
        for x in f.get("comparisons") or []:
            if isinstance(x, dict):
                x = dict(x)
                if isinstance(x.get("test_quote"), dict):
                    x["test_quote"] = _drop_nulls(x["test_quote"]) or None
                comps.append(_drop_nulls(x))
        f["comparisons"] = comps
        ans = f.get("answer")
        if isinstance(ans, list):
            f["answer"] = {str(a["name"]): a.get("value") for a in ans if isinstance(a, dict) and a.get("name")}
        out["final"] = f
    return out
