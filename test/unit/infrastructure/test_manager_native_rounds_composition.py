"""PLAN_70 Phase 7: the native round owners are opened only by their own explicit flag."""

from dataclasses import dataclass
from types import SimpleNamespace
from typing import NoReturn

from src.application.use_cases.manager_native_responsibilities import ManagerNativeResponsibilities
from src.domain.interfaces.ports.manager_native_responsibility import NativeRoundResult
from src.infrastructure.composition import manager_agent, parts


def _refuse(*_args: object, **_kwargs: object) -> NoReturn:
    raise AssertionError("a closed feature must not open a connection")


def test_the_flag_is_off_by_default_and_opens_no_connection(monkeypatch):
    monkeypatch.delenv("MANAGER_NATIVE_ROUNDS_ENABLED", raising=False)
    monkeypatch.setattr(parts.config, "state_db_dsn", _refuse)
    assert manager_agent.native_rounds_enabled() is False
    assert parts.build_manager_responsibilities_service() is None


def test_the_flag_builds_the_controls_service_without_opening_a_connection(monkeypatch):
    monkeypatch.setenv("MANAGER_NATIVE_ROUNDS_ENABLED", "1")
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened-test-dsn")
    monkeypatch.setattr(parts.config, "_conn_factory", lambda dsn: _refuse)
    assert manager_agent.native_rounds_enabled() is True
    assert isinstance(parts.build_manager_responsibilities_service(), ManagerNativeResponsibilities)


@dataclass
class Claims:
    dues: tuple = ()

    def claim_due(self, tenant_id, **_kwargs):
        return self.dues

    def release(self, *_args, **_kwargs):
        return None


def services(*, adopt=None, rounds=None, round_claims=None):
    return SimpleNamespace(
        native_responsibilities=adopt,
        native_rounds=rounds,
        native_round_claims=round_claims,
        followups=SimpleNamespace(
            activate_pending_checks=lambda tenant: (("check-1", "activated"),)
        ),
        case_claims=Claims(),
        case_wakeups=SimpleNamespace(),
        due_attention=SimpleNamespace(),
    )


def due(commitment_id, parent_id):
    from src.domain.entities.wakeup_claim import WakeupClaimStatus

    return SimpleNamespace(
        commitment=SimpleNamespace(commitment_id=commitment_id, subject_id=parent_id),
        claim=SimpleNamespace(status=WakeupClaimStatus.CLAIMED),
    )


def test_a_closed_flag_leaves_the_due_pass_to_the_followups_only():
    due_pass = manager_agent.build_native_due_pass(services(), worker_id="w", salt_version="v1")
    report = due_pass("tenant")
    assert report.claimed == 0 and report.runs == 0
    assert report.outcomes == (("check-1", "activated"),)


def test_the_due_pass_adopts_first_and_then_opens_the_due_round():
    opened = []

    class Rounds:
        def ensure_due(self, value, *, owner, salt_version):
            opened.append((value.commitment.commitment_id, owner, salt_version))
            return NativeRoundResult("created", run_id="run-1", responsibility_id="parent")

    adopt = SimpleNamespace(
        adopt_pending=lambda tenant: (("snap-1", "adopted"), ("snap-2", "failed"))
    )
    value = services(
        adopt=adopt,
        rounds=Rounds(),
        round_claims=Claims((due("commit-1", "parent"),)),
    )
    report = manager_agent.build_native_due_pass(value, worker_id="w", salt_version="v1")("tenant")
    assert opened == [("commit-1", "w:agent-round", "v1")]
    assert report.claimed == 1 and report.runs == 1
    assert ("snap-1", "responsibility_adopted") in report.outcomes
    assert ("commit-1", "created:run-1") in report.outcomes
    assert ("snap-2", "check_activation_failed") in report.errors
