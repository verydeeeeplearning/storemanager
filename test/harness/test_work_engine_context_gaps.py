"""Record the missing gate evaluator without treating missing evaluation as compliance.

The standards writer now persists gates. D-2 values/legal review remain external;
condition text is not interpreted here. Current production supplies unknown and
the runtime must fail closed before observation, judgment or action. An explicit
evaluation digest is a necessary binding, not proof of facts freshness or law.
"""

from __future__ import annotations

import ast
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from src.domain.entities.work_plan import WorkGate
from src.domain.errors import InvalidValue
from src.domain.services.work_plan_expansion import blocking_gates, expand
from src.infrastructure.agents.work_engine import Verdict, build_work_engine
from src.infrastructure.outbox.worker import OutboxService
from test.builders import make_identity, make_policy
from test.e2e.test_work_engine_three_patterns import (
    _ACTION,
    _CAPABILITY,
    _NOW,
    _STORE,
    _TENANT,
    _Outbox,
    _plan,
    _Policy,
    _Sensor,
    _sum_tool,
)
from test.fakes import FakeModelGateway, FakeTenantScope
from test.support.composition_source import composition_definition, composition_source

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"


def _supplier_source() -> str:
    body = composition_definition("build_work_engine_supplier")
    assert body, "production work-engine supplier disappeared; retarget this sensor"
    return body


def test_current_production_explicitly_supplies_unknown_without_evaluation_evidence() -> None:
    # Change this contract only with an actual evaluator → runtime → user result test.
    tree = ast.parse(_supplier_source())
    values = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if isinstance(key, ast.Constant) and key.value in {
                    "violated",
                    "gate_evaluation_sha256",
                }:
                    values[key.value] = value
    assert set(values) == {"violated", "gate_evaluation_sha256"}
    assert all(isinstance(value, ast.Constant) and value.value is None for value in values.values())


def test_written_gates_without_evaluation_cannot_expand_as_compliant() -> None:
    # This replaces the false historical premise that no writer can create gates.
    # Actual writer roundtrip + production supplier + durable FAILED are exercised
    # in test_work_engine_gate_outcome_pg.py, not inferred from source presence.
    writer = _SRC / "infrastructure" / "persistence" / "standards_writer.py"
    assert "work_plan_gates" in writer.read_text(encoding="utf-8")
    plan = _plan(gates=(WorkGate("unreviewed", "condition requiring evaluation", "warn"),))
    with pytest.raises(InvalidValue, match="gate evaluation unavailable"):
        expand(plan, at=_NOW)
    with pytest.raises(InvalidValue, match="gate evaluation unavailable"):
        blocking_gates(plan)
    assert expand(_plan(), at=_NOW), "absence of gates is still a valid normal plan"


def test_nothing_creates_the_approval_row_the_engine_would_need() -> None:
    """🔴 엔진의 `act` 는 승인 행을 **요구만** 한다 — 만드는 쪽이 아직 없다.

    🔒 그래서 공급자는 **읽기 전용**이다(`PostgresRunApprovalRef`). 여기서 행을 지어내면
    사람의 승인 없이 외부 효과가 나간다 — 이 레포가 지키는 가장 굵은 경계다.
    """
    source = _supplier_source()

    assert "approvals.approved_ref_for" in source, (
        "공급자가 승인 참조를 다른 방식으로 채운다 — 그것이 **행을 만드는** 경로라면 "
        "승인 경계가 코드로 옮겨간 것이다. 그 경로를 먼저 확인하라"
    )
    reader = composition_source()
    start = reader.index("class PostgresRunApprovalRef")
    body = reader[start : start + 1_600]
    assert "INSERT" not in body.upper(), (
        "🎉 승인 참조 어댑터가 쓰기를 시작했다 — 이 센서를 지우고, 그 쓰기가 "
        "**사람의 결정 뒤**에만 일어나는지 검증하는 테스트로 대체하라"
    )


def test_the_engine_still_reads_both_fields() -> None:
    """🥇 **양성 대조.** 엔진이 그 칸들을 안 읽으면 위 등재는 빈 방을 지킨다."""
    engine = (_SRC / "infrastructure" / "agents" / "work_engine.py").read_text(encoding="utf-8")

    assert 'ctx["violated"]' in engine, "엔진이 `violated` 를 더는 안 읽는다 — 공백의 뜻이 바뀌었다"
    assert 'ctx["approval_ref"]' in engine, "엔진이 `approval_ref` 를 더는 안 읽는다"


# ── D-55: `Outbox` 포트와 운영 `OutboxService` 의 시그니처 불일치 ─────────────────────────────────


