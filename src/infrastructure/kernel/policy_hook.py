"""Server-owned ToolPolicyGateway enforcement boundary (PLAN_27 Task 2 / PLAN_39 M0.3)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import secrets
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any, Literal, Protocol

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    ActionRiskTier,
    AuditSink,
    ExternalEffect,
    PolicySnapshot,
    PreparedToolCall,
    ToolCallEnvelope,
    ToolDecision,
    ToolRegistryPort,
    ToolResult,
    ToolSpec,
)
from src.domain.services.capability_catalog import require_capability, risk_tier_exceeds

DecisionKind = Literal[
    "DENY", "EXECUTE_SYNC", "STAGE_AND_INTERRUPT", "ENQUEUE_OUTBOX_AFTER_APPROVAL", "DEGRADE"
]
JsonTypeName = Literal[
    "string", "integer", "integer_or_null", "number", "boolean", "object", "array"
]
Sanitizer = Callable[[Mapping[str, Any]], Mapping[str, Any]]

_SYNC_CATEGORIES = {"read", "context", "driver", "domain"}
_HIGH_RISK = {ActionRiskTier.R3, ActionRiskTier.R4}
_GRAPH_PINNED_TIERS = {ActionRiskTier.R2, ActionRiskTier.R3, ActionRiskTier.R4}
"""그래프 핀을 **요구하는** 티어 (PLAN_46 Phase 7.2, H-5=D).

R0/R1은 면제한다. 조회·순수계산은 되돌릴 것이 없고, 면제가 없으면 그래프 실행이 아닌
호출(인입 워커·배치·MCP)이 조회 한 번을 위해 핀을 **지어내게** 된다 — 그 발명은
게이트에게 진짜 핀으로 보인다. 없는 것은 없다고 말하게 하고, 위험한 곳에서만 요구한다.

