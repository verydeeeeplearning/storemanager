"""Approval/Outbox 멱등 디스패치 (PLAN_27 Task 3, PLAN_01 Phase 6, SPEC §5.5.2).

핵심 불변식:
  - side-effect는 승인 후 outbox dispatch에서만 (interrupt 전 외부호출 0).
  - approve(CAS) + outbox insert가 단일 트랜잭션 (원자성). outbox UNIQUE(approval_request_id)로
    중복 resume이 두 번째 job을 만들 수 없다.
  - outbox UNIQUE(tenant_id, idempotency_key)로 동일 키 1회만 enqueue → 1회 dispatch.
  - 실패 job은 retryable이면 재시도(attempts 상한 후 dead_letter), permanent면 즉시 dead_letter.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

ConnFactory = Callable[[], Connection]
# dispatcher(payload_ref) -> raw_response_ref. 실패는 아래 예외로 신호.
Dispatcher = Callable[[str], str]

MAX_ATTEMPTS = 3


class RetryableDispatchError(Exception):
    """일시적 실패 — 재시도 대상(transient)."""


class PermanentDispatchError(Exception):
    """영구 실패 — 재시도 없이 dead_letter."""


class ApprovalNotApproved(Exception):
    """approved 상태가 아닌 approval을 enqueue 시도 — 미승인 side-effect 차단."""


class OutboxService:
    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def approve_and_enqueue(
        self,
        *,
        approval_request_id: str,
        decided_by: str,
        job_type: str,
        payload_ref: str,
        idempotency_key: str,
        scope: Any,
    ) -> str:
        """approve(pending→approved) CAS + outbox insert를 단일 트랜잭션. 멱등.

        approved 상태가 된(또는 이미 approved인) 경우에만 enqueue한다. rejected/expired/
        cancelled/missing은 ApprovalNotApproved로 거부 — 미승인 side-effect를 차단한다.
        """
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "UPDATE approval_requests SET status='approved', decided_at=now(), "
                    "decided_by=%s WHERE id=%s AND status='pending' RETURNING id",
                    (decided_by, approval_request_id),
                )
                if cur.fetchone() is None:
                    # pending이 아니었음 — 이미 approved(중복 resume)만 enqueue 허용.
                    cur.execute(
                        "SELECT status FROM approval_requests WHERE id=%s", (approval_request_id,)
                    )
                    cur_row = cur.fetchone()
                    if cur_row is None or cur_row["status"] != "approved":
                        status = cur_row["status"] if cur_row else "missing"
                        raise ApprovalNotApproved(
                            f"approval {approval_request_id} enqueue 불가 (status={status})"
                        )
                cur.execute(
                    "INSERT INTO outbox(id, tenant_id, approval_request_id, idempotency_key, "
                    "job_type, payload_ref, status) "
                    "VALUES (gen_random_uuid(), %s, %s, %s, %s, %s, 'pending') "
                    "ON CONFLICT (approval_request_id) DO NOTHING RETURNING id",
                    (scope.tenant_id, approval_request_id, idempotency_key, job_type, payload_ref),
                )
                row = cur.fetchone()
                if row is not None:
                    return str(row["id"])
                # 이미 enqueue됨(중복 resume) → 기존 outbox id 반환(2번째 job 생성 안 함).
                cur.execute(
                    "SELECT id FROM outbox WHERE approval_request_id=%s", (approval_request_id,)
                )
                existing = cur.fetchone()
                assert existing is not None
                return str(existing["id"])

    def enqueue(
        self, *, idempotency_key: str, job_type: str, payload_ref: str, scope: Any
    ) -> str | None:
        """동일 (tenant, idempotency_key)는 1회만 — 중복은 None 반환(side-effect 없음)."""
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "INSERT INTO outbox(id, tenant_id, idempotency_key, job_type, payload_ref, "
                    "status) VALUES (gen_random_uuid(), %s, %s, %s, %s, 'pending') "
                    "ON CONFLICT (tenant_id, idempotency_key) DO NOTHING RETURNING id",
                    (scope.tenant_id, idempotency_key, job_type, payload_ref),
                )
                row = cur.fetchone()
                return str(row["id"]) if row is not None else None

    def dispatch(self, scope: Any, dispatcher: Dispatcher, *, include_failed: bool = False) -> int:
        """pending(+옵션 failed) job을 멱등 dispatch. 성공 수를 반환."""
        statuses = ["pending", "failed"] if include_failed else ["pending"]
        dispatched = 0
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM outbox WHERE status = ANY(%s) ORDER BY created_at "
                    "FOR UPDATE SKIP LOCKED",
                    (statuses,),
                )
                jobs = cur.fetchall()
                for job in jobs:
                    dispatched += self._dispatch_one(cur, job, dispatcher, scope.tenant_id)
        return dispatched

    @staticmethod
    def _dispatch_one(cur: Any, job: dict[str, Any], dispatcher: Dispatcher, tenant_id: str) -> int:
        try:
            raw_ref = dispatcher(job["payload_ref"])
        except PermanentDispatchError:
            cur.execute(
                "UPDATE outbox SET status='dead_letter', attempts=attempts+1 WHERE id=%s",
                (job["id"],),
            )
            return 0
        except RetryableDispatchError:
            attempts = job["attempts"] + 1
            status = "dead_letter" if attempts >= MAX_ATTEMPTS else "failed"
            cur.execute(
                "UPDATE outbox SET status=%s, attempts=%s WHERE id=%s",
                (status, attempts, job["id"]),
            )
            return 0
        cur.execute(
            "UPDATE outbox SET status='dispatched', attempts=attempts+1 WHERE id=%s", (job["id"],)
        )
        # raw/normalized 분리 저장 (provider dedupe).
        cur.execute(
            "INSERT INTO driver_calls(tenant_id, outbox_id, idempotency_key, raw_response_ref, "
            "normalized_ref, status) VALUES (%s, %s, %s, %s, %s, 'ok') "
            "ON CONFLICT (tenant_id, idempotency_key) DO NOTHING",
            (tenant_id, job["id"], job["idempotency_key"], raw_ref, f"norm:{raw_ref}"),
        )
        return 1

    def status_of(self, outbox_id: str, scope: Any) -> str:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute("SELECT status FROM outbox WHERE id=%s", (outbox_id,))
                row = cur.fetchone()
                assert row is not None
                return str(row[0])
