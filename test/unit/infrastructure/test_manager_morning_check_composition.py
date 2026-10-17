"""PLAN_70 Phase 7.8 + 결정 D2-10: 전역 플래그는 기능 제공 여부이고 켜기와 한도는 점주 설정이다."""

from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn

from src.application.use_cases.manager_morning_check import ManagerMorningCheck
from src.domain.interfaces.ports.manager_morning_check import MorningDayResult
from src.infrastructure.composition import manager_agent, parts

STORE = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
THIRD = "33333333-3333-4333-8333-333333333333"
ROOT = Path(__file__).resolve().parents[3]


def _refuse(*_args: object, **_kwargs: object) -> NoReturn:
    raise AssertionError("assembling the service must not open a connection")


def test_the_flag_is_off_by_default_and_the_feature_is_not_provided(monkeypatch):
    monkeypatch.delenv("MANAGER_MORNING_CHECK_ENABLED", raising=False)
    assert manager_agent.morning_check_enabled() is False


def test_without_a_state_database_there_is_no_settings_service(monkeypatch):
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: None)
    assert parts.build_manager_morning_check_service() is None


def test_a_closed_flag_still_builds_the_settings_service_so_an_owner_can_read_and_turn_it_off(
    monkeypatch,
):
    monkeypatch.delenv("MANAGER_MORNING_CHECK_ENABLED", raising=False)
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened-test-dsn")
    monkeypatch.setattr(parts.config, "_conn_factory", lambda dsn: _refuse)
    service = parts.build_manager_morning_check_service()
    assert isinstance(service, ManagerMorningCheck)
    assert service.feature_available is False


def test_an_open_flag_provides_the_feature_without_any_store_limit_in_the_environment(monkeypatch):
    monkeypatch.setenv("MANAGER_MORNING_CHECK_ENABLED", "1")
    monkeypatch.delenv("MANAGER_MORNING_CHECK_MONTHLY_BUDGET_KRW", raising=False)
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened-test-dsn")
    monkeypatch.setattr(parts.config, "_conn_factory", lambda dsn: _refuse)
    assert manager_agent.morning_check_enabled() is True
    service = parts.build_manager_morning_check_service()
    assert isinstance(service, ManagerMorningCheck) and service.feature_available is True


def test_the_store_limit_is_not_read_from_the_environment_any_more():
    """D2-10: 매장 월 비용 한도는 점주가 정한다. 환경 변수가 값을 공급하는 경로가 남아 있지 않다."""
    assert not hasattr(manager_agent, "morning_check_monthly_budget_krw")
    needle = "MANAGER_MORNING_CHECK_MONTHLY_BUDGET_KRW"
    holders = [
        path.relative_to(ROOT).as_posix()
        for path in [ROOT / ".env.example", *sorted((ROOT / "src").rglob("*.py"))]
        if needle in path.read_text(encoding="utf-8", errors="replace")
    ]
    assert holders == [], f"{needle} still supplies a limit in: {holders}"


class Claims:
    def claim_due(self, tenant_id, **_kwargs):
        return ()


def services(*, days=None):
    return SimpleNamespace(
        native_responsibilities=None,
        native_rounds=None,
        native_round_claims=None,
        followups=SimpleNamespace(activate_pending_checks=lambda tenant: ()),
        case_claims=Claims(),
        case_wakeups=SimpleNamespace(),
        due_attention=SimpleNamespace(),
        morning_days=days,
    )


def result(status, store=STORE, **changes):
    return MorningDayResult(status, store, business_date=date(2026, 10, 10), **changes)


def test_a_closed_morning_check_leaves_the_due_pass_untouched():
    report = manager_agent.build_native_due_pass(services(), worker_id="w", salt_version="v1")("t")
    assert report.runs == 0 and report.outcomes == () and report.errors == ()


def test_the_due_pass_opens_each_due_check_and_counts_only_real_runs():
    calls = []

    class Days:
        def open_due(self, tenant, *, salt_version):
            calls.append(("open", tenant, salt_version))
            return (
                result("opened", run_id="run-1", child_case_id="case-1"),
                result("budget_exhausted", OTHER),
                result("dormant", THIRD, reason="no_current_owner"),
            )

    report = manager_agent.build_native_due_pass(
        services(days=Days()), worker_id="w", salt_version="v1"
    )("tenant")
    assert calls == [("open", "tenant", "v1")], "the tick adopts nothing: owners create settings"
    assert report.runs == 1
    assert (STORE, "morning_opened:run-1") in report.outcomes
    assert (OTHER, "morning_budget_exhausted") in report.outcomes
    assert (THIRD, "morning_dormant:no_current_owner") in report.outcomes
    assert not any("adopted" in label for _, label in report.outcomes)
    assert report.errors == ()


def test_a_failing_morning_pass_is_reported_and_never_stops_the_other_due_work():
    class Days:
        def open_due(self, tenant, *, salt_version):
            raise RuntimeError("database unavailable")

    report = manager_agent.build_native_due_pass(
        services(days=Days()), worker_id="w", salt_version="v1"
    )("tenant")
    assert report.runs == 0
    assert ("morning_check", "RuntimeError") in report.errors
