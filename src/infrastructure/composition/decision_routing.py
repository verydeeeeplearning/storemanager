"""Decision 소비자의 조립 지점 - 포트 공급, 모드, 회로 차단, 정책 허용 (P71-DM2, P71-DMW).

## 포트 공급은 이 파일의 `runtime_decision_port` 한 곳입니다

근거 대조(`parts.build_agent_grounding`)는 여기서 포트를 받습니다. 점주 질문 패널은 PLAN70
Phase 8 8.7 2단계에서 지웠으므로 소비자는 근거 대조 하나입니다. 호출 지점마다 신원, 정책, 예산이
다르므로 호출 지점이 그 문맥(`DecisionCallContext`)을 넘기고,
이 함수가 dm1 게이트웨이를 지나는 어댑터를 돌려줍니다.

| 조건 | 결과 |
|---|---|
| `STOREOS_DECISION_MODE=off` | `None`. 기존 경로가 그대로 동작한다 |
| `OPENAI_API_KEY` 없음 | `None`. 기존 경로가 그대로 동작한다(예외로 표면을 죽이지 않는다) |
| 호출 문맥 없음 | `None`. 정책 없이 호출할 수 없다 |
| 그 밖 | `GatewayRuntimeDecisionPort` |

게이트웨이, 원장, 감사 sink, 회로 차단기는 프로세스에서 하나를 공유합니다. 차단기는 provider 단위
상태이므로 호출 문맥마다 새로 만들면 아무것도 막지 못합니다. 소비자 경로의 게이트웨이는 재시도를
끕니다(`max_attempts=1`). 소비자의 `timeout_s`는 한 번의 대기 상한이고, 기존 경로가 곧 재시도이기
때문입니다.

## 예산 원장

run 범위 원장(`PostgresModelBudgetLedger`)은 살아 있는 `graph_runs` 리스를 요구합니다. 소비자 호출은
run 안(근거 대조)과 run 밖(점주 질문)에 모두 있으므로 둘 다 run 이 없는 지출 원장
(`PostgresRunlessSpendLedger`)을 씁니다. 호출당 상한은 호출 문맥의 `TokenBudget`이 걸고, 테넌트 월
예산 입장은 이 원장이 거칩니다. DB가 없으면 인메모리 원장입니다.

## 모드

`STOREOS_DECISION_MODE`는 `off`, `shadow`, `on`이며 기본값은 `shadow`입니다. 처음에는 Decision을
호출하되 결과를 행동에 쓰지 않고 `(확률, 기존 판단)`만 모읍니다. 잘못된 값은 조용히 기본값으로
돌아가지 않고 예외로 막습니다.

## 정책 허용

`decision` 라우트는 호출한 정책 스냅샷의 `allowed_models`에 `gpt-6-luna`가, `provider_allowlist`에
`openai`가 있을 때만 열립니다. 정책 스냅샷은 `build_runtime_policy_provider`가 run 생성 시점에
얼리므로 `policy_grants`가 Decision이 켜져 있을 때만 그 두 값을 더합니다. 테넌트 정책 행은
바꾸지 않습니다(SQL 변경 없음). Decision을 쓰지 않는 배포에서는 스냅샷이 전혀 바뀌지 않습니다.

## 임계값과 차단기 환경 변수

임계값 기본값은 `DecisionThresholds`에 있습니다. 라벨 예시로 조정한 값만 환경 변수로 바꿉니다.
잘못된 값(범위 밖, 수락 임계값이 거절 임계값보다 낮음)은 기동 시 예외로 막습니다. 조용히 기본값으로
돌아가면 사람이 조정했다고 믿는 임계값이 적용되지 않기 때문입니다.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.runtime_decision import DecisionMode, RuntimeDecisionPort
from src.domain.services.decision_routing import DEFAULT_DECISION_THRESHOLDS, DecisionThresholds
from src.domain.value_objects.decision import DECISION_MODEL, DECISION_PROVIDER
from src.infrastructure.app_env import env_float, env_int, env_text
from src.infrastructure.composition import config
from src.infrastructure.model.decision_circuit_breaker import DecisionCircuitBreaker
from src.infrastructure.model.decision_gateway import DecisionModelGateway
from src.infrastructure.model.runtime_decision_port import (
    DecisionCallContext,
    GatewayRuntimeDecisionPort,
)

__all__ = [
    "binding_for_run",
    "decision_enabled",
    "decision_mode",
    "decision_thresholds",
    "policy_grants",
    "reset_runtime_decision_state",
    "runtime_decision_port",
]

_DEFAULT_BREAKER_FAILURES = 5
_DEFAULT_BREAKER_COOLDOWN_S = 60.0


def decision_mode(env: Mapping[str, str] | None = None) -> DecisionMode:
    """`STOREOS_DECISION_MODE`. 비우면 `shadow`. 모르는 값은 예외다."""
    raw = env_text("STOREOS_DECISION_MODE", DecisionMode.SHADOW.value, env).lower()
    try:
        return DecisionMode(raw)
    except ValueError as exc:
        raise InvalidValue("STOREOS_DECISION_MODE must be one of off, shadow, on") from exc


def _openai_key(env: Mapping[str, str] | None) -> str:
    return env_text("OPENAI_API_KEY", "", env)


def decision_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Decision을 쓸 수 있는가. 모드가 `off`가 아니고 OpenAI 키가 있을 때 참이다."""
    return decision_mode(env) is not DecisionMode.OFF and bool(_openai_key(env))


