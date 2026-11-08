"""DeepSeek ``ChatDeepSeek`` provider adapter contract (no network).

PLAN_44 Phase 4가 NVIDIA ``ChatNVIDIA``를 대체하며 이 자리를 인수했다 — 계측·추정·transient
분류 계약은 그대로다. 머리말이 아직 "NVIDIA" 라고 말하고 있었다(2026-08-23 정정).
"""

from __future__ import annotations

import sys
from decimal import Decimal
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from src.domain.services.model_token_estimator import (
    estimate_input_tokens,
    estimate_output_tokens,
)
from src.infrastructure.model.deepseek_provider import (
    DEFAULT_MAX_COMPLETION_TOKENS,
    DEFAULT_MODEL,
    _counter,
    make_deepseek_provider,
)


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


@pytest.mark.parametrize(
    "value",
    [
        True,
        -1,
        -1.0,
        1.9,
        Decimal("1.9"),
        float("nan"),
        float("inf"),
        Decimal("NaN"),
        Decimal("Infinity"),
        "1.9",
    ],
)
def test_counter_rejects_non_integral_or_non_finite_values(value: object):
    assert _counter({"input_tokens": value}, "input_tokens") is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [(0, 0), (7, 7), (7.0, 7), (Decimal("7"), 7), ("7", 7), (" +7 ", 7)],
)
def test_counter_preserves_integral_provider_values(value: object, expected: int):
    assert _counter({"input_tokens": value}, "input_tokens") == expected


def test_constructs_chatdeepseek_with_defaults(monkeypatch: pytest.MonkeyPatch):
    created: list[dict[str, Any]] = []
    client = _Client()
    module = ModuleType("langchain_deepseek")

    def chat_deepseek(**kwargs: Any) -> _Client:
        created.append(kwargs)
        return client

    module.ChatDeepSeek = chat_deepseek  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "langchain_deepseek", module)

    provider = make_deepseek_provider(api_key="test-key")
    provider({"prompt": "hello"})

    (kwargs,) = created
    assert {k: v for k, v in kwargs.items() if k != "api_key"} == {
        "model": DEFAULT_MODEL,
        "temperature": 1.0,
        "top_p": 1.0,
        # ChatDeepSeek 생성자는 OpenAI 호환 ``max_tokens``를 받는다.
        # ``seed``는 생성자 파라미터가 아니므로 넘기지 않는다(호출별 옵션으로만 전달).
        # 🔒 **리터럴을 복제하지 않는다.** 예전엔 여기 `16384`가 박혀 있어, 상한을 올리자
        #    이 테스트만 빨개졌다 — 값을 두 곳에 적으면 한쪽이 반드시 뒤처진다.
        #    상한 자체가 API 실측치인지는 `test_no_self_imposed_token_caps.py`가 지킨다.
        "max_tokens": DEFAULT_MAX_COMPLETION_TOKENS,
        "max_retries": 0,
        "timeout": 120.0,
    }
    # 🔒 키는 SecretStr로만 넘어간다 — 값은 살아있되 repr·로그·trace에는 평문이 없다.
    assert kwargs["api_key"].get_secret_value() == "test-key"
    assert "test-key" not in repr(kwargs["api_key"])


def test_absent_api_key_is_not_wrapped_into_a_bogus_secret(monkeypatch: pytest.MonkeyPatch):
    """키가 없으면 ``SecretStr('')``이 아니라 ``None``이어야 한다.

    빈 SecretStr을 넘기면 클라이언트가 "키가 있다"고 오인해 env fallback을 건너뛴다.
    """
    created: list[dict[str, Any]] = []
    module = ModuleType("langchain_deepseek")
    module.ChatDeepSeek = lambda **kw: created.append(kw) or _Client()  # type: ignore[attr-defined,func-returns-value]
    monkeypatch.setitem(sys.modules, "langchain_deepseek", module)

    make_deepseek_provider(api_key="")({"prompt": "hello"})

    assert created[0]["api_key"] is None


