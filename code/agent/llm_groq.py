"""Groq (OpenAI-compatible) client used as an independent second-provider LLM judge.

Same `generate()` contract as llm.Gemini (text contents only): JSON output, disk cache,
usage records. The free tier allows ~1000 requests/day but only 8000 tokens per minute
(which also caps a single request), so prompts must stay compact and calls are throttled
on an estimated tokens-per-minute budget.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from collections import deque

import requests

from .llm import CACHE_DIR, USAGE_LOG, LLMUnavailable, extract_json, load_env

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_GROQ_MODEL = os.environ.get("CAMPAIGN_JUDGE_MODEL", "openai/gpt-oss-120b")
TPM_LIMIT = int(os.environ.get("GROQ_TPM", "7500"))


def groq_key() -> str | None:
    load_env()
    return os.environ.get("GROQ_API_KEY") or None


class Groq:
    def __init__(self, model: str | None = None, use_cache: bool = True, cache_only: bool = False):
        self.model = model or DEFAULT_GROQ_MODEL
        self.cache_only = cache_only   # serve earlier verdicts only (cross-provider agreement check)
        self.use_cache = use_cache and os.environ.get("CAMPAIGN_LLM_CACHE", "1") != "0"
        self.lock = threading.Lock()
        self.window: deque = deque()   # (t, tokens)
        self.session_usage: list[dict] = []

    @property
    def available(self) -> bool:
        return groq_key() is not None

    def _throttle(self, est_tokens: int):
        while True:
            with self.lock:
                now = time.time()
                while self.window and now - self.window[0][0] > 60:
                    self.window.popleft()
                used = sum(t for _, t in self.window)
                if used + est_tokens <= TPM_LIMIT or not self.window:
                    entry = [now, est_tokens]       # corrected to the actual tokens after the call
                    self.window.append(entry)
                    return entry
                wait = 60 - (now - self.window[0][0]) + 0.5
            time.sleep(max(0.5, wait))

    def generate(self, *, system: str, contents: list, tag: str, json_mode: bool = True,
                 temperature: float = 0.0, max_output_tokens: int = 1500, case_id: str | None = None,
                 **_ignored) -> dict:
        key = groq_key()
        if not key:
            raise LLMUnavailable("GROQ_API_KEY not set")
        user = "\n\n".join(c if isinstance(c, str) else json.dumps(c, ensure_ascii=False) for c in contents)
        h = hashlib.sha256(json.dumps({"m": self.model, "s": system, "u": user, "j": json_mode, "t": temperature},
                                      sort_keys=True).encode("utf-8")).hexdigest()[:32]
        cpath = CACHE_DIR / f"groq_{h}.json"
        if self.use_cache and cpath.exists():
            out = json.loads(cpath.read_text(encoding="utf-8"))
            out["cached"] = True
            return out
        if self.cache_only:
            raise LLMUnavailable("not in the cache (cache-only mode)")
        est = (len(system) + len(user)) // 4 + min(max_output_tokens, 800)   # realistic; corrected after
        body = {"model": self.model, "temperature": temperature, "max_tokens": max_output_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        last = None
        for attempt in range(6):
            entry = self._throttle(est)
            t0 = time.time()
            r = requests.post(GROQ_URL, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=120)
            if r.status_code == 429:
                last = r.text[:200]
                if "per day" in r.text.lower() or "tpd" in r.text.lower() or "rpd" in r.text.lower():
                    raise LLMUnavailable(f"groq daily limit reached: {last}")
                time.sleep(float(r.headers.get("retry-after", 10)) + 1)
                continue
            if r.status_code >= 500:
                last = r.text[:200]
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code != 200:
                raise LLMUnavailable(f"groq {r.status_code}: {r.text[:200]}")
            js = r.json()
            text = js["choices"][0]["message"].get("content") or ""
            u = js.get("usage", {})
            with self.lock:
                entry[1] = (u.get("prompt_tokens", 0) or 0) + (u.get("completion_tokens", 0) or 0) or entry[1]
            usage = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "provider": "groq", "model": f"groq/{self.model}",
                     "tag": tag, "case_id": case_id, "input_tokens": u.get("prompt_tokens", 0),
                     "output_tokens": u.get("completion_tokens", 0), "thinking_tokens": 0,
                     "latency_s": round(time.time() - t0, 2)}
            out = {"text": text, "model": f"groq/{self.model}", "usage": usage, "cached": False}
            if json_mode:
                out["json"] = extract_json(text)
            with self.lock:
                self.session_usage.append(usage)
                with open(USAGE_LOG, "a", encoding="utf-8") as f:
                    f.write(json.dumps(usage) + "\n")
            if self.use_cache:
                cpath.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
            return out
        raise LLMUnavailable(f"groq retries exhausted: {last}")

