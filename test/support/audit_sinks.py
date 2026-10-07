"""AuditSink 의 시험 대역.

2026-10-07 PLAN_70 B5: 운영은 `RepositoryAuditSink`(`src/infrastructure/model/audit_sink.py`)만
쓴다. 인메모리 수집기와 no-op sink 는 시험(`test_audit_sink.py`,
`test_tool_policy_enforcement.py`)만 써서 `test/support/` 아래로 옮겼다.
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
