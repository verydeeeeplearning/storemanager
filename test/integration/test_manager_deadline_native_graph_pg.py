"""Canonical deadline receipt -> claimed native graph -> current-owner private API."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.manager_agent_action_choices import ManagerAgentActionChoices
from src.application.use_cases.notify_deadline import DeadlineAlert
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.interfaces.ports import ModelToolCall
from src.infrastructure.api.manager import PostgresManagerService, create_manager_router
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.manager_agent_action_choices import (
    PostgresManagerAgentActionChoices,
)
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_agent_deadline_sources import (
    PostgresManagerAgentDeadlineSources,
)
from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups
from src.infrastructure.persistence.manager_agent_operational_output import (
    PostgresManagerAgentOperationalOutput,
)
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_operational_results import (
    PostgresManagerOperationalResults,
)
from src.infrastructure.persistence.manager_source_receipts import PostgresSourceReceiptInbox
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.grant_deadline_sweep import PostgresDeadlineAlertLog

from test.integration.test_manager_agent_composition_pg import (
    checkpoint_schema as checkpoint_schema,
)
from test.integration.test_manager_agent_composition_pg import (
    drive,
    gateway_for,
)
from test.integration.test_manager_agent_composition_pg import (
    observed_graphs as observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import (
    production as production,
)
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.support.removed_ledger_objects import assert_decision_ledger_absent

pytestmark = pytest.mark.integration


def test_actual_deadline_native_graph_retains_readonly_preparation_result_for_current_owner(
    production,
):
    services, _, _, resolver, tracer, _, value = production
    admin, app = value["admin"], value["app"]
    tenant, store = value["access"].tenant_id, value["conversation"].store_ids[0]
    # Reuse production admission/policy fixtures; finish their conversation through the real graph.
    initial, _ = gateway_for(
        production,
        [
            (
                "",
                (ModelToolCall("manager_answer", {"text": "대화 확인입니다."}, "initial-answer"),),
            ),
            ("대화 확인입니다.", ()),
        ],
    )
    assert drive(production, initial).done
    old_state = resolver._run_store.load(production[1].run_id, production[2])
    resolver._run_store.compare_and_set(old_state, "completed", production[2])

    operational = PostgresManagerAgentOperationalSources(app, access_resolver=services.access)
    cases = PostgresManagerCaseRepository(app)
    followups = PostgresManagerAgentFollowups(
        app,
        operational_sources=operational,
        cases=cases,
        ledger=PostgresWakeupLedger(app),
        work_sources=services.sources,
        retention_policy_ref="retention:deadline-native-graph",
        retention_seconds=14 * 86400,
    )
    native = PostgresManagerAgentCaseWakeups(operational, services.wakeups._runs)
    publisher = PostgresManagerAgentDeadlineSources(
        retention_policy_ref="retention:deadline-native-graph",
        retention_seconds=14 * 86400,
    )
    day = datetime.now(UTC).date()
    alert = DeadlineAlert(
        store, str(uuid4()), "지원사업", day + timedelta(days=7), 7, day, "unknown"
    )
    log = PostgresDeadlineAlertLog(app, source_publisher=publisher.publish_in_transaction)
    assert log.deliver_once(tenant, alert).recorded
    assert not log.deliver_once(tenant, alert).recorded
    receipts = PostgresSourceReceiptInbox(app).claim_due(
        tenant,
        owner="deadline-native-source",
        lease_seconds=120,
        limit=10,
        max_attempts=3,
    )
    [receipt] = [item for item in receipts if item.source == "grant.deadline_alerts"]
    # The canonical allocator binds source, Case and original current owner before queue admission.
    [allocated] = native.ensure_source(
        receipt,
        owner="deadline-native-source",
        salt_version="deadline-native-graph-v1",
    )
    assert allocated.run_id and allocated.subject_id and allocated.wakeup
    selected = allocated.wakeup.acting_for_actor_id
    role = allocated.wakeup.acting_for_role
    scope = GucTenantScope(tenant, selected, role)
    [claimed] = PostgresRunQueue(app, lease_seconds=900).claim_due("deadline-native-graph", scope)
    assert claimed.run_id == allocated.run_id
    # Advance only the outer runtime state via its canonical CAS, preserving the actual claim lease.
    store_state = PostgresRunStateStore(app)
    state = store_state.load(claimed.run_id, scope)
    for target in ("context_loading", "planning", "running"):
        state = store_state.compare_and_set(state, target, scope)
    claimed = replace(claimed, status=state.status, run_version=state.run_version)
    context = resolver.resolve(
        claimed.run_id,
        scope,
        lease_owner=claimed.lease_owner,
        run_version=claimed.run_version,
    )
    assert context.identity.authority_context["manager_wakeup_kind"] == "source_receipt"
    assert context.identity.caller_actor_id == selected
    with operational.session(operational.resolve_access(context), store) as cur:
        source = operational.validate_in_transaction(
            cur,
            operational.resolve_access(context),
            context,
            case_id=allocated.subject_id,
        )
    assert source.accepted_snapshot is None and source.grant_readiness == "unknown"
    services = replace(
        services,
        operational_sources=operational,
        followups=followups,
        case_wakeups=native,
        output=PostgresManagerAgentOperationalOutput(app, sources=operational),
        action_choices=ManagerAgentActionChoices(
            PostgresManagerAgentActionChoices(app, followups=followups)
        ),
    )
    native_production = services, claimed, scope, resolver, tracer, context, value
    body = (
        "지원사업 마감 확인 결과입니다. 현재 신청 준비 상태는 확인되지 않았습니다. "
        "자격 조건을 직접 확인해 주세요."
    )
    gateway, calls = gateway_for(
        native_production,
        [
            ("", (ModelToolCall("manager_grant_context", {}, "deadline-read"),)),
            ("", (ModelToolCall("record_result", {"summary": body}, "deadline-record"),)),
            ("", (ModelToolCall("manager_answer", {"text": body}, "deadline-private-answer"),)),
            (body, ()),
        ],
    )
    outcome = drive(native_production, gateway)
    assert outcome.done and outcome.termination_reason == "completed"
    assert len(calls) == 4 and value["composition_graphs"]
    model_input = "\n".join(
        str(message.get("content", ""))
        for message in gateway.requests[0].raw_payload["messages"]
        if message.get("role") == "system"
    )
    assert '"grant_readiness": "unknown"' in model_input
    assert str(alert.grant_id) in model_input
    [record] = admin.execute(
        "SELECT action,terminal FROM agent_manager_case_tool_receipts WHERE run_id=%s",
        (claimed.run_id,),
    ).fetchall()
    assert record["action"] == "record_result" and not record["terminal"]
    identity = ProductIdentity(tenant, selected, role, store)
    service = PostgresManagerService(
        app, operational_results=PostgresManagerOperationalResults(app)
    )
    api = FastAPI()
    api.include_router(
        create_manager_router(identity_resolver=lambda token: identity, service=service)
    )
    with TestClient(api) as client:
        listing = client.get(
            f"/v1/manager/cases?storeId={store}&featureId=F06",
            headers={"Authorization": "Bearer owner"},
        )
        assert listing.status_code == 200, listing.text
        assert allocated.subject_id in {item["case_id"] for item in listing.json()["items"]}
        response = client.get(
            f"/v1/manager/cases/{allocated.subject_id}", headers={"Authorization": "Bearer owner"}
        )
        briefing = client.get(
            f"/v1/manager/briefings/today?storeId={store}",
            headers={"Authorization": "Bearer owner"},
        )
    assert briefing.status_code == 200, briefing.text
    shown_cases = {
        item["case_id"]
        for item in (*briefing.json()["decision_items"], *briefing.json()["in_progress_items"])
    }
    fallback = [
        item
        for item in briefing.json()["deadline_notices"]
        if item["read_target"]["opportunity_id"] == str(alert.grant_id)
    ]
    # 같은 마감 사건은 한 카드다. native Case 카드가 보이면 대체 카드는 접힌다.
    assert len(fallback) == (0 if allocated.subject_id in shown_cases else 1)
    assert response.status_code == 200, response.text
    detail = response.json()
    result = detail["operational_result"]
    assert result and result["body"] == body and result["result_ref"]
    assert "준비 상태는 확인되지 않았습니다" in result["body"]
    assert detail["case"]["effect_capability"] == "READ_ONLY"
    assert detail["state"] != "resolved"
    assert selected not in json.dumps(result, ensure_ascii=False)
    assert (
        admin.execute(
            "SELECT count(*) n FROM agent_manager_operational_outputs WHERE run_id=%s",
            (claimed.run_id,),
        ).fetchone()["n"]
        == 1
    )
    for table in (
        "agent_intent_drafts",
        "agent_accepted_intent_snapshots",
        "approval_requests",
        "outbox",
    ):
        assert admin.execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0
    assert_decision_ledger_absent(admin)