R2+는 요구한다. 외부효과·제안·집행은 "어느 그래프가 이걸 시켰나"에 답이 없으면
사후 추적이 끊긴다.
"""
_MAX_ARGUMENT_BYTES = 64 * 1024
_MAX_JSON_DEPTH = 20
_RESERVED_AUTHORITY_ARGUMENTS = frozenset(
    {
        "tenant_id",
        "store_id",
        "actor_id",
        "actor_role",
        "policy_version",
        "tool_registry_version",
        "model_policy_version",
    }
)
_STORE_MANAGER_APPROVAL_TOOLS = {
    "schedule_confirm",
    "schedule_vacancy_inquire",
    "schedule_draft_generate",
    "notify_attendance",
    "notify_send_staff",
}


DEFAULT_DENY_CODE = "policy_violation"


class ToolPolicyViolation(Exception):
    """The caller attempted to bypass or mutate the tool-policy boundary.

    `reason_code` is the closed-vocabulary cause (`TOOL_DENY_REASON_CODES`); the message is
    human-readable text that may name the tool, so only the code goes to traces and logs.
    """

    def __init__(self, message: str = "", *, reason_code: str = DEFAULT_DENY_CODE) -> None:
        super().__init__(message)
        self.reason_code = reason_code


@dataclass(frozen=True)
class _Denial:
    """One deny verdict: a closed-vocabulary `code` plus the human-readable `text`."""

    code: str
    text: str


class ToolQuotaEnforcer(Protocol):
    """Durable quota admission supplied by the composition root."""

    def admit(
        self,
        call: ToolCallEnvelope,
        *,
        per_run_limit: int,
        tenant_daily_limit: int,
    ) -> bool: ...


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        _plain_json(value),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _plain_json(value: Any) -> Any:
    """Detach immutable MappingProxy/tuple authority into JSON-native values."""

    if isinstance(value, Mapping):
        return {key: _plain_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain_json(item) for item in value]
    return value


@dataclass(frozen=True)
class ToolArgumentSchema:
    """Small, closed JSON-object schema; no plugin/schema engine is needed for current tools."""

    properties: Mapping[str, JsonTypeName] = field(default_factory=lambda: MappingProxyType({}))
    required: frozenset[str] = frozenset()

    def hash_for(self, tool_name: str) -> str:
        encoded = _canonical_json(
            {
                "tool": tool_name,
                "properties": dict(sorted(self.properties.items())),
                "required": sorted(self.required),
                "additionalProperties": False,
            }
        )
        return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


def _schema(
    properties: Mapping[str, JsonTypeName] | None = None,
    *,
    required: tuple[str, ...] = (),
) -> ToolArgumentSchema:
    return ToolArgumentSchema(
        properties=MappingProxyType(dict(properties or {})), required=frozenset(required)
    )


#: 사용자에게 닿는 마지막 답변 도구다. 실행당 도구 호출 한도(`max_tool_calls`)를 조회가 다 써도
#: 이 도구만 `RESERVED_ANSWER_CALLS`번까지 한도를 넘어 받는다. 한도 자체는 그대로다.
ANSWER_TOOLS = frozenset({"manager_answer"})
RESERVED_ANSWER_CALLS = 2

_EMPTY_SCHEMA = _schema()
_NOTIFY_SCHEMA = _schema(
    {"target_id": "string", "channel": "string", "message_type": "string"},
    required=("target_id", "channel", "message_type"),
)
_OKF_SEARCH_SCHEMA = _schema(
    {"query": "string", "type": "string", "tags": "array"}, required=("query",)
)
# PLAN_45 Phase 2.4 — 도너 `SearchPort`(Tavily) 접합. 외부로 **질의가 나가는** 도구라
# 서버가 스키마를 소유한다. 모델은 query·max_results만 채우고, 목적지·키·마스킹은
# 전부 서버 소유다(egress는 policy.provider_allowlist가 별도로 강제).
_WEB_SEARCH_SCHEMA = _schema({"query": "string", "max_results": "integer"}, required=("query",))
_MANUAL_CHECK_SCHEMA = _schema({"check_id": "string"}, required=("check_id",))
_GRANT_DRAFT_SCHEMA = _schema(
    {"grant_external_id": "string", "draft_fields": "object"},
    required=("grant_external_id", "draft_fields"),
)
_SCHEDULE_PROPOSAL_SCHEMA = _schema(
    {
        "availabilities": "array",
        "demands": "array",
        "profiles": "array",
        "peak_from_pos": "boolean",
        "store_rules_loaded": "boolean",
    },
    required=(
        "availabilities",
        "demands",
        "profiles",
        "peak_from_pos",
        "store_rules_loaded",
    ),
)
_SCHEDULE_CONFIRM_SCHEMA = _schema(
    {
        "preparation_ref": "string",
        "aggregate_payload_hash": "string",
    }
)
_VACANCY_INQUIRY_SCHEMA = _schema(
    {"preparation_ref": "string", "aggregate_payload_hash": "string"},
    required=("preparation_ref", "aggregate_payload_hash"),
)
_ATTENDANCE_NOTIFY_SCHEMA = _schema({"session_id": "string"}, required=("session_id",))
_LABOR_REVIEW_SCHEMA = _schema({"calculation_id": "string"}, required=("calculation_id",))
_SANDBOX_EXECUTE_SCHEMA = _schema(
    {"profile": "string", "argv": "array", "input_refs": "array"},
    required=("profile", "argv", "input_refs"),
)
# 도너 도구 (PLAN_46 Phase 7.4). 조회 5종은 **빈 스키마**다 — LangChain 시그니처의
# `store_id`는 모델 인자가 아니라 주입된 권위이고(`TenantScopeMiddleware._with_scope`가
# 무조건 덮어쓴다), `_RESERVED_AUTHORITY_ARGUMENTS`가 지키는 경계다. 스키마에 실으면
# "모델이 준 매장이 유효하다"고 선언하는 셈이 된다.
_DRAFT_SCHEMA = _schema({"title": "string", "body": "string"}, required=("title", "body"))
_EMIT_SIGNAL_SCHEMA = _schema(
    {
        "judgment_type": "string",
        "criterion_source": "string",
        "claim": "string",
        "evidence": "array",
        "impact_score": "number",
        "deadline": "string",
        "proposed_action": "string",
    },
    # `store_id`·`case_id`는 여기 없다 — ReviewGate가 채운다. 모델이 주는 값이 아니다.
    required=("judgment_type", "criterion_source", "claim", "evidence", "impact_score"),
)
#: 집행 도구의 인자. 🔒 `executor_seam.stage(action=…, detail=…)` 의 서명과 **같아야**
#: 한다 — 봉투가 `f"{action} — {detail}"` 로 승인 미리보기를 만들고, 그 문장이 점주가
#: 읽고 승인하는 유일한 내용이다. 여기 인자가 하나 더 생기면 그 값은 미리보기에
#: 실리지 않은 채 승인된다.
_AGENT_EXECUTE_SCHEMA = _schema(
    {"action": "string", "detail": "string"}, required=("action", "detail")
)
_MCP_SEARCH_CATALOG_SCHEMA = _schema({"query": "string"}, required=("query",))
_MCP_NOTIFY_CATALOG_SCHEMA = _schema(
    {"recipient_ref": "string", "message_ref": "string"},
    required=("recipient_ref", "message_ref"),
)

TOOL_SCHEMAS: Mapping[str, ToolArgumentSchema] = MappingProxyType(
    {
        "schema:okf_search": _OKF_SEARCH_SCHEMA,
        "schema:okf_view": _EMPTY_SCHEMA,
        "schema:state_query": _EMPTY_SCHEMA,
        "schema:manager_schedule_context": _schema({"business_date": "string"}),
        "schema:manager_margin_evidence": _schema({"business_date": "string"}),
        "schema:manager_margin_compute": _schema({"business_date": "string"}),
        "schema:manager_grant_context": _EMPTY_SCHEMA,
        "schema:manager_inventory_context": _schema(
            {
                "sku": "string",
                "after_sku": "string",
                "expected_state_ref": "string",
                "view": "string",
                "demand_id": "string",
                "after_demand_id": "string",
                "after_allocation_id": "string",
            }
        ),
        "schema:manager_answer": _schema(
            {"text": "string", "margin_claims": "array"}, required=("text",)
        ),
        "schema:manager_propose_intents": _schema(
            {"items": "array", "goal_title": "string"}, required=("items",)
        ),
        # 🔒 찾을 낱말만 모델 인자다. 매장과 권한은 실행 신원이 정한다.
        "schema:memory_query": _schema({"query": "string"}),
        # 🔒 질의만 모델 인자다. 매장·권한·문서 범위는 실행 신원이 정한다(P71-F053).
        "schema:manager_document_search": _schema({"query": "string"}, required=("query",)),
        # 🔒 모델 인자는 조회 종류, 대상 매장 id, 영업일뿐이다. 범위(테넌트, 매장, 역할)는 접수자의
        #    현재 멤버십으로 서버가 정한다(P71-Q87).
        "schema:manager_store_query": _schema(
            {"kind": "string", "store_ids": "array", "business_date": "string"},
            required=("kind",),
        ),
        "schema:manager_prepare_staff_contact": _schema(
            {
                "vacancy_id": "string",
                "recipient_ids": "array",
                "message": "string",
                "ends_at": "string",
                "starts_at": "string",
            },
            required=("vacancy_id", "recipient_ids", "message", "ends_at"),
        ),
        # 🔒 모델 인자는 행동, 효과, 범위, 점주 원문 인용뿐이다. 매장, 화자, 메시지, 권한은 서버가
        #    정한다(PLAN71 R1-A).
        "schema:manager_record_delegation": _schema(
            {
                "action": "string",
                "effect": "string",
                "scope": "string",
                "source_quote": "string",
            },
            required=("action", "effect", "scope", "source_quote"),
        ),
        "schema:manager_change_task_interaction": _schema(
            {"mode": "string", "source_quote": "string"}, required=("mode", "source_quote")
        ),
        # 🔒 PLAN_72: 업무, 초안·운영·제어 버전은 서버가 정한다. 모델 인자는 의도뿐이다.
        "schema:manager_workflow": _schema(
            {
                "action": "string",
                "source_quote": "string",
                "definition": "object",
                "operations": "array",
                "change_id": "string",
                "control_action": "string",
                "synthetic_inputs": "object",
                "business_date": "string",
            },
            required=("action",),
        ),
        # 🔒 모델 인자는 기능, 업무 요약, 완료 조건뿐이다. 매장, 점주, 부모 Case, 위임 근거는 서버가
        #    정한다(PLAN71 R2, RM-02).
        "schema:manager_open_task": _schema(
            {
                "feature_id": "string",
                "work_summary": "string",
                "completion_conditions": "array",
                "inventory_demand_id": "string",
            },
            required=("feature_id", "work_summary"),
        ),
        "schema:manager_apportion_received_stock": _schema(
            {"demand_id": "string", "source_receipt_id": "string", "quantity": "string"},
            required=("demand_id", "source_receipt_id", "quantity"),
        ),
        "schema:manager_reallocate_pending_stock": _schema(
            {
                "source_allocation_id": "string",
                "target_demand_id": "string",
                "expected_pending_quantity": "string",
                "transfer_quantity": "string",
            },
            required=("source_allocation_id", "target_demand_id", "expected_pending_quantity"),
        ),
        # 🔒 점주 도구: 모델 인자는 목표 선택, 점주 말의 인용, 지표, 관찰 기간뿐이다.
        #    매장, 점주, 권한, 실행 신원은 서버가 정한다(PLAN71 R2, DEC-R03).
        "schema:manager_set_goal_outcome": _schema(
            {
                "goal_id": "string",
                "statement_quote": "string",
                "metrics": "array",
                "window_start": "string",
                "window_end": "string",
                "expected_version": "integer",
            },
            required=("statement_quote", "metrics", "window_start", "window_end"),
        ),
        # 🔒 에이전트 도구: 측정 서술을 고치거나 보조 지표를 더할 뿐, 점주가 정한 지표와
        #    기준값은 못 바꾼다.
        "schema:manager_refine_goal_outcome": _schema(
            {
                "kind": "string",
                "reason": "string",
                "definition_updates": "array",
                "auxiliary_metrics": "array",
            },
            required=("kind", "reason"),
        ),
        # 🔒 계획 도구: 목표와 매장은 서버가 묶은 업무에서 정한다(PLAN71 R2, RT-01).
        "schema:manager_read_plan": _EMPTY_SCHEMA,
        "schema:manager_revise_plan": _schema(
            {"expected_revision": "integer", "add": "array", "cancel": "array"},
            required=("expected_revision",),
        ),
        # 🔒 모델 인자는 판단 지점, 사용처, 출처가 붙은 근거, 가정, 질문뿐이다. 근거는 서버가
        #    이번 run이 본 출처와 대조하고, 결과는 참고 자료이다(PLAN71 R2, DEC-11~18).
        "schema:manager_evaluate_decision": _schema(
            {
                "decision_point": "string",
                "use": "string",
                "facts": "array",
                "questions": "array",
                "assumptions": "array",
            },
            required=("decision_point", "use", "facts", "questions"),
        ),
        "schema:schedule_check": _schema({"due_at": "string"}, required=("due_at",)),
        "schema:record_result": _schema({"summary": "string"}, required=("summary",)),
        "schema:complete_case": _EMPTY_SCHEMA,
        "schema:ask_owner": _schema(
            {
                "question": "string",
                "conflicting_instructions": "boolean",
                "question_purpose": "string",
                "artifact_ref": "string",
                "expected_interaction_version": "integer",
            },
            required=("question",),
        ),
        "schema:handover": _schema({"reason_code": "string"}, required=("reason_code",)),
        "schema:memory_write": _schema(
            {"category": "string", "text": "string"}, required=("category", "text")
        ),
        "schema:memory_edit": _schema(
            {
                "memory_id": "string",
                "category": "string",
                "text": "string",
                "expected_version": "integer",
            },
            required=("memory_id", "category", "text", "expected_version"),
        ),
        "schema:memory_forget": _schema(
            {"memory_id": "string", "expected_version": "integer"},
            required=("memory_id", "expected_version"),
        ),
        "schema:session_search": _EMPTY_SCHEMA,
        "schema:grant_api_fetch": _EMPTY_SCHEMA,
        "schema:web_search": _WEB_SEARCH_SCHEMA,
        "schema:check_manual_submission": _MANUAL_CHECK_SCHEMA,
        "schema:schedule_validate": _EMPTY_SCHEMA,
        "schema:draft_grant_match": _GRANT_DRAFT_SCHEMA,
        "schema:schedule_draft_generate": _EMPTY_SCHEMA,
        "schema:propose_manual": _EMPTY_SCHEMA,
        "schema:propose_x": _EMPTY_SCHEMA,
        "schema:propose_schedule": _SCHEDULE_PROPOSAL_SCHEMA,
        "schema:schedule_confirm": _SCHEDULE_CONFIRM_SCHEMA,
        "schema:schedule_vacancy_inquire": _VACANCY_INQUIRY_SCHEMA,
        "schema:commit_grant": _EMPTY_SCHEMA,
        "schema:notify_in_app": _NOTIFY_SCHEMA,
        "schema:notify_send": _NOTIFY_SCHEMA,
        "schema:notify_attendance": _ATTENDANCE_NOTIFY_SCHEMA,
        "schema:review_labor_calculation": _LABOR_REVIEW_SCHEMA,
        "schema:notify_send_staff": _NOTIFY_SCHEMA,
        "schema:sandbox_execute": _SANDBOX_EXECUTE_SCHEMA,
        # 도너 도구 (PLAN_46 Phase 7.4).
        "schema:retrieve_store_profile": _EMPTY_SCHEMA,
        "schema:retrieve_criteria": _EMPTY_SCHEMA,
        "schema:retrieve_owner_operations": _EMPTY_SCHEMA,
        "schema:retrieve_case_history": _EMPTY_SCHEMA,
        "schema:retrieve_external_notice": _EMPTY_SCHEMA,
        "schema:draft": _DRAFT_SCHEMA,
        "schema:emit_signal": _EMIT_SIGNAL_SCHEMA,
        # 🔒 `store_id` 는 **여기 없다** — `TenantScopeMiddleware` 가 주입한다. 스키마에
        #    넣으면 모델이 채울 수 있는 값이 되고, 그 순간 매장 격리가 프롬프트 문제가
        #    된다(`tools/execute.py` 의 서명은 기본값 `""` 로 받아 덮어쓴다).
        "schema:agent_execute": _AGENT_EXECUTE_SCHEMA,
        # Catalog-only remote contracts. Production execution binds the reviewed MCP
        # manifest's exact schema; these entries are never included in the local
        # executable registry assembled by the composition root.
        "schema:mcp_search": _MCP_SEARCH_CATALOG_SCHEMA,
        "schema:mcp_notify": _MCP_NOTIFY_CATALOG_SCHEMA,
    }
)


def _tool_spec(
    name: str,
    category: Literal["context", "driver", "domain", "read", "propose", "commit", "notify"],
    risk: ActionRiskTier,
    *,
    effect: ExternalEffect,
    sanitizer: str = "sanitize:default",
    capabilities: tuple[str, ...] = (),
) -> ToolSpec:
    schema_ref = f"schema:{name}"
    schema = TOOL_SCHEMAS[schema_ref]
    return ToolSpec(
        name=name,
        category=category,
        action_risk_tier=risk,
        args_schema_ref=schema_ref,
        input_schema_hash=schema.hash_for(name),
        sanitizer_policy_ref=sanitizer,
        external_effect=effect,
        allowed_capabilities=capabilities,
        # Display-only schema for model context. Enforcement uses TOOL_SCHEMAS + pinned hash.
        arguments_schema=MappingProxyType(
            {
                "type": "object",
                "properties": {
                    key: {"type": ["integer", "null"] if value == "integer_or_null" else value}
                    for key, value in schema.properties.items()
                },
                "required": tuple(sorted(schema.required)),
                "additionalProperties": False,
            }
        ),
    )


# 외부 효과 등록부 (PLAN_70 A6, 4.0 결정). 도구마다 `effect`를 반드시 적는다.
# 분류 기준은 받는 사람이다.
# - NONE: 조회, 내부 초안 저장, 점주와 매장 관리자에게 가는 앱 안 알림(emit_signal,
#   notify_in_app, notify_attendance)이다.
# - PUBLISH, SEND: 직원이나 외부가 받는 게시와 연락이다. 자유 텍스트 집행 도구
#   (agent_execute, sandbox_execute)는 가장 넓은 값인 SEND로 등록한다.
# - SPEND: 돈이 드는 일이다. 지금은 이 값을 쓰는 도구가 없다.
# 효과가 있는 도구가 승인 없이 실행되지 않는다는 규칙은
# `test/harness/test_external_effect_registry.py`가 조립된 그래프에서 확인한다.
TOOL_SPECS: Mapping[str, ToolSpec] = MappingProxyType(
    {
        spec.name: spec
        for spec in (
            _tool_spec("okf_search", "context", ActionRiskTier.R1, effect=ExternalEffect.NONE),
            _tool_spec("okf_view", "context", ActionRiskTier.R1, effect=ExternalEffect.NONE),
            _tool_spec("state_query", "read", ActionRiskTier.R0, effect=ExternalEffect.NONE),
            _tool_spec(
                "manager_answer",
                "domain",
                ActionRiskTier.R1,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "manager_propose_intents",
                "domain",
                ActionRiskTier.R1,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "memory_query",
                "read",
                ActionRiskTier.R0,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            # Reads processed uploaded documents of the bound store and returns page-level
            # citations. Document text is untrusted data; the tool has no external effect.
            _tool_spec(
                "manager_document_search",
                "context",
                ActionRiskTier.R1,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            # Reads the question-panel store queries (store list, margin, ranking, menu cause,
            # open cases) inside the acting-for membership scope. Read only, no external effect.
            _tool_spec(
                "manager_store_query",
                "context",
                ActionRiskTier.R1,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            # Prepares one reviewed staff contact and stages its approval. The send is a separate
            # approved saga step, so this tool itself has no external effect (decision 3).
            # Records the owner's own clear standing instruction as a delegation policy version.
            # The write changes who may act, so it is offered only to owner and hq_admin
            # conversation runs and verifies the quote against the owner's message (R1-A).
            _tool_spec(
                "manager_record_delegation",
                "domain",
                ActionRiskTier.R1,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "manager_change_task_interaction",
                "domain",
                ActionRiskTier.R1,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            # Opens one agent-owned, read-only task inside the owner's current delegation. It writes
            # a witness and a child Case, never a human acceptance, so it has no external effect.
            _tool_spec(
                "manager_open_task",
                "domain",
                ActionRiskTier.R1,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            # Goal outcome criteria, plan revision and the dynamic Decision question each write only
            # the server's own records (criteria versions, plan revisions, decision call records).
            # None of them has an external effect or grants authority.
            *(
                _tool_spec(
                    name,
                    "domain",
                    ActionRiskTier.R1,
                    capabilities=("mgr01",),
                    effect=ExternalEffect.NONE,
                )
                for name in (
                    "manager_apportion_received_stock",
                    "manager_reallocate_pending_stock",
                    "manager_set_goal_outcome",
                    "manager_refine_goal_outcome",
                    "manager_read_plan",
                    "manager_revise_plan",
                    "manager_workflow",
                    "manager_evaluate_decision",
                )
            ),
            _tool_spec(
                "manager_prepare_staff_contact",
                "domain",
                ActionRiskTier.R1,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            *(
                _tool_spec(
                    name,
                    "domain",
                    ActionRiskTier.R1,
                    capabilities=("mgr01",),
                    effect=ExternalEffect.NONE,
                )
                for name in (
                    "schedule_check",
                    "record_result",
                    "complete_case",
                    "ask_owner",
                    "handover",
                )
            ),
            _tool_spec(
                "memory_write",
                "domain",
                ActionRiskTier.R1,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "memory_edit",
                "domain",
                ActionRiskTier.R1,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "memory_forget",
                "domain",
                ActionRiskTier.R1,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "manager_schedule_context",
                "read",
                ActionRiskTier.R0,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "manager_margin_evidence",
                "read",
                ActionRiskTier.R0,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "manager_grant_context",
                "read",
                ActionRiskTier.R0,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "manager_inventory_context",
                "read",
                ActionRiskTier.R0,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "manager_margin_compute",
                "domain",
                ActionRiskTier.R2,
                capabilities=("mgr01",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec("session_search", "read", ActionRiskTier.R1, effect=ExternalEffect.NONE),
            _tool_spec("grant_api_fetch", "driver", ActionRiskTier.R1, effect=ExternalEffect.NONE),
            _tool_spec("web_search", "driver", ActionRiskTier.R1, effect=ExternalEffect.NONE),
            _tool_spec(
                "check_manual_submission",
                "read",
                ActionRiskTier.R1,
                capabilities=("exe01",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "schedule_validate", "domain", ActionRiskTier.R2, effect=ExternalEffect.NONE
            ),
            _tool_spec(
                "draft_grant_match",
                "domain",
                ActionRiskTier.R2,
                capabilities=("mon03",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "schedule_draft_generate", "propose", ActionRiskTier.R2, effect=ExternalEffect.NONE
            ),
            _tool_spec("propose_manual", "propose", ActionRiskTier.R2, effect=ExternalEffect.NONE),
            _tool_spec("propose_x", "propose", ActionRiskTier.R2, effect=ExternalEffect.NONE),
            _tool_spec(
                "propose_schedule",
                "domain",
                ActionRiskTier.R2,
                capabilities=("peo01",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "schedule_confirm", "commit", ActionRiskTier.R3, effect=ExternalEffect.PUBLISH
            ),
            _tool_spec(
                "schedule_vacancy_inquire",
                "notify",
                ActionRiskTier.R3,
                capabilities=("peo01",),
                effect=ExternalEffect.SEND,
            ),
            _tool_spec("commit_grant", "commit", ActionRiskTier.R3, effect=ExternalEffect.SEND),
            _tool_spec(
                "notify_in_app",
                "notify",
                ActionRiskTier.R2,
                sanitizer="sanitize:notify",
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "notify_send",
                "notify",
                ActionRiskTier.R3,
                sanitizer="sanitize:notify",
                effect=ExternalEffect.SEND,
            ),
            _tool_spec(
                "notify_attendance",
                "notify",
                ActionRiskTier.R2,
                sanitizer="sanitize:notify",
                capabilities=("peo02",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "review_labor_calculation",
                "read",
                ActionRiskTier.R1,
                capabilities=("lab01",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "notify_send_staff",
                "notify",
                ActionRiskTier.R3,
                sanitizer="sanitize:notify",
                effect=ExternalEffect.SEND,
            ),
            _tool_spec("sandbox_execute", "commit", ActionRiskTier.R3, effect=ExternalEffect.SEND),
            _tool_spec(
                "mcp_search",
                "context",
                ActionRiskTier.R1,
                capabilities=("mon03",),
                effect=ExternalEffect.NONE,
            ),
            _tool_spec(
                "mcp_notify",
                "notify",
                ActionRiskTier.R2,
                sanitizer="sanitize:notify",
                capabilities=("mon03",),
                effect=ExternalEffect.SEND,
            ),
            # ── 도너 도구 (PLAN_46 Phase 7.4, 티어 = H-13 사람 판정) ──────────────
            # 등재의 효과: `seal_subagent`가 tier를 **볼 수 있게** 된다. 등재 전에는
            # spec이 없어 조용히 통과했고, "subagent 상한 R1"이 도너 도구에 대해
            # 아무 의미가 없었다.
            _tool_spec(
                "retrieve_store_profile", "read", ActionRiskTier.R0, effect=ExternalEffect.NONE
            ),
            _tool_spec("retrieve_criteria", "read", ActionRiskTier.R0, effect=ExternalEffect.NONE),
            _tool_spec(
                "retrieve_owner_operations", "read", ActionRiskTier.R0, effect=ExternalEffect.NONE
            ),
            _tool_spec(
                "retrieve_case_history", "read", ActionRiskTier.R0, effect=ExternalEffect.NONE
            ),
            _tool_spec(
                "retrieve_external_notice", "read", ActionRiskTier.R0, effect=ExternalEffect.NONE
            ),
            # 초안은 바깥으로 나가지 않는다 — 순수 계산이라 domain/R1.
            _tool_spec("draft", "domain", ActionRiskTier.R1, effect=ExternalEffect.NONE),
            # 🔒 R2다. ReviewGate가 이미 게이트하므로 **이중 승인은 걸지 않는다**(설계서 7B).
            # R2인 이유는 승인 때문이 아니라 위임 상한(R1) 때문이다 — 이 티어가
            # `EFFECT_BEARING_TOOLS` 이름 차단에 이어 두 번째 방어선이 된다.
            _tool_spec(
                "emit_signal",
                "notify",
                ActionRiskTier.R2,
                sanitizer="sanitize:notify",
                effect=ExternalEffect.NONE,
            ),
            # 🔴 **집행 도구** (PLAN_58 Phase 6.5, 2026-08-26). 이름은 `execute` 가 아니라
            #    `agent_execute` 다 — 승인 봉투(`executor_seam`)가 그 이름으로
            #    `target_kind`·`job_type` 을 이미 DB 에 쓰고 있고, 지난 행을 소급해
            #    고칠 수는 없다. `tools/execute.py::EXECUTE_TOOL` 이 정본이고
            #    `test/harness/test_execute_tool_name_is_one_name.py` 가 셋을 묶는다.
            #
            # 🔒 **R3 다.** 되돌리기 어려운 외부 집행이라서가 아니라 — 실제로는
            #    `ApprovalBoundExecutor` 가 효과를 막고 승인 행만 만든다 — **위임 상한**
            #    때문이다. 등재 전에는 `spec is None` 가지로 빠져 tier 검사가 통째로
            #    건너뛰어졌고(`subagent_authority._assert_tool_is_delegable`),
            #    방어선이 이름 차단 **하나뿐**이었다. 이제 둘이다.
            #
            # 🔒 sanitizer 는 `notify` 다. `action`·`detail` 은 승인 화면과 직원 알림으로
            #    **그대로 나가는 문장**이라, 기본 sanitizer 로는 그 표면에 실릴 수 없는
            #    것이 섞여도 걸러지지 않는다.
            _tool_spec(
                "agent_execute",
                "commit",
                ActionRiskTier.R3,
                sanitizer="sanitize:notify",
                capabilities=("exe01",),
                effect=ExternalEffect.SEND,
            ),
        )
    }
)


@dataclass(frozen=True)
class StaticToolRegistry:
    """Canonical server registry; tenant policy may only intersect with these entries."""

    specs: Mapping[str, ToolSpec] = field(default_factory=lambda: TOOL_SPECS)

    def resolve(self, tool_name: str, capability: str) -> ToolSpec | None:
        spec = self.specs.get(tool_name)
        if spec is None:
            return None
        if capability:
            try:
                definition = require_capability(capability)
            except InvalidValue:
                return None
            if tool_name not in definition.tool_names:
                return None
            if risk_tier_exceeds(spec.action_risk_tier, definition.max_risk_tier):
                return None
        if capability and spec.allowed_capabilities and capability not in spec.allowed_capabilities:
            return None
        return spec

    def bind_executables(self, tool_names: Iterable[str]) -> StaticToolRegistry:
        """Return an expose-only-what-can-run registry and reject binding drift."""

        names = frozenset(tool_names)
        unknown = sorted(names.difference(self.specs))
        if unknown:
            raise ValueError(
                "executable tools are absent from the canonical registry: " + ",".join(unknown)
            )
        return StaticToolRegistry(
            MappingProxyType({name: self.specs[name] for name in sorted(names)})
        )


def _default_sanitizer(arguments: Mapping[str, Any]) -> Mapping[str, Any]:
    return dict(arguments)


def _notify_sanitizer(arguments: Mapping[str, Any]) -> Mapping[str, Any]:
    return {
        key: value.strip() if isinstance(value, str) else value for key, value in arguments.items()
    }


SANITIZERS: Mapping[str, Sanitizer] = MappingProxyType(
    {"sanitize:default": _default_sanitizer, "sanitize:notify": _notify_sanitizer}
)


@dataclass
class StaticToolPolicyGateway:
    """Fail-closed gateway with server binding, strict arguments, quota, receipt and audit."""

    registry: ToolRegistryPort = field(default_factory=StaticToolRegistry)
    schemas: Mapping[str, ToolArgumentSchema] = field(default_factory=lambda: TOOL_SCHEMAS)
    sanitizers: Mapping[str, Sanitizer] = field(default_factory=lambda: SANITIZERS)
    quota: ToolQuotaEnforcer | None = None
    audit_sink: AuditSink | None = None
    receipt_key: bytes = field(default_factory=lambda: secrets.token_bytes(32), repr=False)
    audit: list[Mapping[str, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if len(self.receipt_key) < 32:
            raise ValueError("tool authorization receipt key must be at least 32 bytes")

    def authorize(self, call: ToolCallEnvelope, policy: PolicySnapshot) -> ToolDecision:
        return self.prepare(call, policy).decision

    def prepare(self, call: ToolCallEnvelope, policy: PolicySnapshot) -> PreparedToolCall:
        """Validate and freeze the exact canonical bytes a sync handler may receive."""

        denial = self._binding_error(call, policy)
        if denial is not None:
            return self._denied_prepared(call, denial)

        spec = self.registry.resolve(call.tool_name, "")
        assert spec is not None  # checked by _binding_error
        try:
            arguments, canonical_bytes = self._sanitize_and_validate(call, spec)
        except (TypeError, ValueError, KeyError) as exc:
            return self._denied_prepared(
                call, _Denial("arguments_rejected", f"schema/sanitizer rejected arguments: {exc}")
            )

        quota_denial = self._quota_error(call, policy)
        if quota_denial is not None:
            return self._denied_prepared(call, quota_denial)

        kind = self._decide_kind(spec.category, call.action_risk_tier)
        if kind == "DENY":
            return self._denied_prepared(
                call, _Denial("unsupported_category", "unsupported canonical category")
            )
        payload_hash = hashlib.sha256(canonical_bytes).hexdigest()
        preview_ref = (
            f"payload:sha256:{payload_hash}"
            if kind in {"STAGE_AND_INTERRUPT", "ENQUEUE_OUTBOX_AFTER_APPROVAL"}
            else None
        )
        frozen_arguments = _deep_freeze(json.loads(canonical_bytes))
        canonical_call = replace(
            call,
            arguments=frozen_arguments,
            input_payload_ref=f"sha256:{payload_hash}",
        )
        receipt = self._make_receipt(canonical_call, kind, payload_hash)
        decision = ToolDecision(
            kind=kind,
            reason=f"{spec.category}/{call.action_risk_tier.value} authorized",
            preview_ref=preview_ref,
            required_approval_role=(
                "store_mgr" if call.tool_name in _STORE_MANAGER_APPROVAL_TOOLS else "tenant"
            )
            if kind in {"STAGE_AND_INTERRUPT", "ENQUEUE_OUTBOX_AFTER_APPROVAL"}
            else None,
            audit_ref=receipt,
            rate_limit_key=f"{call.identity.tenant_id}:{call.tool_name}",
            sanitizer_policy_ref=spec.sanitizer_policy_ref,
            output_schema_hash=spec.input_schema_hash,
        )
        try:
            self._emit(canonical_call, "authorize", decision=kind, payload_hash=payload_hash)
        except Exception as exc:  # audit is authority; exporter-style best effort is forbidden here
            return self._denied_prepared(
                call,
                _Denial("audit_unavailable", f"audit sink unavailable: {type(exc).__name__}"),
            )
        return PreparedToolCall(
            call=canonical_call,
            decision=decision,
            arguments=frozen_arguments,
            canonical_bytes=canonical_bytes,
            payload_hash=payload_hash,
        )

    def record_result(
        self,
        call: ToolCallEnvelope,
        decision: ToolDecision,
        result: ToolResult,
    ) -> None:
        """Persist a result using only the self-contained signed authorization receipt."""

        if result.tool_call_id != call.tool_call_id:
            raise ToolPolicyViolation("result tool_call_id does not match authorization")
        payload_hash = self._verify_receipt(call, decision)
        self._emit(
            call,
            "record_result",
            decision=decision.kind,
            payload_hash=payload_hash,
            success=str(result.success),
            result_ref=result.payload_ref or "",
            error_digest=(
                hashlib.sha256(result.error.encode("utf-8")).hexdigest() if result.error else ""
            ),
        )

    def verify_authorization(
        self,
        call: ToolCallEnvelope,
        decision: ToolDecision,
        policy: PolicySnapshot,
    ) -> None:
        """Verify a persisted authorization without admitting quota or emitting audit.

        Async transports call this immediately before an external effect.  Admission
        already happened in the graph, so repeating ``prepare`` would double-charge
        quota and mint a different receipt instead of verifying the frozen one.
        """

        denial = self._binding_error(call, policy)
        if denial is not None:
            raise ToolPolicyViolation(denial.text, reason_code=denial.code)
        spec = self.registry.resolve(call.tool_name, "")
        assert spec is not None  # checked by _binding_error
        expected_kind = self._decide_kind(spec.category, spec.action_risk_tier)
        if decision.kind != expected_kind:
            raise ToolPolicyViolation("authorization decision no longer matches tool policy")
        # Every execution kind carries the same signed authority receipt.  Verify it
        # before any transport is allowed to perform an external effect; preview-only
        # verification would otherwise leave EXECUTE_SYNC receipts unauthenticated.
        payload_hash = self._verify_receipt(call, decision)
        expected_preview = (
            f"payload:sha256:{payload_hash}"
            if expected_kind in {"STAGE_AND_INTERRUPT", "ENQUEUE_OUTBOX_AFTER_APPROVAL"}
            else None
        )
        if decision.preview_ref != expected_preview:
            raise ToolPolicyViolation("authorization preview does not bind the tool payload")
        expected_role = (
            ("store_mgr" if call.tool_name in _STORE_MANAGER_APPROVAL_TOOLS else "tenant")
            if expected_preview is not None
            else None
        )
        if decision.required_approval_role != expected_role:
            raise ToolPolicyViolation("authorization approval role no longer matches tool policy")
        if (
            decision.sanitizer_policy_ref != spec.sanitizer_policy_ref
            or decision.output_schema_hash != spec.input_schema_hash
        ):
            raise ToolPolicyViolation("authorization schema or sanitizer binding changed")

    def _binding_error(self, call: ToolCallEnvelope, policy: PolicySnapshot) -> _Denial | None:
        identity = call.identity
        required = {
            "tool_call_id": call.tool_call_id,
            "tool_name": call.tool_name,
            "args_schema_ref": call.args_schema_ref,
            "tenant_id": identity.tenant_id,
            "actor_id": identity.actor_id,
            "actor_role": identity.actor_role,
            "run_id": identity.run_id,
            "policy_version": call.policy_version,
            "snapshot_hash": policy.snapshot_hash,
            "tool_policy_version": policy.tool_policy_version,
        }
        missing = sorted(key for key, value in required.items() if not value)
        if missing:
            return _Denial("missing_authority", f"missing authority fields: {','.join(missing)}")
        if identity.tenant_id != policy.tenant_id:
            return _Denial("tenant_mismatch", "tool identity tenant does not match policy tenant")
        # 🔒 **deny-wins, 그리고 맨 앞이다** (PLAN_54 C3 Phase 2). 점주가 "절대 금지" 로
        #    적은 도구는 허용목록·스키마·티어를 따지기 전에 막힌다. 뒤에 두면 인자가
        #    멀쩡한 금지 호출이 검사만 통과해 실행 판정까지 가고, 그 사이 구간이
        #    "막혔다" 와 "닿지 못했다" 를 구별하지 못하게 만든다.
        # ⚠️ 신원·테넌트 정합성보다는 뒤다. 어느 테넌트의 정책인지 모르는 채로 그 테넌트의
        #    금지 목록을 적용하는 것은 판정이 아니라 추측이다.
        if call.tool_name in policy.forbidden_actions:
            return _Denial(
                "forbidden_by_delegation",
                f"tool {call.tool_name} is forbidden by the tenant delegation policy",
            )
        if not (call.policy_version == identity.policy_version == policy.policy_version):
            return _Denial("version_binding_mismatch", "tool policy version binding mismatch")
        if identity.tool_registry_version != policy.tool_registry_version:
            return _Denial("version_binding_mismatch", "tool registry version binding mismatch")
        if identity.model_policy_version != policy.model_policy_version:
            return _Denial("version_binding_mismatch", "model policy version binding mismatch")
        spec = self.registry.resolve(call.tool_name, "")
        if spec is None:
            return _Denial(
                "tool_unregistered", f"tool {call.tool_name} has no registered category/spec"
            )
        configured_tier = policy.allowed_tools.get(call.tool_name)
        if configured_tier is None:
            return _Denial("tool_not_allowlisted", f"tool {call.tool_name} not in tenant allowlist")
        if configured_tier != spec.action_risk_tier.value:
            return _Denial(
                "risk_binding_mismatch", "tenant policy risk does not match canonical ToolSpec"
            )
        if call.action_risk_tier.value != configured_tier:
            return _Denial("risk_binding_mismatch", "envelope risk does not match tenant policy")
        if call.action_risk_tier != spec.action_risk_tier:
            return _Denial(
                "risk_binding_mismatch", "envelope risk does not match canonical ToolSpec"
            )
        if call.category != spec.category:
            return _Denial("category_mismatch", "tool category mismatch with canonical ToolSpec")
        if spec.action_risk_tier in _HIGH_RISK and call.category in _SYNC_CATEGORIES:
            return _Denial(
                "high_risk_sync_category", "high-risk tool cannot use a synchronous category"
            )
        if spec.action_risk_tier in _GRAPH_PINNED_TIERS and not identity.pin.is_graph_pinned:
            # 🔒 여기서 티어를 spec에서 읽는다 — envelope이 아니다. 위에서 둘의 일치를
            #    이미 확인했지만, 권위의 출처는 언제나 서버 레지스트리다.
            return _Denial(
                "graph_pin_required", f"{spec.action_risk_tier.value} tool requires a graph pin"
            )
        if call.args_schema_ref != spec.args_schema_ref:
            return _Denial(
                "schema_binding_mismatch", "envelope schema ref does not match canonical ToolSpec"
            )
        if call.input_schema_hash != spec.input_schema_hash:
            return _Denial(
                "schema_binding_mismatch",
                "envelope schema hash does not match canonical ToolSpec",
            )
        if _RESERVED_AUTHORITY_ARGUMENTS.intersection(call.arguments):
            return _Denial(
                "reserved_authority_arguments", "tool arguments contain reserved authority fields"
            )
        if call.category == "commit" and not call.idempotency_key:
            return _Denial("idempotency_required", "commit requires idempotency_key")
        return None

    def _sanitize_and_validate(
        self, call: ToolCallEnvelope, spec: ToolSpec
    ) -> tuple[Mapping[str, Any], bytes]:
        schema = self.schemas.get(spec.args_schema_ref)
        if schema is None or schema.hash_for(spec.name) != spec.input_schema_hash:
            raise ValueError("server schema unavailable or hash drifted")
        self._validate_arguments(call.arguments, schema)
        sanitizer = self.sanitizers.get(spec.sanitizer_policy_ref)
        if sanitizer is None:
            raise ValueError("sanitizer policy unavailable")
        try:
            sanitized = sanitizer(call.arguments)
        except Exception as exc:
            raise ValueError(f"sanitizer failed: {type(exc).__name__}") from exc
        self._validate_arguments(sanitized, schema)
        canonical = _canonical_json(sanitized)
        if len(canonical) > _MAX_ARGUMENT_BYTES:
            raise ValueError(f"canonical arguments exceed {_MAX_ARGUMENT_BYTES} bytes")
        return sanitized, canonical

    @staticmethod
    def _validate_arguments(arguments: Mapping[str, Any], schema: ToolArgumentSchema) -> None:
        if not isinstance(arguments, Mapping) or any(not isinstance(k, str) for k in arguments):
            raise TypeError("arguments must be a JSON object with string keys")
        _assert_json_value(arguments)
        extra = set(arguments).difference(schema.properties)
        if extra:
            raise ValueError(f"additional properties are forbidden: {','.join(sorted(extra))}")
        missing = schema.required.difference(arguments)
        if missing:
            raise ValueError(f"required properties missing: {','.join(sorted(missing))}")
        for key, value in arguments.items():
            if not _json_type_matches(value, schema.properties[key]):
                raise TypeError(f"{key} must be {schema.properties[key]}")
        _canonical_json(arguments)  # rejects non-JSON values and NaN/Infinity

    def _quota_error(self, call: ToolCallEnvelope, policy: PolicySnapshot) -> _Denial | None:
        per_run = policy.autonomy_limits.get("max_tool_calls", 0)
        daily = policy.autonomy_limits.get("max_tool_calls_per_day", 0)
        if per_run < 0 or daily < 0:
            return _Denial("quota_invalid", "invalid negative tool quota")
        if per_run == 0 and daily == 0:
            return None
        if self.quota is None:
            return _Denial("quota_unavailable", "durable quota enforcer unavailable")
        if per_run > 0 and call.tool_name in ANSWER_TOOLS:
            # 조회가 한도를 다 써도 사용자에게 닿는 마지막 답변은 작은 몫을 따로 받는다.
            per_run += RESERVED_ANSWER_CALLS
        try:
            admitted = self.quota.admit(call, per_run_limit=per_run, tenant_daily_limit=daily)
        except Exception as exc:
            return _Denial(
                "quota_admission_failed", f"quota admission failed: {type(exc).__name__}"
            )
        return None if admitted else _Denial("tool_quota_exceeded", "tool quota exceeded")

    def _make_receipt(self, call: ToolCallEnvelope, kind: str, payload_hash: str) -> str:
        payload = _canonical_json(self._receipt_fields(call, kind, payload_hash))
        encoded = base64.urlsafe_b64encode(payload).rstrip(b"=")
        signature = hmac.new(self.receipt_key, encoded, hashlib.sha256).hexdigest()
        return f"tool-auth:v1:{encoded.decode('ascii')}.{signature}"

    def _verify_receipt(self, call: ToolCallEnvelope, decision: ToolDecision) -> str:
        receipt = decision.audit_ref or ""
        if not receipt.startswith("tool-auth:v1:"):
            raise ToolPolicyViolation("authorization receipt missing")
        try:
            encoded_text, signature = receipt.removeprefix("tool-auth:v1:").rsplit(".", 1)
            encoded = encoded_text.encode("ascii")
            expected_signature = hmac.new(self.receipt_key, encoded, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected_signature):
                raise ToolPolicyViolation("authorization receipt signature mismatch")
            padded = encoded + b"=" * (-len(encoded) % 4)
            fields = json.loads(base64.urlsafe_b64decode(padded))
        except ToolPolicyViolation:
            raise
        except Exception as exc:
            raise ToolPolicyViolation("authorization receipt is malformed") from exc

        spec = self.registry.resolve(call.tool_name, "")
        if spec is None:
            raise ToolPolicyViolation("authorization receipt references unknown tool")
        try:
            _, canonical = self._sanitize_and_validate(call, spec)
        except (TypeError, ValueError, KeyError) as exc:
            raise ToolPolicyViolation("authorization receipt payload no longer validates") from exc
        payload_hash = hashlib.sha256(canonical).hexdigest()
        expected_fields = self._receipt_fields(call, decision.kind, payload_hash)
        if fields != expected_fields:
            raise ToolPolicyViolation("authorization receipt does not bind this call")
        return payload_hash

    @staticmethod
    def _receipt_fields(call: ToolCallEnvelope, kind: str, payload_hash: str) -> dict[str, str]:
        identity = call.identity
        return {
            "tenant_id": identity.tenant_id,
            "store_id": identity.store_id or "",
            "actor_id": identity.actor_id,
            "actor_role": identity.actor_role,
            "run_id": identity.run_id,
            "tool_call_id": call.tool_call_id,
            "tool_name": call.tool_name,
            "category": call.category,
            "risk_tier": call.action_risk_tier.value,
            "policy_version": call.policy_version,
            "tool_registry_version": identity.tool_registry_version,
            "decision": kind,
            "payload_hash": payload_hash,
        }

    @staticmethod
    def _decide_kind(category: str, tier: ActionRiskTier) -> DecisionKind:
        if category in _SYNC_CATEGORIES:
            return "EXECUTE_SYNC"
        if category == "propose":
            return "STAGE_AND_INTERRUPT"
        if category == "commit":
            return "ENQUEUE_OUTBOX_AFTER_APPROVAL"
        if category == "notify":
            return "ENQUEUE_OUTBOX_AFTER_APPROVAL" if tier in _HIGH_RISK else "EXECUTE_SYNC"
        return "DENY"

    def _denied_prepared(self, call: ToolCallEnvelope, denial: _Denial) -> PreparedToolCall:
        decision = self._deny(call, denial)
        return PreparedToolCall(
            call=call,
            decision=decision,
            arguments=MappingProxyType({}),
            canonical_bytes=b"{}",
            payload_hash=hashlib.sha256(b"{}").hexdigest(),
        )

    def _deny(self, call: ToolCallEnvelope, denial: _Denial) -> ToolDecision:
        try:
            self._emit(call, "deny", decision="DENY", reason=denial.text, reason_code=denial.code)
        except Exception:
            # No execution follows a denial; local immutable evidence remains in self.audit.
            pass
        return ToolDecision(
            kind="DENY",
            reason=denial.text,
            audit_ref=f"audit:{call.tool_call_id}",
            reason_code=denial.code,
        )

    def _emit(self, call: ToolCallEnvelope, event: str, **details: str) -> Mapping[str, str]:
        identity = call.identity
        payload = MappingProxyType(
            {
                "event": event,
                "tenant_id": identity.tenant_id,
                "store_id": identity.store_id or "",
                "actor_id": identity.actor_id,
                "actor_role": identity.actor_role,
                "run_id": identity.run_id,
                "trace_id": identity.trace_id,
                "tool_call_id": call.tool_call_id,
                "tool_name": call.tool_name,
                "category": call.category,
                "risk_tier": call.action_risk_tier.value,
                "policy_version": call.policy_version,
                "tool_registry_version": identity.tool_registry_version,
                "audit_event_id": (
                    f"tool:{identity.tenant_id}:{identity.run_id}:{call.tool_call_id}:{event}"
                ),
                **details,
            }
        )
        self.audit.append(payload)
        if self.audit_sink is not None:
            self.audit_sink.record(payload)
        return payload


@dataclass(frozen=True)
class PolicyBoundExecutor:
    """One sync boundary: prepare canonical bytes, execute once, record exactly one result."""

    gateway: StaticToolPolicyGateway

    def execute(
        self,
        call: ToolCallEnvelope,
        policy: PolicySnapshot,
        handler: Callable[[Mapping[str, Any]], ToolResult],
    ) -> ToolResult:
        prepared = self.gateway.prepare(call, policy)
        if prepared.decision.kind != "EXECUTE_SYNC":
            raise ToolPolicyViolation(
                prepared.decision.reason,
                reason_code=prepared.decision.reason_code or DEFAULT_DENY_CODE,
            )
        try:
            result = handler(prepared.arguments)
            if (
                not isinstance(result, ToolResult)
                or result.tool_call_id != prepared.call.tool_call_id
            ):
                raise ToolPolicyViolation("handler returned an unbound ToolResult")
        except Exception as exc:
            failure = ToolResult(
                tool_call_id=call.tool_call_id,
                success=False,
                error=f"{type(exc).__name__}: {exc}"[:500],
            )
            try:
                self.gateway.record_result(prepared.call, prepared.decision, failure)
            except Exception as audit_exc:
                exc.add_note(f"tool result audit failed: {type(audit_exc).__name__}")
            raise
        self.gateway.record_result(prepared.call, prepared.decision, result)
        return result


def _json_type_matches(value: Any, expected: JsonTypeName) -> bool:
    if expected == "integer_or_null":
        return value is None or (isinstance(value, int) and not isinstance(value, bool))
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and (not isinstance(value, float) or math.isfinite(value))
        )
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "object":
        return isinstance(value, Mapping)
    if expected == "array":
        return isinstance(value, (list, tuple))
    return False


def _assert_json_value(value: Any, depth: int = 0) -> None:
    if depth > _MAX_JSON_DEPTH:
        raise ValueError(f"JSON nesting exceeds {_MAX_JSON_DEPTH}")
    if value is None or isinstance(value, (str, bool)):
        return
    if isinstance(value, int):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("JSON numbers must be finite")
        return
    if isinstance(value, Mapping):
        if any(not isinstance(key, str) for key in value):
            raise TypeError("JSON object keys must be strings")
        for item in value.values():
            _assert_json_value(item, depth + 1)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _assert_json_value(item, depth + 1)
        return
    raise TypeError(f"value of type {type(value).__name__} is not JSON")


def _deep_freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: _deep_freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_deep_freeze(item) for item in value)
    return value