def workflow_decisions_available(env: Mapping[str, str] | None = None) -> bool:
    """업무 흐름의 Decision 분기에 답을 줄 수 있는가. 모드가 `on`이고 OpenAI 키가 있을 때만 참이다.

    분기는 답으로 다음 단계를 고르는 행동이므로 shadow는 포함하지 않는다. 실행기에 포트를 주는
    판단과 점주에게 미리 알리는 판단이 이 함수 하나를 함께 쓴다.
    """
    return decision_mode(env) is DecisionMode.ON and bool(_openai_key(env))


def policy_grants(
    env: Mapping[str, str] | None = None,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """얼린 정책에 더할 `(모델, provider)`. Decision이 꺼져 있으면 둘 다 비어 있다."""
    if not decision_enabled(env):
        return (), ()
    return (DECISION_MODEL,), (DECISION_PROVIDER,)


def decision_thresholds(env: Mapping[str, str] | None = None) -> DecisionThresholds:
    """환경 변수로 덮어쓴 임계값. 변수가 없으면 `DecisionThresholds` 기본값입니다."""
    d = DEFAULT_DECISION_THRESHOLDS
    return DecisionThresholds(
        grounding_accept_min=env_float(
            "STOREOS_DECISION_GROUNDING_ACCEPT_MIN", d.grounding_accept_min, env
        ),
        grounding_reject_max=env_float(
            "STOREOS_DECISION_GROUNDING_REJECT_MAX", d.grounding_reject_max, env
        ),
        grounding_timeout_s=env_float(
            "STOREOS_DECISION_GROUNDING_TIMEOUT_S", d.grounding_timeout_s, env
        ),
        intent_accept_min=env_float("STOREOS_DECISION_INTENT_ACCEPT_MIN", d.intent_accept_min, env),
        intent_timeout_s=env_float("STOREOS_DECISION_INTENT_TIMEOUT_S", d.intent_timeout_s, env),
        dynamic_timeout_s=env_float("STOREOS_DECISION_DYNAMIC_TIMEOUT_S", d.dynamic_timeout_s, env),
    )


# -- 호출 문맥 ---------------------------------------------------------------


def binding_for_run(ctx: Any) -> DecisionCallContext | None:
    """run 안의 호출(근거 대조). 예산이 묶이지 않은 run 은 문맥을 만들지 않는다."""
    budget = ctx.control.token_budget
    if budget is None:
        return None
    return DecisionCallContext(identity=ctx.identity, policy=ctx.policy, budget=budget)


# -- 포트 공급 ---------------------------------------------------------------


@dataclass(frozen=True)
class _Shared:
    gateway: DecisionModelGateway
    breaker: DecisionCircuitBreaker


_shared_lock = threading.Lock()
_shared: dict[tuple[str, str, int, float], _Shared] = {}


def reset_runtime_decision_state() -> None:
    """공유 게이트웨이와 차단기를 버린다. 시험과 설정 변경 뒤 재조립에 쓴다."""
    with _shared_lock:
        _shared.clear()


def _shared_for(api_key: str, env: Mapping[str, str] | None) -> _Shared:
    failures = env_int(
        "STOREOS_DECISION_BREAKER_FAILURES",
        _DEFAULT_BREAKER_FAILURES,
        env=env,
        minimum=1,
        maximum=100,
    )
    cooldown = env_float("STOREOS_DECISION_BREAKER_COOLDOWN_S", _DEFAULT_BREAKER_COOLDOWN_S, env)
    dsn = config.state_db_dsn() or ""
    key = (api_key, dsn, failures, cooldown)
    with _shared_lock:
        existing = _shared.get(key)
        if existing is not None:
            return existing
        built = _Shared(
            gateway=_build_gateway(api_key, dsn),
            breaker=DecisionCircuitBreaker(failure_threshold=failures, cooldown_s=cooldown),
        )
        _shared[key] = built
        return built


def _build_gateway(api_key: str, dsn: str) -> DecisionModelGateway:
    from src.infrastructure.composition.decision_model import build_decision_model_gateway

    if not dsn:
        return cast(
            DecisionModelGateway,
            build_decision_model_gateway(api_key=api_key, max_attempts=1),
        )
    from src.infrastructure.model.spend_ledger import PostgresRunlessSpendLedger

    conn_factory = config._conn_factory(dsn)
    return cast(
        DecisionModelGateway,
        build_decision_model_gateway(
            conn_factory,
            budget_ledger=PostgresRunlessSpendLedger(conn_factory),
            api_key=api_key,
            max_attempts=1,
        ),
    )


def runtime_decision_port(
    binding: DecisionCallContext | None = None, *, env: Mapping[str, str] | None = None
) -> RuntimeDecisionPort | None:
    """런타임 소비자가 쓰는 Decision 포트. 쓸 수 없으면 `None`(기존 경로로 저하 동작)."""
    if binding is None or not decision_enabled(env):
        return None
    shared = _shared_for(_openai_key(env), env)
    return GatewayRuntimeDecisionPort(
        shared.gateway,
        binding,
        breaker=shared.breaker,
        audit_sink=shared.gateway.audit_sink,
    )
