"""PLAN_61 Phase 4.2·4.3 — 결속이 **실 스키마에서** 산다.

🔴 이 마이그레이션의 위험은 **기존 것을 죽이는 것**이다. `AutomationProvisioner` 가 만든
`exe01`·`mon03` 행은 `capability` 만 들고 있고 워크플로 키가 없다. 새 CHECK 이 그것을
막으면 자동화가 통째로 선다 — 그리고 그 증상은 *"자동화가 안 돈다"* 라서 원인(마이그레이션)을
안 닮는다.

🥇 그래서 이 파일은 **양쪽**을 단언한다: 새 형태가 살고, **옛 형태도 그대로 산다.**
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from src.domain.interfaces.ports import WorkflowBinding
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore

from test.builders import make_identity, make_policy

pytestmark = pytest.mark.integration

_TPL = "cccccccc-1111-1111-1111-111111111111"


def _binding(version: int = 1) -> WorkflowBinding:
    return WorkflowBinding(
        pattern_id="P1",
        declaration_ref=f"template:{_TPL}@{version}",
        subject_ref="store:aaaaaaaa-1111-1111-1111-111111111111",
    )


#: ⚠️ 빈 `identity_snapshot` 은 트리거가 거부한다 —
#: `enforce_runtime_executable_digest_columns()` 가 `executable_digest` 를 요구한다.
_IDENTITY_SNAPSHOT = f'{{"executable_digest": "sha256:{"1" * 64}"}}'


def _insert_automation(conn: Any, *, tenant: str, store: str, **cols: Any) -> str:
    row_id = str(uuid.uuid4())
    extra_names = "".join(f", {name}" for name in cols)
    extra_values = "".join(f", {value}" for value in cols.values())
    conn.execute(
        "INSERT INTO automation_registry"
        " (id, tenant_id, store_id, capability, trigger_kind, cron_expr,"
        "  max_action_risk_tier, identity_snapshot, policy_snapshot, created_by, updated_by"
        f"{extra_names})"
        " VALUES (%s, %s, %s, 'exe01', 'schedule', '0 9 * * *', 'R2',"
        f"         %s::jsonb, '{{}}'::jsonb, 'test', 'test'{extra_values})",
        (row_id, tenant, store, _IDENTITY_SNAPSHOT),
    )
    return row_id


# ── 4.3 등록부: 기존 행이 계속 산다 ──────────────────────────────────────────


def test_existing_capability_rows_still_insert_and_dispatch(
    pg_admin: Any, seed_tenants: dict[str, str]
) -> None:
    """🥇 **하위호환이 이 마이그레이션의 전부다.** 워크플로 키 없는 행이 그대로 들어간다.

    그리고 디스패처가 **실제로 쓰는 질의**로 되읽는다 — 컬럼을 더하면 `SELECT *` 가 아닌
    질의는 안 깨지지만, 그 사실을 확인하지 않으면 *"안 깨졌겠지"* 가 된다.
    """
    row_id = _insert_automation(
        pg_admin, tenant=seed_tenants["tenant_a"], store=seed_tenants["store_a"]
    )

    # `run_factory.py:198` 가 쓰는 컬럼 목록 그대로.
    row = pg_admin.execute(
        "SELECT id,store_id,capability,trigger_kind,event_name,"
        "max_action_risk_tier,enabled FROM automation_registry WHERE id = %s",
        (row_id,),
    ).fetchone()
    assert row is not None and row["capability"] == "exe01" and row["enabled"] is True

    keys = pg_admin.execute(
        "SELECT workflow_template_id, workflow_version FROM automation_registry WHERE id = %s",
        (row_id,),
    ).fetchone()
    assert keys == {"workflow_template_id": None, "workflow_version": None}


def test_a_workflow_keyed_row_is_admitted(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """🥇 **양성 대조** — 위 `None` 이 *"컬럼이 아예 못 쓰인다"* 로 통과하는 것을 막는다."""
    row_id = _insert_automation(
        pg_admin,
        tenant=seed_tenants["tenant_a"],
        store=seed_tenants["store_a"],
        workflow_template_id=f"'{_TPL}'",
        workflow_version="3",
    )
    row = pg_admin.execute(
        "SELECT workflow_template_id, workflow_version FROM automation_registry WHERE id = %s",
        (row_id,),
    ).fetchone()
    assert str(row["workflow_template_id"]) == _TPL and row["workflow_version"] == 3


def test_a_half_set_workflow_key_is_refused(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """🔒 반쪽 핀은 *"최신"* 으로 흘러 결속이 무의미해진다 — DB 가 막는다.

    🔴 **제약 이름까지 확인한다.** `CheckViolation` 만 보면 *다른* 제약에 막힌 것을 내
    제약으로 오독한다 — 실제로 그랬다(빈 `identity_snapshot` 이 digest 트리거에 걸렸는데
    이 테스트는 초록이었다). 4xx 만 보고 인가에 닿았다고 세는 것과 같은 실수다
    ([[4xx-without-reaching-authz]]).
    """
    import psycopg

    with pytest.raises(psycopg.errors.CheckViolation, match="automation_registry_workflow_pair"):
        _insert_automation(
            pg_admin,
            tenant=seed_tenants["tenant_a"],
            store=seed_tenants["store_a"],
            workflow_template_id=f"'{_TPL}'",
        )


# ── 4.2 run: 결속이 durable 하게 왕복한다 ────────────────────────────────────


def _create(runs: Any, scope: Any, tenant: str, store: str, **kw: Any) -> Any:
    run_id = str(uuid.uuid4())
    identity = make_identity(
        tenant_id=tenant,
        store_id=store,
        run_id=run_id,
        actor_id=str(uuid.uuid4()),
        actor_role="tenant",
        auth_type="platform_service_account",
    )
    policy = make_policy(
        tenant_id=tenant,
        allowed_tools={"noop": "R0"},
        budget_caps={
            "max_turns": 4,
            "step_budget": 8,
            "max_input_tokens": 100,
            "max_output_tokens": 100,
            "max_cost_krw": 100,
            "max_no_progress_turns": 2,
            "max_repeated_tool_calls": 2,
        },
    )
    return run_id, runs.create(identity, policy, scope, RunStatus.RUNNING, **kw)


def test_a_bound_run_round_trips_its_pin(
    app_conn_factory: Any, scope_a: Any, seed_tenants: dict[str, str]
) -> None:
    """🟢 실 PG 왕복 — 심은 핀이 그대로 나온다(버전 포함)."""
    runs = PostgresRunStateStore(app_conn_factory)
    run_id, _ = _create(
        runs,
        scope_a,
        seed_tenants["tenant_a"],
        seed_tenants["store_a"],
        capability="exe01",
        workflow=_binding(version=2),
    )

    loaded = runs.load(run_id, scope_a)

    assert loaded.workflow is not None
    assert loaded.workflow.declaration_version == 2
    assert loaded.workflow.template_id == _TPL
    assert loaded.workflow.pattern_id == "P1"


def test_an_unbound_run_still_works(
    app_conn_factory: Any, scope_a: Any, seed_tenants: dict[str, str]
) -> None:
    """🥇 **하위호환 대조** — 기존 capability run 이 결속 없이 그대로 돈다."""
    runs = PostgresRunStateStore(app_conn_factory)
    run_id, _ = _create(
        runs, scope_a, seed_tenants["tenant_a"], seed_tenants["store_a"], capability="exe01"
    )

    loaded = runs.load(run_id, scope_a)

    assert loaded.workflow is None
    assert loaded.capability == "exe01"


def test_recreating_the_same_run_with_a_different_pin_is_refused(
    app_conn_factory: Any, scope_a: Any, seed_tenants: dict[str, str]
) -> None:
    """🔴 **재시도가 핀을 갈아 끼우면 안 된다.**

    `create` 는 멱등이다 — 같은 run 을 다시 만들면 조용히 성공한다. 그 술어에 결속을 안 넣으면
    같은 `run_id` 를 **다른 선언으로** 다시 만드는 것이 통과하고, 승인 대기 중이던 run 의 핀이
    바뀐다. 사람은 자기가 본 것과 다른 것이 집행됐다는 사실을 알 방법이 없다.
    """
    runs = PostgresRunStateStore(app_conn_factory)
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    run_id = str(uuid.uuid4())
    identity = make_identity(
        tenant_id=tenant,
        store_id=store,
        run_id=run_id,
        actor_id=str(uuid.uuid4()),
        actor_role="tenant",
        auth_type="platform_service_account",
    )
    policy = make_policy(
        tenant_id=tenant,
        allowed_tools={"noop": "R0"},
        budget_caps={
            "max_turns": 4,
            "step_budget": 8,
            "max_input_tokens": 100,
            "max_output_tokens": 100,
            "max_cost_krw": 100,
            "max_no_progress_turns": 2,
            "max_repeated_tool_calls": 2,
        },
    )
    runs.create(identity, policy, scope_a, RunStatus.RUNNING, workflow=_binding(version=1))

    # 🥇 같은 핀으로 다시 만들면 **멱등하게 성공한다** — 재시도가 죽으면 안 된다.
    again = runs.create(identity, policy, scope_a, RunStatus.RUNNING, workflow=_binding(version=1))
    assert again.workflow is not None and again.workflow.declaration_version == 1

    with pytest.raises(ValueError):
        runs.create(identity, policy, scope_a, RunStatus.RUNNING, workflow=_binding(version=2))


def test_the_schema_refuses_a_pin_without_a_version(
    pg_admin: Any, seed_tenants: dict[str, str]
) -> None:
    """🔒 형식을 **DB 도** 안다 — API 를 우회한 시드가 들어오는 문이 있다."""
    import psycopg

    with pytest.raises(psycopg.errors.CheckViolation, match="graph_runs_workflow_ref_is_pinned"):
        pg_admin.execute(
            "INSERT INTO graph_runs(run_id, tenant_id, status, workflow_pattern_id,"
            " workflow_declaration_ref, workflow_subject_ref)"
            " VALUES (%s, %s, 'running', 'P1', %s, 'store:x')",
            (str(uuid.uuid4()), seed_tenants["tenant_a"], f"template:{_TPL}"),
        )


def test_the_schema_refuses_a_half_set_triple(pg_admin: Any, seed_tenants: dict[str, str]) -> None:
    """🔒 반쪽 결속은 *"있는 것처럼"* 보이면서 핀은 못 지킨다."""
    import psycopg

    with pytest.raises(psycopg.errors.CheckViolation, match="graph_runs_workflow_triple"):
        pg_admin.execute(
            "INSERT INTO graph_runs(run_id, tenant_id, status, workflow_declaration_ref)"
            " VALUES (%s, %s, 'running', %s)",
            (str(uuid.uuid4()), seed_tenants["tenant_a"], f"template:{_TPL}@1"),
        )
