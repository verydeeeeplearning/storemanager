"""Published waiting output cannot hide an unfinished completion or stale Case version."""

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.manager_inventory import APPORTION_RECEIVED_STOCK_ACTION
from src.infrastructure.persistence.manager_agent_operational_output import (
    PostgresManagerAgentOperationalOutput,
)

from test.integration.test_manager_inventory_apportion_pg import inventory as inventory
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


def ready(output, ctx):
    probe = getattr(output, "finished_waiting_output", None)
    assert callable(probe), "no verified waiting-output finish boundary"
    return probe(ctx)


def test_waiting_finish_requires_a_current_publication_and_the_saved_future_check(pending):
    item = pending
    ctx = operational(item, allowed=(ACTION,))
    assert item.service.reallocate(ctx, item.move, "move")["outcome"] == "reallocated"
    case_id = ctx.identity.authority_context["manager_case_id"]
    followups = followups_for(item)
    followups.record_result(ctx, case_id, "미입고를 옮겼고 5kg 부족합니다.", "record")
    output = PostgresManagerAgentOperationalOutput(item.env["app"], sources=item.sources)
    assert ready(output, ctx) is None
    output.publish_final(ctx, "아직 다음 확인을 예약하지 않았습니다.", "before-schedule")
    assert ready(output, ctx) is None
    followups.schedule_check(ctx, case_id, datetime.now(UTC) + timedelta(hours=1), "schedule")
    assert ready(output, ctx) is None  # the earlier output belongs to the previous Case version
    ref = output.publish_final(
        ctx, "5kg 부족하며 한 시간 뒤 확인을 예약했습니다.", "after-schedule"
    )
    assert ready(output, ctx) == ref


def test_a_fulfilled_inventory_goal_still_requires_its_complete_case_step(inventory):
    item = inventory
    ctx = operational(item, allowed=(APPORTION_RECEIVED_STOCK_ACTION,))
    assert item.service.apportion(ctx, item.request, "assign")["fulfilled"]
    case_id = ctx.identity.authority_context["manager_case_id"]
    followups = followups_for(item)
    followups.record_result(ctx, case_id, "입고 7kg을 채웠습니다.", "record")
    followups.schedule_check(ctx, case_id, datetime.now(UTC) + timedelta(hours=1), "schedule")
    output = PostgresManagerAgentOperationalOutput(item.env["app"], sources=item.sources)
    output.publish_final(ctx, "필요한 입고 7kg을 채웠습니다.", "answer")
    assert ready(output, ctx) is None
    assert followups.complete_case(ctx, case_id, "complete").lifecycle.value == "resolved"
