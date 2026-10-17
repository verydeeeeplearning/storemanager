"""매니저의 동적 Decision 호출 기록 (PLAN71 R2, DEC-16).

호출 전에 요청을 쓰고(`begin`), 응답을 받으면 같은 행을 채운다(`complete`, `fail`). 상한은
run, 목표, 매장에 걸리며 같은 숫자를 데이터베이스 트리거가 다시 확인한다. 근거 발췌 원문은
저장하지 않고 해시만 저장한다. 같은 호출 ID의 재전송은 저장된 결과를 돌려주고, 응답 전에 멈춘
호출은 한정된 횟수만 같은 ID로 다시 시도한다.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from hashlib import sha256
from typing import TYPE_CHECKING, Any, cast

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_decision_request import (
    AnswerState,
    DecisionOutcome,
    DecisionRequestSpec,
    QuestionResult,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.domain.interfaces.ports.manager_decision_calls import (
    MAX_ATTEMPTS,
    MAX_CALLS_PER_GOAL_DAY,
    MAX_CALLS_PER_RUN,
    MAX_CALLS_PER_STORE_DAY,
    BeganCall,
    DecisionCallRefusal,
    DecisionCallStatus,
    StoredDecisionCall,
)
from src.domain.services.korea_time import kst_date
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.manager_agent_operational_sources import (
    bind_operational_actor,
)
from src.infrastructure.persistence.manager_goal_criteria import goal_id_of
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now

if TYPE_CHECKING:
    from src.domain.interfaces.ports.manager_decision_calls import ManagerDecisionCallPort

_COLUMNS = (
    "call_id::text AS call_id, request_digest, status, attempts, outcome, reason, shown, "
    "ordinal, business_date"
)


def spec_record(spec: DecisionRequestSpec) -> dict[str, Any]:
    """요청의 기록 모양. 근거 발췌는 해시로만 남기고 가정은 개수만 남긴다."""
    return {
        "point": spec.decision_point,
        "use": spec.use.value,
        "facts": [
            {"source_ref": f.source_ref, "excerpt_sha256": sha256(f.excerpt.encode()).hexdigest()}
            for f in spec.facts
        ],
        "assumption_count": len(spec.assumptions),
        "questions": [
            {
                "name": q.name,
                "kind": q.kind,
                "instructions": q.instructions,
                "options": [{"label": o.label, "description": o.description} for o in q.options],
            }
            for q in spec.questions
        ],
    }


def outcome_record(outcome: DecisionOutcome) -> list[dict[str, Any]]:
    return [
        {
            "name": r.name,
            "kind": r.kind,
            "state": r.state.value,
            "probability": r.probability,
            "choice": r.choice,
            "probabilities": [[label, p] for label, p in r.probabilities],
            "score": r.score,
            "level_probabilities": [[label, p] for label, p in r.level_probabilities],
        }
        for r in outcome.results
    ]


def outcome_from_record(record: list[dict[str, Any]]) -> DecisionOutcome:
    return DecisionOutcome(
        tuple(
            QuestionResult(
                name=item["name"],
                kind=item["kind"],
                state=AnswerState(item["state"]),
                probability=item["probability"],
                choice=item["choice"],
                probabilities=tuple((str(v), float(p)) for v, p in item["probabilities"]),
                score=item["score"],
                level_probabilities=tuple(
                    (str(v), float(p)) for v, p in item["level_probabilities"]
                ),
            )
            for item in record
        )
    )


def _stored(row: dict[str, Any]) -> StoredDecisionCall:
    return StoredDecisionCall(
        call_id=row["call_id"],
        digest=row["request_digest"],
        status=DecisionCallStatus(row["status"]),
        attempts=int(row["attempts"]),
        outcome=None if row["outcome"] is None else outcome_from_record(row["outcome"]),
        reason=row["reason"],
        shown=bool(row["shown"]),
    )


class PostgresManagerDecisionCalls:
    def __init__(
        self,
        connect: Callable[[], Any],
        resolve_access: Callable[[RunContext], ConversationAccess],
        metadata: Any,
        *,
        retention_policy_ref: str,
        retention_seconds: int,
    ) -> None:
        if not retention_policy_ref.strip() or not 3600 <= retention_seconds <= 31_536_000:
            raise InvalidValue("decision call records require bounded operational retention")
        self._connect, self._resolve_access, self._metadata = connect, resolve_access, metadata
        self._retention_ref, self._retention_seconds = retention_policy_ref, retention_seconds

    @contextmanager
    def _session(self, context: RunContext) -> Iterator[tuple[Any, ConversationAccess, str]]:
        access = self._resolve_access(context)
        store_id = context.identity.store_id
        if store_id is None:
            raise PermissionDenied("decision call requires its actual store")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                require_store_in_scope(cur, access, store_id)
                # 저장소 범위 정책이 읽는 점주 바인딩. 지금 유효한 멤버십이 없으면 여기서 거절한다.
                bind_operational_actor(cur, access, str(store_id), self._metadata)
                yield cur, access, str(store_id)

    # --- 호출 전 ---------------------------------------------------------------------------

    def begin(
        self, context: RunContext, spec: DecisionRequestSpec, call_id: str, *, shown: bool
    ) -> BeganCall:
        with self._session(context) as (cur, access, store_id):
            cur.execute(
                f"SELECT {_COLUMNS} FROM agent_manager_decision_calls "
                "WHERE tenant_id=%s AND call_id=%s FOR UPDATE",
                (access.tenant_id, call_id),
            )
            existing = cur.fetchone()
            if existing is not None:
                return self._resume(cur, access.tenant_id, spec, existing)
            prior = self._prior_same_request(cur, access.tenant_id, context.identity.run_id, spec)
            if prior is not None:
                stored = _stored(prior)
                if stored.status is DecisionCallStatus.UNAVAILABLE:
                    return BeganCall(stored, repeat_of=stored)
                return BeganCall(stored, existing=True)
            return self._insert(cur, access, store_id, context, spec, call_id, shown)

    def _resume(
        self, cur: Any, tenant_id: str, spec: DecisionRequestSpec, row: dict[str, Any]
    ) -> BeganCall:
        if row["request_digest"] != spec.digest:
            raise ManagerContractConflict("the same decision call carries a changed request")
        stored = _stored(row)
        if stored.status is not DecisionCallStatus.REQUESTED:
            return BeganCall(stored, existing=True)
        if stored.attempts >= MAX_ATTEMPTS:
            cur.execute(
                "UPDATE agent_manager_decision_calls SET status='unavailable',"
                "reason='attempts_exhausted',completed_at=%s WHERE tenant_id=%s AND call_id=%s",
                (db_now(cur), tenant_id, stored.call_id),
            )
            return BeganCall(None, DecisionCallRefusal.ATTEMPTS_EXHAUSTED, existing=True)
        cur.execute(
            "UPDATE agent_manager_decision_calls SET attempts=attempts+1 "
            "WHERE tenant_id=%s AND call_id=%s",
            (tenant_id, stored.call_id),
        )
        return BeganCall(
            StoredDecisionCall(
                stored.call_id,
                stored.digest,
                stored.status,
                stored.attempts + 1,
                shown=stored.shown,
            ),
            existing=True,
        )

    @staticmethod
    def _prior_same_request(
        cur: Any, tenant_id: str, run_id: str, spec: DecisionRequestSpec
    ) -> dict[str, Any] | None:
        """같은 run이 같은 요청으로 이미 끝낸 호출. 문구를 그대로 반복해도 상한만 쓰지 않는다."""
        cur.execute(
            f"SELECT {_COLUMNS} FROM agent_manager_decision_calls "
            "WHERE tenant_id=%s AND run_id=%s AND request_digest=%s AND status<>'requested' "
            "ORDER BY ordinal LIMIT 1",
            (tenant_id, run_id, spec.digest),
        )
        return cur.fetchone()

    def _insert(  # noqa: PLR0913
        self,
        cur: Any,
        access: ConversationAccess,
        store_id: str,
        context: RunContext,
        spec: DecisionRequestSpec,
        call_id: str,
        shown: bool,
    ) -> BeganCall:
        tenant_id, run_id = access.tenant_id, context.identity.run_id
        case_id = cast(
            str | None, context.identity.authority_context.get("manager_case_id") or None
        )
        goal_id = self._goal_of(cur, tenant_id, case_id)
        now = db_now(cur)
        business_date = kst_date(now)
        in_run, refusal = self._limit(cur, tenant_id, store_id, run_id, goal_id, business_date)
        if refusal is not None:
            return BeganCall(None, refusal)
        ordinal = in_run + 1
        cur.execute(
            "INSERT INTO agent_manager_decision_calls(tenant_id,call_id,store_id,run_id,"
            "tool_call_ref,ordinal,case_id,goal_id,acting_for_actor_id,use,spec,request_digest,"
            "shown,status,attempts,business_date,created_at,expires_at,retention_policy_ref) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'requested',1,%s,%s,%s,%s)",
            (
                tenant_id,
                call_id,
                store_id,
                run_id,
                f"decision:{call_id}",
                ordinal,
                case_id,
                goal_id,
                access.actor_id,
                spec.use.value,
                Jsonb(spec_record(spec)),
                spec.digest,
                shown,
                business_date,
                now,
                now + timedelta(seconds=self._retention_seconds),
                self._retention_ref,
            ),
        )
        return BeganCall(
            StoredDecisionCall(call_id, spec.digest, DecisionCallStatus.REQUESTED, 1, shown=shown)
        )

    @staticmethod
    def _goal_of(cur: Any, tenant_id: str, case_id: str | None) -> str | None:
        if case_id is None:
            return None
        cur.execute(
            "SELECT goal_ref FROM manager_cases WHERE tenant_id=%s AND case_id=%s",
            (tenant_id, case_id),
        )
        row = cur.fetchone()
        return None if row is None else goal_id_of(row["goal_ref"])

    @staticmethod
    def _limit(  # noqa: PLR0913
        cur: Any,
        tenant_id: str,
        store_id: str,
        run_id: str,
        goal_id: str | None,
        business_date: Any,
    ) -> tuple[int, DecisionCallRefusal | None]:
        """이 run에서 이미 부른 횟수와, 상한을 넘었다면 그 이유.

        데이터베이스 트리거가 같은 숫자를 직렬화된 잠금 안에서 다시 확인한다. 여기서는 모델에게
        이유를 돌려주려고 먼저 센다.
        """
        cur.execute(
            "SELECT count(*) AS n FROM agent_manager_decision_calls "
            "WHERE tenant_id=%s AND run_id=%s",
            (tenant_id, run_id),
        )
        in_run = int(cur.fetchone()["n"])
        cur.execute(
            "SELECT count(*) FILTER (WHERE goal_id=%s) AS in_goal, count(*) AS in_store "
            "FROM agent_manager_decision_calls "
            "WHERE tenant_id=%s AND store_id=%s AND business_date=%s",
            (goal_id, tenant_id, store_id, business_date),
        )
        counts = cur.fetchone()
        if in_run >= MAX_CALLS_PER_RUN:
            return in_run, DecisionCallRefusal.RUN_LIMIT
        if goal_id is not None and int(counts["in_goal"]) >= MAX_CALLS_PER_GOAL_DAY:
            return in_run, DecisionCallRefusal.GOAL_DAY_LIMIT
        if int(counts["in_store"]) >= MAX_CALLS_PER_STORE_DAY:
            return in_run, DecisionCallRefusal.STORE_DAY_LIMIT
        return in_run, None

    # --- 호출 후 ---------------------------------------------------------------------------

    def complete(
        self, context: RunContext, call_id: str, outcome: DecisionOutcome
    ) -> StoredDecisionCall:
        return self._finish(
            context,
            call_id,
            "status='answered',outcome=%s,completed_at=%s",
            lambda now: (Jsonb(outcome_record(outcome)), now),
        )

    def fail(self, context: RunContext, call_id: str, reason: str) -> StoredDecisionCall:
        return self._finish(
            context,
            call_id,
            "status='unavailable',reason=%s,completed_at=%s",
            lambda now: (reason, now),
        )

    def _finish(
        self, context: RunContext, call_id: str, assignment: str, values: Callable[[Any], tuple]
    ) -> StoredDecisionCall:
        with self._session(context) as (cur, access, _store):
            cur.execute(
                f"UPDATE agent_manager_decision_calls SET {assignment} "
                "WHERE tenant_id=%s AND call_id=%s AND status='requested' "
                f"RETURNING {_COLUMNS}",
                (*values(db_now(cur)), access.tenant_id, call_id),
            )
            row = cur.fetchone()
            if row is None:
                cur.execute(
                    f"SELECT {_COLUMNS} FROM agent_manager_decision_calls "
                    "WHERE tenant_id=%s AND call_id=%s",
                    (access.tenant_id, call_id),
                )
                row = cur.fetchone()
            if row is None:
                raise PermissionDenied("decision call to finish was never recorded")
            return _stored(row)


if TYPE_CHECKING:

    def _conformance(adapter: PostgresManagerDecisionCalls) -> ManagerDecisionCallPort:
        return adapter
