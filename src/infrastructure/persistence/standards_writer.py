"""선언과 그 `default` 근거를 심는 어댑터 (PLAN_61 Phase 6.9).

🔴 **이것이 근거 평면의 첫 production writer 다.** Phase 5.16 이 *"쓰는 쪽이 0건"* 을
센서로 등재했고(`test_grounding_plane_has_no_writer.py`), 이 파일이 그것을 빨갛게 만든다.

## 🔒 삽입이 아니라 **수렴**이다 — 그리고 DB 가 그것을 강요한다

선언은 append-only 라 고치는 것이 아니라 **새 버전**을 넣는다. 재실행은 기존 내용과
발효 시각을 대조한 뒤 수렴하며 **id 가 결정론적**이어야 한다:

    template_id     use case 가 `uuid5(tenant:store:kind)` 로 만든다
    grounding_id    여기서 `uuid5(tenant:template:version:item:default)` 로 만든다

⚠️ `work_item_groundings` 에는 `(template, version, item, kind)` UNIQUE 가 **없다**
(평범한 인덱스뿐이다 — 한 항목이 근거를 여럿 가질 수 있어야 하기 때문이다). 그러니
`grounding_id` 를 랜덤으로 만들면 재실행마다 근거가 **늘어난다.**

## 🔒 선언과 근거는 한 트랜잭션이다

갈라 쓰면 선언은 있는데 근거가 없는 상태가 생긴다. 그 항목은 M0 라 판정에 못 쓰이는데,
화면에는 **보인다** — *"에이전트가 아무 말도 안 한다"* 로 보이고 원인과 닮지 않는다.

## 호출자가 쓰기 역할을 정한다

부트스트랩은 행위자가 없어 service-role connection을 사용한다. HQ 수기 발행은
인증된 사람의 app-role connection과 RLS를 사용한다. `plant_in_transaction`은 호출자가
검증한 커서를 받아 선언·항목·게이트·근거를 같은 트랜잭션에 기록한다.

"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from psycopg import Connection, Cursor
from psycopg.rows import dict_row

from src.domain.errors import InvalidValue
from src.infrastructure.persistence.work_plan_repository import PostgresWorkPlanRepository

if TYPE_CHECKING:
    from src.domain.entities.grounding import Grounding
    from src.domain.entities.operation_session import OperationItemDefinition
    from src.domain.entities.work_plan import WorkPlan
    from src.domain.interfaces.ports import WorkItemRef

ConnFactory = Callable[[], Connection]

#: 🔒 use case 의 `_NAMESPACE` 와 **다른 값이다.** 같은 값을 쓰면 선언 id 와 근거 id 가
#:    같은 입력에서 충돌할 수 있고, 그때 증상은 *"근거가 하나 모자란다"* 로만 보인다.
_GROUNDING_NAMESPACE = uuid.UUID("6b1f0d3a-0000-4000-8000-0000000061a1")

_PLAN_COLUMNS = (
    "tenant_id",
    "store_id",
    "template_id",
    "version",
    "operation_kind",
    "effective_from",
    "timezone",
    "calendar_rule",
    "content_sha256",
    "created_by",
    "recurrence",
    "recurrence_expr",
    "trigger_kind",
    "anchor",
    "lead_days",
)
_INSERT_PLAN = (
    f"INSERT INTO operation_templates({','.join(_PLAN_COLUMNS)}) "
    f"VALUES ({','.join('%s' for _ in _PLAN_COLUMNS)}) "
    "ON CONFLICT (tenant_id, template_id, version) DO NOTHING"
)

_ITEM_COLUMNS = (
    "tenant_id",
    "store_id",
    "template_id",
    "template_version",
    "item_id",
    "label",
    "required_role",
    "due_offset_minutes",
    "severity_on_miss",
    "allowed_evidence_kinds",
    "minimum_evidence_count",
    "acknowledgment_required",
    "privacy_class",
    "depends_on",
    "standard_text",
    "provisional",
    "default_source",
    "declaration_position",
)
_INSERT_ITEM = (
    f"INSERT INTO operation_template_items({','.join(_ITEM_COLUMNS)}) "
    f"VALUES ({','.join('%s' for _ in _ITEM_COLUMNS)}) "
    "ON CONFLICT (tenant_id, template_id, template_version, item_id) DO NOTHING"
)

_INSERT_GATE = (
    "INSERT INTO work_plan_gates(tenant_id, template_id, template_version, "
    "gate_id, condition, on_violation, declaration_position) "
    "VALUES (%s,%s,%s,%s,%s,%s,%s)"
)

_INSERT_GROUNDING = (
    "INSERT INTO work_item_groundings("
    "tenant_id, grounding_id, template_id, template_version, item_id, kind, default_source) "
    "VALUES (%s,%s,%s,%s,%s,'default',%s) "
    "ON CONFLICT (tenant_id, grounding_id) DO NOTHING"
)


_INSERT_OBSERVED = (
    "INSERT INTO work_item_groundings("
    "tenant_id, grounding_id, template_id, template_version, item_id, kind, "
    "observed_lo, observed_hi, observed_n, observed_window_days, observed_metric) "
    "VALUES (%s,%s,%s,%s,%s,'observed',%s,%s,%s,%s,%s) "
    "ON CONFLICT (tenant_id, grounding_id) DO NOTHING"
)


class PostgresStandardsWriter:
    """`WorkPlanWriterPort` · `GroundingWriterPort` 구현.

    🔒 **한 어댑터가 둘을 구현한다.** SQL 을 두 벌로 두면 컬럼이 늘 때 한쪽만 고쳐지고
    둘 다 맞아 보인다([[upsert-tests-half-the-code]]). 포트는 갈라 두되 배선은 하나다.
    """

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def plant(
        self, plan: WorkPlan, *, preserve_initial_effective_from: bool = False
    ) -> tuple[str, ...]:
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            if preserve_initial_effective_from:
                return self.plant_in_transaction(cur, plan, preserve_initial_effective_from=True)
            return self.plant_in_transaction(cur, plan)

    @staticmethod
    def plant_in_transaction(
        cur: Cursor[dict[str, Any]],
        plan: WorkPlan,
        *,
        preserve_initial_effective_from: bool = False,
    ) -> tuple[str, ...]:
        """Write and verify within the caller's transaction; never commit or open a connection."""
        if preserve_initial_effective_from and (
            plan.version != 1
            or plan.store_id is None
            or not plan.items
            or any(
                not item.provisional
                or item.default_source is None
                or not item.default_source.startswith("industry:")
                for item in plan.items
            )
        ):
            raise InvalidValue("only initial store industry defaults may preserve effective time")
        expected_effective_from = plan.effective_from
        # HQ review/publish and legacy WorkPlanWriterPort callers share this scope
        # lock, including the absent first version and future scheduled versions.
        tenant_id = str(uuid.UUID(plan.tenant_id))
        store_scope = str(uuid.UUID(plan.store_id)) if plan.store_id is not None else "brand"
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,6601))",
            (f"{tenant_id}:{store_scope}:{plan.operation_kind}",),
        )
        cur.execute(_INSERT_PLAN, PostgresStandardsWriter._plan_row(plan))
        inserted = bool(cur.rowcount)
        if not inserted:
            cur.execute(
                "SELECT content_sha256, effective_from FROM operation_templates "
                "WHERE tenant_id=%s AND template_id=%s AND version=%s",
                (plan.tenant_id, plan.template_id, plan.version),
            )
            existing = cur.fetchone()
            if (
                existing is None
                or existing["content_sha256"] != plan.content_sha256
                or (
                    not preserve_initial_effective_from
                    and existing["effective_from"] != plan.effective_from
                )
            ):
                raise InvalidValue("declaration identity already belongs to different content")
            if preserve_initial_effective_from:
                expected_effective_from = existing["effective_from"]
        else:
            for position, item in enumerate(plan.items):
                cur.execute(_INSERT_ITEM, PostgresStandardsWriter._item_row(plan, item, position))
                # A manual item has no manufactured default evidence or blocking authority.
                if item.provisional:
                    cur.execute(
                        _INSERT_GROUNDING, PostgresStandardsWriter._grounding_row(plan, item)
                    )
            for position, gate in enumerate(plan.gates):
                cur.execute(
                    _INSERT_GATE,
                    (
                        plan.tenant_id,
                        plan.template_id,
                        plan.version,
                        gate.gate_id,
                        gate.condition,
                        gate.on_violation,
                        position,
                    ),
                )
        saved = PostgresWorkPlanRepository.find_pinned_in_transaction(
            cur,
            tenant_id=plan.tenant_id,
            declaration_ref=f"template:{plan.template_id}@{plan.version}",
        )
        if (
            saved is None
            or saved.content_sha256 != plan.content_sha256
            or saved.effective_from != expected_effective_from
        ):
            raise InvalidValue("stored declaration does not match its content digest")
        return tuple(item.item_id for item in plan.items)

    @staticmethod
    def _plan_row(plan: WorkPlan) -> tuple[Any, ...]:
        return (
            plan.tenant_id,
            plan.store_id,
            plan.template_id,
            plan.version,
            plan.operation_kind,
            plan.effective_from,
            plan.timezone,
            plan.calendar_rule,
            plan.content_sha256,
            plan.created_by,
            plan.recurrence.value if plan.recurrence is not None else None,
            plan.recurrence_expr,
            plan.trigger_kind.value,
            plan.anchor.value,
            list(plan.lead_days),
        )

    @staticmethod
    def _item_row(plan: WorkPlan, item: OperationItemDefinition, position: int) -> tuple[Any, ...]:
        rule = item.evidence_rule
        return (
            plan.tenant_id,
            plan.store_id,
            plan.template_id,
            plan.version,
            item.item_id,
            item.label,
            item.required_role,
            item.due_offset_minutes,
            item.severity_on_miss,
            # 🔒 정렬해 넣는다. 배열은 순서가 값의 일부라, 카탈로그 파일에서 순서만 바뀌어도
            #    같은 기준이 **다른 행**처럼 보인다.
            sorted(kind.value for kind in rule.allowed_kinds),
            rule.minimum_count,
            rule.acknowledgment_required,
            item.privacy_class,
            list(item.depends_on),
            item.standard_text,
            item.provisional,
            item.default_source,
            position,
        )

    @staticmethod
    def _grounding_row(plan: WorkPlan, item: OperationItemDefinition) -> tuple[Any, ...]:
        # 🔴 `default_source` 가 없으면 DB 의 `..._default_complete` CHECK 가 거부한다.
        #    그것이 옳다 — 출처 없는 임시 기준은 "임시" 라고 말할 근거가 없다.
        seed = f"{plan.tenant_id}:{plan.template_id}:{plan.version}:{item.item_id}:default"
        return (
            plan.tenant_id,
            str(uuid.uuid5(_GROUNDING_NAMESPACE, seed)),
            plan.template_id,
            plan.version,
            item.item_id,
            item.default_source,
        )

    # ── GroundingWriterPort ────────────────────────────────────────────────

    def record_observed(self, *, tenant_id: str, ref: WorkItemRef, grounding: Grounding) -> bool:
        """관측 근거를 남긴다. 새로 썼으면 `True`.

        🥇 **수렴이 `ON CONFLICT` 가 아니라 id 에서 나온다.** `work_item_groundings` 에는
        `(template, version, item, kind)` UNIQUE 가 **없다** — 한 항목이 근거를 여럿
        가져야 하기 때문이다. 그래서 id 를 **값에서** 파생시킨다:

            같은 분포  → 같은 id → 충돌 → 안 쓴다 (매일 도는 Job 이 표를 못 자라게 한다)
            다른 분포  → 다른 id → 새 행   (옛 행은 남는다 — `REVOKE DELETE` 이기도 하다)

        ⚠️ 그래서 범위가 A→B→A 로 돌아오면 세 번째는 행을 안 남긴다. 이력이 *"돌아왔다"*
        를 못 말하는 대신 표가 안 자란다 — 후자가 더 중요하다.
        """
        seed = (
            f"{tenant_id}:{ref.template_id}:{ref.template_version}:{ref.item_id}:observed"
            f":{grounding.observed_lo}:{grounding.observed_hi}"
            f":{grounding.observed_n}:{grounding.observed_window_days}"
            f":{grounding.observed_metric}"
        )
        with self._connect() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                _INSERT_OBSERVED,
                (
                    tenant_id,
                    str(uuid.uuid5(_GROUNDING_NAMESPACE, seed)),
                    ref.template_id,
                    ref.template_version,
                    ref.item_id,
                    grounding.observed_lo,
                    grounding.observed_hi,
                    grounding.observed_n,
                    grounding.observed_window_days,
                    # 🔒 `StrEnum` 을 그대로 주면 psycopg 가 어댑터를 못 찾는다.
                    str(grounding.observed_metric),
                ),
            )
            return bool(cur.rowcount)
