import json
from decimal import Decimal

import httpx
import pytest
from scripts.dev.plan76_live_budget import (
    QualificationLimits,
    QualificationTransport,
    build_live_provider,
)


def request(**changes):
    return httpx.Request(
        "POST",
        "https://api.deepseek.com/chat/completions",
        json={
            "model": "deepseek-flash",
            "max_tokens": 2048,
            "thinking": {"type": "disabled"},
            "messages": [],
            **changes,
        },
    )


def test_reviewed_batch_estimate_stays_below_twenty_cents():
    assert Decimal(QualificationLimits().cost_plan()["estimated_upper_usd"]) < Decimal("0.20")


def test_request_limit_survives_a_process_transport_restart(tmp_path):
    calls = []
    inner = httpx.MockTransport(lambda req: calls.append(req) or httpx.Response(200, json={}))
    journal = tmp_path / "attempts.sqlite"
    for _ in range(8):
        client = QualificationTransport(inner, journal, approval_ref="synthetic-approval")
        client.handle_request(request())
    client = QualificationTransport(inner, journal, approval_ref="synthetic-approval")
    with pytest.raises(RuntimeError, match="exhausted"):
        client.handle_request(request())
    assert len(calls) == 8


def test_uncertain_request_cannot_be_replayed_or_replaced(tmp_path):
    calls = []

    def interrupted(req):
        calls.append(req)
        raise httpx.ReadTimeout("synthetic timeout")

    journal = tmp_path / "attempts.sqlite"
    client = QualificationTransport(
        httpx.MockTransport(interrupted), journal, approval_ref="synthetic-approval"
    )
    with pytest.raises(httpx.ReadTimeout):
        client.handle_request(request())
    client = QualificationTransport(
        httpx.MockTransport(interrupted), journal, approval_ref="synthetic-approval"
    )
    with pytest.raises(RuntimeError, match="uncertain"):
        client.handle_request(request())
    assert len(calls) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"max_tokens": 2049},
        {"model": "deepseek-v4-pro"},
        {"thinking": {"type": "enabled"}},
        {"stream": True},
    ],
)
def test_unreviewed_model_or_unbounded_output_never_reaches_the_provider(tmp_path, change):
    calls = []
    client = QualificationTransport(
        httpx.MockTransport(lambda req: calls.append(req) or httpx.Response(200, json={})),
        tmp_path / "attempts.sqlite",
        approval_ref="synthetic-approval",
    )
    with pytest.raises(ValueError):
        client.handle_request(request(**change))
    assert not calls


def test_actual_sdk_and_product_provider_send_the_reviewed_caps_without_retries(tmp_path):
    calls = []

    def provider_reply(req):
        calls.append(json.loads(req.content))
        return httpx.Response(
            200,
            json={
                "id": "synthetic",
                "object": "chat.completion",
                "created": 1,
                "model": "deepseek-flash",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "synthetic reply"},
                    }
                ],
                "usage": {"prompt_tokens": 20, "completion_tokens": 5, "total_tokens": 25},
            },
        )

    provider = build_live_provider(
        tmp_path / "attempts.sqlite",
        api_key="synthetic-key",
        approval_ref="synthetic-approval",
        transport=httpx.MockTransport(provider_reply),
    )
    text, usage = provider({"messages": [{"role": "user", "content": "synthetic input"}]})
    assert text == "synthetic reply" and usage["input_tokens"] == 20
    assert len(calls) == 1 and calls[0]["max_tokens"] == 2048
    assert calls[0]["thinking"] == {"type": "disabled"}
