"""Versioned next-action proposals; no tool execution or completion authority (PLAN_68 K01)."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
    _aware,
    _digest,
    _integer,
    _references,
    _text,
    _uuid,
)
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES
from src.domain.value_objects.executable_digest import require_executable_digest


class NextActionKind(StrEnum):
    READ = "read"
    COMPUTE = "compute"
    REQUEST_MISSING_INPUT = "request_missing_input"
    PROPOSE_ACTION = "propose_action"
    WAIT = "wait"
    RECHECK = "recheck"
    ESCALATE = "escalate"
    COMPLETION_CANDIDATE = "completion_candidate"


class NextActionSubjectKind(StrEnum):
    INTENT_DRAFT = "intent_draft"
    RESPONSIBILITY = "responsibility"
    CASE = "case"


class ManagerActionAdmission(StrEnum):
    """Current server-derived lifecycle admission, never a field of model output."""

    ALLOWED = "allowed"
    BLOCKED = "blocked"
    RECONCILIATION_ONLY = "reconciliation_only"


def _authorization_digest(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
        raise InvalidValue("compiled_authorization_digest must be a prefixed lowercase sha256")


@dataclass(frozen=True, slots=True)
class ManagerActionBasis:
    evidence_ref: str
    version: int
    observed_at: datetime
    stale_after: datetime

    def __post_init__(self) -> None:
        _text(self.evidence_ref, "evidence_ref")
        _integer(self.version, "basis version")
        _aware(self.observed_at, "observed_at")
        _aware(self.stale_after, "stale_after")
        if self.stale_after <= self.observed_at:
            raise InvalidValue("stale_after must follow observed_at")


@dataclass(frozen=True, slots=True)
class ManagerNextAction:
    decision_id: str
    scope: ManagerWorkScope
    subject_kind: NextActionSubjectKind
    subject_id: str
    subject_version: int
    decision_version: int
    stop_epoch: int
    action_kind: NextActionKind
    capability_ref: str
    basis: tuple[ManagerActionBasis, ...]
    policy: ResponsibilityPolicyBinding
    compiled_authorization_digest: str
    toolset_digest: str
    runtime_artifact_ref: str
    producer_run_id: str
    producer_run_version: int
    model_ref: str
    prompt_ref: str
    executable_digest: str
    created_at: datetime
    expected_result_ref: str
    reason_code: str
    confidence_basis: str
    tool_name: str | None = None
    arguments_ref: str | None = None
    arguments_hash: str | None = None
    missing_inputs: tuple[str, ...] = ()
    wait_condition_ref: str | None = None
    next_check_at: datetime | None = None
    supersedes_decision_id: str | None = None
    producer_handoff_ref: str | None = None
    business_capability_ref: str | None = None

    @property
    def business_capability(self) -> str:
        return self.business_capability_ref or self.capability_ref

    def __post_init__(self) -> None:
        _uuid(self.decision_id, "decision_id")
        _uuid(self.subject_id, "subject_id")
        _uuid(self.producer_run_id, "producer_run_id")
        _integer(self.producer_run_version, "producer_run_version", 0)
        if not isinstance(self.scope, ManagerWorkScope):
            raise InvalidValue("action needs a ManagerWorkScope")
        if not isinstance(self.policy, ResponsibilityPolicyBinding):
            raise InvalidValue("action needs a policy binding")
        if not isinstance(self.subject_kind, NextActionSubjectKind):
            raise InvalidValue("subject_kind must use NextActionSubjectKind")
        if not isinstance(self.action_kind, NextActionKind):
            raise InvalidValue("action_kind must use NextActionKind")
        for label in ("subject_version", "decision_version"):
            _integer(getattr(self, label), label)
        _integer(self.stop_epoch, "stop_epoch", 0)
        _aware(self.created_at, "created_at")
        _text(self.capability_ref, "capability_ref")
        if not re.fullmatch(r"[a-z][a-z0-9]{2,31}", self.capability_ref):
            raise InvalidValue("capability_ref must be a canonical capability slug")
        if self.capability_ref == "mgr01":
            if self.business_capability_ref not in {
                r.business_capability_ref for r in MANAGER_WORKLOAD_ROUTES.values()
            }:
                raise InvalidValue("manager planning requires an explicit supported business owner")
        elif self.business_capability_ref is not None:
            raise InvalidValue("only manager planning separates the business capability")
        for label in (
            "runtime_artifact_ref",
            "model_ref",
            "prompt_ref",
            "expected_result_ref",
            "confidence_basis",
        ):
            _text(getattr(self, label), label)
        _text(self.reason_code, "reason_code")
        if not re.fullmatch(r"[a-z][a-z0-9_.-]{0,127}", self.reason_code):
            raise InvalidValue("reason_code must be a bounded code")
        _digest(self.toolset_digest, "toolset_digest")
        _authorization_digest(self.compiled_authorization_digest)
        try:
            require_executable_digest(self.executable_digest)
        except ValueError as exc:
            raise InvalidValue(str(exc)) from exc
        if not isinstance(self.basis, tuple) or not self.basis:
            raise InvalidValue("action needs immutable nonempty basis")
        refs: list[str] = []
        for item in self.basis:
            if not isinstance(item, ManagerActionBasis):
                raise InvalidValue("basis must contain ManagerActionBasis values")
            if item.observed_at > self.created_at:
                raise InvalidValue("decision cannot cite future observations")
            refs.append(item.evidence_ref)
        if len(refs) != len(set(refs)):
            raise InvalidValue("basis references must be unique")
        _references(self.missing_inputs, "missing_inputs")
        tool_action = self.action_kind in {NextActionKind.READ, NextActionKind.COMPUTE}
        if tool_action:
            if self.tool_name is None or self.arguments_ref is None or self.arguments_hash is None:
                raise InvalidValue("read/compute needs tool and immutable arguments binding")
            _text(self.tool_name, "tool_name")
            _text(self.arguments_ref, "arguments_ref")
            _digest(self.arguments_hash, "arguments_hash")
        elif any(x is not None for x in (self.tool_name, self.arguments_ref, self.arguments_hash)):
            raise InvalidValue("non-tool action cannot carry an executable tool")
        if self.action_kind is NextActionKind.WAIT and self.wait_condition_ref is None:
            raise InvalidValue("wait needs a wait_condition_ref")
        if self.wait_condition_ref is not None:
            _text(self.wait_condition_ref, "wait_condition_ref")
            if self.action_kind is not NextActionKind.WAIT:
                raise InvalidValue("wait_condition_ref is only valid for wait")
        if self.action_kind is NextActionKind.RECHECK and self.next_check_at is None:
            raise InvalidValue("recheck needs a next_check_at candidate")
        if self.next_check_at is not None:
            _aware(self.next_check_at, "next_check_at")
            if (
                self.action_kind is not NextActionKind.RECHECK
                or self.next_check_at <= self.created_at
            ):
                raise InvalidValue("next_check_at must be a future recheck candidate")
        if self.action_kind is NextActionKind.REQUEST_MISSING_INPUT and not self.missing_inputs:
            raise InvalidValue("request_missing_input needs missing_inputs")
        if self.supersedes_decision_id is not None:
            _uuid(self.supersedes_decision_id, "supersedes_decision_id")
            if self.supersedes_decision_id == self.decision_id:
                raise InvalidValue("decision cannot supersede itself")
        if self.producer_handoff_ref is not None:
            _uuid(self.producer_handoff_ref, "producer_handoff_ref")
            if (
                self.subject_kind is not NextActionSubjectKind.CASE
                or self.supersedes_decision_id is None
            ):
                raise InvalidValue("accepted producer handoff requires Case and original decision")


def accepted_case_head(
    plan: ManagerNextAction,
    *,
    decision_id: str,
    case_id: str,
    case_version: int,
    acceptance_key: str,
    created_at: datetime,
    basis: tuple[ManagerActionBasis, ...],
    confidence_basis: str,
    next_check_at: datetime | None,
    producer_handoff_ref: str | None,
) -> ManagerNextAction:
    """A reviewed plan copied as an accepted Case's first head (0140 single, 0174 round).

    The subject, the identity, the clock, the basis and the refs under the acceptance key
    change. Policy, runtime pins, action and tool binding stay the reviewed plan's own. Only
    the round trigger (0174) checks the `:result`, `:arguments` and `:wait` refs against the
    key; the single acceptance trigger (0140, 0142) checks the Case goal ref only.
    """
    return replace(
        plan,
        decision_id=decision_id,
        subject_kind=NextActionSubjectKind.CASE,
        subject_id=case_id,
        subject_version=case_version,
        decision_version=1,
        created_at=created_at,
        supersedes_decision_id=plan.decision_id,
        confidence_basis=confidence_basis,
        basis=basis,
        expected_result_ref=f"{acceptance_key}:result",
        arguments_ref=f"{acceptance_key}:arguments" if plan.arguments_ref is not None else None,
        wait_condition_ref=(
            f"{acceptance_key}:wait" if plan.action_kind is NextActionKind.WAIT else None
        ),
        next_check_at=next_check_at,
        producer_handoff_ref=producer_handoff_ref,
    )


def validate_manager_next_action_selection(
    *,
    action: ManagerNextAction,
    scope: ManagerWorkScope,
    subject_kind: NextActionSubjectKind,
    subject_id: str,
    subject_version: int,
    stop_epoch: int,
    policy: ResponsibilityPolicyBinding,
    compiled_authorization_digest: str,
    toolset_digest: str,
    runtime_artifact_ref: str,
    executable_digest: str,
    model_ref: str,
    prompt_ref: str,
    allowed_tool_names: frozenset[str],
    current_basis: tuple[ManagerActionBasis, ...],
    admission: ManagerActionAdmission,
    at: datetime,
    for_dispatch: bool,
) -> None:
    """Revalidate server-supplied current facts before head CAS/dispatch admission.

    current_basis comes from canonical source readers, not the proposal's metadata.
    It is the complete relevant basis set for the subject/observation scope, so
    a newly relevant fact invalidates the old decision even while old facts remain fresh.
    admission is derived from the current persisted lifecycle and authority by the
    server. Matching version/stop_epoch alone does not authorize a stopped subject.
    Existing-effect reconciliation remains the outbox/receipt owner's operation;
    RECONCILIATION_ONLY never admits a new next-action dispatch (including reads).

    This does not execute a tool, approve an effect, register a wakeup, or complete
    a Case. ToolPolicyGateway and the domain completion contracts still apply.
    """
    if action.scope != scope:
        raise CrossTenantAccess("next action scope mismatch")
    _aware(at, "at")
    _uuid(subject_id, "subject_id")
    _integer(subject_version, "subject_version")
    _integer(stop_epoch, "stop_epoch", 0)
    if not isinstance(subject_kind, NextActionSubjectKind):
        raise InvalidValue("subject_kind must use NextActionSubjectKind")
    if not isinstance(policy, ResponsibilityPolicyBinding):
        raise InvalidValue("selection needs a current policy binding")
    _digest(toolset_digest, "toolset_digest")
    _authorization_digest(compiled_authorization_digest)
    for label, value in (
        ("runtime_artifact_ref", runtime_artifact_ref),
        ("model_ref", model_ref),
        ("prompt_ref", prompt_ref),
    ):
        _text(value, label)
    try:
        require_executable_digest(executable_digest)
    except ValueError as exc:
        raise InvalidValue(str(exc)) from exc
    if not isinstance(allowed_tool_names, frozenset):
        raise InvalidValue("allowed_tool_names must be an immutable frozenset")
    for name in allowed_tool_names:
        _text(name, "allowed_tool_names")
    if not isinstance(current_basis, tuple):
        raise InvalidValue("current_basis must be an immutable canonical snapshot tuple")
    canonical_basis: dict[str, ManagerActionBasis] = {}
    for item in current_basis:
        if not isinstance(item, ManagerActionBasis):
            raise InvalidValue("current_basis must contain ManagerActionBasis values")
        if item.evidence_ref in canonical_basis:
            raise InvalidValue("current_basis references must be unique")
        canonical_basis[item.evidence_ref] = item
    if not isinstance(admission, ManagerActionAdmission):
        raise InvalidValue("admission must be server-derived ManagerActionAdmission")
    if type(for_dispatch) is not bool:
        raise InvalidValue("for_dispatch must be boolean")
    if (
        action.subject_kind is not subject_kind
        or action.subject_id != subject_id
        or action.subject_version != subject_version
        or action.stop_epoch != stop_epoch
        or action.policy != policy
        or action.compiled_authorization_digest != compiled_authorization_digest
        or action.toolset_digest != toolset_digest
        or action.runtime_artifact_ref != runtime_artifact_ref
        or action.executable_digest != executable_digest
        or action.model_ref != model_ref
        or action.prompt_ref != prompt_ref
    ):
        raise ManagerContractConflict("next action subject, policy, toolset or deployment changed")
    if at < action.created_at:
        raise InvalidValue("selection time cannot precede decision creation")
    if for_dispatch and admission is not ManagerActionAdmission.ALLOWED:
        raise PermissionDenied("current lifecycle admission forbids new action dispatch")
    if set(canonical_basis) != {item.evidence_ref for item in action.basis}:
        raise ManagerContractConflict("next action relevant basis set changed")
    for item in action.basis:
        trusted = canonical_basis.get(item.evidence_ref)
        if trusted is None or trusted != item:
            raise ManagerContractConflict("next action basis differs from canonical metadata")
        if not trusted.observed_at <= at < trusted.stale_after:
            raise ManagerContractConflict("next action basis is no longer fresh")
    if action.tool_name is not None and action.tool_name not in allowed_tool_names:
        raise PermissionDenied("next action tool is not currently allowed")
    if for_dispatch and action.subject_kind is NextActionSubjectKind.INTENT_DRAFT:
        raise PermissionDenied("intent draft cannot dispatch work")
