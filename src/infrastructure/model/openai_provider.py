"""OpenAI provider — ModelGateway의 외부 전송 경계 구현 (PLAN_37 walking skeleton).

StaticModelGateway가 privacy decision·redaction·provider allowlist·budget를 *먼저* 강제하고,
허용된 payload만 이 provider에 넘긴다. 즉 provider는 "전송만" 한다(정책 판단 없음).
시크릿(api_key)은 env로만 주입한다. `openai`는 lazy import(미설치/미사용 환경 보호),
테스트는 client를 주입해 네트워크 없이 검증한다.
"""

from __future__ import annotations

import os
import time
from collections.abc import Mapping
from typing import Any

from src.domain.interfaces.ports import ModelUsage
from src.infrastructure.model.pricing import estimate_cost_krw

DEFAULT_MODEL = "gpt-4o-mini"


def _client_kwargs() -> dict[str, Any]:
    """OpenAI 클라이언트 timeout/max_retries (감사 F-F: 기본 ~600s 블로킹 방지).

    외부 모델 호출은 명시 timeout으로 tick/이벤트 루프 블로킹을 막는다(drivers/base.py와 정렬).
    env로 운영 조정: OPENAI_TIMEOUT_S(기본 30초), OPENAI_MAX_RETRIES(기본 2).
    """
    return {
        "timeout": float(os.environ.get("OPENAI_TIMEOUT_S", "30")),
        "max_retries": int(os.environ.get("OPENAI_MAX_RETRIES", "2")),
    }


def _usage_from_resp(resp: Any, model: str, latency_ms: int) -> ModelUsage:
    """OpenAI 응답의 usage(prompt/completion tokens)를 ModelUsage로 환산(감사 F-A).

    resp.usage가 없으면(테스트 fake·구버전) 0 토큰으로 안전 처리. 비용은 단가표로 산출.
    """
    u = getattr(resp, "usage", None)
    in_tok = int(getattr(u, "prompt_tokens", 0) or 0) if u is not None else 0
    out_tok = int(getattr(u, "completion_tokens", 0) or 0) if u is not None else 0
    return ModelUsage(
        input_tokens=in_tok,
        output_tokens=out_tok,
        model_name=model,
        latency_ms=latency_ms,
        estimated_cost_krw=estimate_cost_krw(model, in_tok, out_tok),
    )


def _to_messages(payload: Mapping[str, Any]) -> list[dict[str, str]]:
    """gateway가 넘긴 (redact 가능) payload를 chat messages로 변환."""
    messages = payload.get("messages")
    if isinstance(messages, list) and messages:
        return [
            {"role": str(m.get("role", "user")), "content": str(m.get("content", ""))}
            for m in messages
        ]
    for key in ("prompt", "text", "input"):
        if payload.get(key) not in (None, ""):
            return [{"role": "user", "content": str(payload[key])}]
    raise ValueError("model input missing; refusing dict-string fallback")


def _completion_options(payload: Mapping[str, Any]) -> dict[str, Any]:
    options: dict[str, Any] = {}
    if payload.get("_model_temperature") is not None:
        options["temperature"] = payload["_model_temperature"]
    if payload.get("_model_top_p") is not None:
        options["top_p"] = payload["_model_top_p"]
    if payload.get("_model_seed") is not None:
        options["seed"] = payload["_model_seed"]
    if payload.get("_model_max_tokens") is not None:
        options["max_completion_tokens"] = payload["_model_max_tokens"]
    return options


def _sanitize_vision_messages(payload: Mapping[str, Any], msgs: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    system = str(payload.get("system_prompt") or "")
    if system:
        out.append({"role": "system", "content": system})
    for raw in msgs:
        if not isinstance(raw, Mapping):
            raise ValueError("vision message must be a mapping")
        role = str(raw.get("role", "user"))
        if role in {"system", "assistant"}:
            raise ValueError("caller-supplied system/assistant vision messages are not allowed")
        if role not in {"user", "tool"}:
            raise ValueError(f"unsupported vision message role: {role}")
        out.append({"role": "user", "content": raw.get("content", "")})
    return out


def make_openai_provider(
    *, api_key: str, model: str = DEFAULT_MODEL, client: Any = None
):
    """ModelGateway provider 콜백(Callable[[Mapping], tuple[str, ModelUsage]])을 만든다.

    client 미주입 시 첫 호출에서 openai.OpenAI를 lazy 생성한다(api_key는 env 출처, timeout 명시).
    반환은 (output_text, ModelUsage) — gateway가 실 토큰/비용/지연을 ModelResult에 전달(감사 F-A).
    """

    state: dict[str, Any] = {"client": client}

    def provider(payload: Mapping[str, Any]) -> tuple[str, ModelUsage]:
        if state["client"] is None:
            from openai import OpenAI  # lazy import

            state["client"] = OpenAI(api_key=api_key, **_client_kwargs())
        started = time.monotonic()
        resp = state["client"].chat.completions.create(
            model=model, messages=_to_messages(payload), **_completion_options(payload)
        )
        latency_ms = int((time.monotonic() - started) * 1000)
        text = resp.choices[0].message.content or ""
        return text, _usage_from_resp(resp, model, latency_ms)

    return provider


def _to_vision_messages(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    """vision payload(prompt·system_prompt·image_data·messages)를 OpenAI vision messages로.

    raganything 멀티모달은 이미 OpenAI 형식 messages를 넘기므로 그대로 전달. image_data(base64)
    형식은 user content에 image_url 블록을 덧붙인다. redact된 payload([REDACTED])는 텍스트로만.
    """
    msgs = payload.get("messages")
    if isinstance(msgs, list):
        return _sanitize_vision_messages(payload, msgs)
    system = str(payload.get("system_prompt") or "")
    prompt = str(payload.get("prompt") or "")
    user_content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    img = payload.get("image_data")
    if isinstance(img, str) and img and img != "[REDACTED]":
        user_content.append(
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img}"}}
        )
    out: list[dict[str, Any]] = []
    if system:
        out.append({"role": "system", "content": system})
    out.append({"role": "user", "content": user_content})
    return out


def make_openai_vision_provider(*, api_key: str, model: str = "gpt-4o", client: Any = None):
    """vision-aware ModelGateway provider — 이미지/표 캡션용 OpenAI vision 호출.

    텍스트 전용 make_openai_provider와 달리 image_url 블록을 보존한다(멀티모달). gateway가 privacy/
    allowlist/redaction을 먼저 강제하므로 provider는 전송만 한다. client 주입 시 네트워크 0(테스트).
    """
    state: dict[str, Any] = {"client": client}

    def provider(payload: Mapping[str, Any]) -> tuple[str, ModelUsage]:
        if state["client"] is None:
            from openai import OpenAI  # lazy import

            state["client"] = OpenAI(api_key=api_key, **_client_kwargs())
        started = time.monotonic()
        resp = state["client"].chat.completions.create(
            model=model, messages=_to_vision_messages(payload), **_completion_options(payload)
        )
        latency_ms = int((time.monotonic() - started) * 1000)
        text = resp.choices[0].message.content or ""
        return text, _usage_from_resp(resp, model, latency_ms)

    return provider
