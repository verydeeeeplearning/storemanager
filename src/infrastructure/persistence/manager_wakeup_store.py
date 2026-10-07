"""PLAN68 K06 재개 약속 소비 단계의 Postgres 어댑터 (D68-18).

tick 의 소비 단계(`ConsumeManagerWakeups`)가 쓰는 세 포트를 구현한다. claim 은 tenant 범위
트랜잭션에서 CAS 로 기록하고, 접수자 확인은 현재 멤버십과 매장 범위를 사람 세션으로 다시
검증하며, 사람에게 넘기는 단계는 claim 과 업무 전이와 결과 기록을 한 트랜잭션에서 한다.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Protocol, cast
from uuid import NAMESPACE_URL, uuid5

from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity, ProductRole
from src.domain.entities.manager_case import CompletionContract, transition_manager_case
from src.domain.entities.manager_intent import ManagerIntentPayload
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.entities.wakeup_claim import (
    AttentionRecoveryPolicy,
    WakeupClaim,
    WakeupClaimStatus,
    hold_claim_for_attention,
    link_claim_run,
    release_claim,
)
from src.domain.entities.wakeup_commitment import CASE_MONITORING_RECHECK, WakeupCommitment
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports.manager_wakeups import DueWakeup, RecheckTarget
from src.domain.services.manager_responsibility_round import round_business_date
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_case_repository import (
    ManagerCaseConflict,
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.manager_intent_acceptance_repository import (
    decode_accepted_snapshot,
)
from src.infrastructure.persistence.manager_intent_repository import (
    work_evidence_business_dates,
)
from src.infrastructure.persistence.manager_recurring_acceptance_owner import (
    decode_parent_snapshot,
)
from src.infrastructure.persistence.manager_repository_access import (
    PostgresManagerRepositoryAccess,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import (
    PostgresWakeupClaims,
    StoredWakeupClaim,
    db_now,
)

ConnFactory = Callable[[], Any]


@contextmanager
def tenant_transaction(connect: ConnFactory, tenant_id: str) -> Iterator[Any]:
    """tenant 범위 GUC 를 적용한 트랜잭션 1개의 커서를 연다."""

    with connect() as conn, conn.transaction():
        GucTenantScope(tenant_id).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            yield cur


def case_event_id(tenant_id: str, key: str) -> str:
    """재확인이 남기는 업무 사건의 ID. 같은 회차의 재실행은 같은 ID 를 얻는다."""

    return str(uuid5(NAMESPACE_URL, f"store-os:{tenant_id}:{key}"))


def record_recheck_result(
    cur: Any,
    *,
    commitment: WakeupCommitment,
    run_id: str | None,
    outcome: str,
    reason_code: str,
    unmet: tuple[str, ...],
    next_commitment_id: str | None,
    decided_at: datetime,
    source_coverage: str | None = None,
    source_read_state: str | None = None,
    source_digest: str | None = None,
) -> None:
    """회차마다 결과 1행을 남긴다. 같은 회차의 재실행은 처음 기록을 유지한다.

    `source_coverage` 는 원천을 읽은 회차만 갖는다. 읽지 않은 회차(권한 상실, 사람에게 넘김)는
    비워 두므로 '조회 성공' 과 '조회하지 않음' 이 섞이지 않는다. PLAN68 K07 의 조회 상태와
    digest 도 같은 규칙을 따른다. 조회 실패 회차는 상태만 있고 digest 는 없다.
    """

    cur.execute(
        "INSERT INTO agent_manager_recheck_results(tenant_id,commitment_id,case_id,run_id,"
        "outcome,reason_code,unmet,next_commitment_id,decided_at,source_coverage,"
        "source_read_state,source_digest) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
        "ON CONFLICT (tenant_id,commitment_id) DO NOTHING",
        (
            commitment.tenant_id,
            commitment.commitment_id,
            commitment.subject_id,
            run_id,
            outcome,
            reason_code,
            list(unmet),
            next_commitment_id,
            decided_at,
            source_coverage,
            source_read_state,
            source_digest,
        ),
    )


class HandoverRecorder(Protocol):
    def __call__(
        self,
        cur: Any,
        commitment: WakeupCommitment,
        *,
        run_id: str | None,
        handed_over: bool,
        reason_code: str,
        now: datetime,
    ) -> None: ...


def _record_recheck_handover(
    cur: Any,
    commitment: WakeupCommitment,
    *,
    run_id: str | None,
    handed_over: bool,
    reason_code: str,
    now: datetime,
) -> None:
    record_recheck_result(
        cur,
        commitment=commitment,
        run_id=run_id,
        outcome="needs_takeover" if handed_over else "skipped",
        reason_code=reason_code,
        unmet=(),
        next_commitment_id=None,
        decided_at=now,
    )


@dataclass(frozen=True, slots=True)
class _AcceptedWork:
    reviewed: ManagerIntentPayload
    store_id: str
    actor_id: str
    role: str
    business_date: date | None


class _TenantTransactions:
    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory
        self._claims = PostgresWakeupClaims()

    def _transaction(self, tenant_id: str) -> AbstractContextManager[Any]:
        return tenant_transaction(self._connect, tenant_id)

    def _current(self, cur: Any, due: DueWakeup) -> StoredWakeupClaim:
        current = self._claims.get_in_transaction(cur, due.claim.tenant_id, due.claim.commitment_id)
        if current is None or current.version != due.version:
            raise ManagerCaseConflict("the wakeup claim changed after it was claimed")
        return current


class PostgresManagerWakeupClaims(_TenantTransactions):
    """`ManagerWakeupClaimsPort`: claim, link, release 를 각각 짧은 트랜잭션으로 기록한다.

    PLAN68 K08-A: 같은 단계를 재판단 목적에도 쓴다. 목적마다 인스턴스를 따로 만든다.
    """

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        purpose: str = CASE_MONITORING_RECHECK,
        attention_policy: AttentionRecoveryPolicy | None = None,
    ):
        super().__init__(conn_factory)
        self._purpose = purpose
        self._attention_policy = (
            AttentionRecoveryPolicy() if attention_policy is None else attention_policy
        )

    def claim_due(
        self,
        tenant_id: str,
        *,
        owner: str,
        lease_seconds: int,
        limit: int,
        max_attempts: int,
    ) -> list[DueWakeup]:
        with self._transaction(tenant_id) as cur:
            claimed = self._claims.claim_due_in_transaction(
                cur,
                tenant_id,
                owner=owner,
                lease_seconds=lease_seconds,
                limit=limit,
                max_attempts=max_attempts,
                purpose=self._purpose,
                attention_policy=self._attention_policy,
            )
        return [
            DueWakeup(item.commitment, item.stored.claim, item.stored.version) for item in claimed
        ]

    def link(self, due: DueWakeup, *, owner: str, run_id: str) -> None:
        self._move(
            due,
            lambda claim, now: link_claim_run(
                claim, owner=owner, generation=due.claim.claim_generation, run_id=run_id, now=now
            ),
        )

    def release(self, due: DueWakeup, *, owner: str, error_code: str) -> None:
        self._move(
            due,
            lambda claim, now: release_claim(
                claim,
                owner=owner,
                generation=due.claim.claim_generation,
                error_code=error_code,
                now=now,
            ),
        )

    def _move(self, due: DueWakeup, change: Callable[[WakeupClaim, datetime], WakeupClaim]) -> None:
        with self._transaction(due.claim.tenant_id) as cur:
            current = self._current(cur, due)
            self._claims.save_in_transaction(cur, change(current.claim, db_now(cur)), current)


class PostgresManagerRecheckTargets(_TenantTransactions):
    """`ManagerRecheckTargetPort`: 접수자의 현재 권한으로만 재확인 대상을 확정한다."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        super().__init__(conn_factory)
        self._access = PostgresManagerRepositoryAccess(conn_factory)

    def resolve(self, commitment: WakeupCommitment) -> RecheckTarget:
        accepted = self._accepted(commitment)
        return RecheckTarget(
            tenant_id=commitment.tenant_id,
            case_id=commitment.subject_id,
            store_id=accepted.store_id,
            owner_actor_id=accepted.actor_id,
            owner_role=accepted.role,
            feature_id=accepted.reviewed.feature_id,
            business_date=(
                accepted.business_date.isoformat() if accepted.business_date is not None else None
            ),
        )

    def completion_contract(
        self, commitment: WakeupCommitment, *, actor_id: str, role: str
    ) -> CompletionContract:
        """재확인 run 의 접수자가 지금도 그 업무의 접수자일 때만 완료 계약을 돌려준다."""

        accepted = self._accepted(commitment)
        if (accepted.actor_id, accepted.role) != (actor_id, role):
            raise PermissionDenied("the recheck run no longer acts for the work's acceptor")
        return accepted.reviewed.completion_contract

    def _accepted(self, commitment: WakeupCommitment) -> _AcceptedWork:
        tenant_id, store_id = commitment.tenant_id, commitment.store_id
        lookup = (tenant_id, commitment.commitment_id)
        with self._transaction(tenant_id) as cur:
            # 🔒 조회 함수는 claim 중인 active 회차의 업무에 대해서만 행을 돌려준다(0148).
            #    일회 접수 업무가 아니면 반복 책임 회차의 자식 업무로 찾는다(0175).
            cur.execute("SELECT * FROM app.manager_recheck_owner(%s,%s)", lookup)
            owner, read_review = cur.fetchone(), _single_case_review
            if owner is None:
                cur.execute("SELECT * FROM app.manager_round_child_owner(%s,%s)", lookup)
                owner, read_review = cur.fetchone(), _round_child_review
        if owner is None or owner["role"] is None or str(owner["store_id"]) != store_id:
            raise PermissionDenied("the acceptor no longer holds a manager role for this work")
        actor_id, role = str(owner["accepted_by"]), str(owner["role"])
        scope = ManagerWorkScope(tenant_id, store_id)
        # 🔒 멤버십과 매장 범위는 여기서 다시 확인한다. 조회 함수가 돌려준 역할은 후보일 뿐이다.
        actor = self._access.resolve_human(
            ProductIdentity(tenant_id, actor_id, cast(ProductRole, role), store_id), scope=scope
        )
        with self._access.session(scope, actor) as cur:
            reviewed, business_date = read_review(cur, commitment, str(owner["snapshot_id"]))
        return _AcceptedWork(reviewed, store_id, actor_id, role, business_date)


