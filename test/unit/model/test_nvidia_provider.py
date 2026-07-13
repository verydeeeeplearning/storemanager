"""NVIDIA ChatNVIDIA provider adapter contract (no network)."""

from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from src.domain.services.model_token_estimator import (
    estimate_input_tokens,
    estimate_output_tokens,
)
from src.infrastructure.model.nvidia_provider import make_nvidia_provider


class _Client:
    def __init__(self, response: object | None = None) -> None:
        self.calls: list[tuple[list[dict[str, str]], dict[str, Any]]] = []
        self.response = response or SimpleNamespace(
            content="ok-response",
            usage_metadata={"input_tokens": 11, "output_tokens": 7, "total_tokens": 18},
        )

    def invoke(self, messages: list[dict[str, str]], **kwargs: Any) -> object:
        self.calls.append((messages, kwargs))
        return self.response


def test_constructs_chatnvidia_with_glm_defaults(monkeypatch: pytest.MonkeyPatch):
    created: list[dict[str, Any]] = []
    client = _Client()
    module = ModuleType("langchain_nvidia_ai_endpoints")

    def chat_nvidia(**kwargs: Any) -> _Client:
        created.append(kwargs)
        return client

    module.ChatNVIDIA = chat_nvidia  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "langchain_nvidia_ai_endpoints", module)

    provider = make_nvidia_provider(api_key="test-key")
    provider({"prompt": "hello"})

    assert created == [
        {
            "model": "z-ai/glm-5.2",
            "api_key": "test-key",
            "temperature": 1.0,
            "top_p": 1.0,
            "max_completion_tokens": 16384,
            "seed": 42,
            "timeout": 120.0,
        }
    ]


def test_forwards_messages_sampling_and_budget_cap():
    client = _Client()
    provider = make_nvidia_provider(api_key="test-key", client=client)

    text, usage = provider(
        {
            "messages": [{"role": "user", "content": "hello"}],
            "_model_temperature": 0.2,
            "_model_top_p": 0.8,
            "_model_seed": 9,
            "_model_max_tokens": 512,
        }
    )

    messages, options = client.calls[0]
    assert messages == [{"role": "user", "content": "hello"}]
    assert options == {
        "temperature": 0.2,
        "top_p": 0.8,
        "seed": 9,
        "max_completion_tokens": 512,
    }
    assert text == "ok-response"
    assert usage["input_tokens"] == 11
    assert usage["output_tokens"] == 7
    assert usage["model_name"] == "z-ai/glm-5.2"
    assert usage["estimated_cost_krw"] > 0


@pytest.mark.parametrize(
    "response",
    (
        SimpleNamespace(content="fallback-response"),
        SimpleNamespace(
            content="fallback-response",
            usage_metadata={"input_tokens": 0, "output_tokens": 0},
        ),
    ),
)
def test_missing_or_zero_usage_falls_back_to_versioned_conservative_estimate(response: object):
    payload = {"prompt": "hello"}
    provider = make_nvidia_provider(api_key="test-key", client=_Client(response))

    text, usage = provider(payload)

    assert text == "fallback-response"
    assert usage["input_tokens"] == estimate_input_tokens(payload)[1]
    assert usage["output_tokens"] == estimate_output_tokens(text)[1]
    assert usage["estimated_cost_krw"] > 0


def test_partial_zero_usage_cannot_bypass_input_accounting():
    response = SimpleNamespace(
        content="measured-output",
        usage_metadata={"input_tokens": 0, "output_tokens": 7},
    )
    payload = {"prompt": "hello"}
    provider = make_nvidia_provider(api_key="test-key", client=_Client(response))

    _, usage = provider(payload)

    assert usage["input_tokens"] == estimate_input_tokens(payload)[1]
    assert usage["output_tokens"] == 7


def test_provider_exception_does_not_expose_api_key(caplog: pytest.LogCaptureFixture):
    secret = "test-secret"

    class _FailingClient:
        def invoke(self, _messages: object, **_kwargs: object) -> object:
            raise RuntimeError("provider down")

    provider = make_nvidia_provider(api_key=secret, client=_FailingClient())

    with pytest.raises(RuntimeError, match="provider down") as exc_info:
        provider({"prompt": "hello"})

    assert secret not in str(exc_info.value)
    assert secret not in caplog.text
    assert secret not in repr(provider)


def test_http_429_is_translated_to_retryable_error():
    class _RateLimitedClient:
        def invoke(self, _messages: object, **_kwargs: object) -> object:
            raise Exception("[429] Too Many Requests")

    provider = make_nvidia_provider(api_key="test-key", client=_RateLimitedClient())

    with pytest.raises(ConnectionError, match="429"):
        provider({"prompt": "hello"})
