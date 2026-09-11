"""선언을 읽는 실 어댑터 (PLAN_61 Phase 7).

🔴 **Phase 4 가 이 자리를 공백으로 등재했다** — `test_workflow_binding.py` 가
*"`WorkPlanRepositoryPort` 인메모리 페이크 — 실 어댑터는 Phase 7 이 붙인다"* 라고 적어
두었다. 그때까지 `resolve_work_plan`·`find_pinned` 는 **production 호출자가 0건**이었고,
그것은 결함이 아니라 순서였다.

## 🔒 두 질의가 다른 질문에 답한다

    find         "지금 발효 중인 것"   — 새 버전이 들어오면 **따라 바뀐다**
    find_pinned  "그 버전"            — 진행 중 run 이 승인받은 그것

🔴 둘을 하나로 합치면 실행 중에 기준이 바뀌고, 사람이 보고 승인한 것과 **다른 것이
집행된다.** 그리고 그 사실을 알 방법이 없다(`ports/work_plan.py` 의 경고가 정본이다).

## ⚠️ 층위는 `store_id` 의 NULL 여부다

`store_id IS NULL` 이 브랜드 선언이다. `= %(store)s` 로 물으면 NULL 은 **한 번도 안
맞는다** — SQL 의 NULL 비교라 오류가 아니라 조용한 0행이다.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

from psycopg import Connection, Cursor
from psycopg.rows import dict_row

from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import Anchor, Recurrence, TriggerKind, WorkGate, WorkPlan

ConnFactory = Callable[[], Connection]

#: `declaration_ref` 형식 — `WorkflowBinding` 이 만드는 그 모양이다(Phase 4).
_REF = re.compile(r"^template:(?P<template_id>[0-9a-fA-F-]{36})@(?P<version>\d+)$")

_PLAN_SELECT = """
SELECT template_id::text AS template_id, tenant_id::text AS tenant_id,
       store_id::text AS store_id, operation_kind, version, effective_from,
       timezone, calendar_rule, created_by
FROM operation_templates
"""

#: 🔒 **정렬 첫 키가 `effective_from` 이다.** 예약을 거르는 것은 `WHERE` 이지 이 정렬이
#:    아니다 — 그 둘을 헷갈리지 않기 위해 적어 둔다. 정렬이 답하는 것은 다른 질문이다:
#:    *"이미 발효한 것이 여럿이면 어느 것인가."* 소급 발효(늦게 심은 낮은 날짜)가 있으면
#:    `version DESC` 만으로는 **번호가 큰 쪽**이 이기는데, 사람이 정한 것은 날짜다.
#:
#: ⚠️ `confirmation_candidates.py`(6.4)는 `version DESC` 만 쓴다. 같은 표를 다른 질문으로
#:    읽기 때문이다(그쪽은 매장 층위 항목 목록이고 이쪽은 층위 해석이다) — 7.8 에서
#:    합치는 것을 검토했고 **합치지 않기로 했다.** 한 SQL 로 묶으면 두 질문이 한 문장을
#:    공유하게 되고, 다음에 한쪽만 바꿔야 할 때 그것을 알아챌 방법이 없다.
_FIND_BRAND = (
    _PLAN_SELECT + "WHERE tenant_id = %(tenant)s AND store_id IS NULL"
    " AND operation_kind = %(kind)s AND effective_from <= %(at)s"
    " ORDER BY effective_from DESC, version DESC LIMIT 1"
)
_FIND_STORE = (
    _PLAN_SELECT + "WHERE tenant_id = %(tenant)s AND store_id = %(store)s"
    " AND operation_kind = %(kind)s AND effective_from <= %(at)s"
    " ORDER BY effective_from DESC, version DESC LIMIT 1"
)
_FIND_PINNED = (
    _PLAN_SELECT + "WHERE tenant_id = %(tenant)s AND template_id = %(template)s"
    " AND version = %(version)s LIMIT 1"
)

_ITEMS = """
SELECT item_id, label, required_role, due_offset_minutes, severity_on_miss,
       allowed_evidence_kinds, minimum_evidence_count, acknowledgment_required,
       privacy_class, depends_on, standard_text, provisional, default_source