def _single_case_review(
    cur: Any, commitment: WakeupCommitment, snapshot_id: str
) -> tuple[ManagerIntentPayload, date | None]:
    """일회 접수 업무의 검토와 업무 날짜를 접수자 세션으로 읽는다. 날짜는 작업 증거에서 구한다."""

    cur.execute(
        "SELECT payload FROM agent_accepted_intent_snapshots "
        "WHERE tenant_id=%s AND snapshot_id=%s AND store_id=%s",
        (commitment.tenant_id, snapshot_id, commitment.store_id),
    )
    row = cur.fetchone()
    if row is None:
        raise PermissionDenied("the accepted work is no longer readable by its acceptor")
    snapshot = decode_accepted_snapshot(row["payload"])
    dates = work_evidence_business_dates(
        cur, commitment.tenant_id, {snapshot.snapshot_id: snapshot.reviewed_payload.basis}
    )
    return snapshot.reviewed_payload, dates.get(snapshot.snapshot_id)


def _round_child_review(
    cur: Any, commitment: WakeupCommitment, snapshot_id: str
) -> tuple[ManagerIntentPayload, date | None]:
    """반복 책임 회차 자식 업무의 검토와 업무 날짜를 접수자 세션으로 읽는다(PLAN68 회차).

    🔒 회차 기록이 이 자식 업무와 그 검토를 지금도 연결해야 하므로, 조회 함수의 답은 후보로만
       쓴다. 업무 날짜는 그 회차의 한국 날짜다(D5). 접수의 비공개 작업 증거는 이미 지워졌을 수
       있으므로 날짜를 거기서 다시 구하지 않는다.
    """

    cur.execute(
        "SELECT s.payload,o.slot_at FROM agent_accepted_responsibility_snapshots s "
        "JOIN agent_responsibility_rounds o "
        "ON o.tenant_id=s.tenant_id AND o.snapshot_id=s.snapshot_id "
        "WHERE s.tenant_id=%s AND s.snapshot_id=%s AND s.store_id=%s AND o.case_id=%s",
        (commitment.tenant_id, snapshot_id, commitment.store_id, commitment.subject_id),
    )
    row = cur.fetchone()
    if row is None:
        raise PermissionDenied("the accepted responsibility is no longer readable by its acceptor")
    snapshot = decode_parent_snapshot(row["payload"])
    return snapshot.reviewed_payload, round_business_date(row["slot_at"])


