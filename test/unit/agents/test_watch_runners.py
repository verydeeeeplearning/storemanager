"""소스 감시 배치 러너 2종 (PLAN_46 Phase 6.2a·6.2b).

도너는 유스케이스만 들고 왔다 — `infrastructure/agents/batch/`는 `__init__.py`만
있었다. 구동체가 없으면 `record_success`가 한 번도 불리지 않고, 그러면 모든 소스가
영원히 "한 번도 성공 못 함"(=SLO 위반) 상태다. 헬스 축 전체가 죽어 있었다는 뜻이다.

**러너의 계약 한 줄**: 실패한 소스는 성공 시각을 남기지 않는다. 그래야 stale이 되고,
`check_source_health`가 집어내고, 조용한 저하가 관측 가능한 멈춤이 된다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.application.agents.use_cases.check_source_health import CheckSourceHealthUseCase
from src.application.agents.use_cases.detect_changes import DetectChangesUseCase
from src.domain.agents.value_objects.detection import DetectedChange, QueueHead, WatchedItem
from src.domain.errors import DriverError
from src.infrastructure.agents.batch.source_health_runner import check_source_health
from src.infrastructure.agents.batch.watch_runner import detect_all

NOW = datetime(2026, 8, 15, 3, 0, tzinfo=UTC)


class FrozenClock:
    def now(self) -> datetime:
        return NOW


class FakeSource:
    def __init__(self, source_id: str, items: tuple[WatchedItem, ...]) -> None:
        self.source_id = source_id
        self._items = items

    def list_items(self) -> tuple[WatchedItem, ...]:
        return self._items


class BrokenSource:
    """상류 스키마가 바뀐 소스 — `list_items`가 터진다."""

    def __init__(self, source_id: str, message: str = "마감 형식을 해석할 수 없습니다") -> None:
        self.source_id = source_id
        self._message = message

    def list_items(self) -> tuple[WatchedItem, ...]:
        raise DriverError(self._message)


class FakeQueue:
    def __init__(self) -> None:
        self.enqueued: list[DetectedChange] = []

    def known_item_ids(self, source_id: str) -> frozenset[str]:
        return frozenset()

    def latest_heads(self, source_id: str) -> dict[str, QueueHead]:
        return {}

    def enqueue(self, change: DetectedChange) -> None:
        self.enqueued.append(change)


class FakeHealth:
    def __init__(self, last: dict[str, datetime] | None = None) -> None:
        self.successes: list[tuple[str, datetime]] = []
        self._last = last or {}

    def record_success(self, source_id: str, at: datetime) -> None:
        self.successes.append((source_id, at))
        self._last[source_id] = at

    def last_success(self, source_id: str) -> datetime | None:
        return self._last.get(source_id)


def _use_case(queue: FakeQueue, health: FakeHealth) -> DetectChangesUseCase:
    return DetectChangesUseCase(queue=queue, health=health, clock=FrozenClock())


class TestDetectAll:
    def test_reports_detected_count_per_source(self) -> None:
        outcomes = detect_all(
            _use_case(FakeQueue(), FakeHealth()),
            [FakeSource("bizinfo", (WatchedItem("A"), WatchedItem("B")))],
        )
        assert [(o.source_id, o.detected, o.error) for o in outcomes] == [("bizinfo", 2, None)]

    def test_one_broken_source_does_not_stop_the_others(self) -> None:
        # 한 소스가 터졌다고 나머지 감시를 멈추면 장애가 번진다.
        outcomes = detect_all(
            _use_case(FakeQueue(), FakeHealth()),
            [BrokenSource("law"), FakeSource("bizinfo", (WatchedItem("A"),))],
        )
        assert [o.source_id for o in outcomes] == ["law", "bizinfo"]
        assert outcomes[1].detected == 1

    def test_failure_is_reported_not_swallowed(self) -> None:
        outcomes = detect_all(_use_case(FakeQueue(), FakeHealth()), [BrokenSource("law")])
        assert outcomes[0].error is not None
        assert "마감 형식" in outcomes[0].error
        assert outcomes[0].detected == 0

    def test_broken_source_records_no_success(self) -> None:
        """🚨 계약의 핵심 — 실패한 소스는 stale이 되어야 한다."""
        health = FakeHealth()
        detect_all(_use_case(FakeQueue(), health), [BrokenSource("law")])
        assert health.successes == []

    def test_healthy_source_records_success(self) -> None:
        health = FakeHealth()
        detect_all(_use_case(FakeQueue(), health), [FakeSource("bizinfo", ())])
        assert health.successes == [("bizinfo", NOW)]

    def test_order_follows_input(self) -> None:
        outcomes = detect_all(
            _use_case(FakeQueue(), FakeHealth()),
            [FakeSource("b", ()), FakeSource("a", ()), FakeSource("c", ())],
        )
        assert [o.source_id for o in outcomes] == ["b", "a", "c"]

    def test_unexpected_error_is_also_contained(self) -> None:
        """`DriverError`만이 아니다 — 어떤 예외든 배치를 죽이면 안 된다."""

        class Exploding:
            source_id = "boom"

            def list_items(self) -> tuple[WatchedItem, ...]:
                raise RuntimeError("네트워크가 끊겼습니다")

        outcomes = detect_all(_use_case(FakeQueue(), FakeHealth()), [Exploding()])
        assert outcomes[0].error is not None
        assert "네트워크" in outcomes[0].error


class TestCheckSourceHealth:
    def _use_case(self, health: FakeHealth, slo_hours: int = 24) -> CheckSourceHealthUseCase:
        return CheckSourceHealthUseCase(
            health=health, clock=FrozenClock(), slo=timedelta(hours=slo_hours)
        )

    def test_fresh_source_is_not_a_violation(self) -> None:
        health = FakeHealth({"bizinfo": NOW - timedelta(hours=1)})
        assert check_source_health(self._use_case(health), ["bizinfo"]) == ()

    def test_stale_source_is_a_violation(self) -> None:
        health = FakeHealth({"bizinfo": NOW - timedelta(days=21)})  # 3주 멈춤
        assert check_source_health(self._use_case(health), ["bizinfo"]) == ("bizinfo",)

    def test_never_run_source_is_a_violation(self) -> None:
        # "아직 안 돌았다"를 정상으로 두면 조용한 실패가 된다.
        assert check_source_health(self._use_case(FakeHealth()), ["bizinfo"]) == ("bizinfo",)

    def test_only_violating_sources_are_returned(self) -> None:
        health = FakeHealth({"fresh": NOW - timedelta(hours=1), "stale": NOW - timedelta(days=21)})
        assert check_source_health(self._use_case(health), ["fresh", "stale"]) == ("stale",)

    def test_empty_source_list_is_rejected(self) -> None:
        """🚨 빈 목록은 '위반 없음'과 구별되지 않는다 — 등록 누락이 GREEN으로 읽힌다."""
        with pytest.raises(ValueError, match="소스"):
            check_source_health(self._use_case(FakeHealth()), [])
