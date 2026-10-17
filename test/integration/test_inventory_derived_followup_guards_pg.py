"""A derived inventory wake cannot bypass a committed, actually due promise."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.domain.entities.manager_agent_wakeup import ManagerAgentWakeupKind
from src.domain.entities.manager_derived_task import derived_origin_hash
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

from test.integration.test_manager_inventory_reallocation_pg import (
    ACTION,
    followups_for,
    operational,
)
from test.integration.test_manager_inventory_reallocation_pg import (
    env as env,
)
from test.integration.test_manager_inventory_reallocation_pg import (
    parent as parent,
)
from test.integration.test_manager_inventory_reallocation_pg import (
    pending as pending,
)
from test.integration.test_manager_inventory_reallocation_pg import (
    wakeups as wakeups,
)

pytestmark = pytest.mark.integration


def prepare_wait(item):
    ctx = operational(item, allowed=(ACTION,))
    assert item.service.reallocate(ctx, item.move, "move-for-check")["outcome"] == "reallocated"
    tools = followups_for(item)
    case_id = ctx.identity.authority_context["manager_case_id"]
    tools.record_result(ctx, case_id, "원래 수요는 5kg 부족합니다.", "record-for-check")
    promise = tools.schedule_check(
        ctx, case_id, datetime.now(UTC) + timedelta(hours=1), "wait-for-check"
    )
    item.env["admin"].execute(
        "UPDATE graph_runs SET status='completed' WHERE run_id=%s", (ctx.identity.run_id,)
    )
    allocator = PostgresManagerAgentCaseWakeups(
        item.sources, item.tasks._runs, ledger=PostgresWakeupLedger(item.env["app"])
    )
    return ctx, promise, allocator


def allocate(item, ctx, allocator, occurrence):
    case_id = ctx.identity.authority_context["manager_case_id"]
    access = item.env["access"]
    with item.sources.session(access, item.store) as cur:
        case = allocator._locked_case(cur, access, case_id, item.store)
        metadata = allocator._accepted(cur, access, case_id)
        task_id = str(metadata["derived_task_id"])
        return allocator._allocate(
            cur,
            access,
            case,
            metadata,
            kind=ManagerAgentWakeupKind.DERIVED_TASK,
            source_id=task_id,
            occurrence_key=occurrence,
            source_hash=derived_origin_hash(
                task_id=task_id,
                parent_run_id=str(metadata["parent_run_id"]),
                business_date=metadata["business_date"],
            ),
            business_date=metadata["business_date"],
            salt_version="manager-routing-v1",
        )


@pytest.mark.parametrize("fault", ["missing_promise", "not_due"])
def test_database_rejects_missing_or_future_inventory_recheck(pending, fault):
    item = pending
    ctx, promise, allocator = prepare_wait(item)
    before = item.env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"]
    identifier = str(uuid4()) if fault == "missing_promise" else promise.commitment_id
    with pytest.raises(InsufficientPrivilege, match="exact witness, Case or occurrence"):
        allocate(item, ctx, allocator, "followup:" + identifier)
    assert item.env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"] == before
    assert (
        item.env["admin"]
        .execute("SELECT count(*) n FROM inventory_pending_reallocations")
        .fetchone()["n"]
        == 1
    )


def test_initial_occurrence_replay_never_opens_another_inventory_run(pending):
    item = pending
    ctx, _, allocator = prepare_wait(item)
    before = item.env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"]
    replay = allocate(item, ctx, allocator, "once")
    assert replay.status == "existing" and replay.run_id == ctx.identity.run_id
    assert item.env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"] == before
