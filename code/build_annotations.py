"""One-time LLM/VLM annotation pass (results cached in code/annotations/*.json).

    python code/build_annotations.py            # all three passes
    python code/build_annotations.py media      # only media notes (VLM)
    python code/build_annotations.py text       # only free-text classification
    python code/build_annotations.py compliance # only VLM creative-requirement checks

1. media_notes.json      Gemini watches every image / video in dataset/media and writes a
                         timestamped timeline, on-screen text, CTA, product reveal times, details.
2. limit_reasons.json    Gemini classifies every distinct ad-limit reason (signed vs provisional,
                         future window, block price, contribution terms, creative requirement,
                         test quote) so the agent can reason over them.
4. creative_compliance.json  Gemini (VLM) checks every served creative against each signed
                         placement requirement in force (e.g. "exactly one image", "show the
                         order-ahead message in the first 4 seconds").
3. measurement_definitions.json  Gemini labels each distinct outcome measurement definition as
                         authoritative (signed/final) or not (dashboard, placeholder, provisional).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE_DIR))

from agent.data import DataStore  # noqa: E402
from agent.llm import Gemini  # noqa: E402
from agent.prompts import COMPLIANCE_PROMPT, COMPLIANCE_SYSTEM, MEDIA_CAROUSEL_PROMPT, MEDIA_IMAGE_PROMPT, MEDIA_SYSTEM, MEDIA_VIDEO_PROMPT  # noqa: E402

ANN = CODE_DIR / "annotations"

LIMIT_SYSTEM = """You label free-text reasons attached to ad spend limits for a media-buying system.
For EACH input text return an object with:
 "kind": one of ["signed_current_clearance","provisional_or_superseded","future_window","backup_capacity",
          "indivisible_block","finance_terms","test_quote","creative_requirement","zero_room","other"],
 "applies_to_current_booking": true|false|null (false if the text itself says provisional, superseded,
          earlier, next window/release/cycle, not approved for the current booking, too late),
 "block_price_usd": number|null, "contribution_per_outcome_usd": number|null (before incentive),
 "creative_requirement": short string|null (what the served creative must show / must not show),
 "test_quote": object|null (per_arm_media_usd, setup_fee_usd, sample_per_arm, available_per_arm,
          start_date, reporting_lag_days - only fields stated),
 "summary": <= 20 words.