def test_forwards_messages_sampling_and_budget_cap():
    client = _Client()
    provider = make_deepseek_provider(api_key="test-key", client=client)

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
        "max_tokens": 512,
    }
    assert text == "ok-response"
    assert usage["input_tokens"] == 11
    assert usage["output_tokens"] == 7
    assert usage["model_name"] == DEFAULT_MODEL
    assert usage["estimated_cost_krw"] > 0
    assert usage["usage_provenance"] == "measured"
    assert usage["usage_estimator_version"] == "provider-reported"


def test_missing_usage_falls_back_to_versioned_conservative_estimate():
    payload = {"prompt": "hello"}
    provider = make_deepseek_provider(
        api_key="test-key", client=_Client(SimpleNamespace(content="fallback-response"))
    )

    text, usage = provider(payload)

    assert text == "fallback-response"
    assert usage["input_tokens"] == estimate_input_tokens(payload)[1]
    assert usage["output_tokens"] == estimate_output_tokens(text)[1]
    assert usage["estimated_cost_krw"] > 0
    assert usage["usage_provenance"] == "estimated"
    assert usage["usage_estimator_version"] == (
        "input:utf8-json-bytes-v1,output:utf8-text-bytes-v1"
    )


def test_explicit_zero_usage_is_not_confused_with_missing_usage():
    response = SimpleNamespace(
        content="",
        usage_metadata={"input_tokens": 5, "output_tokens": 0},
    )
    provider = make_deepseek_provider(api_key="test-key", client=_Client(response))

    _, usage = provider({"prompt": "hello"})

    assert usage["input_tokens"] == 5
    assert usage["output_tokens"] == 0
    assert usage["estimated_cost_krw"] > 0
    assert usage["usage_provenance"] == "measured"
    assert usage["usage_estimator_version"] == "provider-reported"


def test_partial_missing_usage_cannot_bypass_input_accounting():
    response = SimpleNamespace(
        content="measured-output",
        usage_metadata={"output_tokens": 7},
    )
    payload = {"prompt": "hello"}
    provider = make_deepseek_provider(api_key="test-key", client=_Client(response))

    _, usage = provider(payload)

    assert usage["input_tokens"] == estimate_input_tokens(payload)[1]
    assert usage["output_tokens"] == 7
    assert usage["usage_provenance"] == "estimated"
    assert usage["usage_estimator_version"] == "input:utf8-json-bytes-v1"


def test_explicit_zero_input_cannot_underreport_non_empty_request():
    response = SimpleNamespace(content="", usage_metadata={"input_tokens": 0, "output_tokens": 0})
    payload = {"prompt": "hello"}
    provider = make_deepseek_provider(api_key="test-key", client=_Client(response))

    _, usage = provider(payload)

    assert usage["input_tokens"] == estimate_input_tokens(payload)[1]
    assert usage["output_tokens"] == 0
    assert usage["usage_provenance"] == "estimated"
    assert usage["usage_estimator_version"] == "input:utf8-json-bytes-v1"


def test_missing_output_counter_with_empty_response_remains_estimated():
    response = SimpleNamespace(content="", usage_metadata={"input_tokens": 5})
    provider = make_deepseek_provider(api_key="test-key", client=_Client(response))

    _, usage = provider({"prompt": "hello"})

    assert usage["input_tokens"] == 5
    assert usage["output_tokens"] == 0
    assert usage["estimated_cost_krw"] > 0
    assert usage["usage_provenance"] == "estimated"
    assert usage["usage_estimator_version"] == "output:utf8-text-bytes-v1"


def test_provider_exception_does_not_expose_api_key(caplog: pytest.LogCaptureFixture):
    secret = "test-secret"

    class _FailingClient:
        def invoke(self, _messages: object, **_kwargs: object) -> object:
            raise RuntimeError("provider down")

    provider = make_deepseek_provider(api_key=secret, client=_FailingClient())

    with pytest.raises(RuntimeError, match="provider down") as exc_info:
        provider({"prompt": "hello"})

    assert secret not in str(exc_info.value)
    assert secret not in caplog.text
    assert secret not in repr(provider)


def test_http_429_is_translated_to_retryable_error():
    class _RateLimitedClient:
        def invoke(self, _messages: object, **_kwargs: object) -> object:
            raise Exception("[429] Too Many Requests")

    provider = make_deepseek_provider(api_key="test-key", client=_RateLimitedClient())

    with pytest.raises(ConnectionError, match="429"):
        provider({"prompt": "hello"})
