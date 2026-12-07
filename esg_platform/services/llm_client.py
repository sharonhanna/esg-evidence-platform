"""Optional, real LLM client (Gemini or Anthropic over REST) with token/latency accounting.

If no API key is configured, or a call fails, ``complete_json`` returns ``None`` and the caller
must fall back to its deterministic path and record that honestly (``mode='deterministic_fallback'``).
Nothing here fabricates a response.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from typing import Any

import requests

TIMEOUT_S = 30
MAX_ATTEMPTS = 3


@dataclass
class LLMResult:
    data: dict[str, Any]
    provider: str
    model: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: float
    attempts: int


def _cost(tokens_in: int, tokens_out: int) -> float:
    """Cost from user-supplied per-1M-token prices (ESG_LLM_PRICE_IN / _OUT). Defaults to 0 (free tier)."""
    p_in = float(os.getenv("ESG_LLM_PRICE_IN", "0") or 0)
    p_out = float(os.getenv("ESG_LLM_PRICE_OUT", "0") or 0)
    return round(tokens_in / 1e6 * p_in + tokens_out / 1e6 * p_out, 6)


def _extract_json(text: str) -> dict[str, Any] | None:
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if m:
            try:
                obj = json.loads(m.group(0))
                return obj if isinstance(obj, dict) else None
            except json.JSONDecodeError:
                return None
    return None


def _call_gemini(prompt: str, key: str) -> tuple[str, int, int, str]:
    model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    r = requests.post(
        url,
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0}},
        timeout=TIMEOUT_S,
    )
    r.raise_for_status()
    body = r.json()
    text = body["candidates"][0]["content"]["parts"][0]["text"]
    usage = body.get("usageMetadata", {})
    return text, int(usage.get("promptTokenCount", 0)), int(usage.get("candidatesTokenCount", 0)), model


def _call_anthropic(prompt: str, key: str) -> tuple[str, int, int, str]:
    model = os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={"model": model, "max_tokens": 800, "temperature": 0, "messages": [{"role": "user", "content": prompt}]},
        timeout=TIMEOUT_S,
    )
    r.raise_for_status()
    body = r.json()
    text = "".join(b.get("text", "") for b in body.get("content", []))
    usage = body.get("usage", {})
    return text, int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0)), model


def llm_available() -> bool:
    return bool(os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("ANTHROPIC_API_KEY", "").strip())


def complete_json(prompt: str) -> LLMResult | None:
    """Call the configured LLM and parse a JSON object. Returns None when unavailable/failed."""
    gem = os.getenv("GEMINI_API_KEY", "").strip()
    ant = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not (gem or ant):
        return None
    provider, caller, key = ("gemini", _call_gemini, gem) if gem else ("anthropic", _call_anthropic, ant)
    t0 = time.perf_counter()
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            text, tin, tout, model = caller(prompt, key)
            data = _extract_json(text)
            if data is None:
                raise ValueError("LLM response was not valid JSON")
            return LLMResult(
                data=data, provider=provider, model=model, tokens_in=tin, tokens_out=tout,
                cost_usd=_cost(tin, tout), latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                attempts=attempt,
            )
        except Exception:  # network, HTTP, parse: retry with backoff, then give up honestly
            if attempt < MAX_ATTEMPTS:
                time.sleep(1.5 * attempt)
    return None
