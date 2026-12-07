"""LLM client: parsing, accounting and honest fallback (HTTP mocked; no network)."""

from esg_platform.services import llm_client


class _Resp:
    def __init__(self, body):
        self._b = body

    def raise_for_status(self):
        pass

    def json(self):
        return self._b


def test_no_key_returns_none(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert llm_client.complete_json("x") is None


def test_gemini_parse_and_tokens(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("ESG_LLM_PRICE_IN", "1.0")
    monkeypatch.setenv("ESG_LLM_PRICE_OUT", "2.0")
    body = {
        "candidates": [{"content": {"parts": [{"text": '```json\n{"gap_hypotheses": ["a"]}\n```'}]}}],
        "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 500},
    }
    monkeypatch.setattr(llm_client.requests, "post", lambda *a, **k: _Resp(body))
    r = llm_client.complete_json("x")
    assert r.data == {"gap_hypotheses": ["a"]}
    assert (r.tokens_in, r.tokens_out, r.attempts) == (1000, 500, 1)
    assert r.cost_usd == round(1000 / 1e6 * 1 + 500 / 1e6 * 2, 6)


def test_failure_retries_then_none(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(llm_client.time, "sleep", lambda s: None)
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise RuntimeError("503")

    monkeypatch.setattr(llm_client.requests, "post", boom)
    assert llm_client.complete_json("x") is None
    assert len(calls) == llm_client.MAX_ATTEMPTS
