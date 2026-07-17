"""provider 회복탄력성 래퍼 — transient 재시도 + 선택적 모델 폴백 (감사 R1).

ModelGateway의 모든 LLM/Vision 호출이 단일 provider 콜을 통과한다. 그 콜에 재시도·폴백이 없으면
OpenAI 429/5xx/일시 timeout 한 번이 곧장 capability run 실패로 직결되고, release 후 재claim 시
그래프가 처음부터 재실행돼 비멱등 side-effect 중복 위험까지 동반한다.

본 래퍼는 gateway가 privacy/redaction/allowlist를 *먼저* 강제해 만든 payload에 대해서만 동작하므로
(provider 경계 안쪽), 재시도/폴백이 privacy 경계를 침해하지 않는다. 결정적 실패(ValueError 등)는
재시도하지 않는다 — 버그를 재시도로 은폐하지 않기 위함(HARNESS_PROTOCOL §7).

Clean Arch: openai 예외 타입은 lazy 해석(미설치 환경 보호). domain 무참조(infra 한정).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping
from typing import Any

from src.infrastructure.model.gateway import Provider

_log = logging.getLogger(__name__)


def _transient_exc_types() -> tuple[type[BaseException], ...]:
    """재시도 대상 transient 예외. openai SDK 가용 시 그 전송 예외도 포함(lazy)."""
    types: list[type[BaseException]] = [TimeoutError, ConnectionError]
    try:
        import openai

        types += [
            openai.APITimeoutError,
            openai.APIConnectionError,
            openai.RateLimitError,
            openai.InternalServerError,
        ]
    except Exception:  # noqa: BLE001 — openai 미설치/구조 변경 시 기본 전송 예외만
        pass
    return tuple(types)


def make_resilient_provider(
    primary: Provider,
    *,
    fallback: Provider | None = None,
    max_retries: int = 2,
    backoff_ms: int = 200,
    backoff_multiplier: float = 2.0,
    sleeper: Callable[[float], None] | None = None,
) -> Provider:
    """primary provider를 transient 재시도(+선택 fallback)로 감싼 Provider를 반환한다.

    transient 예외(timeout/connection/429/5xx)는 지수 백오프로 max_retries회 재시도하고, 소진되면
    fallback provider(있으면)로 1회 전환한다. 둘 다 실패하면 마지막 예외를 전파한다. 결정적 예외는
    재시도하지 않고 즉시 전파한다. 반환 타입(str | (str, ModelUsage))은 그대로 보존한다(투명 래퍼).
    """
    sleep = sleeper if sleeper is not None else time.sleep
    transient = _transient_exc_types()

    def provider(payload: Mapping[str, Any]) -> Any:
        delay = backoff_ms / 1000.0
        last_exc: BaseException | None = None
        for attempt in range(max_retries + 1):
            try:
                return primary(payload)
            except transient as exc:  # 결정적 예외(ValueError 등)는 여기 안 잡혀 즉시 전파
                last_exc = exc
                _log.warning(
                    "provider transient 실패 (attempt %d/%d): %s",
                    attempt + 1,
                    max_retries + 1,
                    exc,
                )
                if attempt < max_retries:
                    sleep(delay)
                    delay *= backoff_multiplier
        if fallback is not None:
            _log.warning("primary provider 재시도 소진 → fallback provider로 전환: %s", last_exc)
            return fallback(payload)
        assert last_exc is not None
        raise last_exc

    return provider
