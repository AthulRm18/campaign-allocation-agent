"""Read-only access to the challenge dataset (CSV requests, briefs, SQLite reports).

Everything is loaded into memory once; all queries are pure Python so the agent's
tools are fast, deterministic and easy to trace.
"""
from __future__ import annotations

import csv
import os
import sqlite3
from collections import defaultdict
from functools import cached_property
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = REPO_ROOT / "dataset"


def _rows(db_path: Path, table: str) -> list[dict]:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(f'SELECT * FROM "{table}"')]
    finally:
        con.close()


class DataStore:
    def __init__(self, dataset_dir: str | os.PathLike | None = None):
        self.dir = Path(dataset_dir or os.environ.get("CAMPAIGN_DATASET_DIR", DEFAULT_DATASET))
        d = self.dir
        self.ads = {r["ad_id"]: r for r in _rows(d / "ads.sqlite", "ads")}
        self.scopes = {r["scope_id"]: r for r in _rows(d / "case_scopes.sqlite", "case_scopes")}
        self.deliveries = {r["delivery_id"]: r for r in _rows(d / "delivery_report.sqlite", "delivery_report")}
        self.outcomes = _rows(d / "outcome_reports.sqlite", "outcome_reports")
        self.secondary = _rows(d / "secondary_reports.sqlite", "secondary_reports")
        self.ad_limits = _rows(d / "ad_limits.sqlite", "ad_limits")
        self.ab_tests = _rows(d / "ab_tests.sqlite", "ab_tests")
        self.video_segments = _rows(d / "video_segment_metrics.sqlite", "video_segment_metrics")

        self.scopes_by_case: dict[str, list[dict]] = defaultdict(list)
        for s in self.scopes.values():
            if s["case_id"]:
                self.scopes_by_case[s["case_id"]].append(s)
        self.deliveries_by_scope: dict[str, list[dict]] = defaultdict(list)
        for dl in self.deliveries.values():
            self.deliveries_by_scope[dl["scope_id"]].append(dl)
        for v in self.deliveries_by_scope.values():
            v.sort(key=lambda x: (x["delivery_date"], x["delivery_id"]))
        self.outcomes_by_delivery: dict[str, list[dict]] = defaultdict(list)
        for r in self.outcomes:
            self.outcomes_by_delivery[r["delivery_id"]].append(r)
        self.secondary_by_delivery: dict[str, list[dict]] = defaultdict(list)
        for r in self.secondary:
            self.secondary_by_delivery[r["delivery_id"]].append(r)
        self.limits_by_scope: dict[str, list[dict]] = defaultdict(list)
        for r in self.ad_limits:
            self.limits_by_scope[r["scope_id"]].append(r)
        self.ab_by_delivery: dict[str, list[dict]] = defaultdict(list)
        self.ab_by_comparison: dict[str, list[dict]] = defaultdict(list)
        for r in self.ab_tests:
            self.ab_by_delivery[r["delivery_id"]].append(r)
            self.ab_by_comparison[r["comparison_id"]].append(r)
        self.segments_by_delivery: dict[str, list[dict]] = defaultdict(list)
        for r in self.video_segments:
            self.segments_by_delivery[r["delivery_id"]].append(r)
        for v in self.segments_by_delivery.values():
            v.sort(key=lambda x: x["segment_start_ms"])

    # ------------------------------------------------------------------ requests
    @cached_property
    def requests(self) -> dict[str, dict]:
        out = {}
        for f in ("marketing_requests.csv", "sample_marketing_requests.csv"):
            p = self.dir / f
            if p.exists():
                for r in csv.DictReader(open(p, encoding="utf-8")):
                    r["_source_file"] = f
                    out[r["case_id"]] = r
        return out

    def load_requests(self, filename: str) -> list[dict]:
        return list(csv.DictReader(open(self.dir / filename, encoding="utf-8")))

    @cached_property
    def briefs(self) -> dict[str, str]:
        """campaign_id -> brief markdown."""
        out = {}
        for p in sorted((self.dir / "campaign_briefs").glob("*.md")):
            text = p.read_text(encoding="utf-8")
            import re
            m = re.search(r"campaign_\d+", text)
            if m:
                out[m.group(0)] = text
        return out

    def media_abspath(self, media_path: str) -> Path | None:
        if not media_path:
            return None
        p = self.dir / media_path
        return p if p.exists() else None
