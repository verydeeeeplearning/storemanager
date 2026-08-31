"""근거 평면에 **쓰는 쪽**이 무엇을 심는가 (PLAN_61 Phase 6.9).

🔴 **이 파일은 `test_grounding_plane_has_no_writer.py` 를 대체한다.** 그 센서는
*"`work_item_groundings` 에 INSERT 하는 production 코드가 0건"* 을 등재했고, 2026-08-31
`PostgresStandardsWriter` 가 생기며 설계대로 빨개졌다. 그 지시("지우고, 그 writer 가
무엇을 심는지 검증하는 테스트로 대체하라")를 여기서 이행한다.

## 🔒 가장 위험한 것부터 잰다 — **성숙도는 권한이다**

    observed·default  → M1   신호까지. 차단 못 한다
    confirmed·document → M2/M3 **판정 · 차단 가능**

이 writer 는 사람의 확인 없이 도는 자동 경로다. 그러니 여기서 `confirmed` 를 심을 수
있으면 그것은 곧 **권한 상승**이다 — 아무도 안 누른 기준이 남의 영업을 막는다.

## ⚠️ 화면이 아니라 컬럼으로 판정한다

*"기준이 심겼다"* 는 fixture 로도 참이 된다. 여기서는 실제 표를 되읽어 `kind`·`provisional`·
`content_sha256` 을 각각 확인한다([[graceful-degradation-hides-a-500]]).
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import WorkPlan
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

pytestmark = [pytest.mark.integration]

_AT = datetime(2026, 8, 31, 0, 0, tzinfo=UTC)


def _item(item_id: str, *, provisional: bool = True) -> OperationItemDefinition:
    return OperationItemDefinition(
        item_id=item_id,
        label=f"{item_id} 확인",
        required_role="staff",
        due_offset_minutes=30,
        severity_on_miss="warning",
        evidence_rule=OperationEvidenceRule(
            allowed_kinds=(EvidenceKind.PHOTO, EvidenceKind.CHECK),
            minimum_count=1,
        ),
        privacy_class="internal",
        provisional=provisional,
        default_source="industry:cafe" if provisional else None,
    )


def _plan(tenant: str, store: str, *items: OperationItemDefinition) -> WorkPlan:
    return WorkPlan(
        template_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{store}:open")),
        tenant_id=tenant,
        store_id=store,
        operation_kind="open",
        version=1,
        effective_from=_AT,
        timezone="Asia/Seoul",
        calendar_rule="daily",
        items=items or (_item("open_x"),),
        created_by="industry-defaults",
    )


def test_the_writer_can_only_plant_m1(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 **권한 상승 경계.** 자동 경로가 `confirmed` 를 심으면 아무도 안 누른 기준이 차단한다.

    🥇 DB 와 소스 **양쪽**에서 잰다. DB 만 보면 *"이번 입력엔 마침 없었다"* 로도 통과하고,
    소스만 보면 조립된 SQL 을 놓친다([[assembled-paths-erase-the-caller]]).

    ⚠️ 금지 목록을 손으로 적지 않는다. 처음엔 *"`default` 뿐"* 이라고 적었는데, 6.3 이
    `observed`(M1, 무해)를 더하자 센서가 빨개졌다 — **경계를 잘못 그은 것**이지 결함이
    아니었다. 지금은 `Maturity.can_block()` 에서 파생하므로 새 종류가 생겨도 따라온다.
    """
    from src.domain.entities.grounding import _MATURITY_OF, GroundingKind

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]

    PostgresStandardsWriter(admin_conn_factory).plant(_plan(tenant, store))

    kinds = pg_admin.execute(
        "SELECT DISTINCT kind FROM work_item_groundings WHERE tenant_id = %s", (tenant,)
    ).fetchall()
    assert {row["kind"] for row in kinds} == {"default"}

    blocking = {kind.value for kind in GroundingKind if _MATURITY_OF[kind].can_block()}
    assert blocking, "차단 가능한 종류가 하나도 없다 — 이 단언이 공허하다"

    source = Path("src/infrastructure/persistence/standards_writer.py").read_text(encoding="utf-8")
    literals = set(re.findall(r"'(observed|default|confirmed|document)'", source))
    assert not (literals & blocking), (
        f"이 writer 가 M2 이상 근거를 심을 수 있다: {sorted(literals & blocking)}"
        " — 사람이 누르지 않은 기준이 차단 권한을 갖는다"
    )


