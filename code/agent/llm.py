"""Thin Gemini client: JSON output, disk cache, rate limiting, retries, usage accounting.

* Reads GEMINI_API_KEY (or GOOGLE_API_KEY) from the environment or from code/.env.
* Every call is cached on disk by a hash of (model, system, contents, config) so re-runs
  are free and reproducible. Set CAMPAIGN_LLM_CACHE=0 to bypass.
* On 429 / quota errors it backs off and, if the quota for a model is exhausted, falls
  back to the next model in the chain.
* Token usage of every *live* call is appended to cache/usage.jsonl and summarised by
  `usage_summary()` for evaluation/usage_report.md.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import threading
import time
from pathlib import Path
from typing import Any

CODE_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = CODE_DIR / "cache" / "llm"
USAGE_LOG = CODE_DIR / "cache" / "usage.jsonl"

# Free-tier friendly defaults; override with CAMPAIGN_MODEL / CAMPAIGN_FALLBACK_MODELS.
# The free tier allows only ~20 requests/day on the full flash models but far more on the
# lite models, so the lite model is the workhorse and the full models are preferred only for
# rule-heavy cases (see agent.CampaignAgent._prefer).
DEFAULT_MODEL = os.environ.get("CAMPAIGN_MODEL", "gemini-3.5-flash-lite")
DEFAULT_FALLBACKS = [m for m in os.environ.get(
    "CAMPAIGN_FALLBACK_MODELS", "gemini-3.1-flash-lite,gemini-flash-lite-latest").split(",") if m]
STRONG_MODELS = [m for m in os.environ.get(
    "CAMPAIGN_STRONG_MODELS", "gemini-3.5-flash,gemini-3-flash-preview").split(",") if m]

# Published list prices (USD per 1M tokens) used only for the cost *estimate*. On the free
# tier the actual charge is $0; the report states both.
PRICES = {
    "gemini-2.5-pro": (1.25, 10.0),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-2.0-flash": (0.10, 0.40),
    "gemini-2.0-flash-lite": (0.075, 0.30),
    "gemini-3-flash": (0.50, 3.00),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-3.5-flash-lite": (0.25, 1.50),
    "gemini-3.5-flash": (0.50, 3.00),
    "groq/openai/gpt-oss-120b": (0.15, 0.60),
    "groq/openai/gpt-oss-20b": (0.075, 0.30),
    "gemini-3-pro": (2.00, 12.00),
}


def load_env() -> None:
    p = CODE_DIR / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def api_key() -> str | None:
    load_env()
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")


class LLMUnavailable(RuntimeError):
    pass


class _RateLimiter:
    def __init__(self, rpm: float):
        self.interval = 60.0 / rpm if rpm > 0 else 0
        self.lock = threading.Lock()
        self.next_t = 0.0

    def wait(self):
        with self.lock:
            now = time.monotonic()
            t = max(now, self.next_t)
            self.next_t = t + self.interval
        if t > now:
            time.sleep(t - now)


def _jsonable(x: Any) -> Any:
    if isinstance(x, (bytes, bytearray)):
        return {"bytes_sha1": hashlib.sha1(x).hexdigest()}
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    return x


def extract_json(text: str) -> Any:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"[\[{].*[\]}]", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise


class Gemini:
    provider = "gemini"
    supports_vision = True

    def __init__(self, model: str | None = None, fallbacks: list[str] | None = None,
                 rpm: float | None = None, use_cache: bool | None = None):
        self.model = model or DEFAULT_MODEL
        self.fallbacks = [m for m in (fallbacks if fallbacks is not None else DEFAULT_FALLBACKS) if m != self.model]
        self.use_cache = (os.environ.get("CAMPAIGN_LLM_CACHE", "1") != "0") if use_cache is None else use_cache
        self.limiter = _RateLimiter(rpm if rpm is not None else float(os.environ.get("CAMPAIGN_RPM", "9")))
        self.exhausted: set[str] = set()
        self._client = None
        self.lock = threading.Lock()
        self.session_usage: list[dict] = []
        CACHE_DIR.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ client
    @property
    def client(self):
        if self._client is None:
            key = api_key()
            if not key:
                raise LLMUnavailable("GEMINI_API_KEY not set (env or code/.env)")
            from google import genai
            self._client = genai.Client(api_key=key)
        return self._client

    @property
    def available(self) -> bool:
        return api_key() is not None

    # ------------------------------------------------------------------ core
    def generate(self, *, system: str, contents: list, tag: str, json_mode: bool = True,
                 temperature: float = 0.0, max_output_tokens: int = 8192,
                 thinking_budget: int | None = None, model: str | None = None,
                 case_id: str | None = None, prefer: list[str] | None = None, **_ignored) -> dict:
        """Returns {"text", "json" (if json_mode), "model", "usage", "cached"}.
        contents may mix genai parts/strings with provider-neutral {"role", "content"} messages."""
        from google.genai import types
        contents = [types.Content(role="model" if c["role"] == "assistant" else "user",
                                  parts=[types.Part(text=c["content"])])
                    if isinstance(c, dict) and "role" in c and "content" in c else c for c in contents]

        chain = []
        for m in (prefer or []) + [model or self.model] + self.fallbacks:
            if m and m not in chain:
                chain.append(m)
        key_material = json.dumps({"system": system, "contents": _jsonable(_serialisable(contents)),
                                   "json": json_mode, "t": temperature, "tb": thinking_budget,
                                   "chain0": chain[0]}, sort_keys=True, ensure_ascii=False)
        h = hashlib.sha256(key_material.encode("utf-8")).hexdigest()[:32]
        cpath = CACHE_DIR / f"{h}.json"
        if self.use_cache and cpath.exists():
            out = json.loads(cpath.read_text(encoding="utf-8"))
            # CAMPAIGN_UPGRADE=1: ignore a cached answer that came from a fallback model when a
            # stronger preferred model may have quota again (e.g. after the daily reset)
            upgrade = os.environ.get("CAMPAIGN_UPGRADE") == "1" and out.get("model") != chain[0] \
                and chain[0] not in self.exhausted
            if not upgrade:
                out["cached"] = True
                return out

        last_err = None
        for m in chain:
            if m in self.exhausted:
                continue
            cfg = dict(system_instruction=system, temperature=temperature,
                       max_output_tokens=max_output_tokens, seed=7)
            if json_mode:
                cfg["response_mime_type"] = "application/json"
            if thinking_budget is not None and "2.5" in m:
                cfg["thinking_config"] = types.ThinkingConfig(thinking_budget=thinking_budget)
            for attempt in range(6):
                self.limiter.wait()
                try:
                    t0 = time.time()
                    resp = self.client.models.generate_content(
                        model=m, contents=contents, config=types.GenerateContentConfig(**cfg))
                    text = resp.text or ""
                    u = resp.usage_metadata
                    usage = {
                        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "model": m, "tag": tag,
                        "case_id": case_id,
                        "input_tokens": getattr(u, "prompt_token_count", 0) or 0,
                        "output_tokens": (getattr(u, "candidates_token_count", 0) or 0),
                        "thinking_tokens": getattr(u, "thoughts_token_count", 0) or 0,
                        "latency_s": round(time.time() - t0, 2),
                    }
                    out = {"text": text, "model": m, "usage": usage, "cached": False}
                    if json_mode:
                        out["json"] = extract_json(text)
                    self._record(usage)
                    if self.use_cache:
                        cpath.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
                    return out
                except Exception as e:  # noqa: BLE001 - classify below
                    last_err = e
                    msg = str(e)
                    if isinstance(e, (json.JSONDecodeError, ValueError)) and "429" not in msg:
                        # malformed JSON: retry once with a nudge, then give up on this model
                        if attempt >= 1:
                            break
                        continue
                    if "429" in msg or "RESOURCE_EXHAUSTED" in msg or "quota" in msg.lower():
                        if "PerDay" in msg or "per day" in msg.lower() or "daily" in msg.lower():
                            self.exhausted.add(m)
                            break
                        delay = _retry_delay(msg) or min(60, 5 * 2 ** attempt)
                        time.sleep(delay + random.random())
                        continue
                    if any(code in msg for code in ("500", "503", "UNAVAILABLE", "overloaded", "deadline")):
                        time.sleep(min(60, 4 * 2 ** attempt))
                        continue
                    if "404" in msg or "not found" in msg.lower() or "not supported" in msg.lower():
                        self.exhausted.add(m)
                        break
                    raise
        raise LLMUnavailable(f"all models failed: {last_err}")

    def _record(self, usage: dict):
        with self.lock:
            self.session_usage.append(usage)
            USAGE_LOG.parent.mkdir(parents=True, exist_ok=True)
            with open(USAGE_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(usage) + "\n")


def _retry_delay(msg: str) -> float | None:
    m = re.search(r"retry(?:Delay)?['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", msg)
    return float(m.group(1)) if m else None


def _serialisable(contents: list) -> list:
    out = []
    for c in contents:
        if isinstance(c, str):
            out.append(c)
        elif hasattr(c, "model_dump"):
            d = c.model_dump(exclude_none=True)
            out.append(d)
        else:
            out.append(c)
    return out


def usage_summary(records: list[dict]) -> dict:
    by_model: dict[str, dict] = {}
    for r in records:
        b = by_model.setdefault(r["model"], {"calls": 0, "input_tokens": 0, "output_tokens": 0,
                                             "thinking_tokens": 0, "tags": {}})
        b["calls"] += 1
        b["input_tokens"] += r["input_tokens"]
        b["output_tokens"] += r["output_tokens"]
        b["thinking_tokens"] += r.get("thinking_tokens", 0)
        b["tags"][r["tag"]] = b["tags"].get(r["tag"], 0) + 1
    for m, b in by_model.items():
        pin, pout = PRICES.get(_price_key(m), (0.30, 2.50))
        b["est_cost_usd"] = round(b["input_tokens"] / 1e6 * pin + (b["output_tokens"] + b["thinking_tokens"]) / 1e6 * pout, 4)
        b["price_per_mtok"] = {"input": pin, "output": pout}
    return by_model


def _price_key(model: str) -> str:
    for k in sorted(PRICES, key=len, reverse=True):
        if model.startswith(k):
            return k
    return model
