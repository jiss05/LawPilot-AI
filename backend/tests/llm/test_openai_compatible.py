"""Grok / OpenAI-compatible provider, and falling back to Ollama when it fails."""

import json
import logging

import httpx
import pytest

from app.llm.config import ModelSettings
from app.llm.gateway import ModelGateway, build_provider
from app.llm.providers.fake import FakeProvider
from app.llm.providers.openai_compatible import OpenAICompatibleProvider
from app.llm.run_recorder import InMemoryRunRecorder
from app.llm.types import (
    ChatMessage,
    GenerationRequest,
    ModelAuthError,
    ModelResponseError,
    ModelTimeoutError,
    ModelUnavailableError,
)
from app.safety.redaction import redact_secrets

KEY = "xai-TESTKEY0123456789abcdefghij"
REQ = GenerationRequest(messages=[ChatMessage("system", "rules"), ChatMessage("user", "hello")],
                        prompt_version="test.v1", purpose="test", max_output_tokens=50)


def settings(**kw):
    base = {"provider": "grok", "api_key": KEY, "model": "grok-4.7", "max_retries": 0,
            "retry_backoff_seconds": 0}
    return ModelSettings(**{**base, **kw})


def provider(handler, **kw):
    s = settings(**kw)
    key = s.api_key.get_secret_value() if s.api_key else ""
    client = httpx.Client(base_url=s.resolved_api_base_url, transport=httpx.MockTransport(handler),
                          headers={"Authorization": f"Bearer {key}"} if key else {})
    return OpenAICompatibleProvider(s, client=client)


def ok_reply(request):
    return httpx.Response(200, json={
        "model": "grok-4.7",
        "choices": [{"message": {"role": "assistant", "content": " Answer [1] "}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15},
    })


def test_default_base_url_is_xai():
    assert settings().resolved_api_base_url == "https://api.x.ai/v1"


def test_generate_sends_openai_request_and_parses_reply():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return ok_reply(request)

    result = provider(handler).generate(REQ, "grok-4.7")
    assert seen["url"] == "https://api.x.ai/v1/chat/completions"
    assert seen["auth"] == f"Bearer {KEY}"
    body = seen["body"]
    assert body["model"] == "grok-4.7" and body["max_tokens"] == 50 and body["stream"] is False
    assert body["messages"][0] == {"role": "system", "content": "rules"}
    assert result.text == "Answer [1]"
    assert (result.prompt_tokens, result.completion_tokens, result.finish_reason) == (12, 3, "stop")


def test_json_mode_requests_json_object():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return ok_reply(request)

    req = GenerationRequest(messages=[ChatMessage("user", "x")], json_mode=True)
    provider(handler).generate(req, "grok-4.7")
    assert seen["body"]["response_format"] == {"type": "json_object"}


@pytest.mark.parametrize("status, error", [
    (401, ModelAuthError), (403, ModelAuthError), (402, ModelAuthError),
    (429, ModelUnavailableError), (503, ModelUnavailableError), (404, ModelUnavailableError),
    (400, ModelResponseError),
])
def test_http_errors_map_to_model_errors(status, error):
    with pytest.raises(error) as exc:
        provider(lambda r: httpx.Response(status, json={"error": "x"})).generate(REQ, "grok-4.7")
    assert KEY not in str(exc.value)


def test_auth_error_is_not_retried():
    assert ModelAuthError.retryable is False


def test_timeout_and_connection_errors():
    def timeout(request):
        raise httpx.ReadTimeout("slow", request=request)

    def down(request):
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ModelTimeoutError):
        provider(timeout).generate(REQ, "grok-4.7")
    with pytest.raises(ModelUnavailableError):
        provider(down).generate(REQ, "grok-4.7")


def test_empty_reply_is_an_error():
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": "  "}}]})

    with pytest.raises(ModelResponseError):
        provider(handler).generate(REQ, "grok-4.7")


def test_missing_key_fails_without_calling_the_api():
    calls = []
    p = provider(lambda r: calls.append(r) or ok_reply(r), api_key=None)
    with pytest.raises(ModelAuthError):
        p.generate(REQ, "grok-4.7")
    assert calls == []
    assert p.health("grok-4.7")["status"] == "unavailable"


