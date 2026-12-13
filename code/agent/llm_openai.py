"""OpenAI client for the planning agent: strict structured outputs, prompt-cache-friendly
message order, a persistent dollar ledger with a hard cap, disk cache and retries.

* Key: OPENAI_API_KEY from the environment or code/.env (never logged or written anywhere).
* Message order is [system (static, byte-identical on every call), user pack, ...] and the
  response schema is constant, so OpenAI's automatic prompt caching discounts the shared prefix.
* Every live response's usage (prompt, cached, completion, reasoning tokens) is priced and added
  to cache/openai_ledger.json. A call is refused (BudgetExceeded) if spent + its worst-case cost
  would pass the cap (CAMPAIGN_USD_CAP, default 4.50), so the cap can never be crossed.
* Responses are cached on disk by a hash of (model, messages, schema, params): re-runs and
  resumed runs never re-bill a call already made.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import threading
import time
from pathlib import Path

import requests

from .llm import CODE_DIR, USAGE_LOG, LLMUnavailable, load_env

OPENAI_URL = "https://api.openai.com/v1/chat/completions"
CACHE_DIR = CODE_DIR / "cache" / "openai"
LEDGER = CODE_DIR / "cache" / "openai_ledger.json"
DEFAULT_OPENAI_MODEL = os.environ.get("CAMPAIGN_OPENAI_MODEL", "gpt-6-luna")
DEFAULT_STRONG_MODEL = os.environ.get("CAMPAIGN_OPENAI_STRONG_MODEL", "gpt-6.1-terra")  # rule-heavy cases
USD_CAP = float(os.environ.get("CAMPAIGN_USD_CAP", "4.50"))

# Standard-tier list prices, USD per 1M tokens (input, cached input, output), from
# developers.openai.com/api/docs/pricing, read 2026-12-12. Reasoning tokens bill as output.
OPENAI_PRICES = {
    "gpt-6.3-astra": (8.00, 0.40, 40.00),
    "gpt-6.2-astra": (8.00, 0.40, 40.00),
    "gpt-6.2-sol": (2.00, 0.10, 10.00),
    "gpt-6.1-sol": (2.00, 0.10, 10.00),
    "gpt-6.1-terra": (1.00, 0.05, 5.00),
    "gpt-6-luna": (0.10, 0.01, 0.50),
    "gpt-5.6-terra": (2.00, 0.20, 12.00),
    "gpt-5.6-luna": (0.20, 0.02, 1.20),
    "gpt-5.4-mini": (0.75, 0.075, 4.50),
    "gpt-5.4-nano": (0.20, 0.02, 1.25),
    "gpt-4.1-mini": (0.40, 0.10, 1.60),
    "gpt-4o-mini": (0.15, 0.075, 0.60),
}
REASONING_PREFIXES = ("gpt-5", "gpt-6", "o1", "o3", "o4")


class BudgetExceeded(LLMUnavailable):
    """Raised before a call that could take total OpenAI spend past the cap."""


def openai_key() -> str | None:
    load_env()
    return os.environ.get("OPENAI_API_KEY") or None


def price(model: str) -> tuple[float, float, float]:
    for k in sorted(OPENAI_PRICES, key=len, reverse=True):
        if model.startswith(k):
            return OPENAI_PRICES[k]
    raise LLMUnavailable(f"no price on file for {model}; refusing to call it unpriced")


def call_cost(model: str, prompt: int, cached: int, completion: int) -> float:
    pin, pcache, pout = price(model)
    return ((prompt - cached) * pin + cached * pcache + completion * pout) / 1e6


class Ledger:
    """Process-safe enough for one run: a lock plus an atomic rewrite after every call."""

    def __init__(self, path: Path = LEDGER, cap: float = USD_CAP):
        self.path, self.cap, self.lock = path, cap, threading.Lock()
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else \
            {"spent_usd": 0.0, "calls": 0, "by_model": {}}

    @property
    def spent(self) -> float:
        return self.data["spent_usd"]

    def reserve_ok(self, worst_case: float) -> bool:
        with self.lock:
            return self.data["spent_usd"] + worst_case <= self.cap

    def add(self, model: str, usage: dict, cost: float):
        with self.lock:
            d = self.data
            d["spent_usd"] = round(d["spent_usd"] + cost, 6)
            d["calls"] += 1
            m = d["by_model"].setdefault(model, {"calls": 0, "input_tokens": 0, "cached_tokens": 0,
                                                 "output_tokens": 0, "reasoning_tokens": 0, "cost_usd": 0.0})
            m["calls"] += 1
            for k in ("input_tokens", "cached_tokens", "output_tokens", "reasoning_tokens"):
                m[k] += usage.get(k, 0)
            m["cost_usd"] = round(m["cost_usd"] + cost, 6)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
            tmp.replace(self.path)


class OpenAIChat:
    provider = "openai"
    supports_vision = False   # vision comes from the cached Gemini annotations only

    def __init__(self, model: str | None = None, use_cache: bool | None = None,
                 reasoning_effort: str | None = None, ledger: Ledger | None = None):
        self.model = model or DEFAULT_OPENAI_MODEL
        self.use_cache = (os.environ.get("CAMPAIGN_LLM_CACHE", "1") != "0") if use_cache is None else use_cache
        self.reasoning_effort = reasoning_effort or os.environ.get("CAMPAIGN_REASONING", "low")
        self.ledger = ledger or Ledger()
        self.session_usage: list[dict] = []
        self.lock = threading.Lock()
        self._dropped_params: set[str] = set()
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        price(self.model)   # fail fast on an unpriced model

    @property
    def available(self) -> bool:
        return openai_key() is not None

    def _body(self, model: str, messages: list[dict], schema: dict | None, max_out: int) -> dict:
        body: dict = {"model": model, "messages": messages, "max_completion_tokens": max_out,
                      "prompt_cache_key": "campaign-agent-v1"}
        if schema is not None:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "agent_turn", "strict": True, "schema": schema}}
        else:
            body["response_format"] = {"type": "json_object"}
        if model.startswith(REASONING_PREFIXES):
            body["reasoning_effort"] = self.reasoning_effort
        else:
            body["temperature"] = 0
            body["seed"] = 7
        for p in self._dropped_params:
            body.pop(p, None)
        return body

    def generate(self, *, system: str, contents: list, tag: str, json_mode: bool = True,
                 schema: dict | None = None, max_output_tokens: int = 6000, case_id: str | None = None,
                 model: str | None = None, cache_only: bool = False, **_ignored) -> dict:
        """contents: [{"role": "user"|"assistant", "content": str}, ...] (str items = user turns).
        Returns {"text", "json", "model", "usage", "cached"}."""
        m = model or self.model
        msgs = [{"role": "system", "content": system}]
        for c in contents:
            msgs.append(c if isinstance(c, dict) else {"role": "user", "content": str(c)})
        body = self._body(m, msgs, schema, max_output_tokens)
        key = json.dumps({k: v for k, v in body.items() if k != "prompt_cache_key"}, sort_keys=True,
                         ensure_ascii=False)
        cpath = CACHE_DIR / f"{hashlib.sha256(key.encode('utf-8')).hexdigest()[:32]}.json"
        if self.use_cache and cpath.exists():
            out = json.loads(cpath.read_text(encoding="utf-8"))
            out["cached"] = True
            return out
        if cache_only:
            raise LLMUnavailable("not in the cache (cache-only lookup)")

        apikey = openai_key()
        if not apikey:
            raise LLMUnavailable("OPENAI_API_KEY not set (env or code/.env)")
        est_in = (len(key) // 3) + 500                        # generous chars->tokens upper bound
        pin, _, pout = price(m)
        worst = (est_in * pin + max_output_tokens * pout) / 1e6
        if not self.ledger.reserve_ok(worst):
            raise BudgetExceeded(f"spend ${self.ledger.spent:.4f} + worst-case ${worst:.4f} would pass "
                                 f"the ${self.ledger.cap:.2f} cap")
        last = None
        for attempt in range(6):
            try:
                t0 = time.time()
                r = requests.post(OPENAI_URL, json=body, timeout=180,
                                  headers={"Authorization": f"Bearer {apikey}"})
            except requests.RequestException as e:
                last = e
                time.sleep(min(30, 2 ** attempt + random.random()))
                continue
            if r.status_code == 200:
                js = r.json()
                choice = js["choices"][0]
                text = choice["message"].get("content") or ""
                u = js.get("usage") or {}
                usage = {
                    "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "provider": "openai",
                    "model": m, "model_snapshot": js.get("model"), "tag": tag, "case_id": case_id,
                    "input_tokens": u.get("prompt_tokens", 0),
                    "cached_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
                    "output_tokens": u.get("completion_tokens", 0),
                    "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0),
                    "finish_reason": choice.get("finish_reason"),
                    "latency_s": round(time.time() - t0, 2),
                }
                usage["cost_usd"] = round(call_cost(m, usage["input_tokens"], usage["cached_tokens"],
                                                    usage["output_tokens"]), 6)
                self.ledger.add(m, usage, usage["cost_usd"])
                with self.lock:
                    self.session_usage.append(usage)
                    with open(USAGE_LOG, "a", encoding="utf-8") as f:
                        f.write(json.dumps(usage) + "\n")
                out = {"text": text, "model": m, "usage": usage, "cached": False}
                try:
                    out["json"] = json.loads(text) if text else {}
                except json.JSONDecodeError:
                    out["json"] = {}
                    out["json_error"] = True
                # only cache complete answers (a length cut-off is retried on the next run)
                if self.use_cache and choice.get("finish_reason") == "stop" and not out.get("json_error"):
                    cpath.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
                return out
            msg = r.text[:400]
            last = f"HTTP {r.status_code}: {msg}"
            if r.status_code == 400 and "nsupported" in msg:
                for p in ("prompt_cache_key", "temperature", "seed", "reasoning_effort"):
                    if f"'{p}'" in msg or f"\"{p}\"" in msg or p in msg:
                        self._dropped_params.add(p)
                        body.pop(p, None)
                        break
                else:
                    raise LLMUnavailable(last)
                continue
            if r.status_code == 429 and "insufficient_quota" in msg:
                raise BudgetExceeded("OpenAI account out of credit (insufficient_quota)")
            if r.status_code in (429, 500, 502, 503, 504):
                wait = float(r.headers.get("retry-after", 0) or 0) or min(60, 2 ** attempt * 2)
                time.sleep(wait + random.random())
                continue
            raise LLMUnavailable(last)
        raise LLMUnavailable(f"OpenAI call failed after retries: {last}")
