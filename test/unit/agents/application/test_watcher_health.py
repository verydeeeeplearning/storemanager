"""소스 헬스 SLO — 멈춤을 조용히 넘기지 않는다.

설계서 Phase 8: 소스별 마지막 성공 시각을 남기고, SLO(신선도 임계)를 넘기면 운영자에게
알린다. 핵심은 "3주 멈춘 Watcher"와 "해당 공고 없음"의 구별 — 둘 다 결과는 비어 보이지만
전자는 성공 시각이 낡았고 후자는 방금 성공했다.
"""

from datetime import UTC, datetime, timedelta

from src.application.agents.use_cases.check_source_health import CheckSourceHealthUseCase
from src.domain.agents.value_objects.source_health import slo_violated

NOW = datetime(2026, 8, 9, 9, 0, tzinfo=UTC)
SLO = timedelta(days=1)


class TestSloViolatedRule:
    def test_never_succeeded_is_a_violation(self) -> None:
        assert slo_violated(None, now=NOW, slo=SLO) is True

    def test_recent_success_is_healthy(self) -> None:
        assert slo_violated(NOW - timedelta(hours=1), now=NOW, slo=SLO) is False

    def test_stale_success_is_a_violation(self) -> None:
        assert slo_violated(NOW - timedelta(days=3), now=NOW, slo=SLO) is True

    def test_exactly_at_slo_is_healthy(self) -> None:
        assert slo_violated(NOW - SLO, now=NOW, slo=SLO) is False


class FakeHealth:
    def __init__(self, last: dict[str, datetime]) -> None:
        self._last = last

    def record_success(self, source_id: str, at: datetime) -> None:  # pragma: no cover
        self._last[source_id] = at

    def last_success(self, source_id: str) -> datetime | None:
        return self._last.get(source_id)


class FrozenClock:
    def now(self) -> datetime:
        return NOW


class TestCheckSourceHealth:
    def test_reports_stale_sources_only(self) -> None:
        health = FakeHealth(
            {
                "fresh": NOW - timedelta(hours=2),
                "stuck": NOW - timedelta(weeks=3),
            }
        )
        use_case = CheckSourceHealthUseCase(health=health, clock=FrozenClock(), slo=SLO)
        violations = use_case.check(["fresh", "stuck"])
        assert violations == ["stuck"]

    def test_stuck_is_distinguished_from_no_notice(self) -> None:
        # 방금 성공했지만 공고가 없던 소스(fresh)는 위반이 아니다.
        # 3주 멈춘 소스(stuck)만 위반이다 — 둘 다 큐는 비었지만 구별된다.
        health = FakeHealth({"fresh": NOW, "stuck": NOW - timedelta(weeks=3)})
        use_case = CheckSourceHealthUseCase(health=health, clock=FrozenClock(), slo=SLO)
        assert use_case.check(["fresh", "stuck"]) == ["stuck"]

    def test_never_run_source_is_a_violation(self) -> None:
        health = FakeHealth({})
        use_case = CheckSourceHealthUseCase(health=health, clock=FrozenClock(), slo=SLO)
        assert use_case.check(["never"]) == ["never"]