class _RecordingCursor:
    """`INSERT ... RETURNING id` 만 흉내 낸다. 실행된 SQL 을 연결에 기록한다."""

    def __init__(self, connection: _RecordingConnection) -> None:
        self._connection = connection

    def __enter__(self) -> _RecordingCursor:
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def execute(self, sql: str, params: object = None) -> None:
        self._connection.statements.append(sql)

    def fetchone(self) -> dict[str, str]:
        return {"id": "outbox-row-1"}


class _RecordingConnection:
    """psycopg 연결의 최소 대역 - DB 없이 `OutboxService.enqueue` 의 본문까지 닿게 한다."""

    def __init__(self) -> None:
        self.statements: list[str] = []

    def __enter__(self) -> _RecordingConnection:
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def transaction(self) -> Any:
        return nullcontext()

    def cursor(self, **_: object) -> _RecordingCursor:
        return _RecordingCursor(self)


def _failing_judge(job: Any) -> Verdict:
    """단정된 FAIL 판정 - `route` 가 `act` 로 가게 한다."""
    return Verdict(
        item_id=job.occurrence.item_id,
        status="FAIL",
        maturity=job.occurrence.maturity,
        asserted=job.occurrence.maturity.may_assert_a_verdict(),
        projection={},
    )


def _run_until_act(outbox: Any) -> dict[str, Any]:
    """승인 참조가 있는 채로 엔진을 `act` 까지 돌린다. 집행 경로를 여는 가장 작은 조립이다."""
    plan = _plan()
    engine = build_work_engine(
        model_gateway=FakeModelGateway(),
        policy=_Policy(),
        sensors={_CAPABILITY: _Sensor()},
        compute_tools={"sum": _sum_tool},
        judges={_CAPABILITY: _failing_judge},
        outbox=outbox,
        checkpointer=InMemorySaver(),
        action=_ACTION,
    )
    context = {
        "plan": plan,
        "identity": make_identity(tenant_id=_TENANT, store_id=_STORE),
        "policy": make_policy(),
        "scope": FakeTenantScope(_TENANT),
        "capability": _CAPABILITY,
        "at": _NOW,
        "target_date": None,
        "violated": (),
        "gate_evaluation_sha256": plan.content_sha256,
        "confirmed_items": frozenset(),
        "approval_ref": "approval-1",
    }
    config = {"configurable": {"thread_id": f"{_TENANT}:{plan.template_id}:outbox-fit"}}
    return dict(engine.invoke({}, config, context=context))


def test_the_outbox_fit_check_really_reaches_the_act_path() -> None:
    """🥇 **양성 대조.** 포트 모양의 대역으로는 같은 조립이 `act` 까지 가서 적재한다.

    이 대조가 없으면 아래 xfail 이 *"act 에 못 닿아서"* 실패해도 같은 모양이다.
    """
    outbox = _Outbox()

    state = _run_until_act(outbox)

    assert state["decision"] == "ENQUEUE_OUTBOX_AFTER_APPROVAL"
    assert len(outbox.jobs) == 1
    assert state["effects"] == [outbox.jobs[0][0].job_id]


@pytest.mark.xfail(
    strict=True,
    raises=TypeError,
    reason="D-55: Outbox 포트와 OutboxService 시그니처 불일치, PLAN_70 4.14에서 수정",
)
def test_the_production_outbox_service_fits_the_act_path() -> None:
    """🔴 운영 `OutboxService` 를 `act` 경로에 꽂으면 `TypeError` 로 죽는다 (지금은 닿지 않는다).

    포트 `Outbox.enqueue(job, idempotency_key)` 와 운영 구현 `OutboxService.enqueue(*,
    idempotency_key, job_type, payload_ref, scope, run_id)` 는 시그니처가 맞지 않는다.
    `build_product_work_engine(outbox: Any)` 가 `Any` 라 mypy 도 못 잡는다. 승인 참조를 만드는
    쪽이 없어 운영에서는 `act` 에 아직 닿지 않으므로 사고는 없다. 고치는 방식(얇은 변환기 또는
    포트 시그니처 변경)은 승인 후 집행 설계에 걸려 PLAN_70 4.14 에서 정한다.

    xfail(strict) 이므로 고쳐지는 날 이 시험이 XPASS 로 빨개진다. 그때 표시를 지우고
    `_PORTS_WITHOUT_AN_ADAPTER` 의 `Outbox` 등재(`test_declared_surface_has_a_runtime_path.py`)를
    함께 지운다. `raises=TypeError` 는 다른 이유의 실패가 이 표시에 가려지지 않게 한다.
    """
    connection = _RecordingConnection()
    service = OutboxService(lambda: connection)  # type: ignore[arg-type,return-value]

    state = _run_until_act(service)

    assert state["effects"], "act 가 아무것도 적재하지 않았다"
    assert any("INSERT INTO outbox" in sql for sql in connection.statements)
