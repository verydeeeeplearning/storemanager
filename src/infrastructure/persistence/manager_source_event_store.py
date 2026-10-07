"""PLAN68 K07 원천 사건 inbox의 Postgres 어댑터.

영수증 claim·상태 기록은 tenant 범위 CAS로 한다.
대상 업무 조회는 원천별 0151/0168 함수와, 반복 책임 회차 자식용 0176 함수를 쓴다.
서비스 주체가 사건을 기록하고 Case CAS와 재개 원장을 함께 저장한다.
0150의 due 검사와 맞추기 위해 DB 시계를 쓴다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from typing import Any

from src.domain.entities.manager_case import (
    advance_manager_case_recheck,
    await_manager_case_source_data,
)
from src.domain.entities.manager_events import ManagerEvent
from src.domain.entities.source_event_receipt import (
    MENU_COSTS_SOURCE,
    SALES_SOURCE,
    SCHEDULE_VACANCY_SOURCE,
    SourceEventReceipt,
    SourceReceiptStatus,
    claim_receipt,
    complete_receipt,
    defer_receipt,
    quarantine_receipt,
    source_payload_hash,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.manager_source_events import (
    ROUND_IN_PROGRESS,
    TARGET_CHANGED,
    RoutedSourceTarget,
    TargetRoundState,
)
from src.domain.services.korea_time import KST
from src.domain.services.manager_event_mapping import (
    SourceDataMove,
    SourceEventTarget,
    source_data_move,
    source_event_commitment_ref,
)
from src.domain.value_objects.manager import CaseLifecycle, CaseOwnerKind
from src.infrastructure.persistence.manager_case_repository import (
    ManagerCaseConflict,
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.manager_event_repository import (
    PostgresManagerEventRepository,
)
from src.infrastructure.persistence.manager_repository_access import (
    PostgresManagerRepositoryAccess,
)
from src.infrastructure.persistence.manager_wakeup_store import (
    case_event_id,
    tenant_transaction,
)
from src.infrastructure.persistence.source_event_receipts import (
    menu_cost_receipt_payload,
    sales_receipt_payload,
    vacancy_reply_receipt_payload,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

ConnFactory = Callable[[], Any]

#: 앞당긴 재확인의 due. 원장 트리거가 due_at>created_at 를 요구하므로 0보다 커야 한다.
ADVANCE_DELAY = timedelta(seconds=1)
_CREATED_BY = "manager-source-events"

_RECEIPT_COLUMNS = (
    "tenant_id,receipt_id,store_id,source,source_row_id,business_date,actor_ref,payload_hash,"
    "status,claim_generation,attempts,lease_owner,lease_until,available_at,outcome,error_code,"
    "created_at"
)


def _decode(row: dict[str, Any]) -> SourceEventReceipt:
    return SourceEventReceipt(
        tenant_id=str(row["tenant_id"]),
        receipt_id=str(row["receipt_id"]),
        store_id=str(row["store_id"]),
        source=row["source"],
        source_row_id=str(row["source_row_id"]),
        business_date=row["business_date"],
        actor_ref=row["actor_ref"],
        payload_hash=row["payload_hash"],
        status=SourceReceiptStatus(row["status"]),
        claim_generation=row["claim_generation"],
        attempts=row["attempts"],
        lease_owner=row["lease_owner"],
        lease_until=row["lease_until"],
        available_at=row["available_at"],
        outcome=row["outcome"],
        error_code=row["error_code"],
        created_at=row["created_at"],
    )


def _write(cur: Any, receipt: SourceEventReceipt, current: SourceEventReceipt) -> None:
    """도메인이 만든 다음 상태를 기록한다. 읽은 뒤 다른 worker 가 바꿨으면 충돌이다."""

    cur.execute(
        "UPDATE agent_source_event_receipts SET status=%s,claim_generation=%s,attempts=%s,"
        "lease_owner=%s,lease_until=%s,available_at=%s,outcome=%s,error_code=%s,"
        "updated_at=greatest(updated_at,clock_timestamp()) "
        "WHERE tenant_id=%s AND receipt_id=%s AND status=%s AND claim_generation=%s",
        (
            receipt.status.value,
            receipt.claim_generation,
            receipt.attempts,
            receipt.lease_owner,
            receipt.lease_until,
            receipt.available_at,
            receipt.outcome,
            receipt.error_code,
            receipt.tenant_id,
            receipt.receipt_id,
            current.status.value,
            current.claim_generation,
        ),
    )
    if cur.rowcount != 1:
        raise ManagerCaseConflict("the source receipt changed concurrently")


class PostgresSourceReceiptInbox:
    """`SourceReceiptInboxPort`: 영수증 claim 과 상태 기록, 원천 행 대조."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def claim_due(
        self,
        tenant_id: str,
        *,
        owner: str,
        lease_seconds: int,
        limit: int,
        max_attempts: int,
    ) -> list[SourceEventReceipt]:
        """due 인 영수증을 오래된 순서로 잠그고 claim 한다. 잠긴 행은 건너뛴다."""

        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        with tenant_transaction(self._connect, tenant_id) as cur:
            now = db_now(cur)
            cur.execute(
                f"SELECT {_RECEIPT_COLUMNS} FROM agent_source_event_receipts "
                "WHERE tenant_id=%s AND ((status='pending' AND available_at<=%s) "
                "OR (status='processing' AND lease_until<=%s)) "
                "ORDER BY available_at,receipt_id LIMIT %s FOR UPDATE SKIP LOCKED",
                (tenant_id, now, now, limit),
            )
            claimed: list[SourceEventReceipt] = []
            for current in [_decode(row) for row in cur.fetchall()]:
                receipt = claim_receipt(
                    current,
                    owner=owner,
                    now=now,
                    lease_seconds=lease_seconds,
                    max_attempts=max_attempts,
                )
                _write(cur, receipt, current)
                claimed.append(receipt)
            return claimed

    def source_mismatch(self, receipt: SourceEventReceipt) -> str | None:
        with tenant_transaction(self._connect, receipt.tenant_id) as cur:
            if receipt.source == MENU_COSTS_SOURCE:
                cur.execute(
                    "SELECT store_id::text AS store_id,menu_id,name,unit_cost_krw,sell_price_krw,"
                    "effective_from FROM menu_costs WHERE tenant_id=%s AND id=%s",
                    (receipt.tenant_id, receipt.source_row_id),
                )
                row = cur.fetchone()
                if row is None:
                    return "source_row_missing"
                payload = menu_cost_receipt_payload(
                    menu_id=row["menu_id"],
                    name=row["name"],
                    unit_cost_krw=row["unit_cost_krw"],
                    sell_price_krw=row["sell_price_krw"],
                    effective_from=row["effective_from"],
                )
                day = row["effective_from"]
            elif receipt.source == SALES_SOURCE:
                cur.execute(
                    "SELECT store_id::text AS store_id,menu_id,units_sold,business_date "
                    "FROM sales WHERE tenant_id=%s AND id=%s",
                    (receipt.tenant_id, receipt.source_row_id),
                )
                row = cur.fetchone()
                if row is None:
                    return "source_row_missing"
                payload = sales_receipt_payload(
                    menu_id=row["menu_id"],
                    units_sold=row["units_sold"],
                    business_date=row["business_date"],
                )
                day = row["business_date"]
            elif receipt.source == SCHEDULE_VACANCY_SOURCE:
                cur.execute(
                    "SELECT a.store_id::text AS store_id,a.vacancy_id::text AS vacancy_id,"
                    "a.artifact_kind,a.payload,a.actor_id,a.actor_role,a.subject_staff_id,"
                    "v.store_id::text AS vacancy_store_id,"
                    "v.shift_start_at "
                    "FROM schedule_vacancy_artifacts a JOIN schedule_vacancies v "
                    "ON v.tenant_id=a.tenant_id AND v.id=a.vacancy_id "
                    "WHERE a.tenant_id=%s AND a.id=%s",
                    (receipt.tenant_id, receipt.source_row_id),
                )
                row = cur.fetchone()
                if row is None:
                    return "source_row_missing"
                if row["store_id"] != row["vacancy_store_id"]:
                    return "source_scope_mismatch"
                if (
                    row["actor_role"] != "staff"
                    or row["actor_id"] != row["subject_staff_id"]
                    or row["subject_staff_id"] != receipt.actor_ref
                ):
                    return "source_actor_mismatch"
                try:
                    payload = vacancy_reply_receipt_payload(
                        vacancy_id=row["vacancy_id"],
                        artifact_kind=row["artifact_kind"],
                        payload=row["payload"],
                    )
                except (InvalidValue, TypeError, ValueError):
                    return "source_payload_invalid"
                day = row["shift_start_at"].astimezone(KST).date()
            else:
                return "unsupported_source"
        if row["store_id"] != receipt.store_id or day != receipt.business_date:
            return "source_scope_mismatch"
        if source_payload_hash(payload) != receipt.payload_hash:
            return "payload_hash_mismatch"
        return None

    def complete(self, receipt: SourceEventReceipt, *, owner: str, outcome: str) -> None:
        with tenant_transaction(self._connect, receipt.tenant_id) as cur:
            current = self._lock(cur, receipt)
            done = complete_receipt(
                current,
                owner=owner,
                generation=receipt.claim_generation,
                now=db_now(cur),
                outcome=outcome,
            )
            _write(cur, done, current)

    def defer(
        self, receipt: SourceEventReceipt, *, owner: str, retry_seconds: int, reason_code: str
    ) -> None:
        with tenant_transaction(self._connect, receipt.tenant_id) as cur:
            current = self._lock(cur, receipt)
            waiting = defer_receipt(
                current,
                owner=owner,
                generation=receipt.claim_generation,
                now=db_now(cur),
                retry_after=timedelta(seconds=retry_seconds),
                reason_code=reason_code,
            )
            _write(cur, waiting, current)

    def quarantine(self, receipt: SourceEventReceipt, *, error_code: str) -> None:
        with tenant_transaction(self._connect, receipt.tenant_id) as cur:
            current = self._lock(cur, receipt)
            if current.claim_generation != receipt.claim_generation:
                raise ManagerCaseConflict("another worker took the source receipt")
            _write(cur, quarantine_receipt(current, error_code=error_code), current)

    @staticmethod
    def _lock(cur: Any, receipt: SourceEventReceipt) -> SourceEventReceipt:
        cur.execute(
            f"SELECT {_RECEIPT_COLUMNS} FROM agent_source_event_receipts "
            "WHERE tenant_id=%s AND receipt_id=%s FOR UPDATE",
            (receipt.tenant_id, receipt.receipt_id),
        )
        row = cur.fetchone()
        if row is None:
            raise ManagerCaseConflict("the source receipt is not visible")
        return _decode(row)


