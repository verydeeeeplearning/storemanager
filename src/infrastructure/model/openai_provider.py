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
