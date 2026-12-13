"""LLM-produced annotations of free-text fields (cached JSON shipped with the code).

`build_annotations.py` asks Gemini to classify every distinct measurement definition and
ad-limit reason once; at run time we only read the cache. Missing entries -> None, and the
caller falls back to its deterministic default.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

ANN_DIR = Path(__file__).resolve().parent.parent / "annotations"


@lru_cache(maxsize=None)
def _load(name: str) -> dict:
    p = ANN_DIR / name
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def measurement_label(text: str) -> dict | None:
    return _load("measurement_definitions.json").get(text)


def limit_label(text: str) -> dict | None:
    return _load("limit_reasons.json").get(text)


def media_notes(media_path: str) -> dict | None:
    v = _load("media_notes.json").get(media_path)
    if isinstance(v, list) and len(v) == 1 and isinstance(v[0], dict):
        v = v[0]
    if isinstance(v, dict) and "error" in v:
        return None
    return v


def compliance_key(ad: dict, reason: str, played: str | None = None) -> str:
    k = (ad.get("media_path") or f"TEXT:{ad.get('ad_copy')}") + "||" + (reason or "")
    return k + (f"||played {played}" if played else "")


def creative_compliance(ad: dict, reason: str, played: str | None = None) -> dict | None:
    """VLM verdict on whether this served creative (or the portion that played) satisfies a
    signed placement note."""
    key = compliance_key(ad, reason, played)
    v = _load("creative_compliance.json").get(key)
    return None if (v is None or "error" in v) else v
