"""배포가 진행 중 세션을 만나면 (PLAN_61 Phase 7.2).

## 🔴 세션의 판은 **고쳐 쓸 수 없다** — 그래서 전환은 취소다

`0062` 의 트리거가 `template_version`·`template_sha256`·`template_snapshot` 을 동결한다:

    operation session identity is frozen and updates require CAS   (ERRCODE 42501)

`SECURITY INVOKER` 라 superuser 로도 우회되지 않는다. 그것이 옳다 — 세션이 든 판이 실행
도중 바뀌면 사람이 보고 시작한 것과 **다른 것이 집행되고**, 화면에는 아무 차이도 없다.

🔒 그래서 `switch` 는 **취소**다. 옛 세션은 무효가 되고 다음 편성이 새 판으로 연다.
취소는 삭제가 아니라 상태 전이라 모은 증빙도 그대로 남는다.

## ⚠️ 낙관적 잠금을 지킨다

같은 트리거가 `NEW.version <> OLD.version + 1` 도 거부한다. 그러니 `version + 1` 을
**한 문장 안에서** 올린다 — 읽고 나서 쓰면 그 사이의 편집을 덮는다.

## ⚠️ service-role 로 쓴다 — 범위는 `WHERE` 가 전부다

배포는 API 요청 안이지만 이 어댑터는 관리 연결을 받을 수 있다(RLS 우회). 그러면
테넌트를 가르는 것은 질의뿐이라, `tenant_id` 를 빼면 배포 한 번이 **남의 테넌트 세션을
취소한다.** `test_switch_leaves_other_tenants_sessions_alone` 이 그것을 잡는다.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg import Connection

from src.application.use_cases.resolve_work_plan import resolve_work_plan
from src.domain.entities.manager_case import transition_manager_case
from src.domain.entities.work_plan import WorkPlan
from src.domain.entities.work_plan_draft import WorkPlanReview, WorkPlanSessionImpact, _digest
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.operation_session_creation import insert_scheduled_session
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.work_plan_drafts import WorkPlanDraftConflict

ConnFactory = Callable[[], Connection]

#: 진행 중 = 아직 끝나지 않은 것. `closed`·`cancelled` 는 이미 종착이라 건드리지 않는다
#: (`0062` 의 전이표도 그 둘에서 나가는 길을 주지 않는다).
_OPEN_LIFECYCLES = ("scheduled", "open", "collecting", "assessing", "exception")


def capture_session_impacts(
    cur: Any, plan: WorkPlan, repo: Any, *, now: datetime
) -> tuple[WorkPlanSessionImpact, ...]:
    """Caller holds all preview store locks. Row locks cover raw child/FK writers too."""
    cur.execute(
        "SELECT s.*,to_jsonb(s) AS sealed_state FROM operation_sessions s "
        "WHERE tenant_id=%s AND (%s::uuid IS NULL OR store_id=%s::uuid) "
        "AND operation_kind=%s AND lifecycle=ANY(%s) "
        "ORDER BY store_id,session_id LIMIT 1001 FOR UPDATE",
        (plan.tenant_id, plan.store_id, plan.store_id, plan.operation_kind, list(_OPEN_LIFECYCLES)),
    )
    parents = cur.fetchall()
    if len(parents) > 1000:
        from src.domain.errors import InvalidValue

        raise InvalidValue("review supports at most 1000 active sessions")
    eligibility = {}
    result = []
    target_ref = f"template:{plan.template_id}@{plan.version}"
    for row in parents:
        store_id, session_id = str(row["store_id"]), str(row["session_id"])
        if store_id not in eligibility:
            effective = resolve_work_plan(
                repo=repo,
                tenant_id=plan.tenant_id,
                store_id=store_id,
                operation_kind=plan.operation_kind,
                at=now,
            )
            eligibility[store_id] = bool(
                effective
                and effective.plan.template_id == plan.template_id
                and effective.plan.version == plan.version
            )
        cur.execute(
            "SELECT to_jsonb(i) AS body FROM operation_session_items i "
            "WHERE tenant_id=%s AND store_id=%s AND session_id=%s ORDER BY item_id",
            (plan.tenant_id, store_id, session_id),
        )
        items = [item["body"] for item in cur.fetchall()]
        cur.execute(
            "SELECT to_jsonb(e) AS body FROM operation_item_evidence e "
            "WHERE tenant_id=%s AND store_id=%s AND session_id=%s ORDER BY evidence_id",
            (plan.tenant_id, store_id, session_id),
        )
        evidence = [item["body"] for item in cur.fetchall()]
        pinned_ref = f"template:{row['template_id']}@{row['template_version']}"
        result.append(
            WorkPlanSessionImpact(
                session_id=session_id,
                store_id=store_id,
                session_version=row["version"],
                lifecycle=row["lifecycle"],
                business_date=row["business_date"].isoformat(),
                due_at=row["due_at"].isoformat(),
                declaration_ref=pinned_ref,
                content_sha256=row["template_sha256"],
                state_digest=_digest(
                    {"session": row["sealed_state"], "items": items, "evidence": evidence}
                ),
                replacement_eligible=eligibility[store_id] and pinned_ref != target_ref,
            )
        )
    return tuple(result)


def _cancel_replaced_session_cases(
    cur: Any,
    review: WorkPlanReview,
    old: WorkPlanSessionImpact,
    *,
    actor_id: str,
    now: datetime,
) -> None:
    """Retire existing exception projections without inventing completion evidence."""
    scope = GucTenantScope(review.plan.tenant_id)
    repository = PostgresManagerCaseRepository(lambda: cur.connection)
    cur.execute(
        "SELECT case_id::text AS case_id FROM manager_cases "
        "WHERE tenant_id=%s AND store_id=%s AND source_type='operation_session' "
        "AND source_ref=%s AND feature_id='F02' AND kind='exception' "
        "AND lifecycle NOT IN ('resolved','cancelled') ORDER BY case_id FOR UPDATE",
        (review.plan.tenant_id, old.store_id, f"operation-session:{old.session_id}"),
    )
    for row in cur.fetchall():
        case = repository.lock_in_transaction(cur, row["case_id"], scope, store_id=old.store_id)
        # Active/failed cases must stop through the existing takeover transition.
        steps = (
            (CaseLifecycle.NEEDS_TAKEOVER, CaseLifecycle.CANCELLED)
            if case.lifecycle
            in {CaseLifecycle.EXECUTING, CaseLifecycle.MONITORING, CaseLifecycle.FAILED}
            else (CaseLifecycle.CANCELLED,)
        )
        for target in steps:
            event_id = str(
                uuid5(
                    NAMESPACE_URL,
                    f"hq-switch-case:{review.review_id}:{case.case_id}:{target.value}",
                )
            )
            change = transition_manager_case(
                case=case,
                expected_tenant_id=review.plan.tenant_id,
                expected_store_id=old.store_id,
                target=target,
                event_id=event_id,
                idempotency_key=f"hq-switch-case:{event_id}",
                actor_type="product_user",
                actor_ref=actor_id,
                occurred_at=max(now, case.updated_at),
                canonical_refs=(f"hq-work-plan-review:{review.review_id}",),
            )
            case = repository.compare_and_set_in_transaction(
                cur, change, case.version, scope, store_id=old.store_id
            )


def replace_reviewed_sessions(
    cur: Any,
    review: WorkPlanReview,
    *,
    actor_id: str,
    now: datetime,
    published_plan: WorkPlan | None = None,
) -> list[dict[str, Any]]:
    """No connection/commit seam: publication owns this entire transaction."""
    impacts = {item.session_id: item for item in review.session_impacts or ()}
    result = []
    for command in review.replacements:
        old = impacts[command.session_id]
        cur.execute(
            "UPDATE operation_sessions SET lifecycle='cancelled',version=version+1,updated_at=%s "
            "WHERE tenant_id=%s AND store_id=%s AND session_id=%s AND version=%s "
            "AND lifecycle=%s RETURNING session_id",
            (
                now,
                review.plan.tenant_id,
                old.store_id,
                old.session_id,
                old.session_version,
                old.lifecycle,
            ),
        )
        if cur.fetchone() is None:
            raise WorkPlanDraftConflict("reviewed session changed before replacement")
        created = insert_scheduled_session(
            cur,
            plan=published_plan or review.plan,
            session_id=str(uuid5(NAMESPACE_URL, f"hq-switch:{review.review_id}:{old.session_id}")),
            store_id=old.store_id,
            business_date=date.fromisoformat(old.business_date),
            due_at=command.due_at,
            now=now,
            assignments=command.assignments,
            predecessor_session_id=old.session_id,
        )
        target_ref = f"template:{review.plan.template_id}@{review.plan.version}"
        cur.execute(
            "INSERT INTO operation_session_replacements(tenant_id,store_id,old_session_id,"
            "new_session_id,"
            "draft_id,review_id,old_session_version,old_declaration_ref,old_content_sha256,"
            "new_declaration_ref,new_content_sha256,reason,created_by,created_at) "
            "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                review.plan.tenant_id,
                old.store_id,
                old.session_id,
                created.session_id,
                review.draft.draft_id,
                review.review_id,
                old.session_version,
                old.declaration_ref,
                old.content_sha256,
                target_ref,
                review.plan.content_sha256,
                review.switch_reason,
                actor_id,
                now,
            ),
        )
        _cancel_replaced_session_cases(cur, review, old, actor_id=actor_id, now=now)
        result.append(
            {
                "storeId": old.store_id,
                "oldSessionId": old.session_id,
                "newSessionId": created.session_id,
                "oldDeclarationRef": old.declaration_ref,
                "newDeclarationRef": target_ref,
                "reason": review.switch_reason,
            }
        )
    return result


_CANCEL = """
UPDATE operation_sessions
SET lifecycle = 'cancelled', version = version + 1, updated_at = %(at)s
WHERE tenant_id = %(tenant)s
  AND template_id = %(template)s
  AND template_version = %(version)s
  AND lifecycle = ANY(%(open)s)
RETURNING session_id::text
"""


class PostgresInFlightSessions:
    """`InFlightSessionPort` 구현."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def cancel_open_sessions(
        self,
        *,
        tenant_id: str,
        template_id: str,
        from_version: int,
        reason_ref: str,
        at: datetime,
    ) -> tuple[str, ...]:
        # ⚠️ `reason_ref` 는 받지만 세션 행에 넣을 자리가 없다 — `operation_sessions` 에
        #    취소 사유 컬럼이 없고(2026-08-31 실측), 컬럼을 새로 여는 것은 이 Phase 의
        #    범위가 아니다. 🔒 그래도 계약에서 빼지 않는다: 사유 없는 취소를 허용하는
        #    포트를 만들면 그 자리를 나중에 되찾기 어렵다.
        with self._connect() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                _CANCEL,
                {
                    "at": at,
                    "tenant": tenant_id,
                    "template": template_id,
                    "version": from_version,
                    "open": list(_OPEN_LIFECYCLES),
                },
            )
            return tuple(row[0] for row in cur.fetchall())
