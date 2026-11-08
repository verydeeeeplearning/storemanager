import httpx
import langchain_deepseek
import pytest
from src.infrastructure.model.deepseek_provider import (
    DeepSeekTransientError,
    make_deepseek_provider,
)


def test_product_provider_leaves_retries_to_the_explicit_resilient_adapter(monkeypatch):
    calls = []
    sdk = langchain_deepseek.ChatDeepSeek

    def response(request):
        calls.append(request)
        return httpx.Response(503, json={"error": {"message": "synthetic temporary failure"}})

    def configured(**kwargs):
        return sdk(**kwargs, http_client=httpx.Client(transport=httpx.MockTransport(response)))

    monkeypatch.setattr(langchain_deepseek, "ChatDeepSeek", configured)
    provider = make_deepseek_provider(api_key="synthetic-key", model="deepseek-flash")
    with pytest.raises(Exception) as captured:
        provider({"messages": [{"role": "user", "content": "synthetic request"}]})
    assert len(calls) == 1
    assert isinstance(captured.value, DeepSeekTransientError)