class PostgresSourceEventTargets:
    """`SourceEventTargetsPort`: 원천별 F05(0151) 또는 정확한 F03 회신 업무(0168)를 돌려준다.

    PLAN68 회차: F05 원천은 반복 책임 회차의 자식 업무(0176)에도 닿는다. F03 회신은 회차 자식
    업무에 닿지 않는다(D6). 연락 준비가 일회 접수 업무만 읽어 회차 자식 업무를 이름으로 가진
    회신이 생길 수 없기 때문이다.
    """

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def find(self, receipt: SourceEventReceipt) -> list[RoutedSourceTarget]:
        with tenant_transaction(self._connect, receipt.tenant_id) as cur:
            if receipt.source == SCHEDULE_VACANCY_SOURCE:
                cur.execute(
                    "SELECT * FROM app.manager_schedule_reply_targets(%s,%s,%s)",
                    (receipt.tenant_id, receipt.store_id, receipt.source_row_id),
                )
                return [_routed_target(row) for row in cur.fetchall()]
            if receipt.source not in {MENU_COSTS_SOURCE, SALES_SOURCE}:
                return []
            lookup = (receipt.tenant_id, receipt.store_id, receipt.business_date)
            cur.execute("SELECT * FROM app.manager_source_event_targets(%s,%s,%s)", lookup)
            single = [_routed_target(row) for row in cur.fetchall()]
            cur.execute(
                "SELECT * FROM app.manager_round_child_source_event_targets(%s,%s,%s)", lookup
            )
            return single + [_routed_target(row, round_child=True) for row in cur.fetchall()]


