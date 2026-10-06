"""Server-owned capability metadata shared by API, runtime and readiness.

The catalog describes what this deployment knows how to compose.  Executable
versions and traffic routing remain owned by RuntimeArtifactManifest/model_versions.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from types import MappingProxyType
from typing import Literal

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier, RuntimeControlKnobs
from src.domain.services.manager_workload_catalog import MANAGER_TOOL_NAMES
from src.domain.value_objects.model import ModelDataClass, ModelPurpose

DecisionMode = Literal[
    "deterministic",
    "outer_graph",
    "typed_model",
    "bounded_inner_agent",
    "async_deep_agent",
]

_SLUG = re.compile(r"^[a-z][a-z0-9]{2,31}$")
_FEATURE = re.compile(r"^F(?:0[1-9]|10)$")
_ARTIFACT_KINDS = frozenset(
    {
        "graph",
        "prompt",
        "agent",
        "model",
        "tool_registry",
        "model_policy",
        "policy",
        "okf",
        "ruleset",
    }
)


@dataclass(frozen=True)
class CapabilityDefinition:
    capability_id: str
    feature_ids: tuple[str, ...]
    purpose: ModelPurpose
    default_data_class: ModelDataClass
    sensor_key: str
    decision_modes: tuple[DecisionMode, ...]
    tool_names: tuple[str, ...]
    required_artifact_kinds: tuple[str, ...]
    default_runtime_controls: RuntimeControlKnobs
    max_risk_tier: ActionRiskTier
    async_job_kind: str | None
    projector_key: str
    readiness_requirements: tuple[str, ...]

    def __post_init__(self) -> None:
        if not _SLUG.fullmatch(self.capability_id):
            raise InvalidValue("capability_id must be a canonical lowercase slug")
        if not self.feature_ids or any(not _FEATURE.fullmatch(item) for item in self.feature_ids):
            raise InvalidValue("feature_ids must contain canonical F01..F10 identifiers")
        for values, label in (
            (self.feature_ids, "feature_ids"),
            (self.decision_modes, "decision_modes"),
            (self.tool_names, "tool_names"),
            (self.required_artifact_kinds, "required_artifact_kinds"),
            (self.readiness_requirements, "readiness_requirements"),
        ):
            if len(values) != len(set(values)):
                raise InvalidValue(f"{label} must be unique")
        if not self.sensor_key or not self.projector_key:
            raise InvalidValue("sensor_key and projector_key are required")
        if any(kind not in _ARTIFACT_KINDS for kind in self.required_artifact_kinds):
            raise InvalidValue("unknown required artifact kind")
        if self.async_job_kind is not None and "async_deep_agent" not in self.decision_modes:
            raise InvalidValue("async_job_kind requires async_deep_agent decision mode")
        if "outer_graph" in self.decision_modes and not self.required_artifact_kinds:
            raise InvalidValue("outer_graph capability requires deployment artifacts")
        required = set(self.required_artifact_kinds)
        if "outer_graph" in self.decision_modes and "graph" not in required:
            raise InvalidValue("outer_graph capability requires a graph artifact")
        if "typed_model" in self.decision_modes and not {
            "prompt",
            "model",
            "model_policy",
        }.issubset(required):
            raise InvalidValue("typed_model capability requires prompt/model/policy artifacts")
        if "deterministic" in self.decision_modes and "ruleset" not in required:
            raise InvalidValue("deterministic capability requires a ruleset artifact")

    @property
    def agent_run_enabled(self) -> bool:
        return "outer_graph" in self.decision_modes


_DEFAULT_CONTROLS = RuntimeControlKnobs()


def _definition(
    capability_id: str,
    feature_ids: tuple[str, ...],
    purpose: ModelPurpose,
    default_data_class: ModelDataClass,
    *,
    decision_modes: tuple[DecisionMode, ...],
    tool_names: tuple[str, ...],
    max_risk_tier: ActionRiskTier,
    async_job_kind: str | None = None,
    required_artifact_kinds: tuple[str, ...] = (
        "graph",
        "prompt",
        "agent",
        "model",
        "tool_registry",
        "model_policy",
        "policy",
        "ruleset",
    ),
    readiness_requirements: tuple[str, ...] = ("runtime_artifact", "active_sensor"),
) -> CapabilityDefinition:
    return CapabilityDefinition(
        capability_id=capability_id,
        feature_ids=feature_ids,
        purpose=purpose,
        default_data_class=default_data_class,
        sensor_key=capability_id,
        decision_modes=decision_modes,
        tool_names=tool_names,
        required_artifact_kinds=required_artifact_kinds,
        default_runtime_controls=replace(
            _DEFAULT_CONTROLS,
            max_action_risk_tier=max_risk_tier,
        ),
        max_risk_tier=max_risk_tier,
        async_job_kind=async_job_kind,
        projector_key=capability_id,
        readiness_requirements=readiness_requirements,
    )


_DEFINITIONS = (
    # The actual source/typed candidate contracts exist. Outer run admission is
    # still closed until canonical message producer/selector/consumer are wired.
    _definition(
        "mgr01",
        ("F03", "F05", "F06"),
        "manager_intake",
        "confidential",
        decision_modes=("typed_model", "bounded_inner_agent"),
        tool_names=MANAGER_TOOL_NAMES,
        max_risk_tier=ActionRiskTier.R2,
        readiness_requirements=("runtime_artifact", "manager_sources", "manager_consumer"),
    ),
    _definition(
        "mon03",
        ("F06",),
        "grant_match",
        "internal",
        decision_modes=("outer_graph", "typed_model", "bounded_inner_agent", "async_deep_agent"),
        tool_names=(
            "grant_api_fetch",
            "draft_grant_match",
            "okf_search",
            "okf_view",
            "state_query",
            "mcp_search",
            "mcp_notify",
            "sandbox_execute",
            # Compatibility seam for the isolated graph harness. Production's
            # executable registry deliberately does not bind this generic tool.
            "propose_x",
        ),
        max_risk_tier=ActionRiskTier.R3,
        async_job_kind="mon03_dossier",
        required_artifact_kinds=(
            "graph",
            "prompt",
            "agent",
            "model",
            "tool_registry",
            "model_policy",
            "policy",
            "okf",
            "ruleset",
        ),
        readiness_requirements=("runtime_artifact", "active_sensor", "mon03_dossier_manifest"),
    ),
    _definition(
        "exe01",
        ("F02",),
        "manual_check",
        "internal",
        # 🔴 **`bounded_inner_agent` 를 더했다** (PLAN_58 Phase 6, 2026-08-26).
        #
        #    지시문을 매핑하면 이 capability 의 run 은 도너 deep agent 그래프로 조립된다
        #    — 즉 **자유 텍스트 ReAct** 다. 그런데 카탈로그는 `outer_graph`·`typed_model`
        #    만 선언하고 있었다. 실 run 이 이미 ReAct 로 돌았으므로(실측: 모델 6턴 →
        #    `agent_execute` 호출 → HITL 인터럽트), 카탈로그가 **사실과 달랐다.**
        #
        # 🔒 `async_deep_agent` 는 더하지 않는다 — 그것은 MON-03 의 비동기 조사 lifecycle
        #    이고(`async_job_kind` 가 그것을 요구한다), 점검 판정은 tick 안에서 끝난다.
        decision_modes=("outer_graph", "typed_model", "bounded_inner_agent"),
        tool_names=(
            "state_query",
            "check_manual_submission",
            "propose_manual",
            "notify_in_app",
            # ✅ **집행 도구** (PLAN_58 Phase 6.6, 2026-08-26).
            #
            # 🔴 2026-08-24 에 `"execute"` 를 여기 넣었다가 되돌렸다. 그 이름이
            #    `TOOL_SPECS` 에 없어서 카탈로그가 **실재하지 않는 도구를 선언한** 상태가
            #    됐기 때문이다. 이번에는 등재된 이름(`agent_execute`)을 쓴다 —
            #    `test_execute_tool_name_is_one_name.py` 가 도구 상수·봉투·등록부 셋을 묶고,
            #    `test_approval_queue_producer.py` 가 선언 ⟺ 집행 집합을 **양방향**으로 건다.
            "agent_execute",
        ),
        # 🔒 **R2 → R3.** 집행 도구가 R3 라 상한을 올려야 카탈로그가 그 도구를 쥘 수 있다.
        #    ⚠️ 상한을 올리는 것은 권위를 넓히는 일이므로, 넓어진 만큼을 다른 곳이 좁힌다:
        #    · 효과는 `ApprovalBoundExecutor` 가 막는다 — `agent_execute` 는 승인 행만 만든다
        #    · 위임은 `EFFECT_BEARING_TOOLS` + subagent R1 상한이 막는다
        #    · 이 capability 가 쥔 다른 도구는 전부 R0~R2 라 상한이 실제로 푸는 것은
        #      `agent_execute` 하나다(`test_capability_catalog_parity` 가 대조한다)
        max_risk_tier=ActionRiskTier.R3,
    ),
    _definition(
        "peo01",
        ("F03",),
        "schedule_explain",
        "confidential",
        decision_modes=("outer_graph", "typed_model"),
        tool_names=(
            "state_query",
            "okf_search",
            "okf_view",
            "schedule_validate",
            "propose_schedule",
            "schedule_confirm",
            "schedule_vacancy_inquire",
            # 🔴 `execute` 를 **의도적으로 넣지 않는다**. F03 확정 집행은 결정론 경로가
            #    소유한다(`PostgresSchedulePreparedDecisionResolver`, 2026-08-24 배선).
            #    판단이 preparation 에 얼려 `aggregate_payload_hash` 로 결속돼 있어서
            #    자유 텍스트 ReAct 가 다시 판단하면 갈라진다 — 그 어긋남은 점주가 승인을
            #    누른 뒤에야 드러난다. `test_prepared_decision_consumer.py` 가 지킨다.
        ),
        max_risk_tier=ActionRiskTier.R3,
    ),
    _definition(
        "peo02",
        ("F02", "F03", "F04"),
        "schedule_explain",
        "confidential",
        decision_modes=("outer_graph", "typed_model"),
        tool_names=(
            "state_query",
            "notify_attendance",
            "notify_in_app",
            "notify_send_staff",
            # 🔴 exe01 과 같은 이유로 집행 도구 미선언 — `EXECUTING_CAPABILITIES` 참조.
        ),
        max_risk_tier=ActionRiskTier.R3,
    ),
    _definition(
        "lab01",
        ("F04",),
        "support_reply",
        "confidential",
        decision_modes=("outer_graph", "typed_model"),
        tool_names=(
            "state_query",
            "review_labor_calculation",
            "notify_in_app",
        ),
        max_risk_tier=ActionRiskTier.R2,
        readiness_requirements=(
            "runtime_artifact",
            "active_sensor",
            "lab01_calc_accuracy",
            "lab01_eligibility_exposure",
        ),
    ),
    _definition(
        "mon02",
        ("F05", "F10"),
        "margin_explain",
        "internal",
        decision_modes=("deterministic",),
        tool_names=(),
        max_risk_tier=ActionRiskTier.R1,
        required_artifact_kinds=("ruleset",),
        readiness_requirements=("mon02_domain_green", "mon02_runtime_sensor_pending"),
    ),
    _definition(
        "exe02",
        ("F07",),
        "order_proposal",
        "internal",
        decision_modes=("deterministic",),
        tool_names=(),
        max_risk_tier=ActionRiskTier.R4,
        required_artifact_kinds=("ruleset",),
        readiness_requirements=("exe02_domain_green", "exe02_runtime_sensor_pending"),
    ),
    _definition(
        "int01",
        ("F01", "F10"),
        "store_monitor",
        "internal",
        decision_modes=("deterministic",),
        tool_names=(),
        max_risk_tier=ActionRiskTier.R1,
        required_artifact_kinds=("ruleset",),
        readiness_requirements=("int01_domain_green", "int01_runtime_sensor_pending"),
    ),
    _definition(
        "int02",
        ("F03", "F07", "F10"),
        "demand_forecast",
        "internal",
        decision_modes=("deterministic",),
        tool_names=(),
        max_risk_tier=ActionRiskTier.R2,
        required_artifact_kinds=("ruleset",),
        readiness_requirements=("int02_domain_green", "int02_runtime_sensor_pending"),
    ),
    _definition(
        "inc01",
        ("F09",),
        "store_monitor",
        "confidential",
        decision_modes=("deterministic",),
        tool_names=(),
        max_risk_tier=ActionRiskTier.R2,
        required_artifact_kinds=("ruleset",),
        readiness_requirements=("inc01_domain_green", "inc01_runtime_sensor_pending"),
    ),
    _definition(
        "gro01",
        ("F08",),
        "review_reply",
        "confidential",
        decision_modes=("deterministic", "typed_model"),
        tool_names=(),
        max_risk_tier=ActionRiskTier.R3,
        required_artifact_kinds=("prompt", "model", "model_policy", "ruleset"),
        readiness_requirements=("gro01_domain_green", "gro01_runtime_sensor_pending"),
    ),
    _definition(
        "gro03",
        ("F10",),
        "campaign_preview",
        "confidential",
        decision_modes=("deterministic",),
        tool_names=(),
        max_risk_tier=ActionRiskTier.R3,
        required_artifact_kinds=("ruleset",),
        readiness_requirements=("gro03_domain_green", "gro03_runtime_sensor_pending"),
    ),
)

_BY_ID = MappingProxyType({item.capability_id: item for item in _DEFINITIONS})
_RISK_ORDER = {tier: index for index, tier in enumerate(ActionRiskTier)}
if len(_BY_ID) != len(_DEFINITIONS):
    raise RuntimeError("duplicate capability_id in canonical catalog")
if any(item.async_job_kind is not None and item.capability_id != "mon03" for item in _DEFINITIONS):
    raise RuntimeError("MON-03 is the only admitted async Deep Agent capability")

CAPABILITY_CATALOG: Mapping[str, CapabilityDefinition] = _BY_ID
CAPABILITY_IDS = frozenset(_BY_ID)
AGENT_RUN_CAPABILITY_IDS = frozenset(
    item.capability_id for item in _DEFINITIONS if item.agent_run_enabled
)
DEFAULT_REQUIRED_CAPABILITIES = tuple(
    item.capability_id for item in _DEFINITIONS if item.agent_run_enabled
)


def require_capability(capability_id: str) -> CapabilityDefinition:
    try:
        return _BY_ID[capability_id]
    except KeyError as exc:
        raise InvalidValue("unknown capability; no fallback execution is allowed") from exc


def require_agent_run_capability(capability_id: str) -> CapabilityDefinition:
    definition = require_capability(capability_id)
    if not definition.agent_run_enabled:
        raise InvalidValue("capability is not enabled for outer graph runs")
    return definition


#: Staged capabilities a composition root may admit outside production (PLAN_68).
#: The catalog itself stays staged, so production and every default caller stay closed.
STAGED_ADMISSION_CANDIDATES = frozenset({"mgr01"})


def require_runtime_capability(
    capability_id: str, *, staged_admission: frozenset[str] = frozenset()
) -> CapabilityDefinition:
    """Outer-graph admission plus an explicit, composition-supplied staged override."""
    if capability_id in staged_admission and capability_id in STAGED_ADMISSION_CANDIDATES:
        return require_capability(capability_id)
    return require_agent_run_capability(capability_id)


def capability_definition_field_names() -> tuple[str, ...]:
    """Stable contract helper used by parity tests and OpenAPI tooling."""

    return tuple(field.name for field in fields(CapabilityDefinition))


def missing_readiness_requirements(
    capability_id: str, satisfied: set[str] | frozenset[str]
) -> tuple[str, ...]:
    """Return catalog-owned readiness gaps without treating a missing key as ready."""

    definition = require_capability(capability_id)
    return tuple(
        requirement
        for requirement in definition.readiness_requirements
        if requirement not in satisfied
    )


def risk_tier_exceeds(requested: ActionRiskTier, maximum: ActionRiskTier) -> bool:
    return _RISK_ORDER[requested] > _RISK_ORDER[maximum]
