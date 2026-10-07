"""브랜드 층위 `WorkPlan` 을 시험이 손으로 만들 때 쓰는 값 (PLAN_70 Phase 2 C11).

`test_hq_publication_integrity_pg.py` 가 발행 전 선언 한 벌을 심을 때 쓴다. 원래는 지운 배포
use case 시험 파일(`test_declaration_distribution.py`)의 보조 함수였고, 그 시험 파일을 지우면서
`src/` 코드가 아니라 시험 지원 코드로 옮겼다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import WorkPlan

_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)
_KIND = "open"


def _item(item_id: str = "brand_open") -> OperationItemDefinition:
    return OperationItemDefinition(
        item_id=item_id,
        label=f"{item_id} 확인",
        required_role="staff",
        due_offset_minutes=30,
        severity_on_miss="warning",
        evidence_rule=OperationEvidenceRule(allowed_kinds=(EvidenceKind.CHECK,), minimum_count=1),
        privacy_class="internal",
    )


def brand_plan(
    tenant: str, *, version: int = 1, effective_from: datetime | None = None
) -> WorkPlan:
    """`store_id=None` 이 곧 브랜드 층위다. 손으로 정하는 값이 아니다."""
    return WorkPlan(
        template_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{tenant}:brand:{_KIND}")),
        tenant_id=tenant,
        store_id=None,
        operation_kind=_KIND,
        version=version,
        effective_from=effective_from or (_NOW - timedelta(days=30)),
        timezone="Asia/Seoul",
        calendar_rule="daily",
        items=(_item(),),
        created_by="hq-1",
    )