def test_health_lists_models():
    def handler(request):
        assert request.url.path == "/v1/models"
        return httpx.Response(200, json={"data": [{"id": "grok-4.7"}, {"id": "grok-3"}]})

    info = provider(handler).health("grok-4.7")
    assert info["status"] == "ok" and info["model_available"] is True and info["api_key_set"] is True
    assert KEY not in json.dumps(info)


def test_key_is_hidden_in_settings_repr_and_logs():
    assert KEY not in repr(settings())
    assert KEY not in redact_secrets(f"calling with {KEY}")


def test_build_provider_creates_grok_and_ollama_backup():
    s = settings(fallback_provider="ollama")
    gw = ModelGateway(s, recorder=InMemoryRunRecorder())
    assert gw.provider.name == "grok" and isinstance(gw.provider, OpenAICompatibleProvider)
    assert gw.fallback_provider.name == "ollama"
    assert build_provider(s, "ollama").name == "ollama"


def test_unknown_provider_rejected():
    with pytest.raises(ValueError):
        ModelSettings(provider="chatgpt")


# ------------------------------------------------------------------ fallback
def gateway(main_replies, backup_replies, **kw):
    s = ModelSettings(provider="fake", model="grok-4.7", fallback_model="qwen2.5:7b-instruct",
                      max_retries=kw.pop("max_retries", 0), retry_backoff_seconds=0, **kw)
    main, backup, rec = FakeProvider(main_replies), FakeProvider(backup_replies), InMemoryRunRecorder()
    backup.name = "ollama"
    gw = ModelGateway(s, provider=main, fallback_provider=backup, recorder=rec, sleep=lambda _: None)
    return gw, main, backup, rec


def test_main_provider_used_when_it_works():
    gw, main, backup, _ = gateway(["From Grok"], ["From Ollama"])
    result = gw.generate(REQ)
    assert result.text == "From Grok" and result.used_fallback is False
    assert backup.calls == []


@pytest.mark.parametrize("error", [
    ModelAuthError("bad key"), ModelUnavailableError("down"), ModelTimeoutError("slow"),
])
def test_falls_back_to_ollama_when_main_fails(error):
    gw, main, backup, rec = gateway([error], ["From Ollama"])
    result = gw.generate(REQ)
    assert result.text == "From Ollama" and result.used_fallback is True
    assert result.provider == "ollama" and result.model == "qwen2.5:7b-instruct"
    assert [r.provider for r in rec.runs] == ["fake", "ollama"]
    assert [r.status for r in rec.runs] == ["failed", "succeeded"]


def test_auth_error_goes_straight_to_backup_without_retry():
    gw, main, backup, _ = gateway([ModelAuthError("bad key")], ["From Ollama"], max_retries=2)
    gw.generate(REQ)
    assert len(main.calls) == 1


def test_both_fail_raises_last_error():
    gw, *_ = gateway([ModelUnavailableError("down")], [ModelUnavailableError("also down")])
    with pytest.raises(ModelUnavailableError):
        gw.generate(REQ)


def test_health_degraded_when_only_backup_works():
    class Down(FakeProvider):
        def health(self, model):
            return {"status": "unavailable", "provider": "grok"}

    class Up(FakeProvider):
        name = "ollama"

        def health(self, model):
            return {"status": "ok", "provider": "ollama"}

    s = ModelSettings(provider="fake", model="grok-4.7")
    gw = ModelGateway(s, provider=Down(), fallback_provider=Up(), recorder=InMemoryRunRecorder())
    info = gw.health()
    assert info["status"] == "degraded" and info["fallback"]["status"] == "ok"


def test_groq_preset_url():
    assert ModelSettings(provider="groq", api_key="gsk_x").resolved_api_base_url == \
        "https://api.groq.com/openai/v1"
    assert build_provider(ModelSettings(provider="groq", api_key="gsk_x")).name == "groq"


def test_reasoning_effort_and_budget_are_sent():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return ok_reply(request)

    provider(handler, reasoning_effort="low", reasoning_token_budget=1024).generate(REQ, "grok-4.7")
    assert seen["body"]["reasoning_effort"] == "low"
    assert seen["body"]["max_tokens"] == 50 + 1024


def test_reasoning_effort_not_sent_by_default():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return ok_reply(request)

    provider(handler).generate(REQ, "grok-4.7")
    assert "reasoning_effort" not in seen["body"] and seen["body"]["max_tokens"] == 50
