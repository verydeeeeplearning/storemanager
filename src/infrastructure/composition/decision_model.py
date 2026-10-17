"""Decision 모델 게이트웨이 조립 (dm1, D2-2). 조립은 composition root 에서만 한다.

`build_model_gateway`(텍스트 모델)와 같은 배선 규칙을 따른다.

- 예산 원장: `conn_factory` 가 있으면 run 범위 durable 원장, 없으면 인메모리다. run 이 없는 호출
  (평가 채점)은 호출자가 `budget_ledger` 로 `PlatformCorpusBudgetLedger` 같은 전용 원장을 주입한다.
- 감사: `conn_factory` 가 있으면 `RepositoryAuditSink`(운영에서는 저장 실패가 호출을 막는다).
- 키: `OPENAI_API_KEY`(env 전용). 없으면 provider 없이 만들어 호출이 `failed` 결과로 돌아온다.
  텍스트 게이트웨이와 달리 prod 기동을 막지 않는다. Decision 은 선택 기능이고, 호출자는
  `answered` 가 아니면 기본 동작으로 내려가야 하기 때문이다.
- 추적: `tracer` 와 `context_for` 를 주면 `TracingDecisionGateway` 로 감싼다
  (`model.turn` 계열 span).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from src.infrastructure.composition import config
from src.infrastructure.model.decision_gateway import (
    DEFAULT_MAX_ATTEMPTS,
    DecisionModelGateway,
)


def build_decision_model_gateway(
    conn_factory: Callable[[], Any] | None = None,
    *,
    budget_ledger: Any | None = None,
    api_key: str | None = None,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    tracer: Any | None = None,
    context_for: Callable[[Any], Any] | None = None,
) -> object:
    """`DecisionModelPort` 구현을 조립한다."""
    from src.infrastructure.model.decision_provider import make_openai_decision_provider

    key = (api_key if api_key is not None else config.openai_api_key() or "").strip()
    provider = make_openai_decision_provider(api_key=key) if key else None

    kwargs: dict[str, Any] = {}
    if budget_ledger is not None:
        kwargs["budget_ledger"] = budget_ledger
    if conn_factory is not None:
        from src.infrastructure.model.audit_sink import RepositoryAuditSink
        from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
        from src.infrastructure.persistence.supabase_repo import PostgresStateRepository

        kwargs.setdefault("budget_ledger", PostgresModelBudgetLedger(conn_factory))
        kwargs["audit_sink"] = RepositoryAuditSink(PostgresStateRepository(conn_factory))
        kwargs["audit_required"] = config._is_prod()
    gateway = DecisionModelGateway(provider=provider, max_attempts=max_attempts, **kwargs)
    if tracer is None or context_for is None:
        return gateway
    from src.infrastructure.observability.tracing_decision_gateway import TracingDecisionGateway

    return TracingDecisionGateway(inner=gateway, tracer=tracer, context_for=context_for)
