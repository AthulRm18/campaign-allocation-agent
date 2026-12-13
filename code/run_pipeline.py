"""One command for the full submitted pipeline:

    python code/run_pipeline.py

  1. main.py                       agent over the 500 scored requests -> output.csv + traces
  2. evaluation/main.py --judge all  evaluator + independent Groq judge
  3. evaluation/select_reruns.py   flag failed / unanswered / repaired / luna draft-disagreeing cases (by rule)
  4. main.py --rerun ...           re-run them on the strong model with the findings as feedback;
                                   a rerun replaces the original only if it checks out at least as well
  5. evaluation/main.py --judge all  final evaluation.md + usage_report.md (unchanged cases are judged
                                   from the disk cache)
  6. evaluation/disagreement.py    LLM-vs-deterministic report incl. rerun outcomes
  7. evaluation/validate_output.py contract check of output.csv

Every step is resumable: finished cases and model responses are cached, and the OpenAI spend cap
(CAMPAIGN_USD_CAP, default $4.50) stops the run cleanly.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

CODE = Path(__file__).resolve().parent


def step(*args: str) -> None:
    cmd = [sys.executable, *args]
    print(">>", " ".join(args), flush=True)
    r = subprocess.run(cmd, cwd=CODE.parent)
    if r.returncode != 0:
        sys.exit(f"step failed ({r.returncode}): {' '.join(args)}")


def main():
    extra = sys.argv[1:]                      # e.g. --workers 5
    step(str(CODE / "main.py"), *extra)
    step(str(CODE / "evaluation" / "main.py"), "--judge", "all")
    step(str(CODE / "evaluation" / "select_reruns.py"))
    step(str(CODE / "main.py"), "--rerun", str(CODE / "evaluation" / "rerun_cases.json"), *extra)
    step(str(CODE / "evaluation" / "main.py"), "--judge", "all")
    step(str(CODE / "evaluation" / "disagreement.py"))
    step(str(CODE / "evaluation" / "validate_output.py"))


if __name__ == "__main__":
    main()
