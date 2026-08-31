"""문서가 개정되면 **영향받은 항목만** 재승인 대기로 올라온다 (PLAN_61 Phase 7.3).

## 🥇 두 번째 단언이 이 Phase 의 요점이다

지목하는 쪽은 쉽다. 어려운 것은 **지목하지 않는 쪽**이다 — 같은 문서의 다른 쪽만
바뀌었는데 그 문서를 인용한 항목을 전부 올리면 목록이 매번 수십 줄이 되고 아무도 안
본다. 그때부터 이 장치는 장식이고, 있는데 읽히지 않는 것은 없는 것보다 나쁘다.

🔒 그래서 판정 단위가 **문서가 아니라 span** 이다 — `(doc_id, page_idx, excerpt_hash)`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import WorkPlan

pytestmark = [pytest.mark.integration]

_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)
_KIND = "open"
_DOC = "manual-2026"

_OLD_P3 = "a" * 64
_NEW_P3 = "b" * 64
_OLD_P9 = "c" * 64
_NEW_P9 = "d" * 64


def _plan(tenant: str) -> WorkPlan:
    """두 항목이 **같은 문서의 다른 쪽**을 인용한다 — 이것이 이 테스트의 전부다."""
    return WorkPlan(
        template_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{tenant}:brand:{_KIND}")),
        tenant_id=tenant,
        store_id=None,
        operation_kind=_KIND,
        version=1,
        effective_from=_NOW - timedelta(days=30),
        timezone="Asia/Seoul",
        calendar_rule="daily",
        items=(_item("fridge_temp"), _item("floor_clean")),
        created_by="hq-1",
    )


def _item(item_id: str) -> OperationItemDefinition:
    return OperationItemDefinition(
        item_id=item_id,
        label=f"{item_id} 확인",
        required_role="staff",
        due_offset_minutes=30,
        severity_on_miss="warning",
        evidence_rule=OperationEvidenceRule(allowed_kinds=(EvidenceKind.CHECK,), minimum_count=1),
        privacy_class="internal",
    )


@pytest.fixture
def _seeded(pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]) -> dict[str, str]:
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    tenant = seed_tenants["tenant_a"]
    plan = _plan(tenant)
    PostgresStandardsWriter(admin_conn_factory).plant(plan)
    with admin_conn_factory() as conn:
        for item_id, page, digest in (
            ("fridge_temp", 3, _OLD_P3),
            ("floor_clean", 9, _OLD_P9),
        ):
            conn.execute(
                "INSERT INTO work_item_groundings("
                "tenant_id, grounding_id, template_id, template_version, item_id, kind, "
                "doc_id, page_idx, excerpt_hash) "
                "VALUES (%s,%s,%s,1,%s,'document',%s,%s,%s)",
                (tenant, str(uuid.uuid4()), plan.template_id, item_id, _DOC, page, digest),
            )
    return {"tenant": tenant, "template": plan.template_id}


def _flag(
    conn_factory: Any, *, tenant: str, revised: dict[tuple[str, int], str]
) -> tuple[str, ...]:
    from src.application.use_cases.flag_revised_standards import flag_revised_standards
    from src.infrastructure.persistence.declaration_distributions import (
        PostgresStandardRevisionReviews,
    )
    from src.infrastructure.persistence.grounding_repository import PostgresGroundingRepository

    return flag_revised_standards(
        tenant_id=tenant,
        revised=revised,
        groundings=PostgresGroundingRepository(conn_factory),
        reviews=PostgresStandardRevisionReviews(conn_factory),
    )


def _pending(conn_factory: Any, tenant: str) -> list[tuple[str, int]]:
    with conn_factory() as conn:
        rows = conn.execute(
            "SELECT item_id, page_idx FROM standard_revision_reviews "
            "WHERE tenant_id = %s AND state = 'pending' ORDER BY item_id",
            (tenant,),
        ).fetchall()
    return [(row[0], int(row[1])) for row in rows]


def test_document_revision_flags_items(_seeded: dict[str, str], admin_conn_factory: Any) -> None:
    """🔴 `excerpt_hash` 가 달라진 span 을 참조하는 항목이 재승인 대기로 올라온다."""
    tenant = _seeded["tenant"]

    opened = _flag(admin_conn_factory, tenant=tenant, revised={(_DOC, 3): _NEW_P3})

    assert len(opened) == 1
    assert _pending(admin_conn_factory, tenant) == [("fridge_temp", 3)]


def test_unaffected_items_are_not_flagged(_seeded: dict[str, str], admin_conn_factory: Any) -> None:
    """🥇 **같은 문서의 다른 쪽만 바뀌면 그 항목은 건드리지 않는다.**

    이 단언이 없으면 문서를 고칠 때마다 전 항목이 재승인 대기가 되고, 그러면 아무도
    안 본다 — 장치가 장식이 되는 순간이다.
    """
    tenant = _seeded["tenant"]

    _flag(admin_conn_factory, tenant=tenant, revised={(_DOC, 3): _NEW_P3})

    assert ("floor_clean", 9) not in _pending(admin_conn_factory, tenant)


def test_reuploading_the_same_text_flags_nothing(
    _seeded: dict[str, str], admin_conn_factory: Any
) -> None:
    """⚠️ 다시 올렸다고 내용이 바뀐 것은 아니다(재인입·포맷 변경).

    해시가 같으면 그 항목의 근거는 **한 글자도 안 바뀌었다** — 올리면 그것이 곧 소음이다.
    """
    tenant = _seeded["tenant"]

    opened = _flag(admin_conn_factory, tenant=tenant, revised={(_DOC, 3): _OLD_P3})

    assert opened == ()
    assert _pending(admin_conn_factory, tenant) == []


def test_flagging_twice_converges(_seeded: dict[str, str], admin_conn_factory: Any) -> None:
    """🔒 같은 개정을 두 번 감지해도 대기가 둘이 되지 않는다.

    ⚠️ 인입은 재시도되는 경로다 — 수렴하지 않으면 재시도 한 번이 목록을 두 배로 만든다.
    """
    tenant = _seeded["tenant"]

    first = _flag(admin_conn_factory, tenant=tenant, revised={(_DOC, 3): _NEW_P3})
    second = _flag(admin_conn_factory, tenant=tenant, revised={(_DOC, 3): _NEW_P3})

    assert len(first) == 1
    assert second == (), "두 번째는 새로 연 것이 없어야 한다"
    assert _pending(admin_conn_factory, tenant) == [("fridge_temp", 3)]


def test_another_tenants_citation_is_not_flagged(
    _seeded: dict[str, str], admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 같은 `doc_id` 를 다른 테넌트도 인용할 수 있다 — 개정은 **묻는 테넌트의 것만** 흔든다."""
    tenant_b = seed_tenants["tenant_b"]

    _flag(admin_conn_factory, tenant=_seeded["tenant"], revised={(_DOC, 3): _NEW_P3})

    assert _pending(admin_conn_factory, tenant_b) == []
