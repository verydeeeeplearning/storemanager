"""소스 감시 저장소 실 PG 검증 — `SourceHealthPort`·`DetectionQueuePort` (PLAN_46 Phase 6.2a).

두 가지를 증명한다:
1. 왕복이 실제로 된다 — 성공 시각·감지 항목이 프로세스를 넘어 살아남는다.
2. 🔒 **app role은 헬스를 쓸 수 없다.** 이게 보안 불변식이다 — 에이전트 경로가 헬스를
   쓸 수 있으면 낡은 소스를 신선하다고 기록한 뒤 "공고 없음"을 단정할 수 있고,
   MON-03의 "비어도 없다고 단정하지 마십시오"가 통째로 무너진다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import psycopg
import pytest
from src.domain.agents.value_objects.detection import DetectedChange
from src.infrastructure.agents.persistence.watch_repo import (
    PostgresDetectionQueue,
    PostgresSourceHealth,
)

pytestmark = pytest.mark.integration

_SOURCE = "bizinfo"
_T1 = datetime(2026, 8, 1, 3, 0, tzinfo=UTC)
_T2 = datetime(2026, 8, 15, 3, 0, tzinfo=UTC)


@pytest.fixture
def admin_factory(pg_admin, app_conn_factory):  # noqa: ANN001, ARG001
    """service-role 상당(로컬 superuser) 커넥션 팩토리 — 전역 쓰기 경로."""
    from test.conftest import _ADMIN_DSN

    def factory():  # noqa: ANN202
        return psycopg.connect(_ADMIN_DSN)

    return factory


class TestSourceHealthRoundTrip:
    def test_unseen_source_has_no_last_success(self, admin_factory) -> None:  # noqa: ANN001
        # 한 번도 안 돈 소스는 None — `slo_violated`가 이것을 위반으로 읽는다.
        assert PostgresSourceHealth(admin_factory).last_success("never-run") is None

    def test_recorded_success_is_readable(self, admin_factory) -> None:  # noqa: ANN001
        health = PostgresSourceHealth(admin_factory)
        health.record_success(_SOURCE, _T1)
        assert health.last_success(_SOURCE) == _T1

    def test_later_success_replaces_the_earlier_one(self, admin_factory) -> None:  # noqa: ANN001
        # 소스마다 행 하나다 — 이력이 아니라 **마지막** 성공 시각이 필요하다.
        health = PostgresSourceHealth(admin_factory)
        health.record_success(_SOURCE, _T1)
        health.record_success(_SOURCE, _T2)
        assert health.last_success(_SOURCE) == _T2

    def test_out_of_order_write_does_not_age_the_source(self, admin_factory) -> None:  # noqa: ANN001
        # 러너가 겹쳐 돌면 느린 쪽이 나중에 끝나며 더 오래된 시각을 쓴다. 그때 방금 성공한
        # 소스가 낡아 보이면 헛된 SLO 경보가 난다 — "마지막 성공"은 쓰기 순서가 아니라 시각이다.
        health = PostgresSourceHealth(admin_factory)
        health.record_success(_SOURCE, _T2)
        health.record_success(_SOURCE, _T1)
        assert health.last_success(_SOURCE) == _T2

    def test_sources_do_not_leak_into_each_other(self, admin_factory) -> None:  # noqa: ANN001
        health = PostgresSourceHealth(admin_factory)
        health.record_success("bizinfo", _T1)
        assert health.last_success("law") is None


class TestDetectionQueue:
    def test_enqueued_item_becomes_known(self, admin_factory) -> None:  # noqa: ANN001
        queue = PostgresDetectionQueue(admin_factory)
        queue.enqueue(DetectedChange(_SOURCE, "PBLN-1", date(2026, 9, 1), promote=False))
        assert queue.known_item_ids(_SOURCE) == frozenset({"PBLN-1"})

    def test_re_enqueue_is_idempotent(self, admin_factory) -> None:  # noqa: ANN001
        # 같은 공고가 두 번 감지돼도 큐에 두 번 쌓이지 않는다 — 중복 알림의 뿌리를 막는다.
        queue = PostgresDetectionQueue(admin_factory)
        change = DetectedChange(_SOURCE, "PBLN-1", None, promote=True)
        queue.enqueue(change)
        queue.enqueue(change)
        assert queue.known_item_ids(_SOURCE) == frozenset({"PBLN-1"})

    def test_known_ids_are_scoped_to_the_source(self, admin_factory) -> None:  # noqa: ANN001
        queue = PostgresDetectionQueue(admin_factory)
        queue.enqueue(DetectedChange("bizinfo", "A", None, promote=False))
        queue.enqueue(DetectedChange("law", "B", None, promote=False))
        assert queue.known_item_ids("bizinfo") == frozenset({"A"})

    def test_promote_and_deadline_survive(self, admin_factory) -> None:  # noqa: ANN001
        queue = PostgresDetectionQueue(admin_factory)
        queue.enqueue(DetectedChange(_SOURCE, "PBLN-2", date(2026, 8, 18), promote=True))
        with admin_factory() as conn:
            row = conn.execute(
                "SELECT deadline, promote FROM watch_detection_queue "
                "WHERE source_id=%s AND item_id=%s",
                (_SOURCE, "PBLN-2"),
            ).fetchone()
        assert row == (date(2026, 8, 18), True)


class TestAppRoleCannotForgeFreshness:
    """🔒 에이전트 경로(app role)는 헬스를 **읽을 수만** 있다."""

    def test_app_role_can_read_health(self, admin_factory, app_conn_factory) -> None:  # noqa: ANN001
        PostgresSourceHealth(admin_factory).record_success(_SOURCE, _T1)
        assert PostgresSourceHealth(app_conn_factory).last_success(_SOURCE) == _T1

    def test_app_role_cannot_record_success(self, app_conn_factory) -> None:  # noqa: ANN001
        # 쓸 수 있으면 "낡은 소스를 신선하다"고 기록한 뒤 "없음"을 단정할 수 있다.
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            PostgresSourceHealth(app_conn_factory).record_success(_SOURCE, _T2)

    def test_app_role_cannot_enqueue(self, app_conn_factory) -> None:  # noqa: ANN001
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            PostgresDetectionQueue(app_conn_factory).enqueue(
                DetectedChange(_SOURCE, "forged", None, promote=True)
            )
