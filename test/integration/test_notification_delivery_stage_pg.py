"""알림 전달 단계의 저장 형식과 기록 규칙 - 실 Postgres (P71-F014).

단계 어휘는 `src/domain/value_objects/delivery_stage.py` 가 소유한다. 이 파일은 그 어휘가
`notification_deliveries` 에 어떻게 저장되고 어떤 기록이 거부되는지 확인한다.

- 앱에 게시된 행은 쓰는 쪽이 누구든 DB 가 게시 시각을 찍는다. `queued` 행은 찍지 않는다.
- 도달 없이 열람, 게시 없이 도달 같은 단계 건너뛰기는 CHECK 가 거부한다.
- 한 번 기록한 단계 시각은 지우거나 바꾸지 못한다(강등 금지).
- 외부 채널 행은 앱 게시 시각을 가질 수 없고, 앱 채널 행은 발송 수락 시각을 가질 수 없다.
- 기록기는 수신자 본인의 열람만 열람으로 받는다.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation
from src.domain.errors import InvalidValue
from src.domain.value_objects.delivery_stage import (
    DeliveryEvidence,
    DeliveryStage,
    resolve_delivery_stage,
)
from src.infrastructure.persistence.notification_delivery_stage import (
    PostgresDeliveryStageRecorder,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_OWNER = "stage-owner"
_OTHER = "stage-other"
_AT = datetime(2026, 10, 12, 3, 0, tzinfo=UTC)
_MIGRATIONS = Path("src/infrastructure/persistence/migrations")


@pytest.fixture
def _tenants(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )


def _row(
    pg_admin: Any,
    *,
    status: str = "delivered",
    channel: str = "app",
    target: str = _OWNER,
    tenant: str = DB_TENANT_A,
) -> str:
    delivery_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO notification_deliveries("
        "id,tenant_id,channel,template_id,target_ref,idempotency_key,status) "
        "VALUES (%s,%s,%s,'agent_signal',%s,%s,%s)",
        (delivery_id, tenant, channel, target, f"key-{delivery_id}", status),
    )
    return delivery_id


def _stage_row(pg_admin: Any, delivery_id: str) -> dict[str, Any]:
    return pg_admin.execute(
        "SELECT published_at,accepted_at,reached_at,read_at,unknown_since "
        "FROM notification_deliveries WHERE id=%s",
        (delivery_id,),
    ).fetchone()


def _stage(pg_admin: Any, delivery_id: str) -> DeliveryStage:
    return resolve_delivery_stage(DeliveryEvidence(**_stage_row(pg_admin, delivery_id)))


@pytest.fixture
def recorder(_tenants, app_conn_factory):
    return PostgresDeliveryStageRecorder(app_conn_factory)


def _record(recorder, delivery_id, stage, *, tenant=DB_TENANT_A, recipient=_OWNER, at=_AT):
    return recorder.record(
        GucTenantScope(tenant), delivery_id=delivery_id, stage=stage, at=at, recipient_ref=recipient
    )


# ── 게시 시각은 DB 가 찍는다 ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("status", ["delivered", "app_available"])
def test_an_app_row_that_is_published_gets_its_publication_time_from_the_database(
    _tenants, pg_admin, status
) -> None:
    delivery_id = _row(pg_admin, status=status)

    row = _stage_row(pg_admin, delivery_id)
    assert row["published_at"] is not None
    assert _stage(pg_admin, delivery_id) is DeliveryStage.APP_PUBLISHED


def test_a_queued_row_is_only_prepared_and_never_counts_as_reached(_tenants, pg_admin) -> None:
    delivery_id = _row(pg_admin, status="queued")

    assert _stage_row(pg_admin, delivery_id)["published_at"] is None
    assert _stage(pg_admin, delivery_id) is DeliveryStage.PREPARED


def test_publishing_a_queued_row_later_stamps_the_time_of_that_update(_tenants, pg_admin) -> None:
    delivery_id = _row(pg_admin, status="queued")
    pg_admin.execute(
        "UPDATE notification_deliveries SET status='delivered' WHERE id=%s", (delivery_id,)
    )

    published_at = _stage_row(pg_admin, delivery_id)["published_at"]
    created_at = pg_admin.execute(
        "SELECT created_at FROM notification_deliveries WHERE id=%s", (delivery_id,)
    ).fetchone()["created_at"]
    assert published_at is not None
    assert published_at >= created_at


def test_an_external_channel_row_marked_delivered_is_not_published_to_the_app(
    _tenants, pg_admin
) -> None:
    delivery_id = _row(pg_admin, status="delivered", channel="kakao")

    assert _stage_row(pg_admin, delivery_id)["published_at"] is None
    assert _stage(pg_admin, delivery_id) is DeliveryStage.PREPARED


def test_the_migration_backfill_marks_existing_delivered_app_rows_as_published(
    _tenants, pg_admin
) -> None:
    """이미 쌓인 행도 게시됨으로 읽힌다. 마이그레이션의 backfill 문을 그대로 실행해 본다."""
    path = next(_MIGRATIONS.glob("0282_*.sql"))
    backfill = re.search(
        r"(UPDATE notification_deliveries\s+SET published_at.*?;)", path.read_text("utf-8"), re.S
    )
    assert backfill, "0282 에서 backfill UPDATE 문을 찾지 못했습니다"
    delivery_id = _row(pg_admin, status="delivered")
    pg_admin.execute("ALTER TABLE notification_deliveries DISABLE TRIGGER USER")
    try:
        pg_admin.execute(
            "UPDATE notification_deliveries SET published_at=NULL WHERE id=%s", (delivery_id,)
        )
        assert _stage_row(pg_admin, delivery_id)["published_at"] is None
        pg_admin.execute(backfill.group(1))
    finally:
        pg_admin.execute("ALTER TABLE notification_deliveries ENABLE TRIGGER USER")

    assert _stage_row(pg_admin, delivery_id)["published_at"] is not None


# ── 단계를 건너뛰거나 모순되는 기록은 거부된다 ───────────────────────────────────────────


def test_reached_without_publication_or_acceptance_is_rejected(_tenants, pg_admin) -> None:
    delivery_id = _row(pg_admin, status="queued")
    with pytest.raises(CheckViolation):
        pg_admin.execute(
            "UPDATE notification_deliveries SET reached_at=%s WHERE id=%s", (_AT, delivery_id)
        )


def test_read_without_reach_is_rejected(_tenants, pg_admin) -> None:
    delivery_id = _row(pg_admin)
    with pytest.raises(CheckViolation):
        pg_admin.execute(
            "UPDATE notification_deliveries SET read_at=%s WHERE id=%s", (_AT, delivery_id)
        )


def test_an_unknown_outcome_cannot_coexist_with_a_confirmed_reach(_tenants, pg_admin) -> None:
    delivery_id = _row(pg_admin)
    pg_admin.execute(
        "UPDATE notification_deliveries SET reached_at=%s WHERE id=%s", (_AT, delivery_id)
    )
    with pytest.raises(CheckViolation):
        pg_admin.execute(
            "UPDATE notification_deliveries SET unknown_since=%s WHERE id=%s", (_AT, delivery_id)
        )


def test_an_unknown_outcome_needs_something_that_was_sent(_tenants, pg_admin) -> None:
    delivery_id = _row(pg_admin, status="queued")
    with pytest.raises(CheckViolation):
        pg_admin.execute(
            "UPDATE notification_deliveries SET unknown_since=%s WHERE id=%s", (_AT, delivery_id)
        )


def test_channel_kind_decides_which_stage_times_a_row_may_carry(_tenants, pg_admin) -> None:
    external = _row(pg_admin, status="queued", channel="kakao")
    in_app = _row(pg_admin)
    with pytest.raises(CheckViolation):
        pg_admin.execute(
            "UPDATE notification_deliveries SET published_at=%s WHERE id=%s", (_AT, external)
        )
    with pytest.raises(CheckViolation):
        pg_admin.execute(
            "UPDATE notification_deliveries SET accepted_at=%s WHERE id=%s", (_AT, in_app)
        )


# ── 한 번 기록한 단계는 강등되지 않는다 ─────────────────────────────────────────────────


@pytest.mark.parametrize("column", ["published_at", "reached_at", "read_at"])
def test_a_recorded_stage_time_can_be_neither_cleared_nor_changed(
    _tenants, pg_admin, column
) -> None:
    delivery_id = _row(pg_admin)
    pg_admin.execute(
        "UPDATE notification_deliveries SET reached_at=%s, read_at=%s WHERE id=%s",
        (_AT, _AT, delivery_id),
    )
    with pytest.raises(CheckViolation):
        pg_admin.execute(
            f"UPDATE notification_deliveries SET {column}=NULL WHERE id=%s", (delivery_id,)
        )
    with pytest.raises(CheckViolation):
        pg_admin.execute(
            f"UPDATE notification_deliveries SET {column}=%s WHERE id=%s",
            (_AT + timedelta(hours=1), delivery_id),
        )


# ── 기록기 ─────────────────────────────────────────────────────────────────────────────────


def test_the_recipient_opening_a_published_row_records_read_and_implies_reached(
    recorder, pg_admin
) -> None:
    delivery_id = _row(pg_admin)

    assert _record(recorder, delivery_id, DeliveryStage.READ) is True

    row = _stage_row(pg_admin, delivery_id)
    assert row["read_at"] == _AT
    assert row["reached_at"] == _AT
    assert _stage(pg_admin, delivery_id) is DeliveryStage.READ


def test_someone_else_opening_the_row_is_not_a_read(recorder, pg_admin) -> None:
    delivery_id = _row(pg_admin, target=_OWNER)

    assert _record(recorder, delivery_id, DeliveryStage.READ, recipient=_OTHER) is False
    assert _stage(pg_admin, delivery_id) is DeliveryStage.APP_PUBLISHED


def test_a_queued_row_cannot_be_recorded_as_read_or_reached(recorder, pg_admin) -> None:
    delivery_id = _row(pg_admin, status="queued")

    assert _record(recorder, delivery_id, DeliveryStage.READ) is False
    assert _record(recorder, delivery_id, DeliveryStage.REACHED) is False
    assert _stage(pg_admin, delivery_id) is DeliveryStage.PREPARED


def test_recording_the_same_stage_twice_keeps_the_first_time(recorder, pg_admin) -> None:
    delivery_id = _row(pg_admin)
    _record(recorder, delivery_id, DeliveryStage.READ, at=_AT)

    assert _record(recorder, delivery_id, DeliveryStage.READ, at=_AT + timedelta(hours=2)) is True

    assert _stage_row(pg_admin, delivery_id)["read_at"] == _AT


def test_a_reach_clears_an_earlier_unknown_outcome_and_unknown_never_overrides_a_reach(
    recorder, pg_admin
) -> None:
    delivery_id = _row(pg_admin)
    assert _record(recorder, delivery_id, DeliveryStage.UNKNOWN) is True
    assert _stage(pg_admin, delivery_id) is DeliveryStage.UNKNOWN

    assert _record(recorder, delivery_id, DeliveryStage.REACHED, at=_AT + timedelta(minutes=5))
    assert _stage(pg_admin, delivery_id) is DeliveryStage.REACHED
    assert _stage_row(pg_admin, delivery_id)["unknown_since"] is None

    assert _record(recorder, delivery_id, DeliveryStage.UNKNOWN) is False
    assert _stage(pg_admin, delivery_id) is DeliveryStage.REACHED


def test_provider_acceptance_is_only_recordable_on_an_external_channel(recorder, pg_admin) -> None:
    external = _row(pg_admin, status="queued", channel="kakao")
    in_app = _row(pg_admin)

    assert _record(recorder, external, DeliveryStage.PROVIDER_ACCEPTED) is True
    assert _stage(pg_admin, external) is DeliveryStage.PROVIDER_ACCEPTED
    assert _record(recorder, in_app, DeliveryStage.PROVIDER_ACCEPTED) is False
    assert _stage(pg_admin, in_app) is DeliveryStage.APP_PUBLISHED


def test_an_accepted_external_row_is_not_reached_until_reach_is_recorded(
    recorder, pg_admin
) -> None:
    external = _row(pg_admin, status="queued", channel="kakao")
    _record(recorder, external, DeliveryStage.PROVIDER_ACCEPTED)
    _record(recorder, external, DeliveryStage.UNKNOWN)

    assert _stage(pg_admin, external) is DeliveryStage.UNKNOWN


def test_a_row_of_another_tenant_cannot_be_recorded(recorder, pg_admin) -> None:
    other_tenants_row = _row(pg_admin, tenant=DB_TENANT_B)

    assert _record(recorder, other_tenants_row, DeliveryStage.READ, tenant=DB_TENANT_A) is False
    assert _stage_row(pg_admin, other_tenants_row)["read_at"] is None


@pytest.mark.parametrize("stage", [DeliveryStage.PREPARED, DeliveryStage.APP_PUBLISHED])
def test_prepared_and_published_are_not_recordable_by_the_caller(recorder, pg_admin, stage) -> None:
    """준비됨은 행 생성이고 앱 게시됨은 DB 가 찍는다. 호출자가 직접 기록하지 못한다."""
    delivery_id = _row(pg_admin)
    with pytest.raises(InvalidValue):
        _record(recorder, delivery_id, stage)


def test_read_requires_the_recipient_to_be_named(recorder, pg_admin) -> None:
    delivery_id = _row(pg_admin)
    with pytest.raises(InvalidValue):
        _record(recorder, delivery_id, DeliveryStage.READ, recipient=None)
