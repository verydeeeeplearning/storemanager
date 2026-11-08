"""PLAN_72 Phase 6: inventory and Decision blocks on real RLS, inventory reads and LangGraph."""

from datetime import timedelta
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest
from src.domain.entities.phase2_operations import InventorySnapshotLine
from src.domain.entities.store_workflow import withheld_notice
from src.domain.interfaces.ports.runtime_decision import DecisionAnswer
from src.infrastructure.runtime.store_workflow_engine import PostgresStoreWorkflowEngine

from test.integration.test_store_workflow_engine_pg import context
from test.integration.test_store_workflow_engine_pg import engine_env as engine_env
from test.integration.test_store_workflow_pg import workflow_env as workflow_env
from test.unit.domain.test_store_workflow_blocks import decision_flow, inventory_flow

pytestmark = pytest.mark.integration


class Decisions:
    """Fake RuntimeDecisionPort; the real gateway's budget and privacy path is Phase 7's trace."""

    model_name = "fake-decision"

    def __init__(self, probability):
        self.probability, self.calls = probability, []

    def decide(self, *, input, questions, purpose, request_id, timeout_s):  # noqa: A002
        self.calls.append(
            {"input": input, "questions": questions, "purpose": purpose, "request_id": request_id}
        )
        return (DecisionAnswer(name=questions[0].name, probability=self.probability),)


def stock(item, *, hours_old=1, freshness=24):
    """beans is below its reorder point today; salt has weeks of cover."""
    ops = item.engine._operations
    for sku in ("beans", "salt"):
        ops.create_inventory_policy(
            item.identity,
            store_id=item.store,
            sku=sku,
            expected_version=0,
            unit="kg",
            target_cover_days=7,
            safety_stock_units=2,
            lead_time_days=2,
            pack_size=1,
            min_order_qty=0,
            supplier_id="supplier-a",
            freshness_max_hours=freshness,
            idempotency_key=f"workflow-policy-{sku}-{uuid4()}",
        )
    ops.create_inventory_snapshot(
        item.identity,
        store_id=item.store,
        observed_at=item.time["now"] - timedelta(hours=hours_old),
        source_mode="USER_INPUT",
        source_watermark=f"count:{uuid4()}",
        lines=(
            InventorySnapshotLine(item.identity.tenant_id, "beans", 1, "kg", 1.0, 1000, 0.9),
            InventorySnapshotLine(item.identity.tenant_id, "salt", 500, "kg", 1.0, 100, 0.9),
        ),
        idempotency_key=f"workflow-count-{uuid4()}",
        snapshot_basis="physical_count",
        expected_ledger_revision=0,
    )


def run(item, payload, *, decisions=None):
    workflow = item.service.create(
        item.identity, item.store, command_id=str(uuid4()), definition=payload
    )
    receipt = item.service.submit_run(
        item.identity,
        item.store,
        workflow["workflow_id"],
        command_id=str(uuid4()),
        draft_revision=1,
    )
    engine = PostgresStoreWorkflowEngine(
        item.env["app"], clock=lambda: item.time["now"], decisions=decisions
    )
    ctx = context(item, receipt)
    result = engine.execute(ctx, receipt["run_id"], assert_runnable=lambda: None)
    [stored] = engine.runs(item.identity, item.store, workflow["workflow_id"])
    return result, stored, receipt, engine, ctx


def test_inventory_workflow_reads_real_stock_and_reports_only_due_items(engine_env):
    item = engine_env
    stock(item)
    result, stored, *_ = run(item, inventory_flow())
    assert result["status"] == "completed", result
    body = result["result"]
    assert body["result_kind"] == "inventory_shortage"
    assert body["shortage"]["count"] == 1
    # Stock is a current snapshot, so reorder timing is judged on the read's own date.
    assert (
        body["shortage"]["as_of"]
        == stored["steps"][1]["output"]["source"]["projection_business_date"]
    )
    assert [row["sku"] for row in body["shortage"]["items"]] == ["beans"]
    assert body["margin"] is None and body["answer_claims"] == []
    assert body["external_effect_count"] == 0
    assert body["source_refs"] and all(
        ref.startswith("state:inventory_snapshots:") for ref in body["source_refs"]
    )
    assert [step["node_type"] for step in stored["steps"]] == [
        "start",
        "read",
        "calculate",
        "condition",
        "verify",
        "notify",
    ]
    assert stored["steps"][3]["branch"] == "no"
    assert stored["steps"][1]["source_refs"] == body["source_refs"]
    assert item.env["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0


def test_decision_is_asked_once_outside_the_step_and_routes_the_branch(engine_env):
    item = engine_env
    stock(item)
    decisions = Decisions(0.9)
    result, stored, receipt, engine, ctx = run(
        item, decision_flow(), decisions=lambda ctx: decisions
    )
    assert result["status"] == "completed", result
    [call] = decisions.calls
    assert call["purpose"] == "store_monitor"
    assert call["questions"][0].instructions == "오늘 점주가 바로 확인해야 하는 재고 상황인가요?"
    assert "beans" in call["input"] and "재주문 시점이 된 재고 품목 1개" in call["input"]
    assert call["request_id"] == str(
        uuid5(NAMESPACE_URL, f"store-workflow-decision:{receipt['run_id']}:ask")
    )
    ask = next(step for step in stored["steps"] if step["node_type"] == "decide")
    assert ask["branch"] == "yes" and ask["status"] == "completed"
    assert stored["steps"][-1]["node_id"] == "urgent"
    assert engine.execute(ctx, receipt["run_id"], assert_runnable=lambda: None) == result
    assert len(decisions.calls) == 1


@pytest.mark.parametrize(
    ("factory", "reason"),
    [
        (lambda ctx: None, "decision_unavailable"),
        (lambda ctx: Decisions(0.5), "decision_uncertain"),
    ],
)
def test_unusable_decision_withholds_the_result_with_a_decision_notice(engine_env, factory, reason):
    item = engine_env
    stock(item)
    result, stored, *_ = run(item, decision_flow(), decisions=factory)
    assert result["status"] == "withheld"
    assert result["result"]["reason_codes"] == [reason]
    assert result["result"]["shortage"] is None
    assert result["result"]["answer_text"] == withheld_notice("inventory_shortage", [reason])
    ask = next(step for step in stored["steps"] if step["node_type"] == "decide")
    assert ask["status"] == "withheld" and ask["reason_codes"] == [reason]


def test_stale_stock_is_withheld_without_asking_decision(engine_env):
    item = engine_env
    stock(item, hours_old=30, freshness=24)
    decisions = Decisions(0.9)
    result, stored, *_ = run(item, decision_flow(), decisions=lambda ctx: decisions)
    assert result["status"] == "withheld"
    assert "stale_evidence" in result["result"]["reason_codes"]
    assert decisions.calls == []
    ask = next(step for step in stored["steps"] if step["node_type"] == "decide")
    assert ask["status"] == "withheld" and ask["branch"] == "no"
