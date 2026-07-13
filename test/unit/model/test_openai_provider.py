"""US-005 — OpenAI provider 인터페이스 + composition degrade. 네트워크 없음(client 주입)."""

from dataclasses import dataclass

import pytest
from src.infrastructure.composition import build_model_gateway
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.model.openai_provider import _to_messages, make_openai_provider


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
