"""PLAN68 반복 책임 회차의 Postgres 어댑터.

tick 의 소비 단계(`ConsumeManagerWakeups`)가 부모의 due 약속을 claim 하면, 접수자의 현재 권한을
다시 확인한 뒤 모델 없는 `round` run 을 만든다. 그 run 은 접수자 세션의 트랜잭션 하나에서 자식
업무를 열고, 서명된 회차 기록 함수(0172)로 회차와 다음 약속을 남기며, claim 을 닫는다. 회차는
부모를 쓰지 않는다. 따라서 사람에게 넘기는 단계도 claim 만 닫는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, cast

from src.application.use_cases.product_actions import ProductIdentity, ProductRole
from src.domain.entities.manager_recurring_acceptance import ManagerAcceptedResponsibilitySnapshot
from src.domain.entities.manager_responsibility import ManagerResponsibility, ManagerWorkScope
from src.domain.entities.wakeup_claim import (
    WakeupClaimStatus,
    complete_claim,
    hold_claim_for_attention,
)
from src.domain.entities.wakeup_commitment import (
    RESPONSIBILITY_ROUND,
    WakeupCommitment,
    WakeupStatus,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.domain.interfaces.ports.manager_wakeups import DueWakeup, ResponsibilityRoundTarget
from src.domain.services.manager_responsibility_round import (
    ResponsibilityRound,
    open_round_case,
    plan_responsibility_round,
)
from src.infrastructure.persistence.manager_case_repository import (
    ManagerCaseConflict,
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.manager_decision_repository import (
    PostgresManagerDecisionRepository,
)
from src.infrastructure.persistence.manager_recurring_acceptance_owner import (
    decode_parent_snapshot,
)
from src.infrastructure.persistence.manager_repository_access import (
    PostgresManagerRepositoryAccess,
)
from src.infrastructure.persistence.manager_responsibility_repository import (
    decode_responsibility,
)
from src.infrastructure.persistence.manager_wakeup_store import ConnFactory, tenant_transaction
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import PostgresWakeupClaims
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

RoundState = Literal["waiting_link", "closed", "owner_access_lost", "no_round", "opened"]


def _transaction_now(cur: Any) -> datetime:
    cur.execute("SELECT transaction_timestamp() AS now")
    value: datetime = cur.fetchone()["now"]
    return value


def _read_round_review(
    cur: Any, scope: ManagerWorkScope, snapshot_id: str, parent_id: str, *, lock: bool = False
) -> tuple[ManagerAcceptedResponsibilitySnapshot, ManagerResponsibility]:
    """접수자 세션으로 승인 검토와 부모를 읽는다. 읽지 못하면 PermissionDenied 를 낸다."""

    cur.execute(
        "SELECT s.payload AS snapshot,r.payload AS parent "
        "FROM agent_accepted_responsibility_snapshots s JOIN agent_responsibilities r "
        "ON r.tenant_id=s.tenant_id AND r.responsibility_id=s.responsibility_id "
        "AND r.accepted_snapshot_id=s.snapshot_id "
        "WHERE s.tenant_id=%s AND s.snapshot_id=%s AND s.store_id=%s AND r.responsibility_id=%s"
        + (" FOR SHARE OF r" if lock else ""),
        (scope.tenant_id, snapshot_id, scope.store_id, parent_id),
    )
    row = cur.fetchone()
    if row is None:
        raise PermissionDenied("the accepted parent is no longer readable by its acceptor")
    return decode_parent_snapshot(row["snapshot"]), decode_responsibility(row["parent"])


class PostgresResponsibilityRoundTargets:
    """`ManagerWakeupTargetPort`: 접수자의 현재 권한으로만 회차 대상을 확정한다."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory
        self._access = PostgresManagerRepositoryAccess(conn_factory)

    def resolve(self, commitment: WakeupCommitment) -> ResponsibilityRoundTarget:
        tenant_id, store_id = commitment.tenant_id, commitment.store_id
        if commitment.purpose != RESPONSIBILITY_ROUND or store_id is None:
            raise InvalidValue("a round target needs a store-scoped parent wakeup")
        with tenant_transaction(self._connect, tenant_id) as cur:
            # 🔒 조회 함수는 claim 중인 active 부모 약속에 대해서만 행을 돌려준다(0172).
            cur.execute(
                "SELECT * FROM app.manager_responsibility_round_owner(%s,%s)",
                (tenant_id, commitment.commitment_id),
            )
            owner = cur.fetchone()
        if (
            owner is None
            or owner["role"] is None
            or str(owner["store_id"]) != store_id
            or str(owner["responsibility_id"]) != commitment.subject_id
        ):
            raise PermissionDenied("the acceptor no longer holds a manager role for this parent")
        actor_id, role = str(owner["accepted_by"]), str(owner["role"])
        scope = ManagerWorkScope(tenant_id, store_id)
        # 🔒 멤버십과 매장 범위는 여기서 다시 확인한다. 조회 함수가 돌려준 역할은 후보일 뿐이다.
        actor = self._access.resolve_human(
            ProductIdentity(tenant_id, actor_id, cast(ProductRole, role), store_id), scope=scope
        )
        with self._access.session(scope, actor) as cur:
            snapshot, _ = _read_round_review(
                cur, scope, str(owner["snapshot_id"]), commitment.subject_id
            )
        return ResponsibilityRoundTarget(
            tenant_id=tenant_id,
            responsibility_id=commitment.subject_id,
            snapshot_id=snapshot.snapshot_id,
            store_id=store_id,
            owner_actor_id=actor_id,
            owner_role=role,
            feature_id=snapshot.reviewed_payload.feature_id,
        )