def _routed_target(row: dict[str, Any], *, round_child: bool = False) -> RoutedSourceTarget:
    """0151·0168·0176 이 같은 열로 돌려준 행 하나를 대상 업무로 바꾼다."""
    return RoutedSourceTarget(
        SourceEventTarget(
            case_id=str(row["case_id"]),
            intent_id=str(row["intent_id"]),
            store_id=str(row["store_id"]),
            business_date=row["business_date"],
            lifecycle=CaseLifecycle(row["lifecycle"]),
            owner_kind=CaseOwnerKind(row["owner_kind"]),
            case_version=row["version"],
            active_commitment_id=(
                str(row["active_commitment_id"])
                if row["active_commitment_id"] is not None
                else None
            ),
            round_child=round_child,
        ),
        TargetRoundState(row["round_state"]),
    )


class PostgresSourceEventPublisher:
    """`SourceEventPublisherPort`: 정규화된 사건을 서비스 주체로 기록한다.

    🔒 서비스 주체(`proactive_service_principals`)가 없는 tenant 에서는 단계가 영수증을 claim
       하지 않는다(`available`). 사람 세션을 빌려 기록하지 않는다.
    """

    def __init__(
        self, access: PostgresManagerRepositoryAccess, events: PostgresManagerEventRepository
    ) -> None:
        self._access, self._events = access, events

    def available(self, tenant_id: str) -> bool:
        try:
            self._access.resolve_service(tenant_id)
        except PermissionDenied:
            return False
        return True

    def publish(self, event: ManagerEvent) -> None:
        actor = self._access.resolve_service(event.scope.tenant_id)
        self._events.append(event, actor=actor)


