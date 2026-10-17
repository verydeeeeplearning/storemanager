"""점검 상태를 에이전트에 보여 주는 두 읽기 경로도 **지금 판정**을 따른다 (P71 fixops 과제 1).

`manual_checks.status` 는 증빙의 제출 상태라 언제나 `received` 다. 판정은
`manual_check_judgments` 에 따로 쌓이고 정본은 `effective_manual_check_status` 다.
exe01 센서(`CapabilitySensorRegistry`)와 `check_manual_submission` 도구가 증빙 행의 원본
상태만 싣던 시기에는, 점주가 FAIL 로 판정한 점검을 에이전트가 계속 `received`(미판정)로 읽었다.
"""

from __future__ import annotations

from src.domain.interfaces.ports import ActionRiskTier
from src.infrastructure.kernel.capability_sensors import CapabilitySensorRegistry
from src.infrastructure.runtime.tool_execution import ToolExecutionRegistry
from test.builders import make_identity, make_sync_decision, make_tool_call
from test.fakes import FakeTenantScope, InMemoryStateRepository


def _repo_with_judgments(*judgments: tuple[str, str, str]) -> InMemoryStateRepository:
    """증빙 m1(s1)과 판정 로그. 각 판정은 (id, 판정, judged_at)."""
    repo = InMemoryStateRepository()
    repo.rows.append(
        {
            "_entity": "manual_checks",
            "id": "m1",
            "tenant_id": "t1",
            "store_id": "s1",
            "manual_id": "opening",
            "status": "received",
            "captured_at": "2026-07-13T00:00:00Z",
        }
    )
    for judgment_id, judgment, judged_at in judgments:
        repo.rows.append(
            {
                "_entity": "manual_check_judgments",
                "id": judgment_id,
                "tenant_id": "t1",
                "store_id": "s1",
                "manual_check_id": "m1",
                "judgment": judgment,
                "judged_at": judged_at,
                "note": None,
            }
        )
    return repo


def _sensor_text(repo: InMemoryStateRepository) -> str:
    identity = make_identity(tenant_id="t1", store_id="s1")
    sensor = CapabilitySensorRegistry(repo).resolve("exe01")
    assert sensor is not None
    return " ".join(f.text for f in sensor.observe(identity, FakeTenantScope("t1")).facts)


def _tool_status(repo: InMemoryStateRepository) -> str:
    call = make_tool_call(
        "check_manual_submission",
        category="read",
        tier=ActionRiskTier.R1,
        identity=make_identity(tenant_id="t1", store_id="s1"),
        arguments={"check_id": "m1"},
    )
    result = ToolExecutionRegistry(repo).execute(
        call, FakeTenantScope("t1"), decision=make_sync_decision()
    )
    assert result.success and result.trusted_projection is not None
    return str(result.trusted_projection["check"]["status"])


def test_the_sensor_fact_shows_the_latest_judgment_not_the_submission_state() -> None:
    repo = _repo_with_judgments(("j1", "INVALID", "2026-07-13T01:00:00Z"))
    assert "상태=INVALID" in _sensor_text(repo)


def test_the_sensor_picks_the_latest_of_several_judgments() -> None:
    repo = _repo_with_judgments(
        ("j1", "INVALID", "2026-07-13T01:00:00Z"), ("j2", "PASS", "2026-07-13T02:00:00Z")
    )
    text = _sensor_text(repo)
    assert "상태=PASS" in text and "INVALID" not in text


def test_the_sensor_keeps_the_submission_state_when_nothing_was_judged() -> None:
    """대조. 판정이 없으면 제출 상태 그대로다."""
    assert "상태=received" in _sensor_text(_repo_with_judgments())


def test_the_tool_projection_shows_the_latest_judgment() -> None:
    assert _tool_status(_repo_with_judgments(("j1", "FAIL", "2026-07-13T01:00:00Z"))) == "FAIL"


def test_the_tool_projection_keeps_the_submission_state_when_nothing_was_judged() -> None:
    assert _tool_status(_repo_with_judgments()) == "received"
