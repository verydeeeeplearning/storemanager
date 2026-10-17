"""Model declarations have closed schemas and runtime-owned proposal identities."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.messages import HumanMessage
from langgraph.store.memory import InMemoryStore
from pydantic import ValidationError
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.autonomous_manager_intents import AutonomousIntentKind
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.manager_agent import build_manager_agent, manager_agent_initial_input
from src.infrastructure.agents.tools.manager_propose_intents import (
    build_manager_propose_intents_tool,
)

from test.builders import make_run_context
from test.support.models import ScriptedChatModel, final_message, tool_call_message
from test.unit.domain.test_manager_intent_contracts import draft as make_draft


class Service:
    def __init__(
        self,
        drafts: tuple[Any, ...] = (),
        *,
        acceptance: Any = None,
        refusal: str | None = None,
    ) -> None:
        self.calls: list[Any] = []
        self.drafts = drafts
        self.acceptance, self.refusal = acceptance, refusal

    def propose(self, context: Any, **kwargs: Any) -> Any:
        self.calls.append((context, kwargs))
        return SimpleNamespace(
            goal_id=None,
            title=None,
            drafts=self.drafts,
            acceptance=self.acceptance,
            acceptance_refusal=self.refusal,
        )


def _run(
    arguments: dict[str, Any],
    *,
    drafts: tuple[Any, ...] = (),
    acceptance: Any = None,
    refusal: str | None = None,
) -> tuple[Service, Any, Any]:
    context = make_run_context(capability="mgr01", store_id="store-1")
    service = Service(drafts, acceptance=acceptance, refusal=refusal)
    tool = build_manager_propose_intents_tool(service, context=context)
    model = ScriptedChatModel(
        responses=[
            tool_call_message("manager_propose_intents", arguments, "actual-call"),
            final_message("검토할 초안입니다."),
        ]
    )
    graph = build_manager_agent(
        build_container(store=InMemoryStore()),
        model=model,
        tools=[tool],
        profile_loader=lambda _: {},
        checkpointer=None,
    )
    result = graph.invoke(
        manager_agent_initial_input({"messages": [HumanMessage(content="지원사업 준비")]}),
        context=StoreOsContext(StoreId(context.identity.store_id)),
    )
    return service, context, result


def test_actual_graph_injects_call_id_and_binds_original_context_with_masked_declarations() -> None:
    service, context, result = _run(
        {"items": [{"kind": "task", "feature_id": "F06", "work_summary": "지원 123-45-67890"}]}
    )
    bound, arguments = service.calls[0]
    assert bound is context and arguments["tool_call_id"] == "actual-call"
    declaration = arguments["declarations"][0]
    assert declaration.kind is AutonomousIntentKind.TASK
    assert "123-45-67890" not in declaration.work_summary
    assert arguments["goal_title"] is None
    payload = json.loads(result["messages"][-2].content)
    assert payload["status"] == "draft" and "case_id" not in payload


def test_model_correctable_proposal_size_failure_returns_a_rejection(monkeypatch):
    def too_large(*args, **kwargs):
        raise InvalidValue("reviewed tool arguments exceed bounded input size")

    monkeypatch.setattr(Service, "propose", too_large)
    _, _, result = _run(
        {"items": [{"kind": "task", "feature_id": "F07", "work_summary": "입고 배정"}]}
    )
    body = json.loads(result["messages"][-2].content)
    assert body["status"] == "rejected" and body["reason"] == "invalid_proposal"


def test_inventory_current_state_does_not_accept_an_unimplemented_historical_date():
    service, _, result = _run(
        {
            "items": [
                {
                    "kind": "task",
                    "feature_id": "F07",
                    "work_summary": "입고 배정",
                    "business_date": "2026-10-16",
                }
            ]
        }
    )
    assert service.calls == []
    assert json.loads(result["messages"][-2].content)["status"] == "rejected"


def test_model_receives_only_review_summary_and_hash_without_private_authority_or_source() -> None:
    draft = make_draft()
    draft = replace(
        draft,
        payload=replace(
            draft.payload,
            tool_arguments={
                "source_projection_json": "private-canonical-source",
                "source_hash": "a" * 64,
            },
        ),
    )
    reviewed_hash = intent_preview_hash(draft)
    _, _, result = _run(
        {"items": [{"kind": "task", "feature_id": "F06", "work_summary": "지원 검토"}]},
        drafts=(draft,),
    )
    payload = json.loads(result["messages"][-2].content)
    item = payload["items"][0]
    assert set(item) == {
        "intent_id",
        "draft_version",
        "preview_hash",
        "kind",
        "feature_id",
        "work_summary",
        "due_at",
        "schedule",
        "expires_at",
        "case_id",
    }
    assert item["case_id"] is None
    assert item["preview_hash"] == reviewed_hash == intent_preview_hash(draft)
    assert item["draft_version"] == draft.version
    assert item["work_summary"] == draft.payload.work_summary
    rendered = json.dumps(payload)
    for private in (
        "owner_actor_id",
        "tenant_id",
        "producer_run_id",
        "compiled_authorization_digest",
        "source_projection_json",
        "policy",
        "completion_contract",
        "basis",
        "target_refs",
        draft.owner_actor_id,
        draft.payload.scope.tenant_id,
        "private-canonical-source",
    ):
        assert private not in rendered


def test_recurring_and_check_keep_explicit_finite_schedule_and_aware_check_time() -> None:
    service, _, _ = _run(
        {
            "goal_title": "지원 일정 확인",
            "items": [
                {
                    "kind": "responsibility",
                    "feature_id": "F06",
                    "work_summary": "매일 확인",
                    "schedule": {
                        "starts_at": "2026-10-10T09:00:00+09:00",
                        "ends_at": "2026-10-17T09:00:00+09:00",
                        "recurrence_seconds": 86400,
                        "restart_mode": "latest_only",
                    },
                },
                {
                    "kind": "check",
                    "feature_id": "F06",
                    "work_summary": "응답 확인",
                    "due_at": "2026-10-10T12:00:00+09:00",
                },
            ],
        }
    )
    declarations = service.calls[0][1]["declarations"]
    assert declarations[0].schedule.recurrence_seconds == 86400
    assert declarations[1].due_at == datetime.fromisoformat("2026-10-10T12:00:00+09:00")


@pytest.mark.parametrize("field", ["tenant_id", "store_id", "producer_run_id", "source_hash"])
def test_nested_declaration_cannot_mint_scope_source_or_run_authority(field: str) -> None:
    tool = build_manager_propose_intents_tool(
        Service(), context=make_run_context(capability="mgr01")
    )
    with pytest.raises(ValidationError):
        tool.tool_call_schema.model_validate(
            {
                "items": [
                    {"kind": "task", "feature_id": "F06", "work_summary": "업무", field: "forged"}
                ]
            }
        )


def test_top_level_scope_is_closed_and_naive_check_time_never_reaches_storage() -> None:
    service = Service()
    tool = build_manager_propose_intents_tool(service, context=make_run_context(capability="mgr01"))
    with pytest.raises(ValidationError):
        tool.tool_call_schema.model_validate({"items": [], "store_id": "forged"})
    with pytest.raises(ValidationError):
        tool.tool_call_schema.model_validate(
            {
                "items": [
                    {
                        "kind": "check",
                        "feature_id": "F06",
                        "work_summary": "확인",
                        "due_at": "2026-10-10T12:00:00",
                    }
                ]
            }
        )
    assert not service.calls


def test_real_graph_rejects_top_level_authority_with_otherwise_valid_declarations() -> None:
    service, _, result = _run(
        {
            "items": [{"kind": "task", "feature_id": "F06", "work_summary": "지원 검토"}],
            "tenant_id": "forged-tenant",
        }
    )
    assert not service.calls
    assert result["messages"][-2].status == "error"


def test_missing_runtime_call_or_different_runtime_store_is_denied_before_storage() -> None:
    service = Service()
    context = make_run_context(capability="mgr01")
    tool = build_manager_propose_intents_tool(service, context=context)
    args = [{"kind": "task", "feature_id": "F06", "work_summary": "업무"}]
    with pytest.raises(InvalidValue):
        tool.func(items=args, runtime=SimpleNamespace(tool_call_id=None))
    with pytest.raises(PermissionDenied):
        tool.func(
            items=args,
            runtime=SimpleNamespace(
                tool_call_id="actual-call", context=StoreOsContext(StoreId("different-store"))
            ),
        )
    assert not service.calls


# P71-C02: 접수 도구는 카탈로그에 등록된 업무만 받습니다. 허용 목록은 설계 인벤토리가 아니라
# 실제 카탈로그와 mgr01 capability에서 읽습니다.
def _inventory_feature_ids() -> set[str]:
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    document = json.loads(
        (root / "docs/design/adlc-engine-feature-inventory-20261010.json").read_text("utf-8")
    )
    return {
        value
        for feature in document["features"]
        for value in feature["canonical_ids"]
        if len(value) == 3 and value[0] == "F" and value[1:].isdigit()
    }


def _item_schema_enum() -> list[str]:
    tool = build_manager_propose_intents_tool(
        Service(), context=make_run_context(capability="mgr01")
    )
    schema = tool.tool_call_schema.model_json_schema()
    item = schema["$defs"]["ManagerProposalItem"]["properties"]["feature_id"]
    return list(item["enum"])


def test_tool_schema_allow_list_is_exactly_the_workload_catalog_and_mgr01_capability() -> None:
    from src.domain.services.capability_catalog import require_capability
    from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES

    assert set(_item_schema_enum()) == set(MANAGER_WORKLOAD_ROUTES)
    assert set(MANAGER_WORKLOAD_ROUTES) == set(require_capability("mgr01").feature_ids)


def test_every_inventory_feature_outside_the_catalog_is_rejected_before_storage() -> None:
    from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES

    unsupported = sorted(_inventory_feature_ids() - set(MANAGER_WORKLOAD_ROUTES))
    assert {"F01", "F08", "F10"} <= set(unsupported)
    service = Service()
    context = make_run_context(capability="mgr01", store_id="store-1")
    runtime = SimpleNamespace(
        tool_call_id="actual-call", context=StoreOsContext(StoreId(context.identity.store_id))
    )
    tool = build_manager_propose_intents_tool(service, context=context)
    for feature in (*unsupported, "F00", "F11", "f03", "F3", "F03 ", "view-001", "SMB-06"):
        item = {"kind": "task", "feature_id": feature, "work_summary": "업무"}
        with pytest.raises(ValidationError):
            tool.tool_call_schema.model_validate({"items": [item]})
        with pytest.raises((ValidationError, InvalidValue)):
            tool.func(items=[item], runtime=runtime)
    assert not service.calls


def test_one_unsupported_item_blocks_the_whole_batch_before_any_draft_is_stored() -> None:
    service, _, result = _run(
        {
            "items": [
                {"kind": "task", "feature_id": "F06", "work_summary": "지원 검토"},
                {"kind": "task", "feature_id": "F08", "work_summary": "지원하지 않는 업무"},
            ]
        }
    )
    assert not service.calls
    assert result["messages"][-2].status == "error"


# ── 모델이 고칠 수 있는 선언 오류는 run을 죽이지 않는다 (PLAN71 R1 유예 결함) ──────────────


@pytest.mark.parametrize(
    ("item", "reason_text"),
    [
        (
            {"kind": "check", "feature_id": "F03", "work_summary": "근무표 확인"},
            "check requires",
        ),
        (
            {"kind": "responsibility", "feature_id": "F03", "work_summary": "매일 확인"},
            "recurring work requires",
        ),
        (
            {
                "kind": "task",
                "feature_id": "F06",
                "work_summary": "지원 검토",
                "business_date": "2026-10-15",
            },
            "business date",
        ),
    ],
)
def test_an_incomplete_declaration_is_returned_to_the_model_instead_of_failing_the_run(
    item, reason_text
) -> None:
    """이전에는 InvalidValue가 도구 밖으로 나가 run 전체가 실패했다. 이제 모델이 고쳐 다시 낸다."""
    service, _, result = _run({"items": [item]})
    assert not service.calls
    tool_message = result["messages"][-2]
    assert tool_message.status != "error"
    payload = json.loads(tool_message.content)
    assert payload["status"] == "rejected" and payload["reason"] == "invalid_declaration"
    assert payload["item_index"] == 0 and reason_text in payload["detail"]
    assert "저장하지 않았습니다" in payload["message"]
    assert result["messages"][-1].content == "검토할 초안입니다."


def test_one_invalid_item_rejects_the_whole_batch_and_names_it() -> None:
    service, _, result = _run(
        {
            "items": [
                {"kind": "task", "feature_id": "F06", "work_summary": "지원 검토"},
                {"kind": "check", "feature_id": "F03", "work_summary": "시각 없는 확인"},
            ]
        }
    )
    assert not service.calls
    payload = json.loads(result["messages"][-2].content)
    assert payload["status"] == "rejected" and payload["item_index"] == 1


def test_a_system_fault_in_the_proposal_still_fails_loudly() -> None:
    """선언 오류만 거절 결과로 바꾼다. 실행 신원이 없는 것 같은 시스템 결함은 숨기지 않는다."""
    context = make_run_context(capability="mgr01", store_id="store-1")
    tool = build_manager_propose_intents_tool(Service(), context=context)
    with pytest.raises(InvalidValue):
        tool.func(
            items=[{"kind": "task", "feature_id": "F06", "work_summary": "업무"}],
            runtime=SimpleNamespace(tool_call_id=None),
        )


# ── 위임 접수 결과 (PLAN71 R2.1, RM-01) ─────────────────────────────────────────────────────


def _one_item():
    return {"items": [{"kind": "task", "feature_id": "F06", "work_summary": "지원 검토"}]}


def test_an_accepted_proposal_tells_the_model_the_work_started_without_a_review() -> None:
    draft = make_draft()
    outcome = SimpleNamespace(intent_id=draft.intent_id, case_id="case-from-delegation")
    _, _, result = _run(
        _one_item(), drafts=(draft,), acceptance=SimpleNamespace(outcomes=(outcome,))
    )
    payload = json.loads(result["messages"][-2].content)
    assert payload["status"] == "accepted" and payload["review_required"] is False
    assert payload["items"][0]["case_id"] == "case-from-delegation"
    assert payload["acceptance_refusal"] is None
    assert "검토 없이 접수" in payload["message"]
    assert "직접 확인했다고 말하지 않습니다" in payload["message"]


@pytest.mark.parametrize("accepted", [True, False])
def test_typed_inventory_intake_explains_the_operational_execution_context(accepted):
    target = "11111111-1111-4111-8111-111111111111"
    draft = make_draft()
    draft = replace(
        draft,
        payload=replace(
            draft.payload,
            feature_id="F07",
            capability_ref="exe02",
            observation_scope_ref=f"manager-observation:{draft.payload.scope.store_id}:F07",
            tool_arguments={
                "autonomous_declaration": {"kind": "task", "inventory_demand_id": target},
                "inventory_objective": {
                    "inventory_demand_id": target,
                    "inventory_target_quantity": "7",
                    "inventory_received_at_open": "2",
                },
            },
        ),
    )
    receipt = (
        SimpleNamespace(
            outcomes=(
                SimpleNamespace(
                    intent_id=draft.intent_id,
                    case_id="operational-case",
                ),
            )
        )
        if accepted
        else None
    )
    _, _, result = _run(
        {
            "items": [
                {
                    "kind": "task",
                    "feature_id": "F07",
                    "work_summary": "입고 배정",
                    "inventory_demand_id": target,
                }
            ]
        },
        drafts=(draft,),
        acceptance=receipt,
    )
    body = json.loads(result["messages"][-2].content)
    if not accepted:
        assert "operational_execution" not in body
        return
    assert body["operational_execution"]["case_ids"] == ["operational-case"]
    assert body["operational_execution"]["context"] == "separate_operational_case"
    assert body["operational_execution"]["current_state"] == "accepted"
    assert "별도 운영 실행" in body["operational_execution"]["instruction"]


@pytest.mark.parametrize("refusal", ["not_delegated", "prohibited", "unsupported_feature"])
def test_a_refused_acceptance_stays_a_review_draft_and_names_why(refusal: str) -> None:
    _, _, result = _run(_one_item(), drafts=(make_draft(),), refusal=refusal)
    payload = json.loads(result["messages"][-2].content)
    assert payload["status"] == "draft" and payload["review_required"] is True
    assert payload["acceptance_refusal"] == refusal
    assert payload["items"][0]["case_id"] is None
    assert "검토 초안" in payload["message"]


def test_each_refusal_reason_has_its_own_explanation() -> None:
    messages = set()
    for refusal in ("not_delegated", "prohibited", "unsupported_feature"):
        _, _, result = _run(_one_item(), drafts=(make_draft(),), refusal=refusal)
        messages.add(json.loads(result["messages"][-2].content)["message"])
    assert len(messages) == 3


def test_a_proposal_without_a_delegation_reader_is_a_plain_draft() -> None:
    _, _, result = _run(_one_item(), drafts=(make_draft(),))
    payload = json.loads(result["messages"][-2].content)
    assert payload["status"] == "draft" and payload["review_required"] is True
    assert payload["acceptance_refusal"] is None
    assert "접수해야 업무가 시작됩니다" in payload["message"]
