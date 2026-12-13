"""Run the campaign agent over a request file and write output.csv.

    python code/main.py                       # 500 scored requests -> ./output.csv
    python code/main.py --sample              # 37 sample requests  -> code/cache/sample_output_pred.csv
    python code/main.py --cases case_36,case_54 --out /tmp/x.csv
    python code/main.py --no-llm              # deterministic engine only (ablation / fallback)
    python code/main.py --provider gemini     # Gemini agent instead of the default OpenAI agent

Resumable: every case finished by the LLM is cached in code/cache/rows/<run>/<model>/<case_id>.json
and skipped on the next run (--fresh ignores that cache). If the OpenAI spend cap
(CAMPAIGN_USD_CAP, default $4.50) would be passed, the run stops cleanly, keeps every finished
case, and writes no partial output CSV unless --allow-partial is given.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE_DIR))

from agent.agent import CampaignAgent  # noqa: E402
from agent.data import DataStore, REPO_ROOT  # noqa: E402
from agent.llm import Gemini  # noqa: E402
from agent.llm_openai import DEFAULT_STRONG_MODEL, BudgetExceeded, OpenAIChat  # noqa: E402
from agent.writer import COLUMNS, to_csv_row  # noqa: E402


_JUDGE = {"llm": None}


def _judge_verdict(ds, req_row: dict, csv_row: dict, trace: dict, model: str | None = None):
    """Independent judge verdict (pass|warn|fail, judge model) for one attempt; (None, None) if unavailable.
    The same single judge as evaluation/main.py, so both attempts of a case are compared by one model."""
    from evaluation.main import judge_cases, make_judge
    if _JUDGE["llm"] is None:
        _JUDGE["llm"] = make_judge()
    if not _JUDGE["llm"].available:
        return None, None, []
    cid = req_row["case_id"]
    j = judge_cases(ds, _JUDGE["llm"], {cid: req_row}, {cid: csv_row}, {cid: trace}, [cid], model=model).get(cid)
    if not isinstance(j, dict) or "verdict" not in j:
        return None, None, []
    from evaluation.main import unanswered
    return j.get("verdict"), j.get("judge_model"), unanswered(j)


def quality(ds, req_row: dict, row: dict, trace: dict, judge_model: str | None = None) -> tuple[tuple, str, str | None]:
    """Rank one attempt (lower is better) on the evaluator's evidence/reasoning/decision checks, the
    validator and the judge verdict ONLY. Agreement with the deterministic draft is not scored: that
    finding is informational and is excluded here."""
    from evaluation.main import review_case
    csv_row = to_csv_row(row)
    rv = review_case(ds, req_row, csv_row, trace)
    items = [(lvl, m) for v in rv["checks"].values() for lvl, m in v if lvl != "info"]
    ev_rank = 2 if any(l == "error" for l, _ in items) else 1 if items else 0
    val = trace.get("validation") or []
    errs = sum(1 for x in val if x.get("level") == "error")
    warns = len(val) - errs
    jv, jm, unans = _judge_verdict(ds, req_row, csv_row, trace, model=judge_model)
    j_rank = {"pass": 0, "warn": 1, "fail": 2}.get(jv, 1)
    if unans and ev_rank == 0:
        ev_rank = 1                       # an unanswered ask is an evaluator warning (as in evaluation.md)
    label = (f"{['PASS', 'WARN', 'FAIL'][ev_rank]}/judge {jv or 'n/a'}"
             + (f", {len(unans)} unanswered ask(s)" if unans else ""))
    return (ev_rank, errs, j_rank, len(unans), len(items), warns), label, jm


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true", help="run the 37 sample requests")
    ap.add_argument("--requests", help="request CSV inside dataset/ (default marketing_requests.csv)")
    ap.add_argument("--cases", help="comma-separated case_ids to run")
    ap.add_argument("--out", help="output CSV path")
    ap.add_argument("--traces", help="trace directory")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--provider", choices=["openai", "gemini"], default="openai")
    ap.add_argument("--model", help="agent model id (default: provider default)")
    ap.add_argument("--strong-model", help="OpenAI model for rule-heavy cases (default gpt-6.1-terra)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--fresh", action="store_true", help="ignore cached per-case results")
    ap.add_argument("--rerun", help="JSON {case_id: [review notes]}: re-run these cases on the strong model with the "
                                    "notes as feedback; all other cases come from the per-case cache")
    ap.add_argument("--allow-partial", action="store_true",
                    help="on a budget stop, fill unfinished cases with the deterministic engine and write the CSV")
    args = ap.parse_args(argv)

    ds = DataStore()
    req_file = args.requests or ("sample_marketing_requests.csv" if args.sample else "marketing_requests.csv")
    rows = ds.load_requests(req_file)
    if args.cases:
        want = set(args.cases.split(","))
        rows = [r for r in rows if r["case_id"] in want]
    run_name = "sample" if args.sample else ("scored" if req_file == "marketing_requests.csv" else Path(req_file).stem)
    out = Path(args.out) if args.out else (REPO_ROOT / "output.csv" if run_name == "scored" and not args.cases
                                           else CODE_DIR / "cache" / f"{run_name}_output_pred.csv")
    trace_dir = Path(args.traces) if args.traces else CODE_DIR / "traces" / run_name
    llm = None
    if not args.no_llm:
        if args.provider == "openai":
            llm = OpenAIChat(model=args.model)
            llm.strong_model = args.strong_model or DEFAULT_STRONG_MODEL
        else:
            llm = Gemini(model=args.model)
        if not llm.available:
            print(f"WARNING: no API key for {args.provider} - running the deterministic engine only.", file=sys.stderr)
            llm = None
    agent = CampaignAgent(ds, llm, trace_dir)

    # per-case result cache -> resumable runs that never re-bill finished cases
    row_dir = CODE_DIR / "cache" / "rows" / run_name / (llm.model if llm else "deterministic")
    row_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, dict] = {}
    statuses: dict[str, str] = {}
    if llm is not None and not args.fresh:
        for r in rows:
            p = row_dir / f"{r['case_id']}.json"
            if p.exists():
                c = json.loads(p.read_text(encoding="utf-8"))
                results[r["case_id"]], statuses[r["case_id"]] = c["row"], c["status"]
    if args.rerun:
        notes = json.loads(Path(args.rerun).read_text(encoding="utf-8"))
        agent.rerun_notes = {k: list(v) for k, v in notes.items()}
        sup = trace_dir / "superseded"
        sup.mkdir(parents=True, exist_ok=True)
        originals: dict[str, tuple[dict, str]] = {}
        for cid in notes:
            if cid in results:
                originals[cid] = (results[cid], statuses[cid])
            results.pop(cid, None)
            statuses.pop(cid, None)
            old = trace_dir / f"{cid}.json"
            if old.exists():          # keep the first attempt: its tokens are part of this run's cost
                old.replace(sup / f"{cid}.json")
    todo = [r for r in rows if r["case_id"] not in results]
    if results:
        print(f"resuming: {len(results)} cases cached in {row_dir.name}, {len(todo)} to run", flush=True)

    t0 = time.time()
    stopped = None
    ex = ThreadPoolExecutor(max_workers=max(1, args.workers))
    futs = {ex.submit(agent.run, r): r["case_id"] for r in todo}
    try:
        for i, f in enumerate(as_completed(futs), 1):
            cid = futs[f]
            try:
                row, trace = f.result()
            except BudgetExceeded as e:
                if stopped is None:
                    stopped = str(e)
                    print(f"BUDGET STOP: {e} - cancelling remaining cases", flush=True)
                    for g in futs:
                        g.cancel()
                continue
            results[cid] = row
            statuses[cid] = trace["status"]
            if trace["status"] == "llm":
                (row_dir / f"{cid}.json").write_text(json.dumps({"status": trace["status"], "row": row},
                                                                ensure_ascii=False), encoding="utf-8")
            errs = [x for x in trace["validation"] if x["level"] == "error"]
            spent = f" spent=${llm.ledger.spent:.4f}" if hasattr(llm, "ledger") else ""
            print(f"[{i}/{len(todo)}] {cid} {trace['status'][:40]} allocs={len(row['allocations_json'])} "
                  f"unalloc={row['unallocated_budget_usd']} errors={len(errs)} {trace['seconds']}s{spent}", flush=True)
    finally:
        ex.shutdown(wait=True, cancel_futures=True)

    if args.rerun:
        # keep a rerun only if it checks out at least as well as the original attempt
        req_by_id = {r["case_id"]: r for r in rows}
        outcomes = {}
        sup = trace_dir / "superseded"
        for cid in agent.rerun_notes:
            if cid not in originals:
                continue
            o_row, o_status = originals[cid]
            o_trace_p, n_trace_p = sup / f"{cid}.json", trace_dir / f"{cid}.json"
            o_trace = json.loads(o_trace_p.read_text(encoding="utf-8")) if o_trace_p.exists() else {}
            rec = {"notes": agent.rerun_notes[cid]}
            if cid in results and n_trace_p.exists():
                n_trace = json.loads(n_trace_p.read_text(encoding="utf-8"))
                n_q, n_v, jm = quality(ds, req_by_id[cid], results[cid], n_trace)
                # the original is judged by the same model as the rerun, so the verdicts are comparable
                o_q, o_v, _ = quality(ds, req_by_id[cid], o_row, o_trace, judge_model=jm)
                rec["original"] = {"verdict": o_v, "rank": o_q}
                rec["rerun"] = {"verdict": n_v, "rank": n_q, "status": statuses[cid]}
                keep_new = statuses[cid] == "llm" and n_q <= o_q
                rec["kept"] = "rerun" if keep_new else "original (rerun checked out worse)"
            else:
                o_q, o_v, _ = quality(ds, req_by_id[cid], o_row, o_trace)
                rec["original"] = {"verdict": o_v, "rank": o_q}
                keep_new = False
                rec["kept"] = "original (rerun did not complete)"
            if not keep_new:
                results[cid], statuses[cid] = o_row, o_status
                if n_trace_p.exists():
                    n_trace_p.replace(sup / f"{cid}.rerun_rejected.json")
                if o_trace_p.exists():
                    o_trace_p.replace(n_trace_p)
                (row_dir / f"{cid}.json").write_text(json.dumps({"status": o_status, "row": o_row},
                                                                ensure_ascii=False), encoding="utf-8")
            outcomes[cid] = rec
        (trace_dir / "_rerun_outcomes.json").write_text(json.dumps(outcomes, indent=1), encoding="utf-8")
        kept = Counter(v["kept"].split(" ")[0] for v in outcomes.values())
        print(f"rerun outcomes: {dict(kept)}", flush=True)

    missing = [r for r in rows if r["case_id"] not in results]
    if missing:
        print(f"{len(missing)} cases unfinished ({'budget stop' if stopped else 'errors'}).", flush=True)
        if not args.allow_partial:
            print("No CSV written; re-run the same command to resume (finished cases are cached).", flush=True)
            sys.exit(2)
        fallback = CampaignAgent(ds, None, trace_dir)
        for r in missing:
            row, trace = fallback.run(r)
            results[r["case_id"]], statuses[r["case_id"]] = row, "deterministic_fallback_after_budget_stop"

    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        for r in rows:  # keep request order
            w.writerow(to_csv_row(results[r["case_id"]]))
    summary = {"run": run_name, "requests": len(rows), "output": str(out), "seconds": round(time.time() - t0, 1),
               "status_counts": {s: list(statuses.values()).count(s) for s in set(statuses.values())},
               "provider": getattr(llm, "provider", None), "model": llm.model if llm else None,
               "openai_spent_usd_total": round(llm.ledger.spent, 4) if hasattr(llm, "ledger") else None,
               "budget_stop": stopped,
               "usage_records_this_run": len(llm.session_usage) if llm else 0}
    (trace_dir / "_run_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    if llm:
        (trace_dir / "_usage.jsonl").write_text("".join(json.dumps(u) + "\n" for u in llm.session_usage), encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
