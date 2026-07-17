"""AuditSink 어댑터 — ModelGateway 결정의 audit seam (PLAN_38 audit-persist).

실 durable DB sink(Postgres audit 테이블)는 후속이다. 본 모듈은 포트 seam을 materialize해
gateway/composition이 지금 배선할 수 있게 한다(InMemory=관측/테스트, Null=비활성).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import cast

from src.domain.interfaces.ports import StateRepository, TenantScope
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_DURABLE_FIELDS = {
    "actor_id",
    "data_class",
    "decision",
    "estimated_cost_krw",
    "estimator_version",
    "event",
    "input_estimation_error",
    "input_tokens",
    "latency_ms",
    "model_name",
    "output_tokens",
    "reason",
    "redaction_profile",
    "request",
    "reserved_cost_krw",
    "reserved_input_tokens",
    "reserved_output_tokens",
    "run_id",
    "tenant_id",
    "usage_status",
    "usage_provenance",
    "usage_estimator_version",
}


@dataclass
class InMemoryAuditSink:
    """결정을 인메모리 list로 수집(기존 동작 미러). 관측·테스트용."""

    entries: list[dict[str, str]] = field(default_factory=list)

    def record(self, entry: Mapping[str, str]) -> None:
        self.entries.append(dict(entry))


@dataclass
class NullAuditSink:
    """no-op sink — audit 비활성(명시적)."""

    def record(self, entry: Mapping[str, str]) -> None:
        return None


@dataclass(frozen=True)
class RepositoryAuditSink:
    """Persist privacy-safe ModelGateway metadata into the existing RLS audit_log."""

    repository: StateRepository

    def record(self, entry: Mapping[str, str]) -> None:
        safe = {key: str(entry[key]) for key in _DURABLE_FIELDS if key in entry}
        tenant_id = safe.get("tenant_id", "")
        request_id = safe.get("request", "")
        if not tenant_id or not request_id:
            raise ValueError("model audit requires tenant_id and request")
        event = safe.get("event", "unknown")
        self.repository.insert(
            "audit_log",
            {
                "id": str(uuid.uuid4()),
                "tenant_id": tenant_id,
                "actor_id": safe.get("actor_id") or None,
                "action": f"model_gateway.{event}",
                "target": request_id,
                "diff_ref": json.dumps(
                    safe, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ),
            },
            cast(TenantScope, GucTenantScope(tenant_id)),
        )
