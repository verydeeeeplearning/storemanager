"""PLAN_61 Phase 1.1~1.2 — 선언의 층위(브랜드 / 매장).

`WorkPlan` 은 `OperationTemplate` 을 승격한 것이다. `Manual` 의 층위(`store_id` 없음)와
`OperationTemplate` 의 두께(timezone·calendar_rule·content_sha256·evidence_rule)를 합쳤다.

🔴 **신설이 아니라 복원이다.** 본사 층위 선언(`Manual{tenant_id, ...}`)과 그 배포
(`distribute_manual`)는 이미 도메인에 있었고 테이블·API·호출자만 0건이었다 — 원설계가
옳았고 구현이 매장 단위로 좁게 갔다.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
    OperationTemplate,
)
from src.domain.entities.work_plan import WorkPlan, WorkScope
from src.domain.errors import InvalidValue

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "aaaaaaaa-1111-1111-1111-111111111111"
_TEMPLATE = "cccccccc-1111-1111-1111-111111111111"
_AT = datetime(2026, 8, 31, 0, 0, tzinfo=UTC)


def _item(item_id: str = "i1") -> OperationItemDefinition:
    return OperationItemDefinition(
        item_id=item_id,
        label="냉장고 온도 확인",
        required_role="staff",
        due_offset_minutes=0,
        severity_on_miss="warning",
        evidence_rule=OperationEvidenceRule(allowed_kinds=(EvidenceKind.PHOTO,), minimum_count=1),
        privacy_class="internal",
    )


def _plan(*, store_id: str | None, **kw: object) -> WorkPlan:
    base: dict[str, object] = {
        "template_id": _TEMPLATE,
        "tenant_id": _TENANT,
        "store_id": store_id,
        "operation_kind": "open",
        "version": 1,
        "effective_from": _AT,
        "timezone": "Asia/Seoul",
        "calendar_rule": "daily",
        "items": (_item(),),
        "created_by": "owner@example.com",
    }
    base.update(kw)
    return WorkPlan(**base)  # type: ignore[arg-type]


def test_brand_plan_has_no_store() -> None:
    """`store_id` 가 None 이면 브랜드 층위다."""
    plan = _plan(store_id=None)
    assert plan.scope is WorkScope.BRAND
    assert plan.store_id is None


def test_store_plan_has_a_store() -> None:
    plan = _plan(store_id=_STORE)
    assert plan.scope is WorkScope.STORE
    assert plan.store_id == _STORE


def test_store_id_must_be_a_uuid_when_present() -> None:
    """🔒 None 을 허용한다고 아무 문자열이나 받지는 않는다."""
    with pytest.raises(InvalidValue):
        _plan(store_id="not-a-uuid")


def test_tenant_id_is_always_required() -> None:
    """층위와 무관하게 테넌트는 있다 — 브랜드도 누군가의 브랜드다."""
    with pytest.raises(InvalidValue):
        _plan(store_id=None, tenant_id="")


def test_store_plan_hash_is_unchanged_from_operation_template() -> None:
    """🔴 **기존 매장 행의 `content_sha256` 이 한 비트도 바뀌면 안 된다.**

    DB 의 CHECK 와 UNIQUE 가 그 값을 보고, `operation_sessions` 는 그것을 FK 로 참조한다
    (`template_sha256`). 승격하면서 해시 규칙이 흔들리면 **기존 세션이 통째로 끊긴다.**
    """
    common = dict(
        template_id=_TEMPLATE,
        tenant_id=_TENANT,
        store_id=_STORE,
        version=1,
        effective_from=_AT,
        timezone="Asia/Seoul",
        calendar_rule="daily",
        items=(_item(),),
        created_by="owner@example.com",
    )
    from src.domain.entities.operation_session import OperationKind

    legacy = OperationTemplate(operation_kind=OperationKind.OPEN, **common)  # type: ignore[arg-type]
    promoted = WorkPlan(operation_kind="open", **common)  # type: ignore[arg-type]

    assert promoted.content_sha256 == legacy.content_sha256


def test_brand_plan_hash_omits_the_store_key() -> None:
    """🥇 브랜드 해시는 `store_id` 키를 **뺀다** — `null` 을 넣지 않는다.

    `null` 을 넣으면 *"매장이 없다"* 와 *"매장을 아직 모른다"* 가 같은 해시가 된다.
    키를 빼면 브랜드 선언끼리만 비교되고, 매장 해시 규칙은 위 단언대로 그대로 남는다.
    """
    brand = _plan(store_id=None)
    store = _plan(store_id=_STORE)
    assert brand.content_sha256 != store.content_sha256

    import json

    assert '"store_id"' not in json.dumps(brand.canonical_payload(), ensure_ascii=True)
    assert '"store_id"' in json.dumps(store.canonical_payload(), ensure_ascii=True)


def test_items_must_be_unique_and_non_empty() -> None:
    """`OperationTemplate` 의 불변식을 승계한다."""
    with pytest.raises(InvalidValue):
        _plan(store_id=_STORE, items=())
    with pytest.raises(InvalidValue):
        _plan(store_id=_STORE, items=(_item("dup"), _item("dup")))
