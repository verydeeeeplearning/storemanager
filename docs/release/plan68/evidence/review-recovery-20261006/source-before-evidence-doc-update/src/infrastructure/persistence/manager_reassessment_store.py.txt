"""PLAN68 K08-A 재판단 run 의 Postgres 어댑터.

`ReassessManagerCase` 가 쓰는 원천 포트와 결과 포트를 구현한다. 원천 포트는 접수자 세션에서
업무, 결정 근거, head, 이전 재판단을 읽는다. 결과 포트는 결과마다 한 transaction 으로 기록한다.
먼저 새 결정의 저장과 head 선택은 접수자 세션에서 원장 약속 소비, claim 완료, 결과 기록과 함께
한다. 다음으로 사람에게 넘기기와 재예약은 K06 과 같이 tenant 작업 세션에서 한다.

🔒 결정 선택은 결정 저장소의 `select_in_transaction` 이 현재 근거, 정책, 배포 핀, head version 을
   다시 검증한다. 따라서 판단 중 새 사실이 오면 이 어댑터가 따로 비교하지 않아도 선택이 거절된다.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any, Literal, cast
from uuid import NAMESPACE_URL, uuid5

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import ManagerCase, transition_manager_case
from src.domain.entities.manager_events import ManagerEvent, ManagerEventType
from src.domain.entities.manager_intelligence import (
    ManagerNextActionCandidate,
    ManagerToolOption,
)
from src.domain.entities.manager_intent import intent_json_metadata
from src.domain.entities.manager_next_action import (
    ManagerNextAction,
    NextActionKind,
    NextActionSubjectKind,
)
from src.domain.entities.manager_reassessment import ActionSignature, ManagerReassessmentInput
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
)
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.entities.wakeup_claim import (
    WakeupClaimStatus,
    complete_claim,
    hold_claim_for_attention,
)
from src.domain.entities.wakeup_commitment import (
    CASE_REASSESSMENT,
    WakeupCommitment,
    WakeupStatus,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerRepositoryActor, RunContext, TenantScope
from src.domain.interfaces.ports.manager_reassessment import (
    ReassessmentJudgement,
    ReassessmentMaterial,
    ReassessmentOutcome,
    ReassessmentToolCall,
)
from src.domain.services.manager_reassessment import REASSESSMENT_DELAY, reassessment_source_ref
from src.domain.services.manager_source_read_state import work_context_digest
from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_decision_repository import (
    PostgresManagerDecisionRepository,
    decision_digest,
)
from src.infrastructure.persistence.manager_wakeup_store import case_event_id, tenant_transaction
from src.infrastructure.persistence.manager_work_evidence import MANAGER_RESULT_FACTS
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import (
    PostgresWakeupClaims,
    StoredWakeupClaim,
    db_now,
)
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.manager_instructions import (
    require_private_reassess_context,
)
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

ConnFactory = Callable[[], Any]
#: 모델에 주는 사실. 원천 자료 자체는 모델이 run 의 도구로 읽는다.
CHANGED_FACT = "원천 자료가 바뀌어 접수된 업무를 다시 판단합니다."
_LIVE = ("created", "context_loading", "planning", "running", "resuming")


@dataclass(frozen=True, slots=True)
class _Run:
    tenant_id: str
    store_id: str
    run_id: str
    case_id: str
    commitment_id: str
    feature_id: str
    owner: ProductIdentity

    @property
    def scope(self) -> ManagerWorkScope:
        return ManagerWorkScope(self.tenant_id, self.store_id)

    @property
    def tenant_scope(self) -> GucTenantScope:
        return GucTenantScope(self.tenant_id)


def _bound(context: RunContext) -> _Run:
    require_private_reassess_context(context)
    identity = context.identity
    authority = identity.authority_context
    if identity.store_id is None or identity.actor_role not in {
        "owner",
        "hq_admin",
        "store_manager",
    }:
        raise PermissionDenied("a reassessment acts for a store acceptor")
    role = cast(Literal["owner", "hq_admin", "store_manager"], identity.actor_role)
    return _Run(
        identity.tenant_id,
        identity.store_id,
        identity.run_id,
        str(authority["manager_case_id"]),
        str(authority["manager_wakeup_commitment_id"]),
        str(authority["manager_feature_id"]),
        ProductIdentity(identity.tenant_id, identity.actor_id, role, identity.store_id),
    )


def _signature(raw: dict[str, Any]) -> ActionSignature:
    return ActionSignature(
        NextActionKind(raw["action_kind"]),
        raw["tool_name"],
        raw["wait_condition"],
        tuple(raw["missing_inputs"]),
    )


def _head_signature(action: ManagerNextAction) -> ActionSignature:
    """head 결정의 행동 서명. 수락 결정의 대기 조건은 ref 이므로 조건 값만 남긴다."""
    wait = action.wait_condition_ref
    return ActionSignature(
        action.action_kind,
        action.tool_name,
        wait if wait in {"new_evidence", "human_reply"} else None,
        tuple(action.missing_inputs),
    )


def record_reassessment_handover(
    cur: Any,
    commitment: WakeupCommitment,
    *,
    run_id: str | None,
    handed_over: bool,
    reason_code: str,
    now: datetime,
) -> None:
    """K06 claim 단계가 재판단 회차를 사람에게 넘기거나 닫을 때의 결과 기록."""
    _insert_result(
        cur,
        tenant_id=commitment.tenant_id,
        commitment_id=commitment.commitment_id,
        case_id=commitment.subject_id,
        run_id=run_id,
        outcome=ReassessmentOutcome.ESCALATED if handed_over else ReassessmentOutcome.CLOSED,
        reason_code=reason_code,
        now=now,
    )


def _insert_result(
    cur: Any,
    *,
    tenant_id: str,
    commitment_id: str,
    case_id: str,
    run_id: str | None,
    outcome: ReassessmentOutcome,
    reason_code: str,
    now: datetime,
    input_sha256: str | None = None,
    candidate: ManagerNextActionCandidate | None = None,
    tool_calls: tuple[ReassessmentToolCall, ...] = (),
    decision_id: str | None = None,
    next_commitment_id: str | None = None,
) -> None:
    """회차마다 결과 1행을 남긴다. 같은 회차의 재실행은 처음 기록을 유지한다."""
    cur.execute(
        "INSERT INTO agent_manager_reassessment_results(tenant_id,commitment_id,case_id,"
        "run_id,outcome,reason_code,decision_id,next_commitment_id,input_sha256,candidate,"
        "tool_calls,decided_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
        "ON CONFLICT (tenant_id,commitment_id) DO NOTHING",
        (
            tenant_id,
            commitment_id,
            case_id,
            run_id,
            outcome.value,
            reason_code,
            decision_id,
            next_commitment_id,
            input_sha256,
            Jsonb(json.loads(json.dumps(asdict(candidate), default=intent_json_metadata)))
            if candidate is not None
            else None,
            Jsonb([asdict(call) for call in tool_calls]),
            now,
        ),
    )


class PostgresManagerReassessments:
    """`ManagerReassessmentSourcePort` 와 `ManagerReassessmentResultsPort`."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        decisions: PostgresManagerDecisionRepository,
        cases: PostgresManagerCaseRepository,
        ledger: PostgresWakeupLedger,
        sources: PostgresManagerWorkSources,
        input_ttl: timedelta = timedelta(minutes=10),
    ) -> None:
        self._connect = conn_factory
        self._decisions, self._cases, self._ledger = decisions, cases, ledger
        self._sources, self._ttl = sources, input_ttl
        self._access = decisions._access
        self._claims = PostgresWakeupClaims()

    # -- source port -------------------------------------------------------------------------

    def recorded(self, context: RunContext) -> ReassessmentOutcome | None:
        run = _bound(context)
        with tenant_transaction(self._connect, run.tenant_id) as cur:
            cur.execute(
                "SELECT outcome FROM agent_manager_reassessment_results "
                "WHERE tenant_id=%s AND commitment_id=%s",
                (run.tenant_id, run.commitment_id),
            )
            row = cur.fetchone()
        return ReassessmentOutcome(row["outcome"]) if row is not None else None

    def load(self, context: RunContext) -> ReassessmentMaterial:
        run = _bound(context)
        with self._acceptor(run) as (cur, _):
            self._require_live_run(cur, context)
            self._occurrence(cur, run, lock=False, conflict=True)
            case = self._lock_case(cur, run)
            if case.lifecycle is not CaseLifecycle.MONITORING:
                raise ManagerContractConflict("only a monitoring case is reassessed")
            basis = self._decisions.current_case_basis(cur, run.scope, run.case_id)
            head = self._decisions.head_in_transaction(cur, run.scope, run.case_id)
            if head is None:
                raise ManagerContractConflict("an accepted case has no selected decision")
            cur.execute(
                "SELECT candidate FROM agent_manager_reassessment_results WHERE tenant_id=%s "
                "AND case_id=%s AND outcome IN ('selected','reserved_again') "
                "ORDER BY decided_at,commitment_id",
                (run.tenant_id, run.case_id),
            )
            previous = tuple(_signature(row["candidate"]) for row in cur.fetchall())
            now = db_now(cur)
        head_version, head_action = head
        value = ManagerReassessmentInput(
            scope=run.scope,
            case_id=run.case_id,
            case_version=case.version,
            commitment_id=run.commitment_id,
            owner_actor_id=run.owner.actor_id,
            feature_id=run.feature_id,
            summary=normalize_summary_body(case.title),
            # 이전 재판단 기록에는 선택되지 않은 재예약 판단도 있다. 모델에는 선택된 행동을 준다.
            previous_action=_head_signature(head_action),
            basis=basis,
            facts=((f"manager-case:{run.case_id}", CHANGED_FACT),),
            tools=self._options(context, run),
            expected_result_refs=(MANAGER_RESULT_FACTS[run.feature_id],),
            now=now,
            expires_at=min([now + self._ttl, *(b.stale_after for b in basis)]),
        )
        return ReassessmentMaterial(value, previous, head_action.decision_id, head_version)

    def validate_input(self, context: RunContext, value: ManagerReassessmentInput) -> datetime:
        run = _bound(context)
        if (
            not isinstance(value, ManagerReassessmentInput)
            or value.scope != run.scope
            or value.owner_actor_id != run.owner.actor_id
            or value.case_id != run.case_id
            or value.commitment_id != run.commitment_id
            or value.feature_id != run.feature_id
            or value.tools != self._options(context, run)
            or value.expected_result_refs != (MANAGER_RESULT_FACTS[run.feature_id],)
        ):
            raise PermissionDenied("reassessment input belongs to another run")
        with self._acceptor(run) as (cur, _):
            self._require_live_run(cur, context)
            self._occurrence(cur, run, lock=False, conflict=True)
            case = self._lock_case(cur, run)
            if case.lifecycle is not CaseLifecycle.MONITORING:
                raise ManagerContractConflict("only a monitoring case is reassessed")
            if case.feature_id != run.feature_id:
                raise PermissionDenied("reassessment feature differs from its case")
            current, _ = self._decisions.review_binding(
                cur, context.identity, run.scope, run.feature_id, "mgr01"
            )
            if current != context.policy:
                raise PermissionDenied("reassessment current policy differs from its frozen run")
            # Lock waits may outlive the lease; check again before returning DB time.
            self._require_live_run(cur, context)
            return db_now(cur)

    @staticmethod
    def _options(context: RunContext, run: _Run) -> tuple[ManagerToolOption, ...]:
        """run 정책이 허용한 업무 도구. 영업일이 필요한 업무에 날짜가 없으면 도구를 주지 않는다."""
        route = MANAGER_WORKLOAD_ROUTES[run.feature_id]
        authority = context.identity.authority_context
        if run.feature_id in {"F03", "F05"} and authority.get("manager_business_date") is None:
            return ()
        options = [ManagerToolOption(route.context_tool, "read")]
        if route.compute_tool:
            options.append(ManagerToolOption(route.compute_tool, "compute"))
        return tuple(o for o in options if o.name in context.policy.allowed_tools)

    # -- results port ------------------------------------------------------------------------

    def publish(
        self, context: RunContext, material: ReassessmentMaterial, judgement: ReassessmentJudgement
    ) -> None:
        run = _bound(context)
        candidate = judgement.candidate
        try:
            with self._acceptor(run) as (cur, actor):
                self._require_live_run(cur, context)
                commitment, stored = self._occurrence(cur, run, lock=True, conflict=True)
                head = self._decisions.head_in_transaction(cur, run.scope, run.case_id)
                if head is None or head[1].decision_id != material.head_decision_id:
                    raise ManagerContractConflict("the case head changed while it was judged")
                previous = head[1]
                binding = self._decisions._runtime.resolve(
                    context.identity, context.policy, capability="mgr01"
                )
                now = db_now(cur)
                decision_id = str(
                    uuid5(NAMESPACE_URL, f"manager-reassess-decision:{run.tenant_id}:{run.run_id}")
                )
                uses_tool = candidate.action_kind in {NextActionKind.READ, NextActionKind.COMPUTE}
                action = ManagerNextAction(
                    decision_id=decision_id,
                    scope=run.scope,
                    subject_kind=NextActionSubjectKind.CASE,
                    subject_id=run.case_id,
                    subject_version=material.input.case_version,
                    decision_version=previous.decision_version + 1,
                    stop_epoch=0,
                    action_kind=candidate.action_kind,
                    capability_ref="mgr01",
                    business_capability_ref=MANAGER_WORKLOAD_ROUTES[
                        run.feature_id
                    ].business_capability_ref,
                    basis=material.input.basis,
                    policy=ResponsibilityPolicyBinding(
                        context.policy.delegation_policy_ref,
                        context.policy.delegation_policy_version,
                        context.policy.delegation_policy_hash,
                    ),
                    compiled_authorization_digest=context.policy.compiled_authorization_digest,
                    toolset_digest=binding.toolset_digest,
                    runtime_artifact_ref=binding.runtime_artifact_ref,
                    producer_run_id=run.run_id,
                    producer_run_version=cast(int, context.run_version),
                    model_ref=binding.model_ref,
                    prompt_ref=binding.prompt_ref,
                    executable_digest=binding.executable_digest,
                    created_at=now,
                    expected_result_ref=candidate.expected_result_ref,
                    reason_code=candidate.reason_code,
                    confidence_basis=candidate.confidence_basis,
                    tool_name=candidate.tool_name,
                    arguments_ref=f"manager-reassessment:{run.run_id}:arguments"
                    if uses_tool
                    else None,
                    arguments_hash=sha256(b"{}").hexdigest() if uses_tool else None,
                    missing_inputs=candidate.missing_inputs,
                    wait_condition_ref=candidate.wait_condition,
                    next_check_at=candidate.next_check_at,
                    supersedes_decision_id=previous.decision_id,
                )
                self._decisions.append_in_transaction(
                    cur, action, actor=actor, event=self._audit(run, action, actor, "append")
                )
                self._decisions.select_in_transaction(
                    cur,
                    action,
                    actor=actor,
                    expected_head_version=material.head_version,
                    expected_subject_version=material.input.case_version,
                    expected_stop_epoch=0,
                    event=self._audit(run, action, actor, "select"),
                )
                self._ledger.consume_in_transaction(cur, commitment, now=now)
                self._finish(
                    cur,
                    run,
                    stored,
                    outcome=ReassessmentOutcome.SELECTED,
                    reason_code=candidate.reason_code,
                    decision_id=decision_id,
                    input_sha256=material.input.digest,
                    candidate=candidate,
                    tool_calls=judgement.tool_calls,
                    now=now,
                )
        except UniqueViolation as exc:
            raise ManagerContractConflict("reassessment decision conflicts") from exc

    def hand_over(
        self,
        context: RunContext,
        material: ReassessmentMaterial | None,
        *,
        reason_code: str,
        tool_calls: tuple[ReassessmentToolCall, ...],
        candidate: ManagerNextActionCandidate | None = None,
    ) -> ReassessmentOutcome:
        run = _bound(context)
        with tenant_transaction(self._connect, run.tenant_id) as cur:
            self._require_live_run(cur, context)
            commitment, stored = self._occurrence(cur, run, lock=True, require_active=False)
            case = self._lock_case(cur, run)
            now = db_now(cur)
            outcome = ReassessmentOutcome.CLOSED
            reason = (
                "case_not_monitoring"
                if case.lifecycle is not CaseLifecycle.MONITORING
                else "commitment_closed"
            )
            if case.lifecycle is CaseLifecycle.MONITORING and commitment.status is (
                WakeupStatus.ACTIVE
            ):
                # 🔒 소비를 먼저 기록한다. 업무가 monitoring 을 떠나면 0153 트리거가 남은 active
                #    약속을 취소하므로, 이 회차는 취소가 아니라 소비로 닫힌다.
                self._ledger.consume_in_transaction(cur, commitment, now=now)
                key = f"reassess-handover:{run.commitment_id}"
                change = transition_manager_case(
                    case=case,
                    expected_tenant_id=run.tenant_id,
                    expected_store_id=run.store_id,
                    target=CaseLifecycle.NEEDS_TAKEOVER,
                    event_id=case_event_id(run.tenant_id, key),
                    idempotency_key=key,
                    actor_type="manager_agent",
                    actor_ref=f"manager-run:{run.run_id}",
                    occurred_at=max(now, case.updated_at),
                    run_refs=(f"manager-run:{run.run_id}",),
                    evidence_refs=(f"manager-reassessment:{run.commitment_id}",),
                )
                self._cases.compare_and_set_in_transaction(
                    cur, change, case.version, run.tenant_scope, store_id=run.store_id
                )
                outcome, reason = ReassessmentOutcome.ESCALATED, reason_code
            self._finish(
                cur,
                run,
                stored,
                outcome=outcome,
                reason_code=reason,
                input_sha256=material.input.digest if material is not None else None,
                candidate=candidate,
                tool_calls=tool_calls,
                now=now,
            )
            return outcome

    def reserve_again(
        self, context: RunContext, material: ReassessmentMaterial, judgement: ReassessmentJudgement
    ) -> ReassessmentOutcome:
        run = _bound(context)
        scope = cast(TenantScope, GucTenantScope(run.tenant_id, run.owner.actor_id, run.owner.role))
        try:
            digest: str | None = work_context_digest(self._sources.read(context.identity, scope))
        except Exception:  # noqa: BLE001 - the next recheck round reads the source again
            digest = None
        with tenant_transaction(self._connect, run.tenant_id) as cur:
            self._require_live_run(cur, context)
            commitment, stored = self._occurrence(cur, run, lock=True, require_active=False)
            case = self._lock_case(cur, run)
            now = db_now(cur)

            def finish(
                outcome: ReassessmentOutcome, reason: str, following: str | None = None
            ) -> ReassessmentOutcome:
                self._finish(
                    cur,
                    run,
                    stored,
                    outcome=outcome,
                    reason_code=reason,
                    next_commitment_id=following,
                    input_sha256=material.input.digest,
                    candidate=judgement.candidate,
                    tool_calls=judgement.tool_calls,
                    now=now,
                )
                return outcome

            if case.lifecycle is not CaseLifecycle.MONITORING:
                return finish(ReassessmentOutcome.CLOSED, "case_not_monitoring")
            if commitment.status is not WakeupStatus.ACTIVE:
                return finish(ReassessmentOutcome.CLOSED, "commitment_closed")
            if digest is None:
                self._ledger.consume_in_transaction(cur, commitment, now=now)
                return finish(ReassessmentOutcome.CLOSED, "source_read_failed")
            following = self._ledger.schedule_case_reassessment_in_transaction(
                cur,
                case,
                source_ref=reassessment_source_ref(run.case_id, run.commitment_id, digest),
                due_at=now + REASSESSMENT_DELAY,
                created_by=run.owner.actor_id,
                now=now,
            )
            return finish(
                ReassessmentOutcome.RESERVED_AGAIN,
                "facts_changed_during_judgement",
                following.commitment_id,
            )

    # -- run gate ------------------------------------------------------------------------------

    def occurrence_state(self, context: RunContext) -> Literal["ready", "waiting_link", "closed"]:
        """run 이 판단을 시작해도 되는지 정한다. K06 재확인 consumer 의 사전 확인과 같은 규칙이다.

        연결 전에 worker 가 죽어 run 만 남은 회차는 재claim 이 같은 run 을 연결할 때까지 기다린다.
        연결 뒤 약속이 닫혔으면(예: 점주가 업무를 인계받음) claim 을 닫고 결과를 남긴다.
        """
        run = _bound(context)
        with tenant_transaction(self._connect, run.tenant_id) as cur:
            commitment = self._ledger.get_in_transaction(
                cur, run.tenant_id, run.commitment_id, lock=True
            )
            stored = self._claims.get_in_transaction(cur, run.tenant_id, run.commitment_id)
            if commitment is None or stored is None or commitment.subject_id != run.case_id:
                raise InvalidValue("the reassessment run has no claimed occurrence")
            claim, active = stored.claim, commitment.status is WakeupStatus.ACTIVE
            if claim.status is WakeupClaimStatus.CLAIMED and claim.run_id is None:
                if active:
                    return "waiting_link"
                self._claims.save_in_transaction(
                    cur, hold_claim_for_attention(claim, error_code="commitment_closed"), stored
                )
                return "closed"
            if claim.run_id != run.run_id:
                raise InvalidValue("the reassessment occurrence is linked to another run")
            if claim.status is WakeupClaimStatus.LINKED and not active:
                self._finish(
                    cur,
                    run,
                    stored,
                    outcome=ReassessmentOutcome.CLOSED,
                    reason_code="commitment_closed",
                    now=db_now(cur),
                )
                return "closed"
            return "ready"

    # -- helpers ------------------------------------------------------------------------------

    @contextmanager
    def _acceptor(self, run: _Run) -> Iterator[tuple[Any, ManagerRepositoryActor]]:
        """접수자의 현재 멤버십으로 연 세션과 그 actor. 권한을 잃었으면 PermissionDenied 를 낸다."""
        actor = self._access.resolve_human(run.owner, scope=run.scope)
        with self._access.session(run.scope, actor) as cur:
            yield cur, actor

    def _lock_case(self, cur: Any, run: _Run) -> ManagerCase:
        return self._cases.lock_in_transaction(
            cur, run.case_id, run.tenant_scope, store_id=run.store_id
        )

    @staticmethod
    def _require_live_run(cur: Any, context: RunContext) -> None:
        cur.execute(
            "SELECT 1 FROM graph_runs WHERE tenant_id=%s AND run_id=%s AND capability='mgr01' "
            "AND run_version=%s AND status=ANY(%s) AND lease_owner=%s "
            "AND lease_expires_at>clock_timestamp() AND stop_requested_at IS NULL FOR SHARE",
            (
                context.identity.tenant_id,
                context.identity.run_id,
                context.run_version,
                list(_LIVE),
                context.lease_owner,
            ),
        )
        if cur.fetchone() is None:
            raise InvalidValue("the reassessment run is not live under its lease")

    def _occurrence(
        self,
        cur: Any,
        run: _Run,
        *,
        lock: bool,
        conflict: bool = False,
        require_active: bool = True,
    ) -> tuple[WakeupCommitment, StoredWakeupClaim]:
        commitment = self._ledger.get_in_transaction(
            cur, run.tenant_id, run.commitment_id, lock=lock
        )
        stored = self._claims.get_in_transaction(cur, run.tenant_id, run.commitment_id)
        if (
            commitment is None
            or commitment.purpose != CASE_REASSESSMENT
            or commitment.subject_id != run.case_id
            or stored is None
            or stored.claim.status is not WakeupClaimStatus.LINKED
            or stored.claim.run_id != run.run_id
        ):
            raise InvalidValue("the reassessment run does not hold this occurrence")
        if require_active and commitment.status is not WakeupStatus.ACTIVE:
            error = ManagerContractConflict if conflict else InvalidValue
            raise error("the reassessment occurrence is closed")
        return commitment, stored

    @staticmethod
    def _audit(
        run: _Run, action: ManagerNextAction, actor: ManagerRepositoryActor, operation: str
    ) -> ManagerEvent:
        return ManagerEvent(
            event_id=str(
                uuid5(NAMESPACE_URL, f"manager-reassess-audit:{action.decision_id}:{operation}")
            ),
            scope=action.scope,
            source="manager.reassessments",
            source_event_id=f"{run.commitment_id}:{operation}",
            event_type=ManagerEventType.DECISION_ACCEPTED,
            schema_version=1,
            aggregate_ref=f"decision:{action.decision_id}",
            aggregate_version=action.decision_version,
            causation_id=f"manager-wakeup:{run.commitment_id}",
            correlation_ref=f"case:{run.case_id}",
            actor_kind="product_user",
            actor_ref=actor.principal_id,
            payload_ref=f"decision:{action.decision_id}",
            payload_hash=decision_digest(action),
            evidence_refs=tuple(b.evidence_ref for b in action.basis),
            occurred_at=action.created_at,
            observed_at=action.created_at,
            policy_ref=action.policy.policy_ref,
        )

    def _finish(
        self,
        cur: Any,
        run: _Run,
        stored: StoredWakeupClaim,
        *,
        outcome: ReassessmentOutcome,
        reason_code: str,
        now: datetime,
        input_sha256: str | None = None,
        candidate: ManagerNextActionCandidate | None = None,
        tool_calls: tuple[ReassessmentToolCall, ...] = (),
        decision_id: str | None = None,
        next_commitment_id: str | None = None,
    ) -> None:
        """claim 을 완료하고 결과 1행을 남긴다."""
        self._claims.save_in_transaction(
            cur, complete_claim(stored.claim, run_id=run.run_id), stored
        )
        _insert_result(
            cur,
            tenant_id=run.tenant_id,
            commitment_id=run.commitment_id,
            case_id=run.case_id,
            run_id=run.run_id,
            outcome=outcome,
            reason_code=reason_code,
            now=now,
            input_sha256=input_sha256,
            candidate=candidate,
            tool_calls=tool_calls,
            decision_id=decision_id,
            next_commitment_id=next_commitment_id,
        )