FROM operation_template_items
WHERE tenant_id = %(tenant)s AND template_id = %(template)s AND template_version = %(version)s
ORDER BY declaration_position NULLS LAST, item_id
"""

_OPTIONS = """
SELECT recurrence, recurrence_expr, trigger_kind, anchor, lead_days
FROM operation_templates
WHERE tenant_id = %(tenant)s AND template_id = %(template)s AND version = %(version)s
"""


_GATES = """
SELECT gate_id, condition, on_violation
FROM work_plan_gates
WHERE tenant_id = %(tenant)s AND template_id = %(template)s AND template_version = %(version)s
ORDER BY declaration_position NULLS LAST, gate_id
"""


class PostgresWorkPlanRepository:
    """`WorkPlanRepositoryPort` 구현."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def find(
        self, *, tenant_id: str, store_id: str | None, operation_kind: str, at: datetime
    ) -> WorkPlan | None:
        with self._connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            return self.find_in_transaction(
                cur, tenant_id=tenant_id, store_id=store_id, operation_kind=operation_kind, at=at
            )

    def find_pinned(self, *, tenant_id: str, declaration_ref: str) -> WorkPlan | None:
        if _REF.fullmatch(declaration_ref.strip()) is None:
            return None
        with self._connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            return self.find_pinned_in_transaction(
                cur, tenant_id=tenant_id, declaration_ref=declaration_ref
            )

    @staticmethod
    def find_in_transaction(
        cur: Cursor[dict[str, Any]],
        *,
        tenant_id: str,
        store_id: str | None,
        operation_kind: str,
        at: datetime,
    ) -> WorkPlan | None:
        params = {"tenant": tenant_id, "store": store_id, "kind": operation_kind, "at": at}
        sql = _FIND_BRAND if store_id is None else _FIND_STORE
        return PostgresWorkPlanRepository._one_in_transaction(cur, sql, params)

    @staticmethod
    def find_pinned_in_transaction(
        cur: Cursor[dict[str, Any]], *, tenant_id: str, declaration_ref: str
    ) -> WorkPlan | None:
        match = _REF.fullmatch(declaration_ref.strip())
        if match is None:
            return None
        return PostgresWorkPlanRepository._one_in_transaction(
            cur,
            _FIND_PINNED,
            {
                "tenant": tenant_id,
                "template": match.group("template_id"),
                "version": int(match.group("version")),
            },
        )

    @staticmethod
    def _one_in_transaction(
        cur: Cursor[dict[str, Any]], sql: str, params: dict[str, Any]
    ) -> WorkPlan | None:
        cur.execute(sql, params)
        head = cur.fetchone()
        if head is None:
            return None
        item_params = {
            "tenant": head["tenant_id"],
            "template": head["template_id"],
            "version": head["version"],
        }
        cur.execute(_ITEMS, item_params)
        item_rows = cur.fetchall()
        cur.execute(_OPTIONS, item_params)
        options = cur.fetchone() or {}
        cur.execute(_GATES, item_params)
        gates = cur.fetchall()
        # Empty or inconsistent declarations fail the domain constructor.
        return _plan(head, item_rows, options, gates)


def _plan(
    head: dict[str, Any],
    items: list[dict[str, Any]],
    options: dict[str, Any],
    gates: list[dict[str, Any]],
) -> WorkPlan:
    return WorkPlan(
        template_id=head["template_id"],
        tenant_id=head["tenant_id"],
        store_id=head["store_id"],
        operation_kind=head["operation_kind"],
        version=int(head["version"]),
        effective_from=head["effective_from"],
        timezone=head["timezone"],
        calendar_rule=head["calendar_rule"],
        items=tuple(_item(row) for row in items),
        created_by=head["created_by"],
        recurrence=Recurrence(options["recurrence"]) if options.get("recurrence") else None,
        recurrence_expr=options.get("recurrence_expr"),
        trigger_kind=TriggerKind(options["trigger_kind"])
        if options.get("trigger_kind")
        else TriggerKind.SCHEDULE,
        anchor=Anchor(options["anchor"]) if options.get("anchor") else Anchor.FORWARD,
        lead_days=tuple(options.get("lead_days") or ()),
        gates=tuple(
            WorkGate(
                gate_id=gate["gate_id"],
                condition=gate["condition"],
                on_violation=gate["on_violation"],
            )
            for gate in gates
        ),
    )


def _item(row: dict[str, Any]) -> OperationItemDefinition:
    return OperationItemDefinition(
        item_id=row["item_id"],
        label=row["label"],
        required_role=row["required_role"],
        due_offset_minutes=int(row["due_offset_minutes"]),
        severity_on_miss=row["severity_on_miss"],
        evidence_rule=OperationEvidenceRule(
            allowed_kinds=tuple(EvidenceKind(kind) for kind in row["allowed_evidence_kinds"]),
            minimum_count=int(row["minimum_evidence_count"]),
            acknowledgment_required=bool(row["acknowledgment_required"]),
        ),
        privacy_class=row["privacy_class"],
        depends_on=tuple(row["depends_on"] or ()),
        standard_text=row.get("standard_text"),
        provisional=bool(row.get("provisional")),
        default_source=row.get("default_source"),
    )


class CursorWorkPlanRepository:
    """Resolve and pin on the caller's scoped transaction, without opening a connection."""

    def __init__(self, cur: Cursor[dict[str, Any]]) -> None:
        self._cur = cur

    def find(
        self, *, tenant_id: str, store_id: str | None, operation_kind: str, at: datetime
    ) -> WorkPlan | None:
        return PostgresWorkPlanRepository.find_in_transaction(
            self._cur,
            tenant_id=tenant_id,
            store_id=store_id,
            operation_kind=operation_kind,
            at=at,
        )

    def find_pinned(self, *, tenant_id: str, declaration_ref: str) -> WorkPlan | None:
        return PostgresWorkPlanRepository.find_pinned_in_transaction(
            self._cur,
            tenant_id=tenant_id,
            declaration_ref=declaration_ref,
        )
