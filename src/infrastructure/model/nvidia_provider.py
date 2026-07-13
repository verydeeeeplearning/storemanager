"""NVIDIA ChatNVIDIA transport behind the Store OS ModelGateway."""

from __future__ import annotations

import os
import re
import time
from collections.abc import Mapping
from typing import Any

from src.domain.interfaces.ports import ModelUsage
from src.domain.services.model_token_estimator import (
    estimate_input_tokens,
    estimate_output_tokens,
)
from src.infrastructure.model.openai_provider import _completion_options, _to_messages
from src.infrastructure.model.pricing import estimate_cost_krw

DEFAULT_MODEL = "z-ai/glm-5.2"
DEFAULT_MAX_COMPLETION_TOKENS = 16_384
_TRANSIENT_STATUS = re.compile(r"^\[(?:429|5\d\d)\]")


class NvidiaTransientError(ConnectionError):
    """Retryable NVIDIA transport or HTTP failure."""


def _counter(values: Mapping[str, Any], *names: str) -> int:
    for name in names:
        if name in values:
            value = values[name]
            if isinstance(value, bool):
                return -1
            try:
                return int(value)
            except (TypeError, ValueError):
                return -1
    return 0


def _usage_from_response(
    response: Any,
    model: str,
    latency_ms: int,
    payload: Mapping[str, Any],
    text: str,
) -> ModelUsage:
    usage = getattr(response, "usage_metadata", None)
    if not isinstance(usage, Mapping):
        usage = {}
    metadata = getattr(response, "response_metadata", None)
    token_usage = metadata.get("token_usage", {}) if isinstance(metadata, Mapping) else {}
    if not isinstance(token_usage, Mapping):
        token_usage = {}

    input_tokens = _counter(usage, "input_tokens")
    output_tokens = _counter(usage, "output_tokens")
    if input_tokens == 0:
        input_tokens = _counter(token_usage, "prompt_tokens", "input_tokens")
    if output_tokens == 0:
        output_tokens = _counter(token_usage, "completion_tokens", "output_tokens")

    # Hosted/free endpoints do not consistently return usage. Zero cannot be
    # treated as measured usage because it would release the durable reservation.
    if input_tokens == 0:
        _, input_tokens = estimate_input_tokens(payload)
    if output_tokens == 0 and text:
        _, output_tokens = estimate_output_tokens(text)
    return ModelUsage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        model_name=model,
        latency_ms=latency_ms,
        estimated_cost_krw=estimate_cost_krw(model, input_tokens, output_tokens),
    )


def _invoke_options(payload: Mapping[str, Any], max_completion_tokens: int) -> dict[str, Any]:
    options = _completion_options(payload)
    requested_cap = payload.get("_model_max_tokens")
    if isinstance(requested_cap, int) and requested_cap > 0:
        options["max_completion_tokens"] = min(requested_cap, max_completion_tokens)
    return options


def _text(response: Any) -> str:
    content = getattr(response, "content", "")
    if isinstance(content, str):
        return content
    return str(getattr(response, "text", ""))


def _is_transient(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    if exc.__class__.__module__.startswith("requests") and exc.__class__.__name__ in {
        "Timeout",
        "ConnectTimeout",
        "ReadTimeout",
        "ConnectionError",
    }:
        return True
    return _TRANSIENT_STATUS.match(str(exc)) is not None


def make_nvidia_provider(
    *,
    api_key: str,
    model: str = DEFAULT_MODEL,
    temperature: float = 1.0,
    top_p: float = 1.0,
    max_completion_tokens: int = DEFAULT_MAX_COMPLETION_TOKENS,
    seed: int = 42,
    timeout_s: float | None = None,
    client: Any = None,
):
    """Build a lazy, synchronous ModelGateway provider using ChatNVIDIA."""

    state: dict[str, Any] = {"client": client}

    def provider(payload: Mapping[str, Any]) -> tuple[str, ModelUsage]:
        if state["client"] is None:
            from langchain_nvidia_ai_endpoints import ChatNVIDIA

            state["client"] = ChatNVIDIA(
                model=model,
                api_key=api_key,
                temperature=temperature,
                top_p=top_p,
                max_completion_tokens=max_completion_tokens,
                seed=seed,
                timeout=(
                    float(timeout_s)
                    if timeout_s is not None
                    else float(os.environ.get("NVIDIA_TIMEOUT_S", "120"))
                ),
            )
        started = time.monotonic()
        try:
            response = state["client"].invoke(
                _to_messages(payload), **_invoke_options(payload, max_completion_tokens)
            )
        except Exception as exc:
            if _is_transient(exc):
                raise NvidiaTransientError(str(exc)) from exc
            raise
        latency_ms = int((time.monotonic() - started) * 1000)
        text = _text(response)
        return text, _usage_from_response(response, model, latency_ms, payload, text)

    return provider