def test_a_planted_standard_says_it_is_provisional(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 Q4 — 화면이 *"임시 기준"* 이라고 말할 근거는 이 두 컬럼이다."""
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]

    PostgresStandardsWriter(admin_conn_factory).plant(_plan(tenant, store))

    row = pg_admin.execute(
        "SELECT provisional, default_source, allowed_evidence_kinds"
        " FROM operation_template_items WHERE tenant_id = %s",
        (tenant,),
    ).fetchone()
    assert row["provisional"] is True
    assert row["default_source"] == "industry:cafe"
    # 🔒 배열은 순서가 값의 일부다 — 카탈로그에서 순서만 바뀌어도 다른 행처럼 보이면 안 된다.
    assert row["allowed_evidence_kinds"] == ["check", "photo"]


def test_the_stored_hash_is_the_domains_hash(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 `operation_sessions.template_sha256` 이 **FK 로** 이 값을 본다.

    writer 가 해시를 스스로 계산하면 도메인과 한 비트만 갈라져도 세션이 통째로 안 열린다.
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    plan = _plan(tenant, store)

    PostgresStandardsWriter(admin_conn_factory).plant(plan)

    row = pg_admin.execute(
        "SELECT content_sha256 FROM operation_templates WHERE tenant_id = %s", (tenant,)
    ).fetchone()
    assert row["content_sha256"] == plan.content_sha256


def test_an_authored_item_gets_no_default_grounding(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 사람이 저작한 항목(Phase 8)은 출처가 우리가 아니다 — `default` 를 붙이면 거짓이다.

    ⚠️ 그리고 붙이려 하면 DB 의 `..._default_complete` CHECK 가 **심기 전체**를 거부한다.
    그러면 저작 경로가 이 writer 를 재사용할 수 없다.
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    plan = _plan(tenant, store, _item("open_a"), _item("open_b", provisional=False))

    planted = PostgresStandardsWriter(admin_conn_factory).plant(plan)

    assert set(planted) == {"open_a", "open_b"}, "저작 항목도 선언에는 들어간다"
    grounded = pg_admin.execute(
        "SELECT item_id FROM work_item_groundings WHERE tenant_id = %s", (tenant,)
    ).fetchall()
    assert {row["item_id"] for row in grounded} == {"open_a"}


def test_replanting_reuses_the_same_grounding_id(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 **수렴의 실제 메커니즘을 잰다.**

    `work_item_groundings` 에는 `(template, version, item, kind)` UNIQUE 가 **없다** —
    한 항목이 근거를 여럿 가질 수 있어야 하기 때문이다. 그래서 재실행이 안 늘어나는 이유는
    `ON CONFLICT` 가 아니라 **`grounding_id` 가 결정론적이라서**다. 행 수만 세면 그 사실이
    안 잡히고, 나중에 id 를 랜덤으로 바꾸면 조용히 매일 늘어난다.
    """
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    writer = PostgresStandardsWriter(admin_conn_factory)

    writer.plant(_plan(tenant, store))
    first = pg_admin.execute(
        "SELECT grounding_id::text FROM work_item_groundings WHERE tenant_id = %s", (tenant,)
    ).fetchone()["grounding_id"]
    writer.plant(_plan(tenant, store))
    rows = pg_admin.execute(
        "SELECT grounding_id::text FROM work_item_groundings WHERE tenant_id = %s", (tenant,)
    ).fetchall()

    assert [row["grounding_id"] for row in rows] == [first]


def test_a_failed_grounding_takes_the_declaration_with_it(
    pg_admin: Any, admin_conn_factory: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 선언만 남고 근거가 없으면 그 항목은 M0 다 — **화면에는 보이는데 아무 말도 안 한다.**

    그 증상은 *"에이전트가 조용하다"* 로 보여 원인과 닮지 않는다
    ([[zero-firings-looks-like-idle]]). 그래서 셋은 한 트랜잭션이어야 한다.

    🥇 근거 INSERT 를 실제로 실패시켜 잰다 — 트랜잭션 경계는 **깨뜨려 봐야** 확인된다.
    """
    import src.infrastructure.persistence.standards_writer as module

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    plan = _plan(tenant, store)
    broken = module._INSERT_GROUNDING.replace("'default'", "'confirmed'")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(module, "_INSERT_GROUNDING", broken)
        with pytest.raises(Exception, match="confirmed_complete"):
            PostgresStandardsWriter(admin_conn_factory).plant(plan)

    left = pg_admin.execute(
        "SELECT count(*) AS n FROM operation_templates WHERE tenant_id = %s", (tenant,)
    ).fetchone()
    assert left["n"] == 0, "근거가 실패했는데 선언이 남았다 — 조용한 M0 항목이 생긴다"