class PostgresSourceDataCases:
    """`SourceDataCasePort`: 업무 CAS 와 원장 약속을 한 트랜잭션에서 기록한다."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        cases: PostgresManagerCaseRepository,
        ledger: PostgresWakeupLedger,
    ) -> None:
        self._connect, self._cases, self._ledger = conn_factory, cases, ledger

    def advance(self, receipt: SourceEventReceipt, target: SourceEventTarget) -> str:
        return self._move(receipt, target, advance=True)

    def await_data(self, receipt: SourceEventReceipt, target: SourceEventTarget) -> str:
        return self._move(receipt, target, advance=False)

    def _move(
        self, receipt: SourceEventReceipt, target: SourceEventTarget, *, advance: bool
    ) -> str:
        source_ref = source_event_commitment_ref(receipt.receipt_id, target.case_id)
        scope = GucTenantScope(receipt.tenant_id)
        with tenant_transaction(self._connect, receipt.tenant_id) as cur:
            cur.execute(
                "SELECT 1 FROM agent_wakeup_commitments WHERE tenant_id=%s "
                "AND purpose='case_monitoring_recheck' AND source_ref=%s",
                (receipt.tenant_id, source_ref),
            )
            if cur.fetchone() is not None:
                return "already_applied"
            if advance:
                blocked = self._lock_active_round(cur, receipt, target)
                if blocked is not None:
                    return blocked
            case = self._cases.lock_in_transaction(
                cur, target.case_id, scope, store_id=receipt.store_id
            )
            now = db_now(cur)
            occurred_at = max(now, case.updated_at)
            next_check_at = occurred_at + ADVANCE_DELAY
            # 조회 뒤 업무 상태가 바뀌었으면 이동하지 않고 대상을 다시 조회하게 한다.
            current = replace(target, lifecycle=case.lifecycle, owner_kind=case.owner_kind)
            expected = SourceDataMove.ADVANCE if advance else SourceDataMove.AWAIT_DATA
            if source_data_move(current) is not expected:
                return TARGET_CHANGED
            if advance and case.next_check_at is not None and case.next_check_at <= next_check_at:
                return "unchanged"
            move = advance_manager_case_recheck if advance else await_manager_case_source_data
            change = move(
                case=case,
                expected_tenant_id=receipt.tenant_id,
                expected_store_id=receipt.store_id,
                next_check_at=next_check_at,
                evidence_ref=f"source-receipt:{receipt.receipt_id}",
                event_id=case_event_id(receipt.tenant_id, source_ref),
                idempotency_key=source_ref,
                occurred_at=occurred_at,
            )
            updated = self._cases.compare_and_set_in_transaction(
                cur, change, case.version, scope, store_id=receipt.store_id
            )
            self._ledger.schedule_case_monitoring_in_transaction(
                cur,
                updated,
                source_ref=source_ref,
                created_by=_CREATED_BY,
                now=now,
                reason_code="source_data_arrived" if advance else "source_data_awaited",
            )
            return "advanced" if advance else "awaiting"

    @staticmethod
    def _lock_active_round(
        cur: Any, receipt: SourceEventReceipt, target: SourceEventTarget
    ) -> str | None:
        """활성 재개 약속을 잠그고 회차 상태를 본다. 앞당길 수 있으면 None, 아니면 사유 코드."""

        # 🔒 약속을 먼저 잠근다. K06 claim 도 `FOR UPDATE OF c SKIP LOCKED` 로 같은 행을 잠그므로
        #    두 단계는 같은 회차를 동시에 바꾸지 않는다. 다만 잠금 대기 중에 K06 이 claim 을
        #    commit 하면 이 조회의 claim 값이 갱신 전일 수 있다. 그 경우의 실제 보호는 아래
        #    `_move` 의 due 재확인이다. claim 된 회차는 이미 due 이므로 앞당길 시각보다 이르고,
        #    따라서 이동하지 않는다('unchanged'). 이 검사를 옮기면 보호가 사라진다.
        cur.execute(
            "SELECT k.status,k.lease_until,k.run_id,"
            "EXISTS(SELECT 1 FROM graph_runs r WHERE r.tenant_id=k.tenant_id "
            "AND r.run_id=k.run_id AND r.status IN ('completed','failed','timed_out',"
            "'budget_exhausted','cancelled','approval_rejected','policy_denied',"
            "'model_blocked','policy_drift')) AS run_ended "
            "FROM agent_wakeup_commitments w LEFT JOIN agent_wakeup_claims k "
            "ON k.tenant_id=w.tenant_id AND k.commitment_id=w.commitment_id "
            "WHERE w.tenant_id=%s AND w.subject_kind='manager_case' AND w.subject_id=%s "
            "AND w.purpose='case_monitoring_recheck' AND w.status='active' "
            "FOR UPDATE OF w",
            (receipt.tenant_id, target.case_id),
        )
        active = cur.fetchone()
        if active is None:
            return "no_active_commitment"
        if active["status"] == "claimed" or (
            active["status"] == "linked" and not active["run_ended"]
        ):
            return ROUND_IN_PROGRESS
        if active["status"] is not None:
            return "round_needs_person"
        return None
