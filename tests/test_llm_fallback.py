"""Provider chain: Groq → Gemini when quota runs out or a provider fails. Gemini is tested against a fake server."""
import json

import httpx
import pytest

from medifact.config import get_settings
from medifact.llm.client import FallbackLLM, LLMConfigError, LLMRateLimited, LLMUnavailable
from medifact.llm.gemini import GeminiClient, classify_429
from medifact.models.schemas import AssistantIntent


def ok_body(text: str) -> dict:
    return {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 5}}


def quota_body(daily: bool, retry: str = "7s") -> dict:
    qid = "GenerateRequestsPerDayPerProjectPerModel-FreeTier" if daily else "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"
    return {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "You exceeded your current quota.",
                      "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": qid}]},
                                  {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry}]}}


def gemini(handler) -> GeminiClient:
    return GeminiClient("test-key", transport=httpx.MockTransport(handler))


def test_gemini_request_format_and_answer():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"], seen["key"], seen["body"] = str(req.url), req.headers["x-goog-api-key"], json.loads(req.content)
        return httpx.Response(200, json=ok_body('{"intent": "labs", "confidence": 0.9}'))

    g = gemini(handler)
    out = g.chat_json([{"role": "system", "content": "Be brief."}, {"role": "user", "content": "my labs?"}],
                      model=get_settings().model_fast, schema=AssistantIntent, prompt_name="ASSISTANT_INTENT")
    assert out.intent == "labs"
    assert seen["url"].endswith("/models/gemini-flash-lite-latest:generateContent")  # fast role → fast Gemini model
    assert seen["key"] == "test-key"
    assert seen["body"]["systemInstruction"]["parts"][0]["text"] == "Be brief."
    assert seen["body"]["contents"] == [{"role": "user", "parts": [{"text": "my labs?"}]}]
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"


def test_gemini_vision_sends_image():
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json=ok_body('{"x": 1}'))

    gemini(handler).vision(b"\x89PNG fake", "read it", model=get_settings().model_vision, mime="image/png")
    part = seen["body"]["contents"][0]["parts"][0]["inline_data"]
    assert part["mime_type"] == "image/png" and part["data"]


def test_gemini_quota_classification():
    assert classify_429(quota_body(daily=True)) == (None, True)
    assert classify_429(quota_body(daily=False, retry="12.5s")) == (12.5, False)


def test_gemini_daily_quota_raises_rate_limited_without_waiting():
    g = gemini(lambda req: httpx.Response(429, json=quota_body(daily=True)))
    with pytest.raises(LLMRateLimited) as e:
        g.chat([{"role": "user", "content": "hi"}], model=get_settings().model_reasoning)
    assert e.value.retry_in is None and any("daily quota" in n for n in g.status_notes)


def test_gemini_retired_model_is_replaced():
    calls = []

    def handler(req):
        if req.method == "GET":
            return httpx.Response(200, json={"models": [
                {"name": "models/gemini-3.6-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-3.6-flash-image", "supportedGenerationMethods": ["generateContent"]}]})
        calls.append(req.url.path)
        if "gemini-flash-latest" in req.url.path:
            return httpx.Response(404, json={"error": {"code": 404, "message": "models/gemini-flash-latest is not found"}})
        return httpx.Response(200, json=ok_body("hello"))

    g = gemini(handler)
    assert g.chat([{"role": "user", "content": "hi"}], model=get_settings().model_reasoning) == "hello"
    assert calls[-1].endswith("/gemini-3.6-flash:generateContent")
    assert any("not available" in n for n in g.status_notes)


def test_gemini_bad_key_is_config_error():
    g = gemini(lambda req: httpx.Response(400, json={"error": {"code": 400, "message": "API key not valid."}}))
    with pytest.raises(LLMConfigError):
        g.chat([{"role": "user", "content": "hi"}], model=get_settings().model_reasoning)


class FakeProvider:
    def __init__(self, name, behaviour):
        self.name, self.behaviour, self.status_notes, self.calls = name, behaviour, [], 0
        self.rate_limit_budget_s = 25.0

    def chat_role(self, role, messages, json_mode=False, temperature=0.1, prompt_name="x"):
        self.calls += 1
        b = self.behaviour
        if isinstance(b, Exception):
            raise b
        return b

    def vision_role(self, *a, **k):
        return self.chat_role("vision", [])


def test_falls_back_when_first_provider_quota_is_used_up():
    groq = FakeProvider("Groq", LLMRateLimited("RPD", retry_in=None))
    gem = FakeProvider("Gemini", "from gemini")
    llm = FallbackLLM([groq, gem])
    assert llm.chat([{"role": "user", "content": "q"}], model=get_settings().model_fast) == "from gemini"
    # Groq is now skipped for fast tasks (daily quota) — no wasted call
    assert llm.chat([{"role": "user", "content": "q"}], model=get_settings().model_fast) == "from gemini"
    assert groq.calls == 1 and gem.calls == 2
    assert llm.active["fast"] == "Gemini" and any("daily quota" in n for n in llm.status_notes)
    # other roles still try Groq first (Groq quotas are per model)
    groq.behaviour = "from groq"
    assert llm.chat([{"role": "user", "content": "q"}], model=get_settings().model_reasoning) == "from groq"


def test_backup_lowers_wait_budget_of_primary():
    groq, gem = FakeProvider("Groq", "a"), FakeProvider("Gemini", "b")
    FallbackLLM([groq, gem])
    assert groq.rate_limit_budget_s < 5 and gem.rate_limit_budget_s == 25.0


@pytest.mark.parametrize("err", [LLMConfigError("bad key"), LLMUnavailable("timeout")])
def test_falls_back_on_config_error_and_outage(err):
    llm = FallbackLLM([FakeProvider("Groq", err), FakeProvider("Gemini", "ok")])
    assert llm.chat([{"role": "user", "content": "q"}], model=get_settings().model_reasoning) == "ok"


def test_all_providers_exhausted_raises_friendly_error():
    llm = FallbackLLM([FakeProvider("Groq", LLMRateLimited("x")), FakeProvider("Gemini", LLMRateLimited("y"))])
    with pytest.raises(LLMRateLimited) as e:
        llm.chat([{"role": "user", "content": "q"}], model=get_settings().model_reasoning)
    assert "quota" in e.value.user_message


def test_get_llm_builds_chain_from_keys(settings):
    from medifact.llm import client

    settings.mock_llm, settings.groq_api_key, settings.gemini_api_key = False, "gsk_x", "AIza_x"
    settings.llm_provider_order = "groq,gemini"
    client.reset_llm()
    llm = client.get_llm()
    assert isinstance(llm, FallbackLLM) and llm.name == "Groq → Gemini"
    settings.groq_api_key = ""
    client.reset_llm()
    assert client.get_llm().name == "Gemini"  # Gemini alone also works
    settings.mock_llm = True
    client.reset_llm()
