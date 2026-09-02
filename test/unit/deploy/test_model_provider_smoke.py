from __future__ import annotations

from typing import Any

import scripts.checks.smoke_model_providers as smoke
from src.domain.interfaces.ports import ModelUsage


def _usage(model: str, *, output_tokens: int) -> ModelUsage:
    return ModelUsage(
        input_tokens=3,
        output_tokens=output_tokens,
        model_name=model,
        latency_ms=1,
        estimated_cost_krw=1,
        usage_provenance="measured",
        usage_estimator_version="provider-reported",
    )


def test_smoke_calls_both_pinned_providers(monkeypatch: Any) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "nvidia-test")
    monkeypatch.setenv("OPENAI_API_KEY", "openai-test")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-chat")
    monkeypatch.setenv("KP_EMBEDDING_MODEL", "text-embedding-3-small")
    monkeypatch.setenv("KP_EMBEDDING_DIM", "3")

    monkeypatch.setattr(
        smoke,
        "make_deepseek_provider",
        lambda **_: lambda _payload: ("OK", _usage("deepseek-chat", output_tokens=1)),
    )
    monkeypatch.setattr(
        smoke,
        "make_openai_embedder",
        lambda **_: (
            lambda _text: (
                [0.1, 0.2, 0.3],
                _usage("text-embedding-3-small", output_tokens=0),
            )
        ),
    )

    assert smoke.smoke_model_providers() == ("deepseek-chat", 4, 3)
