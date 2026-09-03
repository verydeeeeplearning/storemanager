"""실행 선언 — 브랜드 층위이거나 매장 층위다 (PLAN_61 Phase 1).

`OperationTemplate`(매장 단위, `PLAN_40 F02`)을 승격한 것이다. `Manual`(본사 층위,
`PLAN_03`)이 옳게 잡았던 **층위**와 `OperationTemplate` 이 쌓아 온 **두께**(timezone·
calendar_rule·evidence_rule·content_sha256)를 합쳤다.

🔴 **신설이 아니라 복원이다.** 본사 층위 선언과 그 배포(`distribute_manual`)는 이미
도메인에 있었고 테이블·API·production 호출자만 0건이었다.

🔒 **매장 선언의 `content_sha256` 은 한 비트도 바뀌지 않는다.** DB 의 CHECK·UNIQUE 가 그
값을 보고 `operation_sessions.template_sha256` 이 FK 로 참조한다 — 규칙이 흔들리면 기존
세션이 통째로 끊긴다. 브랜드 선언만 `store_id` 키를 **뺀다**(`null` 을 넣으면 *"매장이
없다"* 와 *"매장을 아직 모른다"* 가 같은 해시가 된다).

외부 무의존(Clean Arch). 검증 헬퍼는 `operation_session` 의 것을 **재사용**한다 — 두 벌이
되면 한쪽만 고쳐지고 둘 다 맞아 보인다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from hashlib import sha256
from json import dumps
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.domain.entities.operation_session import (
    OperationItemDefinition,
    _aware,
    _text,
    _uuid,
)
from src.domain.errors import InvalidValue


class WorkScope(StrEnum):
    """선언이 누구 것인가. `store_id` 에서 파생된다 — 손으로 정하지 않는다."""

    BRAND = "brand"
    STORE = "store"


class Recurrence(StrEnum):
    """주기 (`P1`). `CRON` 은 식이 함께 있어야 한다 — 이름만 있으면 조용히 안 돈다."""

    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    YEARLY = "yearly"
    CRON = "cron"


class TriggerKind(StrEnum):
    """무엇이 이 선언을 깨우나."""

    SCHEDULE = "schedule"  # 시계 — P1
    DEADLINE = "deadline"  # 기한 데이터 — P2
    MANUAL = "manual"  # 사람이 시작 — P3
    EVENT = "event"  # 다른 패턴이 낸 사실


class Anchor(StrEnum):
    """기한을 어디서 재나."""

    FORWARD = "forward"  # 시작일 순산
    BACKWARD = "backward"  # 목표일 역산 — P3


@dataclass(frozen=True)
class WorkGate:
    """전개를 막거나 경고하는 조건.

    🔒 `block` 은 **성숙도 M2 이상에서만 성립한다**(Q5). 미만이면 `warn` 으로 강등되고
    그 사실이 `Occurrence.demoted_gates` 에 남는다 — 조용히 내리면 점주가 *"왜 안 막았지"*
    를 물을 때 답할 데이터가 없다.
    """

    gate_id: str
    condition: str
    on_violation: Literal["block", "warn"]

    def __post_init__(self) -> None:
        _text(self.gate_id, "gate_id", maximum=100)
        _text(self.condition, "gate condition", maximum=500)


#: `recurrence` 가 있는 선언(P1)의 기한 오프셋 한계 — 하루. 주기 점검에서 이것은
#: 넓힐 이유가 없고, 넓히면 "오늘 회차" 의 의미가 흐려진다.
_RECURRING_OFFSET_LIMIT = 1_440


@dataclass(frozen=True)
class WorkPlan:
    """실행 선언 한 벌. `store_id=None` 이면 브랜드 층위이고 매장이 상속한다."""

    template_id: str
    tenant_id: str
    store_id: str | None
    operation_kind: str
    version: int
    effective_from: datetime
    timezone: str
    calendar_rule: str
    items: tuple[OperationItemDefinition, ...]
    created_by: str
    # ── PLAN_61 Phase 2: 한 스키마가 P1·P2·P3 을 표현한다 ───────────────────
    # 🔒 전부 기본값이 있고, 기본값이면 canonical payload 에서 빠진다.
    recurrence: Recurrence | None = None
    recurrence_expr: str | None = None
    trigger_kind: TriggerKind = TriggerKind.SCHEDULE
    anchor: Anchor = Anchor.FORWARD
    lead_days: tuple[int, ...] = ()
    gates: tuple[WorkGate, ...] = ()

    def __post_init__(self) -> None:
        _uuid(self.template_id, "template_id")
        _uuid(self.tenant_id, "tenant_id")
        if self.store_id is not None:
            _uuid(self.store_id, "store_id")
        _text(self.operation_kind, "operation_kind", maximum=100)
        if self.version < 1:
            raise InvalidValue("plan version must be positive")
        _aware(self.effective_from, "effective_from")
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise InvalidValue("plan timezone is invalid") from exc
        _text(self.calendar_rule, "calendar_rule", maximum=1_000)
        _text(self.created_by, "created_by", maximum=200)
        if not self.items or len(self.items) > 100:
            raise InvalidValue("plan must contain 1..100 items")
        item_ids = [item.item_id for item in self.items]
        if len(set(item_ids)) != len(item_ids):
            raise InvalidValue("plan item ids must be unique")
        self._validate_options(frozenset(item_ids))

    def _validate_options(self, item_ids: frozenset[str]) -> None:
        """Phase 2 옵션의 불변식. 🔒 **생성 시점에 막는다 — 실행 중에 발견하면 늦다.**"""
        if self.recurrence is Recurrence.CRON and not self.recurrence_expr:
            raise InvalidValue("cron recurrence needs an expression")
        if self.recurrence_expr is not None:
            _text(self.recurrence_expr, "recurrence_expr", maximum=200)

        # 주기 점검(P1)에서 기한은 하루를 넘지 않는다. 넘는 오프셋은 역산(P3)의 것이다.
        if self.recurrence is not None:
            for item in self.items:
                if abs(item.due_offset_minutes) > _RECURRING_OFFSET_LIMIT:
                    raise InvalidValue(
                        "recurring plan items must stay within one day;"
                        " use anchor=backward for staged rollouts"
                    )

        if len(set(self.lead_days)) != len(self.lead_days):
            raise InvalidValue("lead_days must be unique")
        if any(day <= 0 for day in self.lead_days) or len(self.lead_days) > 12:
            raise InvalidValue("lead_days must be 1..12 positive values")

        gate_ids = [gate.gate_id for gate in self.gates]
        if len(set(gate_ids)) != len(gate_ids):
            raise InvalidValue("gate ids must be unique")

        self._validate_dependencies(item_ids)

    def _validate_dependencies(self, item_ids: frozenset[str]) -> None:
        """의존 그래프가 성립하는가 — 대상 존재 + 순환 없음."""
        graph = {item.item_id: item.depends_on for item in self.items}
        for item_id, deps in graph.items():
            unknown = set(deps) - item_ids
            if unknown:
                raise InvalidValue(f"item {item_id} depends on unknown items: {sorted(unknown)}")

        # 색칠 DFS — 🔒 A→B→A 를 여기서 잡는다. 실행 중에 만나면 run 이 영원히 안 열린다.
        WHITE, GREY, BLACK = 0, 1, 2
        colour = dict.fromkeys(graph, WHITE)

        def visit(node: str) -> None:
            if colour[node] == GREY:
                raise InvalidValue(f"cyclic item dependency at {node}")
            if colour[node] == BLACK:
                return
            colour[node] = GREY
            for nxt in graph[node]:
                visit(nxt)
            colour[node] = BLACK

        for node in graph:
            visit(node)

    @property
    def scope(self) -> WorkScope:
        return WorkScope.STORE if self.store_id is not None else WorkScope.BRAND

    def canonical_payload(self) -> dict[str, Any]:
        """해시 대상.

        🔒 **기본값인 키는 넣지 않는다.** 매장 선언의 키 집합이 `OperationTemplate` 과
        **동일하게** 유지돼야 기존 행의 `content_sha256` 이 안 바뀐다 —
        `operation_sessions.template_sha256` 이 FK 로 그 값을 본다.

        🔒 반대로 **값이 있으면 반드시 들어간다.** 안 그러면 서로 다른 두 선언이 같은 해시를
        갖고, 배포 중복 제거가 조용히 틀린다.
        """
        payload: dict[str, Any] = {
            "calendar_rule": self.calendar_rule,
            "items": [self._item_payload(item) for item in self.items],
            "operation_kind": self.operation_kind,
            "template_id": self.template_id,
            "timezone": self.timezone,
            "version": self.version,
        }
        if self.store_id is not None:
            payload["store_id"] = self.store_id
        if self.recurrence is not None:
            payload["recurrence"] = self.recurrence.value
        if self.recurrence_expr is not None:
            payload["recurrence_expr"] = self.recurrence_expr
        if self.trigger_kind is not TriggerKind.SCHEDULE:
            payload["trigger_kind"] = self.trigger_kind.value
        if self.anchor is not Anchor.FORWARD:
            payload["anchor"] = self.anchor.value
        if self.lead_days:
            payload["lead_days"] = list(self.lead_days)
        if self.gates:
            payload["gates"] = [
                {
                    "condition": gate.condition,
                    "gate_id": gate.gate_id,
                    "on_violation": gate.on_violation,
                }
                for gate in self.gates
            ]
        return payload

    @staticmethod
    def _item_payload(item: OperationItemDefinition) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "allowed_kinds": sorted(kind.value for kind in item.evidence_rule.allowed_kinds),
            "acknowledgment_required": item.evidence_rule.acknowledgment_required,
            "due_offset_minutes": item.due_offset_minutes,
            "item_id": item.item_id,
            "label": item.label,
            "minimum_count": item.evidence_rule.minimum_count,
            "privacy_class": item.privacy_class,
            "required_role": item.required_role,
            "severity_on_miss": item.severity_on_miss,
        }
        if item.depends_on:
            payload["depends_on"] = list(item.depends_on)
        if item.standard_text is not None:
            payload["standard_text"] = item.standard_text
        if item.provisional:
            payload["provisional"] = True
            payload["default_source"] = item.default_source
        return payload

    @property
    def content_sha256(self) -> str:
        return sha256(
            dumps(
                self.canonical_payload(),
                ensure_ascii=True,
                separators=(",", ":"),
                sort_keys=True,
            ).encode()
        ).hexdigest()
