"""목표의 계획 head CAS와 단계 generation (PLAN71 R2, RT-01).

계획 수정은 파생 업무를 부모 run의 도구로 열고 닫는 한 번의 채택이다. 채택은 읽은 head에 대해서만
성립하고, 한 트랜잭션에서 다음을 함께 확정한다.

1. 새 revision 행과 head 이동. 같은 부모 revision의 두 번째 채택은 데이터베이스 제약에서도 막힌다.
2. 취소하는 단계의 Case 취소와 단계의 generation 증가. 취소된 Case의 run은 더 이상 현재가 아니다.
3. 더하는 단계의 파생 업무 전체(자식 Case, wake, 바인딩, run)와 단계 행.

도중에 하나라도 실패하면 모두 되돌린다. 응답만 유실되면 같은 채택 키로 기존 결과를 읽는다. 단계를
여는 위임이나 한도가 거절하면 계획은 바뀌지 않고, 그 이유를 돌려준다.
"""

from __future__ import annotations

from datetime import datetime
from hashlib import sha256
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.manager_case import transition_manager_case
from src.domain.entities.manager_derived_task import DerivedTaskRefusal
from src.domain.entities.manager_plan_revision import (
    ADOPTION_KEY_MAX_LENGTH,
    PlanChange,
    PlanRefusal,
    PlanState,
    PlanStep,
    StepState,
    decide_plan_adoption,
    step_digest,
    step_is_current,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.entities.source_event_receipt import source_payload_hash
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerRepositoryActor, RunContext
from src.domain.interfaces.ports.manager_goal_plan import PlanResult, PlanSnapshot, PlanStepView
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_agent_operational_sources import bind_operational_actor
from src.infrastructure.persistence.manager_case_repository import ManagerCaseConflict
from src.infrastructure.persistence.manager_goal_criteria import goal_id_of
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.interfaces.ports.manager_goal_plan import ManagerGoalPlanPort
    from src.infrastructure.persistence.manager_derived_tasks import PostgresManagerDerivedTasks

_STEP_COLUMNS = (
    "s.step_id::text AS step_id, s.task_id::text AS task_id, "
    "s.child_case_id::text AS child_case_id, "
    "s.digest, s.generation, s.state, s.added_in_revision, s.cancelled_in_revision, "
    "s.feature_id, t.work_summary"
)


class _Rolled(Exception):
    """채택을 되돌리고 이유만 호출자에게 전한다."""

    def __init__(self, refusal: PlanRefusal | None, opening: DerivedTaskRefusal | None = None):
        super().__init__("plan adoption rolled back")
        self.refusal, self.opening = refusal, opening


def change_digest(change: PlanChange, expected_revision: int) -> str:
    return source_payload_hash(
        {
            "expected_revision": expected_revision,
            "add": sorted(step_digest(request) for request in change.add),
            "cancel": sorted(change.cancel),
        }
    )


def _opening_key(adoption_key: str, index: int) -> str:
    """단계를 여는 파생 업무의 도구 호출 신원. 채택 키가 같으면 같은 업무를 가리킨다."""
    return f"plan:{sha256(adoption_key.encode()).hexdigest()[:48]}:{index}"


class PostgresManagerGoalPlan:
    def __init__(self, derived: PostgresManagerDerivedTasks) -> None:
        self._derived = derived
        self._sources = derived._sources
        self._cases = derived._cases

    # --- 읽기 ------------------------------------------------------------------------------

    def read(self, context: RunContext) -> PlanSnapshot:
        case_id = context.identity.authority_context.get("manager_case_id")
        if not isinstance(case_id, str) or not case_id:
            raise PermissionDenied("a plan is read from its server-bound Case")
        with self._derived.command(context, case_id) as (cur, access, source):
            goal_id = self._goal(source)
            return self._snapshot(cur, access.tenant_id, goal_id)

    def step_current(
        self, context: RunContext, *, step_id: str, generation: int, digest: str
    ) -> bool:
        """늦게 도착한 판단이 지금 활성인 그 단계의, 그 generation과 digest에 대한 것인가."""
        case_id = context.identity.authority_context.get("manager_case_id")
        if not isinstance(case_id, str) or not case_id:
            raise PermissionDenied("a plan step is checked from its server-bound Case")
        with self._derived.command(context, case_id) as (cur, access, source):
            goal_id = self._goal(source)
            state = self._state(
                cur, access.tenant_id, goal_id, self._head(cur, access.tenant_id, goal_id)
            )
            return step_is_current(state, step_id=step_id, generation=generation, digest=digest)

    @staticmethod
    def _goal(source: Any) -> str:
        goal_id = goal_id_of(source.current_case.goal_ref)
        if goal_id is None:
            raise PermissionDenied("this work belongs to no accepted goal")
        return goal_id

    def _head(self, cur: Any, tenant_id: str, goal_id: str) -> int:
        cur.execute(
            "SELECT head_revision FROM manager_goal_plan_heads WHERE tenant_id=%s AND goal_id=%s",
            (tenant_id, goal_id),
        )
        row = cur.fetchone()
        return 0 if row is None else int(row["head_revision"])

    def _steps(self, cur: Any, tenant_id: str, goal_id: str) -> list[dict[str, Any]]:
        cur.execute(
            f"SELECT {_STEP_COLUMNS} FROM manager_goal_plan_steps s "
            "JOIN agent_manager_derived_tasks t ON t.tenant_id=s.tenant_id AND t.task_id=s.task_id "
            "WHERE s.tenant_id=%s AND s.goal_id=%s ORDER BY s.added_in_revision, s.step_id",
            (tenant_id, goal_id),
        )
        return list(cur.fetchall())

    def _snapshot(self, cur: Any, tenant_id: str, goal_id: str) -> PlanSnapshot:
        head = self._head(cur, tenant_id, goal_id)
        views = tuple(
            PlanStepView(
                row["step_id"],
                row["feature_id"],
                row["work_summary"],
                row["generation"],
                row["digest"],
            )
            for row in self._steps(cur, tenant_id, goal_id)
            if row["state"] == "active"
        )
        return PlanSnapshot(goal_id, head, views)

    def _state(self, cur: Any, tenant_id: str, goal_id: str, head: int) -> PlanState:
        return PlanState(
            goal_id,
            head,
            tuple(
                PlanStep(
                    row["step_id"],
                    row["task_id"],
                    row["child_case_id"],
                    row["digest"],
                    row["generation"],
                    StepState(row["state"]),
                    row["added_in_revision"],
                    row["cancelled_in_revision"],
                )
                for row in self._steps(cur, tenant_id, goal_id)
            ),
        )

    # --- 채택 ------------------------------------------------------------------------------

    def adopt(
        self,
        context: RunContext,
        change: PlanChange,
        *,
        expected_revision: int,
        adoption_key: str,
    ) -> PlanResult:
        if (
            not isinstance(adoption_key, str)
            or not adoption_key.strip()
            or len(adoption_key) > ADOPTION_KEY_MAX_LENGTH
        ):
            raise InvalidValue("plan adoption requires the actual bounded tool call identity")
        case_id = context.identity.authority_context.get("manager_case_id")
        if not isinstance(case_id, str) or not case_id:
            raise PermissionDenied("a plan is revised from its server-bound Case")
        try:
            with self._derived.command(context, case_id) as (cur, access, source):
                return self._adopt(
                    cur, access, source, context, change, expected_revision, adoption_key
                )
        except _Rolled as rolled:
            # 트랜잭션은 이미 되돌려졌다. 지금 계획은 새 읽기 트랜잭션으로 다시 읽는다.
            return PlanResult(False, self.read(context), rolled.refusal, rolled.opening)

    def _adopt(  # noqa: PLR0913
        self,
        cur: Any,
        access: ConversationAccess,
        source: Any,
        context: RunContext,
        change: PlanChange,
        expected_revision: int,
        adoption_key: str,
    ) -> PlanResult:
        tenant_id, store_id = access.tenant_id, str(context.identity.store_id)
        goal_id = self._goal(source)
        digest = change_digest(change, expected_revision)
        cur.execute(
            "SELECT revision, change_digest FROM manager_goal_plan_revisions "
            "WHERE tenant_id=%s AND adoption_key=%s",
            (tenant_id, adoption_key),
        )
        held = cur.fetchone()
        if held is not None:
            if held["change_digest"] != digest:
                raise ManagerContractConflict(
                    "this tool call already adopted a different plan change; a new change "
                    "needs a new call"
                )
            return PlanResult(True, self._snapshot(cur, tenant_id, goal_id), replayed=True)
        now = db_now(cur)
        # head 행은 잠그기 위해 먼저 둔다. 거절되어도 revision 0의 빈 head가 남을 뿐이다.
        cur.execute(
            "INSERT INTO manager_goal_plan_heads(tenant_id,goal_id,store_id,head_revision,"
            "updated_at) VALUES (%s,%s,%s,0,%s) ON CONFLICT (tenant_id,goal_id) DO NOTHING",
            (tenant_id, goal_id, store_id, now),
        )
        cur.execute(
            "SELECT head_revision FROM manager_goal_plan_heads "
            "WHERE tenant_id=%s AND goal_id=%s FOR UPDATE",
            (tenant_id, goal_id),
        )
        head = int(cur.fetchone()["head_revision"])
        state = self._state(cur, tenant_id, goal_id, head)
        decision = decide_plan_adoption(state, change, expected_revision=expected_revision)
        if not decision.adopted or decision.revision is None:
            return PlanResult(False, self._snapshot(cur, tenant_id, goal_id), decision.refusal)
        revision = decision.revision
        cur.execute(
            "INSERT INTO manager_goal_plan_revisions(tenant_id,goal_id,revision,parent_revision,"
            "store_id,adoption_key,change_digest,adopted_run_id,added,cancelled,"
            "acting_for_actor_id,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                tenant_id,
                goal_id,
                revision,
                head,
                store_id,
                adoption_key,
                digest,
                context.identity.run_id,
                len(decision.added),
                len(decision.cancelled),
                access.actor_id,
                now,
            ),
        )
        for step_id in decision.cancelled:
            self._cancel(cur, access, store_id, state, step_id, revision, now)
        for index, request in enumerate(decision.added):
            self._add(
                cur,
                access,
                source,
                context,
                goal_id,
                revision,
                request,
                _opening_key(adoption_key, index),
            )
        cur.execute(
            "UPDATE manager_goal_plan_heads SET head_revision=%s,updated_at=%s "
            "WHERE tenant_id=%s AND goal_id=%s AND head_revision=%s",
            (revision, now, tenant_id, goal_id, head),
        )
        return PlanResult(True, self._snapshot(cur, tenant_id, goal_id))

    def _add(  # noqa: PLR0913
        self,
        cur: Any,
        access: ConversationAccess,
        source: Any,
        context: RunContext,
        goal_id: str,
        revision: int,
        request: Any,
        opening_key: str,
    ) -> None:
        opened = self._derived.open_in_transaction(
            cur, access, source, context, request, opening_key
        )
        if not opened.opened or opened.task_id is None or opened.child_case_id is None:
            raise _Rolled(None, opened.refusal or DerivedTaskRefusal.NOT_DELEGATED)
        cur.execute(
            "INSERT INTO manager_goal_plan_steps(tenant_id,goal_id,step_id,task_id,child_case_id,"
            "store_id,feature_id,digest,generation,state,added_in_revision) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,1,'active',%s)",
            (
                access.tenant_id,
                goal_id,
                str(uuid5(NAMESPACE_URL, f"store-os:plan-step:{opened.task_id}")),
                opened.task_id,
                opened.child_case_id,
                str(context.identity.store_id),
                request.feature_id,
                step_digest(request),
                revision,
            ),
        )

    def _cancel(  # noqa: PLR0913
        self,
        cur: Any,
        access: ConversationAccess,
        store_id: str,
        state: PlanState,
        step_id: str,
        revision: int,
        now: datetime,
    ) -> None:
        step = state.step(step_id)
        assert step is not None  # 결정이 존재하는 활성 단계만 통과시켰다.
        scope = SimpleNamespace(tenant_id=access.tenant_id)
        principal = resolve_platform_service_principal_from_cursor(cur, access.tenant_id)
        case = self._cases.lock_in_transaction(cur, step.child_case_id, scope, store_id=store_id)
        try:
            change = transition_manager_case(
                case=case,
                expected_tenant_id=access.tenant_id,
                expected_store_id=store_id,
                target=CaseLifecycle.CANCELLED,
                event_id=str(
                    uuid5(NAMESPACE_URL, f"store-os:plan-cancel-event:{step_id}:{revision}")
                ),
                idempotency_key=f"plan-cancel:{step_id}:{revision}",
                actor_type="platform_service_account",
                actor_ref=principal.principal_id,
                occurred_at=max(now, case.updated_at),
            )
        except IllegalTransition:
            raise _Rolled(PlanRefusal.STEP_NOT_CANCELLABLE) from None
        service = ManagerRepositoryActor(
            access.tenant_id,
            principal.principal_id,
            "service",
            f"proactive-credential:{principal.credential_version}",
            now,
            principal.revocation_epoch,
        )
        # 서비스가 Case를 취소하고, 점주의 묶음을 되돌려 나머지를 쓴다. 파생 업무를 열 때와 같다.
        self._sources._metadata.bind_in_transaction(
            cur, ManagerWorkScope(access.tenant_id, store_id), service
        )
        try:
            self._cases.compare_and_set_in_transaction(
                cur, change, case.version, scope, store_id=store_id
            )
        except ManagerCaseConflict:
            raise _Rolled(PlanRefusal.STEP_NOT_CANCELLABLE) from None
        finally:
            bind_operational_actor(cur, access, store_id, self._sources._metadata)
        cur.execute(
            "UPDATE manager_goal_plan_steps SET state='cancelled',generation=generation+1,"
            "cancelled_in_revision=%s WHERE tenant_id=%s AND step_id=%s AND state='active' "
            "AND generation=%s",
            (revision, access.tenant_id, step_id, step.generation),
        )
        if cur.rowcount != 1:
            raise _Rolled(PlanRefusal.STEP_NOT_ACTIVE)


if TYPE_CHECKING:

    def _conformance(adapter: PostgresManagerGoalPlan) -> ManagerGoalPlanPort:
        return adapter