Return JSON: {"labels": [{"id": <input id>, ...}]}"""

MEAS_SYSTEM = """You label measurement-definition notes attached to outcome reports in a marketing
dataset. For EACH note decide whether a count carrying this note is an AUTHORITATIVE count of the
campaign's qualifying outcome (signed/final/reconciled review, a plain outcome definition, a randomized
pilot's final outcome) or NOT (dashboard exports, placeholders, provisional or duplicated rows,
planning-deck attributions, open reviews, partial windows, engagement/click proxies).
Return JSON: {"labels": [{"id": <input id>, "authoritative": true|false, "kind": "final|definition|provisional|
dashboard|planning_deck|proxy_metric|open_review|peer_definition|partial_window|other", "note": "<= 15 words"}]}"""


def _save(name: str, data: dict):
    ANN.mkdir(parents=True, exist_ok=True)
    (ANN / name).write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def _load(name: str) -> dict:
    p = ANN / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def media_pass(ds: DataStore, llm: Gemini):
    from google.genai import types
    from agent.media import media_part, media_parts, split_paths
    notes = _load("media_notes.json")
    paths = sorted({a["media_path"] for a in ds.ads.values() if a["media_path"]})
    for i, mp in enumerate(paths, 1):
        if mp in notes and "error" not in notes[mp]:
            continue
        try:
            files = split_paths(mp)
            is_video = len(files) == 1 and files[0].lower().endswith(".mp4")
            if is_video:
                part = media_part(ds, files[0])
                parts = [types.Part(inline_data=part.inline_data, video_metadata=types.VideoMetadata(fps=2)),
                         MEDIA_VIDEO_PROMPT]
            elif len(files) > 1:
                parts = media_parts(ds, mp) + [MEDIA_CAROUSEL_PROMPT.format(n=len(files))]
            else:
                parts = [media_part(ds, files[0]), MEDIA_IMAGE_PROMPT]
            out = llm.generate(system=MEDIA_SYSTEM, contents=parts, tag="media_annotation", max_output_tokens=6000)
            js = out["json"]
            if isinstance(js, list) and len(js) == 1 and isinstance(js[0], dict):
                js = js[0]
            notes[mp] = js
            print(f"[{i}/{len(paths)}] {mp} ok ({out['model']}, cached={out['cached']})", flush=True)
        except Exception as e:  # noqa: BLE001
            notes[mp] = {"error": str(e)[:300]}
            print(f"[{i}/{len(paths)}] {mp} ERROR {e}", flush=True)
        _save("media_notes.json", notes)


def _batched_labels(llm: Gemini, system: str, texts: list[str], tag: str, batch: int) -> dict:
    out = {}
    for start in range(0, len(texts), batch):
        chunk = texts[start:start + batch]
        payload = [{"id": i, "text": t} for i, t in enumerate(chunk)]
        res = llm.generate(system=system, contents=[json.dumps({"items": payload}, ensure_ascii=False)],
                           tag=tag, max_output_tokens=16000)
        for lab in (res["json"] or {}).get("labels", []):
            try:
                idx = int(lab.pop("id"))
                out[chunk[idx]] = lab
            except (KeyError, ValueError, IndexError):
                continue
        print(f"{tag}: {min(start + batch, len(texts))}/{len(texts)}", flush=True)
    return out


def text_pass(ds: DataStore, llm: Gemini):
    reasons = sorted({r["reason"] for r in ds.ad_limits if r["reason"]})
    labels = _load("limit_reasons.json")
    todo = [r for r in reasons if r not in labels]
    if todo:
        labels.update(_batched_labels(llm, LIMIT_SYSTEM, todo, "limit_reason_labels", 40))
        _save("limit_reasons.json", labels)
    defs = sorted({r["measurement_definition"] for r in ds.outcomes if r["measurement_definition"]})
    mlabels = _load("measurement_definitions.json")
    todo = [d for d in defs if d not in mlabels]
    if todo:
        mlabels.update(_batched_labels(llm, MEAS_SYSTEM, todo, "measurement_labels", 60))
        _save("measurement_definitions.json", mlabels)


def compliance_verdict(js: dict) -> dict:
    """Deterministic verdict from the VLM's per-condition checks: every 'must' and 'must_not'
    condition has to be met; 'allowed' items never fail a creative."""
    conds = [c for c in (js.get("conditions") or []) if isinstance(c, dict)]
    binding = [c for c in conds if c.get("type") in ("must", "must_not")]
    if not binding:
        return {"satisfies": None, "evidence": "note sets no creative condition"}
    failed = [c for c in binding if c.get("met") is False]
    unknown = [c for c in binding if c.get("met") is None]
    if failed:
        return {"satisfies": False, "evidence": "; ".join(f"{c.get('condition')}: {c.get('evidence')}" for c in failed)}
    if unknown:
        return {"satisfies": None, "evidence": "; ".join(f"{c.get('condition')}: unclear" for c in unknown)}
    return {"satisfies": True, "evidence": "; ".join(f"{c.get('condition')}: {c.get('evidence')}" for c in binding)}


def compliance_pass(ds: DataStore, llm: Gemini):
    """VLM check of every (served creative, signed creative requirement) pair in force for a request."""
    import csv
    from google.genai import types
    from agent import annotations
    from agent.media import media_part, media_parts, split_paths
    from agent.metrics import RequestSpec, visible_ad_limits
    from agent.annotations import compliance_key
    from agent.tools import played_window
    labels = _load("limit_reasons.json")
    out = _load("creative_compliance.json")
    todo = {}
    for f in ("marketing_requests.csv", "sample_marketing_requests.csv"):
        for r in csv.DictReader(open(ds.dir / f, encoding="utf-8")):
            req = RequestSpec.from_row(r)
            for sc in ds.scopes_by_case.get(req.case_id, []):
                if not sc["eligible"]:
                    continue
                for ad_id, lim in visible_ad_limits(ds, req, sc["scope_id"]).items():
                    if (labels.get(lim["reason"]) or {}).get("creative_requirement") and ad_id in ds.ads:
                        played = played_window(ds, req, ad_id, sc["scope_id"])
                        k = compliance_key(ds.ads[ad_id], lim["reason"], played)
                        if k not in out or "error" in out[k]:
                            todo[k] = (ds.ads[ad_id], lim["reason"], played)
    for i, (k, (ad, reason, played)) in enumerate(sorted(todo.items()), 1):
        files = split_paths(ad["media_path"])
        kind = ("text only" if not files else "video" if files[0].endswith(".mp4") and len(files) == 1
                else f"carousel of {len(files)} images" if len(files) > 1 else "single image")
        try:
            parts = []
            if kind == "video":
                p0 = media_part(ds, files[0])
                parts = [types.Part(inline_data=p0.inline_data, video_metadata=types.VideoMetadata(fps=2))]
            elif files:
                parts = media_parts(ds, ad["media_path"])
            notes = annotations.media_notes(ad["media_path"]) if files else None
            prompt = COMPLIANCE_PROMPT.format(ad_id=ad["ad_id"], media_kind=kind, copy=ad["ad_copy"], cta=ad["cta"],
                                              reason=reason, notes=json.dumps(notes, ensure_ascii=False)[:3000])
            if played:
                prompt += (f"\nIMPORTANT: in this placement ONLY the portion {played} of the video played "
                           f"(from the delivery's segment reports). Viewers never saw anything outside {played}: "
                           f"judge every condition (length, what is shown, what is absent) on that window alone.")
            res = llm.generate(system=COMPLIANCE_SYSTEM, contents=parts + [prompt], tag="creative_compliance",
                               max_output_tokens=2000)
            js = res["json"]
            if isinstance(js, list) and js and isinstance(js[0], dict):
                js = js[0]
            out[k] = {**js, **compliance_verdict(js), "media_kind": kind, "model": res["model"]}
            if played:
                out[k]["played_window"] = played
            print(f"[{i}/{len(todo)}] {ad['ad_id']} played={played} satisfies={out[k]['satisfies']} ({res['model']})", flush=True)
        except Exception as e:  # noqa: BLE001
            out[k] = {"error": str(e)[:300]}
            print(f"[{i}/{len(todo)}] {ad['ad_id']} ERROR {e}", flush=True)
        _save("creative_compliance.json", out)


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    ds, llm = DataStore(), Gemini()
    if not llm.available:
        sys.exit("GEMINI_API_KEY not found (env or code/.env)")
    if which in ("all", "text"):
        text_pass(ds, llm)
    if which in ("all", "media"):
        media_pass(ds, llm)
    if which in ("all", "compliance"):
        compliance_pass(ds, llm)
