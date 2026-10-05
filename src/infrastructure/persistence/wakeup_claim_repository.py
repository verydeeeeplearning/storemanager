"""PLAN68 K06 재개 약속 claim 의 Postgres 어댑터.

전이 규칙은 도메인(`wakeup_claim`)이 정하고, 이 파일은 같은 트랜잭션에서 CAS 로 기록한다. DB
트리거가 같은 전이를 한 번 더 강제한다(`0147_manager_wakeup_claims.sql`). 시각은 DB 시계를
쓴다. 그 이유는 삽입 트리거가 due 판정에 `clock_timestamp()` 를 쓰기 때문이다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from src.domain.entities.wakeup_claim import (
    DEFAULT_MAX_CLAIM_ATTEMPTS,
    AttentionRecoveryPolicy,
    WakeupClaim,
    WakeupClaimStatus,
    claim_wakeup,
    hold_claim_for_attention,
    reserve_attention_recovery,
)
from src.domain.entities.wakeup_commitment import (
    CASE_MONITORING_RECHECK,
    WAKEUP_PURPOSES,
    WakeupCommitment,
)
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.persistence.manager_case_repository import ManagerCaseConflict
from src.infrastructure.persistence.wakeup_repository import (
    COMMITMENT_COLUMNS,
    decode_commitment,
)

_CLAIM_COLUMNS = (
    "tenant_id,commitment_id,status,claim_generation,attempts,lease_owner,lease_until,run_id,"
    "error_code,attention_attempts,attention_retry_at,version"
)
#: graph_runs 종료 상태. 이 상태의 run 은 더 이상 재확인 결과를 반영하지 않는다.
_ENDED_RUN_STATUSES = sorted(status.value for status in TERMINAL_STATES)
_ALIASED_COMMITMENT_COLUMNS = ",".join(f"c.{name}" for name in COMMITMENT_COLUMNS.split(","))


@dataclass(frozen=True, slots=True)
class StoredWakeupClaim:
    claim: WakeupClaim
    version: int


@dataclass(frozen=True, slots=True)
class ClaimedWakeup:
    commitment: WakeupCommitment
    stored: StoredWakeupClaim


def _decode(row: dict[str, Any]) -> StoredWakeupClaim:
    claim = WakeupClaim(
        tenant_id=str(row["tenant_id"]),
        commitment_id=str(row["commitment_id"]),
        status=WakeupClaimStatus(row["status"]),
        claim_generation=row["claim_generation"],
        attempts=row["attempts"],
        lease_owner=row["lease_owner"],
        lease_until=row["lease_until"],
        run_id=str(row["run_id"]) if row["run_id"] is not None else None,
        error_code=row["error_code"],
        attention_attempts=row["attention_attempts"],
        attention_retry_at=row["attention_retry_at"],
    )
    return StoredWakeupClaim(claim, row["version"])


def db_now(cur: Any) -> datetime:
    cur.execute("SELECT clock_timestamp() AS now")
    value: datetime = cur.fetchone()["now"]
    return value


class PostgresWakeupClaims:
    """due 회차를 claim 하고 그 수명을 기록한다. 모든 쓰기는 호출자의 트랜잭션 안에서 한다."""

    def claim_due_in_transaction(
        self,
        cur: Any,
        tenant_id: str,
        *,
        owner: str,
        lease_seconds: int,
        limit: int,
        max_attempts: int = DEFAULT_MAX_CLAIM_ATTEMPTS,
        purpose: str = CASE_MONITORING_RECHECK,
        attention_policy: AttentionRecoveryPolicy | None = None,
    ) -> list[ClaimedWakeup]:
        """due 인 active 약속을 ready 시각 순서로 잠그고 claim 한다.

        잠긴 약속은 건너뛰므로(SKIP LOCKED) 두 worker 가 같은 회차를 맡지 않는다. 시도를 다 쓴
        회차는 attention 으로 닫혀 결과에 포함되며, 호출자가 업무를 사람에게 넘긴다.

        attention 은 별도 횟수·backoff 안에서만 다시 배정하며, 인계 전에 같은 claim Tx 에서
        admission 을 저장한다. 상한이 소진돼도 active 미결은 남는다. 연결된 run 이 결과를
        반영하지 못하고 끝난 회차도 attention 으로 닫고 첫 admission 을 저장한다.
        """

        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        if purpose not in WAKEUP_PURPOSES:
            raise ValueError("claim purpose is unavailable")
        if attention_policy is None:
            attention_policy = AttentionRecoveryPolicy()
        if not isinstance(attention_policy, AttentionRecoveryPolicy):
            raise ValueError("attention recovery requires a bounded policy")
        selected_at = db_now(cur)
        cur.execute(
            f"SELECT {_ALIASED_COMMITMENT_COLUMNS} FROM agent_wakeup_commitments c "
            "LEFT JOIN agent_wakeup_claims k "
            "ON k.tenant_id=c.tenant_id AND k.commitment_id=c.commitment_id "
            "WHERE c.tenant_id=%s AND c.status='active' AND c.purpose=%s AND c.due_at<=%s "
            "AND (k.commitment_id IS NULL OR (k.status='claimed' AND k.lease_until<=%s) "
            "OR (k.status='attention' AND k.attention_attempts<%s "
            "AND (k.attention_retry_at IS NULL OR k.attention_retry_at<=%s)) "
            "OR (k.status='linked' AND EXISTS("
            "SELECT 1 FROM graph_runs r WHERE r.tenant_id=k.tenant_id AND r.run_id=k.run_id "
            "AND r.status=ANY(%s)))) "
            "ORDER BY COALESCE(k.attention_retry_at,c.due_at),c.due_at,c.commitment_id "
            "LIMIT %s FOR UPDATE OF c SKIP LOCKED",
            (
                tenant_id,
                purpose,
                selected_at,
                selected_at,
                attention_policy.max_attempts,
                selected_at,
                _ENDED_RUN_STATUSES,
                limit,
            ),
        )
        commitments = [decode_commitment(row) for row in cur.fetchall()]
        claimed: list[ClaimedWakeup] = []
        for commitment in commitments:
            current = self.get_in_transaction(cur, tenant_id, commitment.commitment_id)
            # The SELECT may wait for a lock. Admission uses a fresh DB time; a reversal or
            # a now-future retry cannot spend metadata or produce a handover item.
            now = db_now(cur)
            if now < selected_at or now < commitment.due_at:
                continue
            if current is not None and current.claim.status is WakeupClaimStatus.ATTENTION:
                if current.claim.attention_attempts >= attention_policy.max_attempts or (
                    current.claim.attention_retry_at is not None
                    and now < current.claim.attention_retry_at
                ):
                    continue
                stored = current
            elif current is not None and current.claim.status is WakeupClaimStatus.LINKED:
                ended = hold_claim_for_attention(current.claim, error_code="run_ended_unapplied")
                stored = self._write(cur, ended, current, now)
            else:
                claim = claim_wakeup(
                    current.claim if current is not None else None,
                    commitment,
                    owner=owner,
                    now=now,
                    lease_seconds=lease_seconds,
                    max_attempts=max_attempts,
                )
                stored = self._write(cur, claim, current, now)
            if stored.claim.status is WakeupClaimStatus.ATTENTION:
                reserved = reserve_attention_recovery(
                    stored.claim, now=now, policy=attention_policy
                )
                stored = self._write(cur, reserved, stored, now)
            claimed.append(ClaimedWakeup(commitment, stored))
        return claimed

    def get_in_transaction(
        self, cur: Any, tenant_id: str, commitment_id: str
    ) -> StoredWakeupClaim | None:
        cur.execute(
            f"SELECT {_CLAIM_COLUMNS} FROM agent_wakeup_claims "
            "WHERE tenant_id=%s AND commitment_id=%s",
            (tenant_id, commitment_id),
        )
        row = cur.fetchone()
        return _decode(row) if row is not None else None

    def save_in_transaction(
        self, cur: Any, claim: WakeupClaim, current: StoredWakeupClaim
    ) -> StoredWakeupClaim:
        """도메인이 만든 다음 claim 상태를 CAS 로 기록한다(link, release, complete, attention)."""

        return self._write(cur, claim, current, db_now(cur))

    def _write(
        self,
        cur: Any,
        claim: WakeupClaim,
        current: StoredWakeupClaim | None,
        now: datetime,
    ) -> StoredWakeupClaim:
        values = (
            claim.status.value,
            claim.claim_generation,
            claim.attempts,
            claim.lease_owner,
            claim.lease_until,
            claim.run_id,
            claim.error_code,
            claim.attention_attempts,
            claim.attention_retry_at,
        )
        if current is None:
            cur.execute(
                f"INSERT INTO agent_wakeup_claims({_CLAIM_COLUMNS},created_at,updated_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1,%s,%s) "
                f"ON CONFLICT DO NOTHING RETURNING {_CLAIM_COLUMNS}",
                (claim.tenant_id, claim.commitment_id, *values, now, now),
            )
        else:
            cur.execute(
                "UPDATE agent_wakeup_claims SET status=%s,claim_generation=%s,attempts=%s,"
                "lease_owner=%s,lease_until=%s,run_id=%s,error_code=%s,"
                "attention_attempts=%s,attention_retry_at=%s,version=version+1,"
                "updated_at=%s WHERE tenant_id=%s AND commitment_id=%s AND version=%s "
                f"RETURNING {_CLAIM_COLUMNS}",
                (*values, now, claim.tenant_id, claim.commitment_id, current.version),
            )
        row = cur.fetchone()
        if row is None:
            raise ManagerCaseConflict("the wakeup claim changed concurrently")
        return _decode(row)
