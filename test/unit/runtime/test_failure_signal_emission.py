"""tick 실패와 DLQ 적재가 구조화 로그를 방출한다 (PLAN_62 Phase 4).

## 🔴 두 신호가 다른 이유로 어렵다

**tick** 은 쉽다. HTTP 응답이 이미 성공과 실패를 가르므로 그 자리에서 낸다. 다만 실패만
내면 **멈춘 tick 을 못 잡는다.** 멈춘 루프는 아무 로그도 내지 않기 때문이다. 그래서 성공
회차도 낸다.

**DLQ** 는 어렵다. 적재가 트랜잭션 안에서 일어나므로, 그 안에서 신호를 내면 롤백된 트랜잭션이
존재하지 않는 적재를 보고한다([[true-return-value-is-not-delivery]]). Phase 5 가 이 신호를
GitHub Issue 로 승격시키므로 재현되지 않는 유령 이슈는 신호가 없는 것보다 나쁘다.

🔒 그래서 이 파일은 **방출 여부**만 보지 않고 **방출 위치**를 본다.
"""

from __future__ import annotations

import ast
import inspect
import logging
from pathlib import Path

import pytest
import src.infrastructure.outbox.aggregate_saga as saga_module
import src.infrastructure.outbox.worker as worker_module
from src.infrastructure.api.worker_main import create_worker_app
from src.infrastructure.observability.failure_signals import (
    OUTBOX_DEAD_LETTER,
    RUNTIME_EVENTS,
    TICK_COMPLETED,
    TICK_FAILED,
    emit_outbox_dead_letter,
)


@pytest.fixture
def captured(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    caplog.set_level(logging.INFO)
    return caplog


def _events(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.event for record in caplog.records if hasattr(record, "event")]


def _client(tick_runner):
    from fastapi.testclient import TestClient

    return TestClient(create_worker_app(readiness_probe=lambda: [], tick_runner=tick_runner))


# ── tick ─────────────────────────────────────────────────────────────────────
def test_a_failing_tick_emits_the_failure_event(captured) -> None:
    response = _client(lambda: {"errors": ["boom", "bang"], "driver_kind": "agent"}).post("/tick")
    assert response.status_code == 500
    assert TICK_FAILED in _events(captured)

    record = next(r for r in captured.records if getattr(r, "event", None) == TICK_FAILED)
    assert record.levelno == logging.ERROR
    assert record.attempt == 2
    assert record.capability == "agent"


def test_the_failure_event_does_not_carry_the_error_bodies(captured) -> None:
    """⚠️ 오류 본문에는 테넌트 데이터가 섞일 수 있고, 이 로그는 레포 밖으로 나간다."""
    secret = "no such user hong@example.com"
    _client(lambda: {"errors": [secret]}).post("/tick")

    record = next(r for r in captured.records if getattr(r, "event", None) == TICK_FAILED)
    assert secret not in record.getMessage()
    assert "hong@example.com" not in str(record.__dict__)


def test_a_successful_tick_emits_the_heartbeat(captured) -> None:
    """🔴 이 줄이 없으면 **멈춘 tick 과 한가한 tick 이 같은 그림**이 된다."""
    response = _client(lambda: {"advanced": [], "driver_kind": "agent"}).post("/tick")
    assert response.status_code == 200
    assert TICK_COMPLETED in _events(captured)
    assert TICK_FAILED not in _events(captured)


def test_a_rejected_tick_emits_nothing(captured) -> None:
    """인증 실패는 자율 루프의 상태가 아니다. 그것으로 지표를 흔들지 않는다."""
    client = TestClientFor(tick_secret="s3cret")
    assert client.post("/tick").status_code == 401
    assert not set(_events(captured)) & RUNTIME_EVENTS


def TestClientFor(*, tick_secret: str):  # noqa: N802 - 헬퍼
    from fastapi.testclient import TestClient

    return TestClient(
        create_worker_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {"errors": []},
            tick_secret=tick_secret,
        )
    )


# ── DLQ ──────────────────────────────────────────────────────────────────────
def test_the_dead_letter_signal_carries_the_tenant_and_a_reason(captured) -> None:
    emit_outbox_dead_letter(logging.getLogger("t"), tenant_id="t-1", reason="retry_exhausted")

    record = next(r for r in captured.records if getattr(r, "event", None) == OUTBOX_DEAD_LETTER)
    assert record.levelno == logging.ERROR
    assert record.tenant_id == "t-1"
    assert record.status == "retry_exhausted"
    assert record.queue == "outbox"


