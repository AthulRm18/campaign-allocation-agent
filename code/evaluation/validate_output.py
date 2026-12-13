"""Contract check of output.csv against SUBMISSION.md and dataset/output_json.md. Read-only:
it never modifies the CSV (fix the solution and rerun instead).

    python code/evaluation/validate_output.py [path/to/output.csv]
Exit code 0 = all checks pass.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
HEADER = ["case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json",
          "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale"]
JSON_COLS = [c for c in HEADER if c.endswith("_json")]
STATUSES = {"confirmed", "pending", "unavailable", "partial_window", "projected"}


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def check(path: Path) -> list[str]:
    errs: list[str] = []
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        return [f"not UTF-8: {e}"]
    if raw.startswith(b"\xef\xbb\xbf"):
        errs.append("file starts with a UTF-8 BOM")
    if b"\r" in raw:
        errs.append("CR characters found (line endings must be LF)")
    if not raw.endswith(b"\n"):
        errs.append("file does not end with LF")
    reader = csv.reader(io.StringIO(text, newline=""))
    header = next(reader)
    if header != HEADER:
        errs.append(f"header mismatch: {header}")
    recs = list(reader)
    reqs = {r["case_id"]: r for r in csv.DictReader(open(REPO / "dataset" / "marketing_requests.csv", encoding="utf-8"))}
    ids = [r[0] for r in recs]
    if len(recs) != len(reqs):
        errs.append(f"{len(recs)} data records, expected {len(reqs)}")
    if len(set(ids)) != len(ids):
        errs.append(f"duplicate case_ids: {sorted({i for i in ids if ids.count(i) > 1})[:10]}")
    if set(ids) != set(reqs):
        errs.append(f"case_id mismatch: missing {sorted(set(reqs) - set(ids))[:10]}, extra {sorted(set(ids) - set(reqs))[:10]}")

    for rec in recs:
        if len(rec) != len(HEADER):
            errs.append(f"{rec[:1]}: {len(rec)} fields")
            continue
        row = dict(zip(HEADER, rec))
        cid = row["case_id"]
        cells = {}
        for col in JSON_COLS:
            cell = row[col]
            if "\n" in cell or "\r" in cell:
                errs.append(f"{cid}.{col}: multi-line JSON")
            try:
                v = json.loads(cell)
            except json.JSONDecodeError as e:
                errs.append(f"{cid}.{col}: invalid JSON ({e})")
                continue
            if not isinstance(v, list) or not all(isinstance(x, dict) for x in v):
                errs.append(f"{cid}.{col}: not an array of objects")
                continue
            if cell != json.dumps(v, ensure_ascii=False, separators=(",", ":")):
                errs.append(f"{cid}.{col}: JSON not compact")
            cells[col] = v
        try:
            unalloc = float(row["unallocated_budget_usd"])
        except ValueError:
            errs.append(f"{cid}: unallocated_budget_usd not numeric")
            unalloc = None
        if not row["rationale"].strip():
            errs.append(f"{cid}: empty rationale")
        if "\n" in row["rationale"]:
            errs.append(f"{cid}: multi-line rationale")

        allocs = cells.get("allocations_json", [])
        for a in allocs:
            if not (isinstance(a.get("ad_variant_id"), str) and isinstance(a.get("scope"), dict)
                    and isinstance(a["scope"].get("scope_id"), str) and _num(a.get("allocation_usd"))
                    and a["allocation_usd"] >= 0):
                errs.append(f"{cid}: malformed allocation {a}")
        if unalloc is not None and cid in reqs:
            total = sum(a.get("allocation_usd", 0) for a in allocs if _num(a.get("allocation_usd"))) + unalloc
            if abs(total - float(reqs[cid]["budget_usd"])) > 0.011:
                errs.append(f"{cid}: allocations + unallocated = {total:.2f} != budget {reqs[cid]['budget_usd']}")

        for m in cells.get("decision_metrics_json", []):
            for side in ("primary", "secondary"):
                x = m.get(side)
                if not isinstance(x, dict):
                    errs.append(f"{cid}: decision metric missing {side}")
                    continue
                st = x.get("status")
                if st not in STATUSES:
                    errs.append(f"{cid}: {side} status {st!r}")
                if st in ("pending", "unavailable") and x.get("value") is not None:
                    errs.append(f"{cid}: {side} is {st} but value is {x.get('value')!r} (must be null)")
                if st == "confirmed" and not _num(x.get("value")):
                    errs.append(f"{cid}: {side} confirmed but value {x.get('value')!r} is not a number")
                if side == "secondary":
                    if x.get("meets_limit") not in (True, False, None):
                        errs.append(f"{cid}: meets_limit {x.get('meets_limit')!r}")
                    if st in ("pending", "unavailable") and x.get("meets_limit") is not None:
                        errs.append(f"{cid}: secondary {st} but meets_limit {x.get('meets_limit')!r}")

        for c in cells.get("comparisons_json", []):
            for k in ("arms", "varied", "held_fixed"):
                if not (isinstance(c.get(k), list) and all(isinstance(s, str) for s in c[k])):
                    errs.append(f"{cid}: comparison {k} is not a list of strings")
            if c.get("status") == "analyzed" and not c.get("comparison_id"):
                errs.append(f"{cid}: analyzed comparison without comparison_id")
            if c.get("status") == "proposed":
                if c.get("comparison_id") is not None:
                    errs.append(f"{cid}: proposed comparison with a comparison_id")
                if not c.get("decision_rule"):
                    errs.append(f"{cid}: proposed comparison without decision_rule")
            if c.get("status") not in ("analyzed", "proposed"):
                errs.append(f"{cid}: comparison status {c.get('status')!r}")
        for e in cells.get("evidence_refs_json", []):
            if not (isinstance(e.get("source_id"), str) and isinstance(e.get("detail"), str)):
                errs.append(f"{cid}: malformed evidence ref {e}")
        for r in cells.get("creative_recommendations_json", []):
            if not (r.get("element") and r.get("proposed_change")):
                errs.append(f"{cid}: creative recommendation missing element/proposed_change")
    return errs


def main(argv=None):
    path = Path((argv or sys.argv[1:] or [str(REPO / "output.csv")])[0])
    errs = check(path)
    print(f"{path}: {'PASS' if not errs else f'{len(errs)} problems'}")
    for e in errs[:50]:
        print(" -", e)
    sys.exit(1 if errs else 0)


if __name__ == "__main__":
    main()
