"""US-005 — OpenAI provider 인터페이스 + composition degrade. 네트워크 없음(client 주입)."""

from dataclasses import dataclass
from decimal import Decimal
from types import SimpleNamespace

import pytest
from src.domain.services.model_token_estimator import estimate_input_tokens
from src.infrastructure.composition import build_model_gateway
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.model.openai_provider import (
    _to_messages,
    _usage_counter,
    _usage_from_resp,
    make_openai_provider,
)


@dataclass
class _FakeMsg:
    content: str


@dataclass
class _FakeChoice:
    message: _FakeMsg


@dataclass
class _FakeResp:
    choices: list


class _FakeCompletions:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def create(self, *, model, messages, **kwargs):
        self.calls.append({"model": model, "messages": messages, **kwargs})
        return _FakeResp(choices=[_FakeChoice(message=_FakeMsg(content="ok-response"))])


class _FakeChat:
    def __init__(self) -> None:
        self.completions = _FakeCompletions()


class _FakeClient:
    def __init__(self) -> None:
        self.chat = _FakeChat()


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
def test_usage_counter_rejects_non_integral_or_non_finite_values(value: object):
    usage = SimpleNamespace(prompt_tokens=value)

    assert _usage_counter(usage, "prompt_tokens") is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [(0, 0), (7, 7), (7.0, 7), (Decimal("7"), 7), ("7", 7), (" +7 ", 7)],
)
def test_usage_counter_preserves_integral_provider_values(value: object, expected: int):
    usage = SimpleNamespace(prompt_tokens=value)

    assert _usage_counter(usage, "prompt_tokens") == expected


def test_to_messages_from_messages_list():
    given = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    assert _to_messages({"messages": given}) == given


def test_to_messages_from_prompt():
    assert _to_messages({"prompt": "hello"}) == [{"role": "user", "content": "hello"}]


def test_provider_calls_injected_client_no_network():
    client = _FakeClient()
    provider = make_openai_provider(api_key="sk-test", model="gpt-4o-mini", client=client)
    text, usage = provider({"prompt": "hi"})  # 이제 (text, ModelUsage) 반환(감사 F-A)
    assert text == "ok-response"
    assert usage["model_name"] == "gpt-4o-mini"
    assert usage["usage_provenance"] == "estimated"
    assert usage["usage_estimator_version"] == (
        "input:utf8-json-bytes-v1,output:utf8-text-bytes-v1"
    )
    assert usage["input_tokens"] > 0
    assert usage["output_tokens"] > 0
    assert client.chat.completions.calls[0]["model"] == "gpt-4o-mini"


def test_provider_forwards_sampling_options():
    client = _FakeClient()
    provider = make_openai_provider(api_key="sk-test", model="gpt-4o-mini", client=client)

    provider(
        {
            "prompt": "hi",
            "_model_temperature": 0.0,
            "_model_top_p": 1.0,
            "_model_seed": 123,
            "_model_max_tokens": 456,
        }
    )

    call = client.chat.completions.calls[0]
    assert call["temperature"] == 0.0
    assert call["top_p"] == 1.0
    assert call["seed"] == 123
    assert call["max_completion_tokens"] == 456


def test_missing_usage_with_empty_response_keeps_estimated_provenance():
    payload = {"prompt": "hello"}

    usage = _usage_from_resp(
        SimpleNamespace(), "gpt-4o-mini", 1, payload=payload, text=""
    )

    assert usage["input_tokens"] == estimate_input_tokens(payload)[1]
    assert usage["output_tokens"] == 0
    assert usage["estimated_cost_krw"] > 0
    assert usage["usage_provenance"] == "estimated"
    assert usage["usage_estimator_version"] == (
        "input:utf8-json-bytes-v1,output:utf8-text-bytes-v1"
    )


def test_explicit_zero_usage_is_not_confused_with_missing_usage():
    response = SimpleNamespace(
        usage=SimpleNamespace(prompt_tokens=5, completion_tokens=0)
    )

    usage = _usage_from_resp(
        response, "gpt-4o-mini", 1, payload={"prompt": "hello"}, text=""
    )

    assert usage["input_tokens"] == 5
    assert usage["output_tokens"] == 0
    assert usage["estimated_cost_krw"] > 0
    assert usage["usage_provenance"] == "measured"
    assert usage["usage_estimator_version"] == "provider-reported"


def test_explicit_zero_input_cannot_underreport_non_empty_request():
    payload = {"prompt": "hello"}
    response = SimpleNamespace(
        usage=SimpleNamespace(prompt_tokens=0, completion_tokens=0)
    )

    usage = _usage_from_resp(
        response, "gpt-4o-mini", 1, payload=payload, text=""
    )

    assert usage["input_tokens"] == estimate_input_tokens(payload)[1]
    assert usage["output_tokens"] == 0
    assert usage["usage_provenance"] == "estimated"
    assert usage["usage_estimator_version"] == "input:utf8-json-bytes-v1"


def test_to_messages_rejects_empty_payload():
    with pytest.raises(ValueError, match="model input"):
        _to_messages({})


def test_build_model_gateway_degrades_chat_without_nvidia_key(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-embedding-test")
    gw = build_model_gateway()
    assert isinstance(gw, StaticModelGateway)
    assert gw.provider_name is None
    assert gw.model_name is None
    assert gw.embedding_provider_name == "openai"
    # degrade provider는 외부 호출 없이 빈 문자열
    assert gw.provider({"prompt": "x"}) == ""


def test_build_model_gateway_uses_nvidia_without_openai_embedding(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("NVIDIA_API_KEY", "test-key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    gw = build_model_gateway()
    assert isinstance(gw, StaticModelGateway)
    assert gw.provider_name == "nvidia"
    assert gw.embedding_provider is None
    assert gw.embedding_provider_name is None
    # provider는 ChatNVIDIA 콜러블 — 네트워크는 실제 호출 시에만(여기선 미호출)
    assert callable(gw.provider)