@pytest.mark.parametrize("module", [worker_module, saga_module], ids=lambda m: m.__name__)
def test_every_dead_letter_emission_sits_outside_a_transaction(module) -> None:
    """🔴 방출이 `with … transaction()` **안**에 있으면 롤백된 적재를 보고한다.

    ⚠️ 이 단언은 "신호가 나온다" 가 아니라 "**어디서** 나온다" 를 본다. 신호가 나오는지만
    보는 테스트는 트랜잭션 안에서 내도 통과하고, 그 결함은 롤백이 실제로 일어나는 드문
    경로에서만 드러난다.
    """
    tree = ast.parse(Path(inspect.getfile(module)).read_text(encoding="utf-8"))
    offenders: list[int] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.With):
            continue
        if not _opens_a_transaction(node):
            continue
        for inner in ast.walk(node):
            if (
                isinstance(inner, ast.Call)
                and isinstance(inner.func, ast.Name)
                and inner.func.id == "emit_outbox_dead_letter"
            ):
                offenders.append(inner.lineno)

    assert not offenders, (
        f"{module.__name__}: 트랜잭션 안에서 DLQ 신호를 낸다 (줄 {offenders}).\n"
        "롤백되면 존재하지 않는 적재로 이슈가 열린다. 커밋 뒤로 옮겨라."
    )


def _opens_a_transaction(node: ast.With) -> bool:
    for item in node.items:
        call = item.context_expr
        if (
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and call.func.attr == "transaction"
        ):
            return True
    return False


#: DLQ 로 넘어가는 경로마다 붙은 사유. 경로가 늘거나 줄면 이 표가 함께 바뀌어야 한다.
#:
#: 🔒 개수가 아니라 **사유 집합**으로 고정한다. 개수만 세면 한 경로를 지우고 다른 경로를
#:    더했을 때 총합이 같아 통과한다.
_EXPECTED_REASONS: dict[str, set[str]] = {
    "src.infrastructure.outbox.worker": {
        "permanent_dispatch_error",
        "retry_exhausted",
    },
    "src.infrastructure.outbox.aggregate_saga": {
        "aggregate_steps_exhausted",
        "aggregate_step_retry_exhausted",
        "aggregate_step_rejected_unstarted",
    },
}


@pytest.mark.parametrize("module", [worker_module, saga_module], ids=lambda m: m.__name__)
def test_every_dead_letter_path_still_emits_with_its_own_reason(module) -> None:
    """DLQ 로 가는 경로마다 신호가 남아 있는가.

    🔴 **처음에는 `"emit_outbox_dead_letter(" in source` 한 줄이었고, 뮤테이션이 그것을
    조용히 통과했다.** 방출 **하나**를 지워도 다른 하나가 남아 있어서 문자열 검사가 참이었기
    때문이다. 그런데 현실의 회귀는 전부 지우는 것이 아니라 **한 갈래를 리팩터하며 그 갈래의
    방출을 떨어뜨리는 것**이다. 그래서 경로별 사유를 집합으로 고정한다.

    ⚠️ 이 표를 고치는 것이 곧 "DLQ 경로를 하나 더했다/뺐다" 를 선언하는 자리다.
    """
    tree = ast.parse(Path(inspect.getfile(module)).read_text(encoding="utf-8"))
    reasons: set[str] = set()
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "emit_outbox_dead_letter"
        ):
            continue
        for keyword in node.keywords:
            if keyword.arg == "reason" and isinstance(keyword.value, ast.Constant):
                reasons.add(str(keyword.value.value))

    expected = _EXPECTED_REASONS[module.__name__]
    assert reasons == expected, (
        f"{module.__name__} 의 DLQ 방출 경로가 달라졌다.\n"
        f"  사라진 것: {sorted(expected - reasons)}\n"
        f"  새로 생긴 것: {sorted(reasons - expected)}\n"
        "사라진 경로는 최종 실패를 **조용히** 넘긴다. 새 경로면 이 표에 등재해라."
    )


def test_the_event_vocabulary_is_the_union_of_both_kinds() -> None:
    """세는 이벤트와 감시하는 이벤트가 모두 정본 집합에 들어 있는가."""
    assert RUNTIME_EVENTS == {TICK_FAILED, TICK_COMPLETED, OUTBOX_DEAD_LETTER}
