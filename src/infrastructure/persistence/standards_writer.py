"""선언과 그 `default` 근거를 심는 어댑터 (PLAN_61 Phase 6.9).

🔴 **이것이 근거 평면의 첫 production writer 다.** Phase 5.16 이 *"쓰는 쪽이 0건"* 을
센서로 등재했고(`test_grounding_plane_has_no_writer.py`), 이 파일이 그것을 빨갛게 만든다.

## 🔒 삽입이 아니라 **수렴**이다 — 그리고 DB 가 그것을 강요한다

세 표 모두 `GRANT SELECT, INSERT` 뿐이다(`0062`·`0101`). 선언은 append-only 라 고치는
것이 아니라 **새 버전**을 넣는다. 그래서 재실행은 `ON CONFLICT DO NOTHING` 으로만 수렴할
수 있고, 그러려면 **id 가 결정론적**이어야 한다:

    template_id     use case 가 `uuid5(tenant:store:kind)` 로 만든다
    grounding_id    여기서 `uuid5(tenant:template:version:item:default)` 로 만든다

⚠️ `work_item_groundings` 에는 `(template, version, item, kind)` UNIQUE 가 **없다**
(평범한 인덱스뿐이다 — 한 항목이 근거를 여럿 가질 수 있어야 하기 때문이다). 그러니
`grounding_id` 를 랜덤으로 만들면 재실행마다 근거가 **늘어난다.**

## 🔒 선언과 근거는 한 트랜잭션이다

갈라 쓰면 선언은 있는데 근거가 없는 상태가 생긴다. 그 항목은 M0 라 판정에 못 쓰이는데,
화면에는 **보인다** — *"에이전트가 아무 말도 안 한다"* 로 보이고 원인과 닮지 않는다.

## ⚠️ service-role 로 쓴다

`operation_templates` 의 INSERT 정책은 `f02_has_store_role` 을 요구하는데, 부트스트랩에는
**행위자가 없다**(등록 직후 또는 프로비저너). `AutomationProvisioner._ensure_principal` 이
같은 이유로 `admin_factory` 를 쓴다. 대신 RLS 를 우회하므로 tenant 를 지어내면 남의 칸에
쓰게 된다 — 그 경계는 DB 가 지킨다:
`operation_templates FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from psycopg import Connection

if TYPE_CHECKING:
    from src.domain.entities.operation_session import OperationItemDefinition
    from src.domain.entities.work_plan import WorkPlan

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
)
_INSERT_ITEM = (
    f"INSERT INTO operation_template_items({','.join(_ITEM_COLUMNS)}) "
    f"VALUES ({','.join('%s' for _ in _ITEM_COLUMNS)}) "
    "ON CONFLICT (tenant_id, template_id, template_version, item_id) DO NOTHING"
)

_INSERT_GROUNDING = (
    "INSERT INTO work_item_groundings("
    "tenant_id, grounding_id, template_id, template_version, item_id, kind, default_source) "
    "VALUES (%s,%s,%s,%s,%s,'default',%s) "
    "ON CONFLICT (tenant_id, grounding_id) DO NOTHING"
)


class PostgresStandardsWriter:
    """`WorkPlanWriterPort` 구현. 선언 · 항목 · `default` 근거를 한 트랜잭션에 심는다."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def plant(self, plan: WorkPlan) -> tuple[str, ...]:
        with self._connect() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(_INSERT_PLAN, self._plan_row(plan))
            for item in plan.items:
                cur.execute(_INSERT_ITEM, self._item_row(plan, item))
                # 🔴 `default` 근거는 **임시 기준에만** 붙는다. 사람이 저작한 항목(Phase 8)은
                #    출처가 우리가 아니므로 `default_source` 가 없고, 여기에 넣으면 DB 의
                #    `..._default_complete` CHECK 가 심기 전체를 거부한다.
                #
                # 🔒 반대 방향은 도메인이 막는다 — `provisional` 인데 출처가 없으면
                #    `OperationItemDefinition` 이 생성 자체를 거부한다. 그래서 이 분기는
                #    "근거 없는 임시 기준" 을 만들 수 없다.
                if item.provisional:
                    cur.execute(_INSERT_GROUNDING, self._grounding_row(plan, item))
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
        )

    @staticmethod
    def _item_row(plan: WorkPlan, item: OperationItemDefinition) -> tuple[Any, ...]:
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