class PostgresManagerRecheckHandover(_TenantTransactions):
    """`ManagerRecheckHandoverPort`: claim 을 닫고 업무를 needs_takeover 로 옮긴다.

    업무가 monitoring 을 떠나면 0145 트리거가 같은 트랜잭션에서 약속을 취소한다. 업무가 이미
    monitoring 이 아니면 claim 만 닫고 결과를 skipped 로 남긴다.
    """

    def __init__(
        self,
        conn_factory: ConnFactory,
        cases: PostgresManagerCaseRepository,
        *,
        record: HandoverRecorder | None = None,
    ) -> None:
        super().__init__(conn_factory)
        self._cases = cases
        # PLAN68 K08-A: 재판단 회차는 자기 결과 표에 남긴다. 기본값은 재확인 결과 표다.
        self._record = record or _record_recheck_handover

    def hand_over(self, due: DueWakeup, *, reason_code: str) -> None:
        commitment = due.commitment
        tenant_id, store_id = commitment.tenant_id, commitment.store_id
        with self._transaction(tenant_id) as cur:
            current = self._current(cur, due)
            if current.claim.status is not WakeupClaimStatus.ATTENTION:
                self._claims.save_in_transaction(
                    cur, hold_claim_for_attention(current.claim, error_code=reason_code), current
                )
            scope = GucTenantScope(tenant_id)
            case = self._cases.lock_in_transaction(
                cur, commitment.subject_id, scope, store_id=store_id
            )
            now = db_now(cur)
            outcome, reason = "skipped", "case_not_monitoring"
            if case.lifecycle is CaseLifecycle.MONITORING:
                key = f"wakeup-handover:{commitment.commitment_id}"
                change = transition_manager_case(
                    case=case,
                    expected_tenant_id=tenant_id,
                    expected_store_id=store_id,
                    target=CaseLifecycle.NEEDS_TAKEOVER,
                    event_id=case_event_id(tenant_id, key),
                    idempotency_key=key,
                    actor_type="manager_agent",
                    actor_ref=f"wakeup:{commitment.commitment_id}",
                    occurred_at=max(now, case.updated_at),
                    evidence_refs=(f"manager-recheck-result:{commitment.commitment_id}",),
                )
                self._cases.compare_and_set_in_transaction(
                    cur, change, case.version, scope, store_id=store_id
                )
                outcome, reason = "needs_takeover", reason_code
            self._record(
                cur,
                commitment,
                run_id=current.claim.run_id,
                handed_over=outcome == "needs_takeover",
                reason_code=reason,
                now=now,
            )
