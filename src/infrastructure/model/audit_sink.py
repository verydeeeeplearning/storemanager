"""AuditSink 어댑터 — ModelGateway 결정의 audit seam (PLAN_38 audit-persist).

실 durable DB sink(Postgres audit 테이블)는 후속이다. 본 모듈은 포트 seam을 materialize해
gateway/composition이 지금 배선할 수 있게 한다(InMemory=관측/테스트, Null=비활성).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field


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
