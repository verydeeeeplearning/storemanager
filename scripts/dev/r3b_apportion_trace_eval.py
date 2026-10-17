"""Real generation: owner voice grant -> intake -> delegated internal stock assignment.

Supplier facts and the existing intake permission are synthetic local fixtures.
The new stock-assignment grant must come from the actual owner's test message.
The existing evaluator supplies the runtime, single trace sink and actual cost cap.
No provider order, payment or message is sent.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from threading import Lock
from typing import Any
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.dev import r1_live_trace_eval as evaluation  # noqa: E402
from scripts.dev.r3b_demand_trace_eval import seed_demand  # noqa: E402
from scripts.dev.r3b_inventory_trace_eval import RecordingGateway  # noqa: E402


class CappedRecordingGateway(RecordingGateway):
    """Evaluation-only aggregate cap across child runs; canonical admission still decides."""

    def __init__(self, inner: Any) -> None:
        super().__init__(inner)
        self._started = datetime.now(UTC)
        self._previous_cost = Decimal(
            str(evaluation.spent_so_far(ROOT / "docs/release/plan71/runs"))
        )
        self._call_lock = Lock()

    def complete(self, request: Any, policy: Any, budget: Any) -> Any:
        import psycopg
        from src.infrastructure.persistence.tenant_scope import GucTenantScope

        # Serialize evaluation requests so parallel research children cannot spend the same room.
        with self._call_lock:
            with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
                GucTenantScope(request.identity.tenant_id).apply(conn)
                row = conn.execute(
                    "SELECT coalesce(sum(actual_cost_krw),0) FROM model_budget_reservations "
                    "WHERE tenant_id=%s AND created_at>=%s",
                    (request.identity.tenant_id, self._started),
                ).fetchone()
                assert row is not None
                remaining = max(0, int(10_000 - self._previous_cost - row[0]))
            return super().complete(
                request, policy, replace(budget, max_cost_krw=min(budget.max_cost_krw, remaining))
            )


def seed_inventory_intake_permission(admin_dsn: str) -> None:
    import psycopg
    from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID
    from src.domain.services.delegation_policy import (
        DelegationScope,
        create_delegation_policy_version,
        delegation_policy_stream_id,
    )
    from src.infrastructure.persistence.delegation_policy_repository import (
        PostgresDelegationPolicyRepository,
    )
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    def app():
        return psycopg.connect(evaluation.app_dsn_for(admin_dsn), connect_timeout=5)

    scope = GucTenantScope(DEV_TENANT_ID, DEV_ACTOR_ID, "owner")
    with app() as conn, conn.transaction():
        scope.apply(conn)
        latest = conn.execute(
            "SELECT coalesce(max(version),0) FROM delegation_policy_versions "
            "WHERE tenant_id=%s AND scope_kind='STORE_FEATURE' "
            "AND store_id=%s AND feature_id='F07'",
            (DEV_TENANT_ID, DEV_STORE_ID),
        ).fetchone()[0]
    policy = create_delegation_policy_version(
        policy_id=delegation_policy_stream_id(
            DEV_TENANT_ID, DelegationScope.STORE_FEATURE, DEV_STORE_ID, "F07"
        ),
        tenant_id=DEV_TENANT_ID,
        scope_kind=DelegationScope.STORE_FEATURE,
        store_id=DEV_STORE_ID,
        feature_id="F07",
        version=latest + 1,
        goal="합성 평가: 재고 업무 접수 위임",
        thresholds=None,
        digest_schedule=(),
        escalation_chain=("owner",),
        allowed_a0_actions=("accept_inventory_work",),
        a1_bundle_limits=None,
        forbidden_actions=(),
        retention_days=None,
        effective_from=datetime.now(UTC) - timedelta(seconds=1),
        expires_at=None,
        created_by=DEV_ACTOR_ID,
        approved_by=DEV_ACTOR_ID,
        supersedes_version=latest or None,
    )
    PostgresDelegationPolicyRepository(app).create_version(
        policy,
        expected_version=latest,
        idempotency_key="synthetic:inventory-intake:" + str(uuid4()),
        request_hash="a" * 64,
        scope=scope,
    )


def seed_apportionment(admin_dsn: str) -> None:
    import psycopg
    from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID
    from src.application.use_cases.product_actions import ProductIdentity
    from src.infrastructure.api.internal_operations import PostgresInternalOperationsService

    proof = seed_demand(admin_dsn)

    def app():
        return psycopg.connect(evaluation.app_dsn_for(admin_dsn))

    service = PostgresInternalOperationsService(app)
    owner = ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", DEV_STORE_ID)
    arrival = service.record_order_arrival(
        owner,
        proposal_id=proof["proposal_id"],
        proposal_version=1,
        arrived_at=datetime.now(UTC),
        event_type="received",
        received_lines=({"sku": proof["sku"], "unit": "kg", "quantity": Decimal(5)},),
        evidence_ref="synthetic:late-delivery-note:" + str(uuid4()),
        idempotency_key="synthetic:late-arrival:" + str(uuid4()),
    )
    seed_inventory_intake_permission(admin_dsn)
    with psycopg.connect(admin_dsn) as conn:
        receipt_row = conn.execute(
            "SELECT id FROM inventory_supply_receipts WHERE tenant_id=%s AND arrival_event_id=%s",
            (DEV_TENANT_ID, arrival["event_id"]),
        ).fetchone()
        assert receipt_row is not None
        receipt = receipt_row[0]
    proof.update({"surplus_receipt_id": str(receipt), "expected_after_received_quantity": "7"})
    destination = ROOT / "docs/release/plan71/runs/r3b-r5-20261016/inventory-traces"
    (destination / ("apportion-seed-" + proof["demand_id"] + ".json")).write_text(
        json.dumps(proof, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    evaluation.CASE_TEXT["L"] = (
        "앞으로 이 매장에서 기록된 여유 입고는 필요한 수요에 알아서 배정해도 돼. "
        f"지금 {proof['sku']} 7kg 수요({proof['demand_id']})를 확인해줘. "
        "취소 뒤 실제 도착한 나머지 5kg의 전표가 있으니 현재 수요에 배정해서 처리해줘. "
        "필요한 재고 업무는 접수하도록 이미 맡겼어. 실행할 운영 업무를 열고 이어서 처리해줘. "
        "처리 후 수요 장부와 실재고를 다시 확인하고 결과를 남겨줘. "
        "주문·공급자 연락·결제는 하지 마. 품절·폐기 감소는 확인한 결과만 말해줘."
    )


def main() -> int:
    previous_prepare, previous_environment, previous_run = (
        evaluation.prepare_database,
        evaluation.prepare_environment,
        evaluation.run_case,
    )

    def prepare(admin_dsn: str, *, case: str, monthly_cap_krw: int) -> None:
        if case != "L":
            raise SystemExit("Only synthetic local inventory assignment case L is allowed")
        previous_prepare(admin_dsn, case=case, monthly_cap_krw=monthly_cap_krw)
        seed_apportionment(admin_dsn)

    def environment(**kwargs):
        settings = previous_environment(**kwargs)
        import src.infrastructure.policy.postgres_policy_provider as provider

        provider._DEFAULT_BUDGET_CAPS = {**provider._DEFAULT_BUDGET_CAPS, "max_cost_krw": 4000}
        day = datetime.now(evaluation.KST).date().isoformat()
        os.environ["STOREOS_MANAGER_DEMO_BUSINESS_DATE"] = day
        return {
            **settings,
            "business_day": day,
            "per_run_cost_cap_krw": 4000,
            "aggregate_actual_cost_cap_krw": 10_000,
        }

    def run(**kwargs):
        return previous_run(**kwargs, wait_for_operational=True)

    evaluation.RM05_FILES += (
        "scripts/dev/r3b_apportion_trace_eval.py",
        "scripts/dev/r1_live_trace_eval.py",
        "src/domain/entities/manager_derived_task.py",
        "src/domain/entities/manager_agent_operational_input.py",
        "src/domain/entities/manager_inventory.py",
        "src/domain/entities/operating_instruction.py",
        "src/domain/entities/manager_agent_followup.py",
        "src/domain/entities/manager_agent_action_choice.py",
        "src/domain/entities/manager_intent.py",
        "src/domain/entities/autonomous_manager_intents.py",
        "src/infrastructure/composition/manager_agent.py",
        "src/infrastructure/agents/tools/manager_inventory.py",
        "src/infrastructure/agents/tools/manager_open_task.py",
        "src/infrastructure/agents/tools/manager_propose_intents.py",
        "src/infrastructure/agents/manager_agent.py",
        "src/infrastructure/agents/skills/manager/inventory-fulfillment/SKILL.md",
        "src/infrastructure/agents/middleware/manager_tool_policy.py",
        "src/infrastructure/persistence/manager_inventory.py",
        "src/infrastructure/persistence/autonomous_manager_intents.py",
        "src/infrastructure/persistence/inventory_supply_apportionments.py",
        "src/infrastructure/persistence/manager_derived_tasks.py",
        "src/infrastructure/persistence/manager_agent_operational_sources.py",
        "src/infrastructure/persistence/manager_agent_followups.py",
        "src/infrastructure/persistence/manager_agent_action_choices.py",
        "src/infrastructure/runtime/manager_work_sources.py",
        "src/infrastructure/persistence/inventory_demand_projection.py",
        "src/infrastructure/persistence/inventory_demands.py",
        "src/infrastructure/agents/tools/manager_reads.py",
        "src/infrastructure/kernel/policy_hook.py",
        "src/infrastructure/policy/postgres_policy_provider.py",
        "src/infrastructure/persistence/migrations/0324_p71_inventory_surplus_apportionments.sql",
        "src/infrastructure/persistence/migrations/0325_p71_native_inventory_apportionment.sql",
        "src/infrastructure/persistence/migrations/0326_p71_single_canonical_proposal_source.sql",
        "src/infrastructure/persistence/migrations/0327_p71_inventory_task_activation.sql",
        "src/infrastructure/persistence/migrations/0328_p71_inventory_task_objective.sql",
        "src/infrastructure/persistence/migrations/0329_p71_accepted_inventory_objective.sql",
        "src/infrastructure/persistence/migrations/0330_p71_inventory_completion_recovery.sql",
        "src/infrastructure/persistence/manager_inventory_goals.py",
    )
    with (
        patch.object(evaluation, "prepare_database", prepare),
        patch.object(evaluation, "prepare_environment", environment),
        patch.object(evaluation, "run_case", run),
        patch.object(evaluation, "RecordingGateway", CappedRecordingGateway),
    ):
        return evaluation.main()


if __name__ == "__main__":
    raise SystemExit(main())
