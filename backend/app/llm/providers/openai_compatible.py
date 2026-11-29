"""
OpenAI-compatible provider: Grok (xAI) by default, or any API that speaks the
OpenAI chat-completions format (set LLM_API_BASE_URL).

    POST {base}/chat/completions   generate a reply
    GET  {base}/models             models this key can use (health check)

The API key is sent only in the Authorization header. It is never logged,
never put in an error message and never stored in model_runs.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.llm.config import OPENAI_COMPATIBLE_PROVIDERS, ModelSettings
from app.llm.types import (
    GenerationRequest,
    ModelAuthError,
    ModelResponseError,
    ModelTimeoutError,
    ModelUnavailableError,
    ProviderResponse,
)


class OpenAICompatibleProvider:
    def __init__(self, settings: ModelSettings, client: httpx.Client | None = None,
                 name: str | None = None) -> None:
        self.settings = settings
        self.name = name or settings.provider or "openai_compatible"
        self.base_url = (settings.api_base_url or OPENAI_COMPATIBLE_PROVIDERS.get(self.name, "")).rstrip("/")
        if not self.base_url:
            raise ValueError("Set LLM_API_BASE_URL for LLM_PROVIDER=openai_compatible.")
        key = settings.api_key.get_secret_value().strip() if settings.api_key else ""
        self._has_key = bool(key)
        self._client = client or httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {key}"} if key else {},
            timeout=httpx.Timeout(
                settings.request_timeout_seconds,
                connect=settings.connect_timeout_seconds,
            ),
        )

    # ------------------------------------------------------------------ #
    def generate(self, request: GenerationRequest, model: str) -> ProviderResponse:
        if not self._has_key:
            raise ModelAuthError("No API key configured (set LLM_API_KEY in backend/.env).")
        s = self.settings
        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "temperature": s.temperature if request.temperature is None else request.temperature,
            "top_p": s.top_p,
            "max_tokens": (request.max_output_tokens or s.max_output_tokens) + max(s.reasoning_token_budget, 0),
            "stream": False,
        }
        if s.reasoning_effort.strip():
            payload["reasoning_effort"] = s.reasoning_effort.strip().lower()
        if request.seed is not None:
            payload["seed"] = request.seed
        if request.json_mode:
            payload["response_format"] = {"type": "json_object"}

        data = self._send("POST", "/chat/completions", model, json=payload)
        choices = data.get("choices") or []
        choice = choices[0] if choices else {}
        text = ((choice.get("message") or {}).get("content") or "").strip()
        if not text:
            hint = (" (it used the whole token budget on reasoning; set LLM_REASONING_EFFORT=low "
                    "and LLM_REASONING_TOKEN_BUDGET=1024)") if choice.get("finish_reason") == "length" else ""
            raise ModelResponseError(f"Model '{model}' returned an empty response{hint}.")
        usage = data.get("usage") or {}
        return ProviderResponse(
            text=text,
            model=data.get("model") or model,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            finish_reason=choice.get("finish_reason"),
            raw_metrics={k: usage[k] for k in ("total_tokens", "reasoning_tokens") if k in usage},
        )

    def list_models(self) -> list[str]:
        data = self._send("GET", "/models", None, timeout=self.settings.connect_timeout_seconds * 2)
        return [m.get("id") for m in data.get("data", []) if m.get("id")]

    def health(self, model: str) -> dict[str, Any]:
        info: dict[str, Any] = {"provider": self.name, "model": model, "api_key_set": self._has_key}
        if not self._has_key:
            return {**info, "status": "unavailable", "error": "model_auth_failed",
                    "hint": "Set LLM_API_KEY in backend/.env"}
        try:
            models = self.list_models()
        except (ModelUnavailableError, ModelTimeoutError, ModelResponseError) as exc:
            return {**info, "status": "unavailable", "error": exc.code}
        available = model in models
        return {**info, "status": "ok" if available or not models else "model_missing",
                "model_available": available if models else None}

    # ------------------------------------------------------------------ #
    def _send(self, method: str, path: str, model: str | None, **kwargs) -> dict:
        label = f"{self.name} (model {model})" if model else self.name
        try:
            response = self._client.request(method, path.lstrip("/"), **kwargs)
        except httpx.TimeoutException as exc:
            raise ModelTimeoutError(f"{label} did not answer in time.") from exc
        except httpx.HTTPError as exc:
            raise ModelUnavailableError(f"Cannot reach the {self.name} API.") from exc
        status = response.status_code
        if status in (401, 403):
            raise ModelAuthError(f"The {self.name} API rejected the API key ({status}).")
        if status == 402:
            raise ModelAuthError(f"The {self.name} account has no credit left (402).")
        if status == 404:
            raise ModelUnavailableError(f"Model '{model}' is not available on {self.name}.")
        if status == 429:
            raise ModelUnavailableError(f"{self.name} rate limit or quota reached (429).")
        if status >= 500:
            raise ModelUnavailableError(f"{self.name} server error ({status}).")
        if status >= 400:
            raise ModelResponseError(f"{self.name} rejected the request ({status}).")
        try:
            return response.json()
        except ValueError as exc:
            raise ModelResponseError(f"{self.name} returned invalid JSON.") from exc