class PostgresResponsibilityRoundHandover:
    """`ManagerRecheckHandoverPort`: 회차는 부모를 쓰지 않으므로 claim 만 사람 확인으로 닫는다."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory
        self._claims = PostgresWakeupClaims()

    def hand_over(self, due: DueWakeup, *, reason_code: str) -> None:
        tenant_id, commitment_id = due.claim.tenant_id, due.claim.commitment_id
        with tenant_transaction(self._connect, tenant_id) as cur:
            current = self._claims.get_in_transaction(cur, tenant_id, commitment_id)
            if current is None or current.version != due.version:
                raise ManagerCaseConflict("the wakeup claim changed after it was claimed")
            if current.claim.status is not WakeupClaimStatus.ATTENTION:
                self._claims.save_in_transaction(
                    cur, hold_claim_for_attention(current.claim, error_code=reason_code), current
                )


@dataclass(frozen=True, slots=True)
class _Run:
    """`round` run 이 받은 값. run 을 만들 때 고정한 authority 에서만 읽는다."""

    owner: ProductIdentity
    scope: ManagerWorkScope
    run_id: str
    parent_id: str
    snapshot_id: str
    commitment_id: str


def _bound(context: RunContext) -> _Run:
    identity = context.identity
    authority = identity.authority_context
    if identity.store_id is None:
        raise InvalidValue("a round run needs its parent's store")
    return _Run(
        owner=ProductIdentity(
            identity.tenant_id,
            identity.actor_id,
            cast(ProductRole, identity.actor_role),
            identity.store_id,
        ),
        scope=ManagerWorkScope(identity.tenant_id, identity.store_id),
        run_id=identity.run_id,
        parent_id=str(authority["manager_subject_id"]),
        snapshot_id=str(authority["manager_snapshot_id"]),
        commitment_id=str(authority["manager_wakeup_commitment_id"]),
    )


def _round_body(planned: ResponsibilityRound, run: _Run) -> dict[str, Any]:
    return {
        "payload": {
            "scope": {"tenant_id": run.scope.tenant_id, "store_id": run.scope.store_id},
            "responsibility_id": planned.responsibility_id,
            "snapshot_id": planned.snapshot_id,
            "stop_epoch": planned.stop_epoch,
            "ordinal": planned.ordinal,
            "slot_at": planned.slot_at.isoformat(),
            "round_id": planned.round_id,
            "case_id": planned.case_id,
            "commitment_id": run.commitment_id,
            "next_commitment_id": planned.next_commitment_id,
            "run_id": run.run_id,
        }
    }


class PostgresResponsibilityRounds:
    """`round` run 하나를 반영한다. 자식 업무, 회차 기록, 다음 약속, claim 이 한 트랜잭션이다."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        cases: PostgresManagerCaseRepository,
        ledger: PostgresWakeupLedger,
        decisions: PostgresManagerDecisionRepository,
    ) -> None:
        self._connect = conn_factory
        self._access = PostgresManagerRepositoryAccess(conn_factory)
        self._cases, self._ledger, self._decisions = cases, ledger, decisions
        self._claims = PostgresWakeupClaims()

    def open_round(self, context: RunContext) -> RoundState:
        run = _bound(context)
        state = self._gate(run)
        if state is not None:
            return state
        try:
            # 🔒 쓰기 전에 접수자의 현재 권한으로 검토를 읽을 수 있는지 확인한다. 권한을 잃은
            #    접수자를 대신해 자식 업무를 만들지 않고 사람에게 넘긴다.
            actor = self._access.resolve_human(run.owner, scope=run.scope)
            with self._access.session(run.scope, actor) as cur:
                _read_round_review(cur, run.scope, run.snapshot_id, run.parent_id)
        except PermissionDenied:
            self._hold(run, "owner_access_lost")
            return "owner_access_lost"
        tenant_id = run.scope.tenant_id
        with self._access.session(run.scope, actor) as cur:
            # 잠금 순서는 부모 다음 약속이다. 부모를 바꾸는 쓰기도 같은 순서를 따라야 한다.
            snapshot, parent = _read_round_review(
                cur, run.scope, run.snapshot_id, run.parent_id, lock=True
            )
            stored = self._claims.get_in_transaction(cur, tenant_id, run.commitment_id)
            commitment = self._ledger.get_in_transaction(
                cur, tenant_id, run.commitment_id, lock=True
            )
            if (
                stored is None
                or commitment is None
                or stored.claim.status is not WakeupClaimStatus.LINKED
                or stored.claim.run_id != run.run_id
                or commitment.status is not WakeupStatus.ACTIVE
            ):
                raise ManagerCaseConflict("the round occurrence changed after it was checked")
            # 기록 함수(0172)와 같은 트랜잭션 시각으로 회차를 고른다. 따라서 slot 경계에서
            # 두 쪽이 서로 다른 회차를 고르지 않는다.
            now = _transaction_now(cur)
            planned = plan_responsibility_round(snapshot=snapshot, responsibility=parent, now=now)
            if planned is None:
                # 검토 기간이 끝난 뒤에 처리된 약속이다. 자식 없이 약속만 소비한다.
                self._ledger.consume_in_transaction(cur, commitment, now=now)
                outcome: RoundState = "no_round"
            else:
                child = open_round_case(
                    planned, snapshot, opened_at=now, actor_ref=f"manager-run:{run.run_id}"
                )
                self._cases.create_in_transaction(
                    cur, child, GucTenantScope(tenant_id), store_id=run.scope.store_id
                )
                self._decisions.record_responsibility_round_in_transaction(
                    cur, _round_body(planned, run)
                )
                outcome = "opened"
            self._claims.save_in_transaction(
                cur, complete_claim(stored.claim, run_id=run.run_id), stored
            )
        return outcome

    def _gate(self, run: _Run) -> RoundState | None:
        """연결된 회차만 반영한다. 그 밖의 상태는 검토를 읽지 않고 끝내거나 큐로 돌려보낸다."""

        tenant_id = run.scope.tenant_id
        with tenant_transaction(self._connect, tenant_id) as cur:
            commitment = self._ledger.get_in_transaction(
                cur, tenant_id, run.commitment_id, lock=True
            )
            stored = self._claims.get_in_transaction(cur, tenant_id, run.commitment_id)
            if commitment is None or stored is None or commitment.subject_id != run.parent_id:
                raise InvalidValue("the round run has no claimed parent occurrence")
            claim, active = stored.claim, commitment.status is WakeupStatus.ACTIVE
            if claim.status is WakeupClaimStatus.CLAIMED and claim.run_id is None:
                if active:
                    # 연결 전에 worker 가 죽어 run 만 남았다. 재claim 이 이 run 을 연결한다.
                    return "waiting_link"
                self._claims.save_in_transaction(
                    cur, hold_claim_for_attention(claim, error_code="commitment_closed"), stored
                )
                return "closed"
            if claim.run_id is not None and claim.run_id != run.run_id:
                raise InvalidValue("the round occurrence is linked to another run")
            if claim.status is not WakeupClaimStatus.LINKED:
                # 이미 반영한 회차의 재실행이거나, 연결 전에 사람에게 넘긴 회차의 남은 run 이다.
                return "closed"
            if not active:
                self._claims.save_in_transaction(
                    cur, complete_claim(claim, run_id=run.run_id), stored
                )
                return "closed"
        return None

    def _hold(self, run: _Run, reason_code: str) -> None:
        tenant_id = run.scope.tenant_id
        with tenant_transaction(self._connect, tenant_id) as cur:
            stored = self._claims.get_in_transaction(cur, tenant_id, run.commitment_id)
            if (
                stored is not None
                and stored.claim.status is WakeupClaimStatus.LINKED
                and stored.claim.run_id == run.run_id
            ):
                self._claims.save_in_transaction(
                    cur, hold_claim_for_attention(stored.claim, error_code=reason_code), stored
                )
