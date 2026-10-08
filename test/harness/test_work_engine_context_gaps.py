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
from src.infrastructure.kernel.approval_reader import PostgresApprovalOutboxRef
from test.builders import make_identity, make_policy
from test.e2e.test_work_engine_three_patterns import (
    _ACTION,
    _CAPABILITY,
    _NOW,
    _STORE,
    _TENANT,
    _ApprovedOutbox,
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


# ── D-55: 업무 엔진은 outbox 에 쓰지 않고 승인 트랜잭션이 만든 행을 조회만 한다 ──────────────────
#
# 종전에는 포트 `Outbox.enqueue(job, key)` 와 운영 `OutboxService.enqueue(*, ...)` 의 시그니처가
# 맞지 않아 `act` 에 닿으면 `TypeError` 였다. 시그니처를 맞추는 대신 쓰기 수단 자체를 없앴다
# (PLAN_70 4.14). outbox 행은 점주 승인 트랜잭션이 승인 CAS 와 함께 만들고, 엔진은 그 행의 id
# 를 효과로 기록한다. 에이전트 경로에 enqueue 권한을 주면 에이전트가 자기 행동을 승인하는 구멍이
# 된다.


class _RecordingCursor:
    """`SELECT id FROM outbox ...` 만 흉내 낸다. 실행된 SQL 을 연결에 기록한다."""

    def __init__(self, connection: _RecordingConnection) -> None:
        self._connection = connection

    def __enter__(self) -> _RecordingCursor:
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def execute(self, sql: str, params: object = None) -> None:
        self._connection.statements.append(sql)
        self._connection.params.append(params)

    def fetchone(self) -> dict[str, str]:
        return {"id": "outbox-row-1"}


class _RecordingConnection:
    """psycopg 연결의 최소 대역 - DB 없이 `PostgresApprovalOutboxRef` 의 본문까지 닿게 한다."""

    def __init__(self) -> None:
        self.statements: list[str] = []
        self.params: list[object] = []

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


def _run_until_act(
    approved_outbox: Any, *, approval_ref: str | None = "approval-1"
) -> dict[str, Any]:
    """승인 참조가 있는 채로 엔진을 `act` 까지 돌린다. 집행 경로를 여는 가장 작은 조립이다."""
    plan = _plan()
    engine = build_work_engine(
        model_gateway=FakeModelGateway(),
        policy=_Policy(),
        sensors={_CAPABILITY: _Sensor()},
        compute_tools={"sum": _sum_tool},
        judges={_CAPABILITY: _failing_judge},
        approved_outbox=approved_outbox,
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
        "approval_ref": approval_ref,
    }
    config = {"configurable": {"thread_id": f"{_TENANT}:{plan.template_id}:{approval_ref}:fit"}}
    return dict(engine.invoke({}, config, context=context))


def test_act_records_the_approved_outbox_row_it_did_not_create() -> None:
    """🥇 **양성 대조 겸 본문.** 승인된 run 의 `act` 는 승인 트랜잭션이 만든 행의 id 를 기록한다."""
    approved_outbox = _ApprovedOutbox()

    state = _run_until_act(approved_outbox)

    assert state["decision"] == "ENQUEUE_OUTBOX_AFTER_APPROVAL"
    assert state["effects"] == ["outbox:outbox-row-1"]
    assert [ref for ref, _scope in approved_outbox.lookups] == ["approval-1"]


def test_act_fails_instead_of_inventing_a_receipt_without_an_outbox_row() -> None:
    """승인은 났는데 결속된 outbox 행이 없다. 있을 수 없는 상태이므로 영수증을 지어내지 않는다."""
    from src.infrastructure.agents.executor_seam import ApprovalSettlementBroken

    approved_outbox = _ApprovedOutbox(ref=None)

    with pytest.raises(ApprovalSettlementBroken):
        _run_until_act(approved_outbox)

    assert [ref for ref, _scope in approved_outbox.lookups] == ["approval-1"]


def test_the_work_engine_has_no_way_to_write_to_the_outbox() -> None:
    """🔒 지금 안 쓴다 ≠ 쓸 수단이 없다. 엔진 소스에 outbox 쓰기 호출과 쓰기 포트 이름이 없다."""
    source = (_SRC / "infrastructure" / "agents" / "work_engine.py").read_text(encoding="utf-8")
    tree = ast.parse(source)

    enqueue_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "enqueue"
    ]
    assert not enqueue_calls, "업무 엔진이 `.enqueue(...)` 를 부른다 - 쓰기 경로가 되살아났다"

    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    names |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    assert not {"Outbox", "SideEffectJob", "build_side_effect_job"} & names


def test_the_production_reference_reads_the_outbox_and_never_writes_it() -> None:
    """운영 어댑터 `PostgresApprovalOutboxRef` 를 `act` 경로에 꽂는다. 읽기 SQL 만 나간다.

    종전 xfail 은 `OutboxService` 를 꽂으면 `TypeError` 가 나는 것을 고정했다. 이제 같은 조립이
    끝까지 돌고, 연결에 나간 문장은 승인에 결속된 outbox 행을 읽는 `SELECT` 뿐이다.
    """
    connection = _RecordingConnection()
    reference = PostgresApprovalOutboxRef(lambda: connection)  # type: ignore[arg-type,return-value]

    state = _run_until_act(reference)

    assert state["effects"] == ["outbox:outbox-row-1"]
    assert connection.statements, "운영 어댑터가 아무것도 읽지 않았다"
    assert all(sql.lstrip().upper().startswith("SELECT") for sql in connection.statements)
    assert not any("INSERT" in sql.upper() for sql in connection.statements)
    assert connection.params == [("approval-1",)]
