"""OpenAI provider — ModelGateway의 외부 전송 경계 구현 (PLAN_37 walking skeleton).

StaticModelGateway가 privacy decision·redaction·provider allowlist·budget를 *먼저* 강제하고,
허용된 payload만 이 provider에 넘긴다. 즉 provider는 "전송만" 한다(정책 판단 없음).
시크릿(api_key)은 env로만 주입한다. `openai`는 lazy import(미설치/미사용 환경 보호),
테스트는 client를 주입해 네트워크 없이 검증한다.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

DEFAULT_MODEL = "gpt-4o-mini"


def _to_messages(payload: Mapping[str, Any]) -> list[dict[str, str]]:
    """gateway가 넘긴 (redact 가능) payload를 chat messages로 변환."""
    messages = payload.get("messages")
    if isinstance(messages, list):
        return [
            {"role": str(m.get("role", "user")), "content": str(m.get("content", ""))}
            for m in messages
        ]
    for key in ("prompt", "text", "input"):
        if key in payload:
            return [{"role": "user", "content": str(payload[key])}]
    return [{"role": "user", "content": str(dict(payload))}]


def make_openai_provider(
    *, api_key: str, model: str = DEFAULT_MODEL, client: Any = None
):
    """ModelGateway provider 콜백(Callable[[Mapping], str])을 만든다.

    client 미주입 시 첫 호출에서 openai.OpenAI를 lazy 생성한다(api_key는 env 출처).
    """

    state: dict[str, Any] = {"client": client}

    def provider(payload: Mapping[str, Any]) -> str:
        if state["client"] is None:
            from openai import OpenAI  # lazy import

            state["client"] = OpenAI(api_key=api_key)
        resp = state["client"].chat.completions.create(
            model=model, messages=_to_messages(payload)
        )
        return resp.choices[0].message.content or ""

    return provider


def _to_vision_messages(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    """vision payload(prompt·system_prompt·image_data·messages)를 OpenAI vision messages로.

    raganything 멀티모달은 이미 OpenAI 형식 messages를 넘기므로 그대로 전달. image_data(base64)
    형식은 user content에 image_url 블록을 덧붙인다. redact된 payload([REDACTED])는 텍스트로만.
    """
    msgs = payload.get("messages")
    if isinstance(msgs, list):
        return [dict(m) for m in msgs]  # 이미 OpenAI 형식(멀티모달)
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

    def provider(payload: Mapping[str, Any]) -> str:
        if state["client"] is None:
            from openai import OpenAI  # lazy import

            state["client"] = OpenAI(api_key=api_key)
        resp = state["client"].chat.completions.create(
            model=model, messages=_to_vision_messages(payload)
        )
        return resp.choices[0].message.content or ""

    return provider
