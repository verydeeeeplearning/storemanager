"""PLAN68 K06: the model-free consumer of one mgr01 recheck run (D68-18).

The run re-reads its workload as the acceptor, then one transaction applies the outcome:
keep monitoring with the next commitment, hand the case to a person, or resolve it when the
completion contract has nothing left unmet. The claim closes and one result row is written in
that same transaction, so a crash leaves either everything or nothing.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Any

from src.domain.entities.manager_case import (
    CaseChange,
    CompletionContract,
    CompletionEvidence,
    ManagerCase,
    reschedule_manager_case_recheck,
    transition_manager_case,
)
from src.domain.entities.wakeup_claim import (
    WakeupClaimStatus,
    complete_claim,
    hold_claim_for_attention,
)
from src.domain.entities.wakeup_commitment import WakeupCommitment, WakeupStatus
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.domain.services.manager_recheck import (
    RecheckObservation,
    RecheckOutcome,
    RecheckOutcomeKind,
    decide_recheck,
)
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_case_repository import (
    ManagerCaseConflict,
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.manager_wakeup_store import (
    PostgresManagerRecheckTargets,
    case_event_id,
    record_recheck_result,
    tenant_transaction,
)
from src.infrastructure.persistence.manager_work_evidence import MANAGER_RESULT_FACTS
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import (
    PostgresWakeupClaims,
    StoredWakeupClaim,
    db_now,
)
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.manager_instructions import require_private_recheck_context
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources
from src.infrastructure.runtime.tick import DriveOutcome

#: 재확인이 만든 약속의 출처 접두어. 회차 수는 이 접두어의 약속 수로 센다.
RECHECK_SOURCE_PREFIX = "wakeup-recheck:"


class ManagerRecheckConsumer:
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        sources: PostgresManagerWorkSources,
        targets: PostgresManagerRecheckTargets,
        cases: PostgresManagerCaseRepository,
        ledger: PostgresWakeupLedger,
        max_rounds: int,
    ) -> None:
        if type(max_rounds) is not int or not 1 <= max_rounds <= 100:
            raise InvalidValue("manager recheck rounds must be bounded")
        self._connect = conn_factory
        self._sources, self._targets, self._cases, self._ledger = sources, targets, cases, ledger
        self._claims = PostgresWakeupClaims()
        self._max_rounds = max_rounds

    def __call__(self, context: RunContext, claimed: Any, scope: Any) -> DriveOutcome:
        require_private_recheck_context(context)
        identity = context.identity
        if (
            identity.tenant_id != scope.tenant_id
            or identity.run_id != claimed.run_id
            or not context.lease_owner
            or context.lease_owner != claimed.lease_owner
            or context.run_version != claimed.run_version
            or identity.store_id is None
        ):
            raise InvalidValue("manager recheck claim differs from its resolved run")
        authority = identity.authority_context
        case_id = str(authority["manager_case_id"])
        commitment_id = str(authority["manager_wakeup_commitment_id"])
        with self._transaction(identity.tenant_id) as cur:
            commitment = self._ledger.get_in_transaction(cur, identity.tenant_id, commitment_id)
            if commitment is None or commitment.subject_id != case_id:
                raise InvalidValue("recheck commitment does not name this case")
            early = self._before_apply(
                cur,
                self._claims.get_in_transaction(cur, identity.tenant_id, commitment_id),
                commitment,
                identity.run_id,
            )
        if early is not None:
            return early
        observation, contract, coverage = self._observe(context, scope, commitment)
        with self._transaction(identity.tenant_id) as cur:
            stored = self._claims.get_in_transaction(cur, identity.tenant_id, commitment_id)
            if (
                stored is None
                or stored.claim.status is not WakeupClaimStatus.LINKED
                or stored.claim.run_id != identity.run_id
            ):
                raise ManagerCaseConflict("the recheck claim changed while the source was read")
            commitment = self._ledger.get_in_transaction(
                cur, identity.tenant_id, commitment_id, lock=True
            )
            case = self._cases.lock_in_transaction(
                cur, case_id, GucTenantScope(identity.tenant_id), store_id=identity.store_id
            )
            if commitment is None or commitment.subject_id != case_id:
                raise InvalidValue("recheck commitment does not name this case")
            now = db_now(cur)
            unmet: tuple[str, ...] = ()
            next_id: str | None = None
            if commitment.status is not WakeupStatus.ACTIVE:
                kind, reason = "skipped", "commitment_closed"
            elif case.lifecycle is not CaseLifecycle.MONITORING:
                kind, reason = "skipped", "case_not_monitoring"
            else:
                outcome = decide_recheck(
                    contract,
                    observation,
                    now=now,
                    interval=commitment.due_at - commitment.created_at,
                    rounds_done=self._ledger.consecutive_rounds_in_transaction(
                        cur, commitment, RECHECK_SOURCE_PREFIX
                    ),
                    max_rounds=self._max_rounds,
                )
                kind, reason, unmet = outcome.kind.value, outcome.reason_code, outcome.unmet
                next_id = self._apply(
                    cur, context, case, commitment, outcome, observation, contract, now
                )
            self._claims.save_in_transaction(
                cur, complete_claim(stored.claim, run_id=identity.run_id), stored
            )
            record_recheck_result(
                cur,
                commitment=commitment,
                run_id=identity.run_id,
                outcome=kind,
                reason_code=reason,
                unmet=unmet,
                next_commitment_id=next_id,
                decided_at=now,
                source_coverage=coverage if kind != "skipped" else None,
            )
        return self._done(identity.run_id)

    def _apply(
        self,
        cur: Any,
        context: RunContext,
        case: ManagerCase,
        commitment: WakeupCommitment,
        outcome: RecheckOutcome,
        observation: RecheckObservation,
        contract: CompletionContract,
        now: datetime,
    ) -> str | None:
        """판정을 업무와 원장에 반영한다. monitoring 유지일 때 새 약속 ID 를 돌려준다."""

        identity = context.identity
        run_ref = f"manager-run:{identity.run_id}"
        evidence_ref = f"manager-recheck:{identity.run_id}"
        key = f"{RECHECK_SOURCE_PREFIX}{commitment.commitment_id}"
        event_id = case_event_id(identity.tenant_id, key)
        occurred_at = max(now, case.updated_at)
        if outcome.kind is RecheckOutcomeKind.KEEP_MONITORING:
            assert outcome.next_check_at is not None
            updated = self._save(
                cur,
                reschedule_manager_case_recheck(
                    case=case,
                    expected_tenant_id=case.tenant_id,
                    expected_store_id=case.store_id,
                    next_check_at=outcome.next_check_at,
                    run_ref=run_ref,
                    evidence_ref=evidence_ref,
                    event_id=event_id,
                    idempotency_key=key,
                    occurred_at=occurred_at,
                ),
                case,
            )
            return self._ledger.schedule_case_monitoring_in_transaction(
                cur,
                updated,
                source_ref=key,
                created_by=identity.actor_id,
                now=now,
                reason_code="recheck_scheduled",
            ).commitment_id
        resolve = outcome.kind is RecheckOutcomeKind.RESOLVE
        evidence = None
        if resolve:
            assert observation.result_fact is not None
            # 🔒 소비를 먼저 기록한다. 업무가 monitoring 을 떠나면 0145 트리거가 남은 active
            #    약속을 취소하므로, 완료 회차는 취소가 아니라 소비로 닫힌다.
            self._ledger.consume_in_transaction(cur, commitment, now=now)
            evidence = CompletionEvidence(facts=frozenset({observation.result_fact}))
        self._save(
            cur,
            transition_manager_case(
                case=case,
                expected_tenant_id=case.tenant_id,
                expected_store_id=case.store_id,
                target=CaseLifecycle.RESOLVED if resolve else CaseLifecycle.NEEDS_TAKEOVER,
                event_id=event_id,
                idempotency_key=key,
                actor_type="manager_agent",
                actor_ref=run_ref,
                occurred_at=occurred_at,
                run_refs=(run_ref,),
                evidence_refs=(evidence_ref,),
                completion_contract=contract if resolve else None,
                completion_evidence=evidence,
            ),
            case,
        )
        return None

    def _before_apply(
        self,
        cur: Any,
        stored: StoredWakeupClaim | None,
        commitment: WakeupCommitment,
        run_id: str,
    ) -> DriveOutcome | None:
        """연결된 회차만 반영한다. 그 밖의 상태는 원천을 읽지 않고 끝내거나 큐로 돌려보낸다."""

        if stored is None:
            raise InvalidValue("recheck run has no claimed occurrence")
        claim = stored.claim
        if claim.run_id is None and claim.status is WakeupClaimStatus.CLAIMED:
            if commitment.status is WakeupStatus.ACTIVE:
                # 연결 전에 worker 가 죽어 run 만 남은 경우다. 재claim 이 같은 멱등 키로 이
                # run 을 연결할 때까지 큐로 돌려보낸다. 실패로 끝내면 회차가 사람에게 넘어간다.
                return DriveOutcome(done=False, event_name="manager_recheck_waiting_link")
            # 연결 전에 약속이 닫혔다(예: 점주가 업무를 인계받음). 재claim 이 일어나지 않으므로
            # 기다리면 run 이 끝나지 않는다. claim 을 닫고 아무것도 반영하지 않고 끝낸다.
            self._claims.save_in_transaction(
                cur, hold_claim_for_attention(claim, error_code="commitment_closed"), stored
            )
            return self._done(run_id)
        if claim.run_id is not None and claim.run_id != run_id:
            raise InvalidValue("another run is linked to this recheck occurrence")
        if claim.status is WakeupClaimStatus.LINKED:
            return None
        # done 은 이미 반영한 회차의 재실행이고, attention 은 사람에게 넘긴 회차다.
        return self._done(run_id)

    def _observe(
        self, context: RunContext, scope: Any, commitment: WakeupCommitment
    ) -> tuple[RecheckObservation, CompletionContract, str | None]:
        """접수자의 현재 권한으로 완료 계약과 원천을 읽는다. 권한을 잃으면 원천을 읽지 않는다."""

        identity = context.identity
        try:
            contract = self._targets.completion_contract(
                commitment, actor_id=identity.actor_id, role=identity.actor_role
            )
            data = self._sources.read(identity, scope)
        except PermissionDenied:
            # 판정은 권한 상실을 먼저 보므로 빈 계약은 쓰이지 않는다.
            return RecheckObservation(False, False, (), None), CompletionContract(), None
        missing = tuple(str(value) for value in data["missing_inputs"])
        complete = data["coverage"] == "complete" and not missing
        observation = RecheckObservation(
            owner_access=True,
            stale=data["coverage"] == "stale",
            missing_inputs=missing,
            result_fact=MANAGER_RESULT_FACTS[data["feature_id"]] if complete else None,
        )
        return observation, contract, str(data["coverage"])

    def _save(self, cur: Any, change: CaseChange, case: ManagerCase) -> ManagerCase:
        return self._cases.compare_and_set_in_transaction(
            cur, change, case.version, GucTenantScope(case.tenant_id), store_id=case.store_id
        )

    def _transaction(self, tenant_id: str) -> AbstractContextManager[Any]:
        return tenant_transaction(self._connect, tenant_id)

    @staticmethod
    def _done(run_id: str) -> DriveOutcome:
        return DriveOutcome(
            done=True, event_name="manager_rechecked", payload_ref=f"manager-recheck:{run_id}"
        )
