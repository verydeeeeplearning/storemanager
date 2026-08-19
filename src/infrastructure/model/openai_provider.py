"""OpenAI provider — ModelGateway의 외부 전송 경계 구현 (PLAN_37 walking skeleton).

StaticModelGateway가 privacy decision·redaction·provider allowlist·budget를 *먼저* 강제하고,
허용된 payload만 이 provider에 넘긴다. 즉 provider는 "전송만" 한다(정책 판단 없음).
시크릿(api_key)은 env로만 주입한다. `openai`는 lazy import(미설치/미사용 환경 보호),
테스트는 client를 주입해 네트워크 없이 검증한다.
"""

from __future__ import annotations

import math
import re
import time
from collections.abc import Mapping
from decimal import Decimal
from typing import Any, Literal

from src.domain.interfaces.ports import ModelUsage
from src.domain.services.model_pricing import estimate_cost_krw
from src.domain.services.model_token_estimator import (
    estimate_input_tokens,
    estimate_output_tokens,
)
from src.infrastructure.app_env import env_float, env_int

DEFAULT_MODEL = "gpt-4o-mini"
_INTEGER_USAGE_COUNTER = re.compile(r"\+?[0-9]+\Z")


def _client_kwargs() -> dict[str, Any]:
    """OpenAI 클라이언트 timeout/max_retries (감사 F-F: 기본 ~600s 블로킹 방지).

    외부 모델 호출은 명시 timeout으로 tick/이벤트 루프 블로킹을 막는다(drivers/base.py와 정렬).
    env로 운영 조정: OPENAI_TIMEOUT_S(기본 30초), OPENAI_MAX_RETRIES(기본 2).
    """
    return {
        "timeout": env_float("OPENAI_TIMEOUT_S", 30),
        "max_retries": env_int("OPENAI_MAX_RETRIES", 2),
    }


def _usage_from_resp(
    resp: Any,
    model: str,
    latency_ms: int,
    *,
    payload: Mapping[str, Any],
    text: str,
) -> ModelUsage:
    """OpenAI 응답의 usage(prompt/completion tokens)를 ModelUsage로 환산(감사 F-A).

    누락·무효 counter와 비어 있지 않은 input/output의 0은 versioned
    conservative estimate로 표시한다. 빈 response의 명시적 output 0만 측정값이다.
    """
    u = getattr(resp, "usage", None)
    in_tok = _usage_counter(u, "prompt_tokens")
    out_tok = _usage_counter(u, "completion_tokens")
    estimator_versions: list[str] = []
    if in_tok in (None, 0):
        estimator, in_tok = estimate_input_tokens(payload)
        estimator_versions.append(f"input:{estimator}")
    if out_tok is None or (out_tok == 0 and text):
        estimator, out_tok = estimate_output_tokens(text)
        estimator_versions.append(f"output:{estimator}")
    assert in_tok is not None and out_tok is not None
    provenance: Literal["measured", "estimated"] = "estimated" if estimator_versions else "measured"
    return ModelUsage(
        input_tokens=in_tok,
        output_tokens=out_tok,
        model_name=model,
        latency_ms=latency_ms,
        estimated_cost_krw=estimate_cost_krw(model, in_tok, out_tok),
        usage_provenance=provenance,
        usage_estimator_version=(
            ",".join(estimator_versions) if estimator_versions else "provider-reported"
        ),
    )


def _usage_counter(usage: Any, name: str) -> int | None:
    if usage is None or not hasattr(usage, name):
        return None
    return _coerce_usage_counter(getattr(usage, name))


def _coerce_usage_counter(value: Any) -> int | None:
    """Accept only finite, non-negative, integral provider counters."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str):
        raw = value.strip()
        return int(raw) if _INTEGER_USAGE_COUNTER.fullmatch(raw) else None
    if isinstance(value, float):
        if not math.isfinite(value) or value < 0 or not value.is_integer():
            return None
        return int(value)
    if isinstance(value, Decimal):
        if not value.is_finite() or value < 0 or value != value.to_integral_value():
            return None
        return int(value)
    return None


def _openai_tool_call(call: Mapping[str, Any]) -> dict[str, Any]:
    """우리 payload 형상 → OpenAI wire 형상 (PLAN_46 F-13).

    게이트웨이가 검사하는 payload는 `{"id","tool","arguments"}`다. OpenAI가 요구하는
    `{"function": {"name": ...}}`를 그쪽에 쓰지 않는 이유는 **키 이름 충돌**이다 —
    `name` 키가 게이트웨이의 person-identity 가드에 걸려 정상 도구 호출이 전부
    차단됐다(실측). 변환은 wire format의 관심사이므로 전송 경계인 여기서 한다.
    """
    return {
        "id": call.get("id") or "",
        "type": "function",
        "function": {
            "name": call.get("tool") or "",
            "arguments": call.get("arguments") or "{}",
        },
    }


def _to_messages(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    """gateway가 넘긴 (redact 가능) payload를 chat messages로 변환."""
    messages = payload.get("messages")
    if isinstance(messages, list) and messages:
        converted: list[dict[str, Any]] = []
        for m in messages:
            item: dict[str, Any] = {
                "role": str(m.get("role", "user")),
                "content": str(m.get("content", "")),
            }
            if m.get("tool_call_id"):
                item["tool_call_id"] = m["tool_call_id"]
            if m.get("tool_calls"):
                item["tool_calls"] = [_openai_tool_call(call) for call in m["tool_calls"]]
            converted.append(item)
        return converted
    # 🔴 **`system_prompt` 를 읽지 않고 있었다** (실측 2026-08-19). 필드는 채워져
    #    있었고 변환이 통째로 버렸다 — 빈 문자열이 아니라 필드째라서 아무도 못 봤다.
    #    두 가지가 조용히 꺼져 있었다:
    #      · LightRAG 의 추출 **형식 지시**(`operate.py:3488`) → 모델이 형식을 지어내
    #        파싱 0건. 잡은 `processed`, 지식 그래프는 빈 채로.
    #      · 우리 D10 **프롬프트 인젝션 격리 지시** → 보안 통제가 도달한 적 없음.
    #    ⚠️ vision 경로(`_sanitize_vision_messages`)는 처음부터 넣고 있었다. 갈라진
    #    쪽은 텍스트였고, 갈라진 줄 몰랐다.
    built: list[dict[str, Any]] = []
    system = str(payload.get("system_prompt") or "")
    if system:
        built.append({"role": "system", "content": system})
    # gleaning(재추출)은 직전 왕복을 history 로 넘긴다 — 버리면 2차 추출이 1차를 모른다.
    history = payload.get("history_messages")
    if isinstance(history, list):
        for item in history:
            if isinstance(item, Mapping) and item.get("content") not in (None, ""):
                built.append(
                    {"role": str(item.get("role", "user")), "content": str(item["content"])}
                )
    for key in ("prompt", "text", "input"):
        if payload.get(key) not in (None, ""):
            built.append({"role": "user", "content": str(payload[key])})
            return built
    # 🔒 지시·history 가 있어도 **본문이 없으면 거부한다.** 조용한 빈 호출을 만들지 않는다.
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


def make_openai_provider(*, api_key: str, model: str = DEFAULT_MODEL, client: Any = None):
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
        return text, _usage_from_resp(resp, model, latency_ms, payload=payload, text=text)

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
        return text, _usage_from_resp(resp, model, latency_ms, payload=payload, text=text)

    return provider
