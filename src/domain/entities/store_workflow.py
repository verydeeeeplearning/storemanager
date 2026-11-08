"""Bounded, read-only workflow definitions; coordinates never affect execution."""

from __future__ import annotations

import hashlib
import json
import math
import re
from copy import deepcopy
from dataclasses import dataclass
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.domain.errors import InvalidValue

NODE_PARAMETERS = {
    "start": {},
    "read": {"source": "store_margin"},
    "calculate": {"operation": "direct_cost_margin"},
    "condition": {"predicate": "data_complete"},
    "decide": {"question": "오늘 점주가 바로 확인해야 하는 상황인가요?"},
    "verify": {"check": "source_reconciliation"},
    "notify": {"channel": "in_app"},
}
NODE_LABELS = {
    "start": "시작하기",
    "read": "자료 확인",
    "calculate": "금액 계산",
    "condition": "조건 나누기",
    "decide": "Decision 분기",
    "verify": "결과 확인",
    "notify": "결과 알려 주기",
}
# Each source has one calculation; the result kind names the facts later steps may consume.
READ_SOURCES = {"store_margin": "margin", "store_inventory": "inventory"}
CALCULATIONS = {"direct_cost_margin": "margin", "inventory_shortage": "inventory"}
RESULT_KINDS = {"margin": "direct_cost_margin", "inventory": "inventory_shortage"}
_RESULT_FACTS = {"margin": "margin", "inventory": "shortage"}
MAX_SHORTAGE_THRESHOLD = 1_000
DECISION_REASONS = ("decision_unavailable", "decision_uncertain")
_WITHHELD_NOTICES = {
    "direct_cost_margin": "자료가 오래되었거나 빠진 내용이 있어 마진 결과를 확정하지 않았습니다.",
    "inventory_shortage": (
        "재고 자료가 오래되었거나 빠진 내용이 있어 부족 품목을 확정하지 않았습니다."
    ),
}
_DECISION_NOTICE = "Decision 판단을 받지 못했거나 확실하지 않아 결과를 확정하지 않았습니다."
_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")
_TIME = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]\Z")


def withheld_notice(result_kind: str, reason_codes: list[str]) -> str:
    """Fixed owner notice for a withheld result; data problems take precedence over Decision."""
    if reason_codes and all(code in DECISION_REASONS for code in reason_codes):
        return _DECISION_NOTICE
    return _WITHHELD_NOTICES[result_kind]


class WorkflowConflict(Exception):
    """An immutable command or expected revision differs from stored state."""


class WorkflowNotFound(Exception):
    """The scoped workflow does not exist."""


class WorkflowUnavailable(Exception):
    """A real persistence, execution, or scheduling dependency is unavailable."""


def validate_workflow_selection(
    workflow_id: str | None,
    revision: int | None,
    *,
    selected_store_id: str | None,
    target_case_id: str | None,
    interaction_mode: str | None,
    interaction_choice_required: bool = False,
) -> None:
    if workflow_id is None:
        if revision is not None:
            raise InvalidValue("업무 방식과 작성 버전은 함께 지정해 주세요.")
        return
    try:
        UUID(workflow_id)
    except (ValueError, TypeError, AttributeError) as exc:
        raise InvalidValue("업무 방식 식별자를 확인해 주세요.") from exc
    if type(revision) is not int or not 1 <= revision <= 2147483647:
        raise InvalidValue("업무 방식의 작성 버전을 함께 지정해 주세요.")
    if (
        selected_store_id is None
        or target_case_id is not None
        or interaction_mode is not None
        or interaction_choice_required
    ):
        raise InvalidValue("업무 방식 편집에는 매장만 지정하고 다른 업무 선택을 함께 넣지 마세요.")


def _object(value: Any, required: set[str], optional: set[str] | None = None) -> dict[str, Any]:
    if (
        not isinstance(value, dict)
        or not required <= value.keys()
        or value.keys() - required - (optional or set())
    ):
        raise InvalidValue("업무 정의의 필수 항목과 지원 항목을 확인해 주세요.")
    return value


def _text(value: Any, *, limit: int = 200) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise InvalidValue("업무 이름과 단계 이름을 확인해 주세요.")
    return value


def _identifier(value: Any) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise InvalidValue("단계와 연결의 식별자가 올바르지 않습니다.")
    return value


def _trigger(value: Any) -> None:
    trigger = _object(value, {"kind"}, {"time", "timezone", "weekdays", "friday_time"})
    if trigger["kind"] == "manual":
        if set(trigger) != {"kind"}:
            raise InvalidValue("직접 실행에는 예약 시간을 넣을 수 없습니다.")
        return
    if trigger["kind"] != "daily" or not {"time", "timezone"} <= trigger.keys():
        raise InvalidValue("직접 실행 또는 매일 실행의 시간을 정해 주세요.")
    for key in ("time", "friday_time"):
        if key in trigger and (
            not isinstance(trigger[key], str) or not _TIME.fullmatch(trigger[key])
        ):
            raise InvalidValue("시작 시간은 00:00부터 23:59까지 지정해 주세요.")
    if not isinstance(trigger["timezone"], str) or len(trigger["timezone"]) > 100:
        raise InvalidValue("실행 시간대를 확인해 주세요.")
    try:
        ZoneInfo(trigger["timezone"])
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise InvalidValue("지원하는 실행 시간대를 지정해 주세요.") from exc
    weekdays = trigger.get("weekdays", list(range(7)))
    if (
        not isinstance(weekdays, list)
        or not weekdays
        or any(type(day) is not int or not 0 <= day <= 6 for day in weekdays)
        or len(set(weekdays)) != len(weekdays)
    ):
        raise InvalidValue("실행 요일은 월요일 0부터 일요일 6까지 중복 없이 지정해 주세요.")


@dataclass(frozen=True, slots=True)
class WorkflowDefinition:
    """Validated schema with graph completeness checked separately for editable drafts."""

    payload: dict[str, Any]

    @classmethod
    def from_dict(cls, value: Any) -> WorkflowDefinition:
        definition = _object(value, {"schema_version", "title", "trigger", "nodes", "edges"})
        if type(definition["schema_version"]) is not int or definition["schema_version"] != 1:
            raise InvalidValue("지원하는 업무 정의 버전은 1입니다.")
        _text(definition["title"])
        _trigger(definition["trigger"])
        nodes, edges = definition["nodes"], definition["edges"]
        if (
            not isinstance(nodes, list)
            or not 1 <= len(nodes) <= 64
            or not isinstance(edges, list)
            or len(edges) > 128
        ):
            raise InvalidValue("업무 정의는 1~64개 단계와 128개 이하 연결을 지원합니다.")
        node_ids: set[str] = set()
        for node in nodes:
            _object(node, {"id", "type", "label", "parameters"})
            node_id = _identifier(node["id"])
            if node_id in node_ids:
                raise InvalidValue("단계 식별자는 중복될 수 없습니다.")
            node_ids.add(node_id)
            _text(node["label"])
            kind = node["type"]
            if not isinstance(kind, str) or kind not in NODE_PARAMETERS:
                raise InvalidValue("현재 지원하지 않는 업무 단계입니다.")
            params = node["parameters"]
            if kind == "condition":
                _object(params, {"predicate"}, {"threshold"})
                if params["predicate"] == "data_complete":
                    if "threshold" in params:
                        raise InvalidValue("자료 완전성 조건에는 금액 기준을 넣을 수 없습니다.")
                elif params["predicate"] == "amount_below":
                    amount = params.get("threshold")
                    if type(amount) is not int or not 0 <= amount <= 9_007_199_254_740_991:
                        raise InvalidValue("비교 금액은 0 이상의 정수로 지정해 주세요.")
                elif params["predicate"] == "count_above":
                    count = params.get("threshold")
                    if type(count) is not int or not 0 <= count <= MAX_SHORTAGE_THRESHOLD:
                        raise InvalidValue("부족 품목 기준은 0~1,000개의 정수로 지정해 주세요.")
                else:
                    raise InvalidValue("현재 지원하지 않는 업무 조건입니다.")
            elif kind == "read":
                _object(params, {"source"})
                if params["source"] not in READ_SOURCES:
                    raise InvalidValue("현재 지원하지 않는 확인 자료입니다.")
            elif kind == "calculate":
                _object(params, {"operation"})
                if params["operation"] not in CALCULATIONS:
                    raise InvalidValue("현재 지원하지 않는 계산입니다.")
            elif kind == "decide":
                _object(params, {"question"})
                question = params["question"]
                if not isinstance(question, str) or not question.strip() or len(question) > 200:
                    raise InvalidValue("Decision 질문은 1~200자로 입력해 주세요.")
            elif params != NODE_PARAMETERS[kind]:
                raise InvalidValue("단계에서 지원하는 입력만 지정해 주세요.")
        edge_ids: set[str] = set()
        for edge in edges:
            _object(edge, {"id", "source", "target", "branch"})
            edge_id = _identifier(edge["id"])
            if edge_id in edge_ids:
                raise InvalidValue("연결 식별자는 중복될 수 없습니다.")
            edge_ids.add(edge_id)
            source, target = _identifier(edge["source"]), _identifier(edge["target"])
            if source not in node_ids or target not in node_ids:
                raise InvalidValue("연결 대상 단계가 없습니다.")
            if edge["branch"] not in ("next", "yes", "no"):
                raise InvalidValue("지원하지 않는 연결 경로입니다.")
        return cls(deepcopy(definition))

    def to_dict(self) -> dict[str, Any]:
        return deepcopy(self.payload)

    @property
    def semantic_digest(self) -> str:
        projection = self.to_dict()
        projection["nodes"] = sorted(projection["nodes"], key=lambda node: node["id"])
        projection["edges"] = sorted(
            [
                {key: edge[key] for key in ("source", "target", "branch")}
                for edge in projection["edges"]
            ],
            key=lambda edge: (edge["source"], edge["target"], edge["branch"]),
        )
        if "weekdays" in projection["trigger"]:
            projection["trigger"]["weekdays"].sort()
        encoded = json.dumps(projection, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(encoded.encode()).hexdigest()

    def validation(self) -> dict[str, Any]:
        nodes = {node["id"]: node for node in self.payload["nodes"]}
        edges = self.payload["edges"]
        issues: list[dict[str, str]] = []

        def issue(code: str, path: str, message: str) -> None:
            issues.append({"code": code, "path": path, "message": message})

        starts = [node_id for node_id, node in nodes.items() if node["type"] == "start"]
        if len(starts) != 1:
            issue("start_count", "nodes", "시작 단계는 하나여야 합니다.")
        outgoing = {
            node_id: [edge for edge in edges if edge["source"] == node_id] for node_id in nodes
        }
        incoming = {
            node_id: [edge for edge in edges if edge["target"] == node_id] for node_id in nodes
        }
        for node_id, node in nodes.items():
            branches = [edge["branch"] for edge in outgoing[node_id]]
            expected = (
                {"yes", "no"}
                if node["type"] in ("condition", "decide")
                else (set() if node["type"] == "notify" else {"next"})
            )
            if set(branches) != expected or len(branches) != len(expected):
                issue("branches", f"nodes.{node_id}", "다음 단계와 조건의 두 경로를 확인해 주세요.")
            if node["type"] == "start" and incoming[node_id]:
                issue("start_incoming", f"nodes.{node_id}", "시작 단계로 돌아갈 수 없습니다.")
        indegrees = {node_id: len(incoming[node_id]) for node_id in nodes}
        pending = [node_id for node_id, degree in indegrees.items() if degree == 0]
        order: list[str] = []
        while pending:
            node_id = pending.pop()
            order.append(node_id)
            for edge in outgoing[node_id]:
                indegrees[edge["target"]] -= 1
                if indegrees[edge["target"]] == 0:
                    pending.append(edge["target"])
        if len(order) != len(nodes):
            issue("cycle", "edges", "같은 업무를 반복하는 연결은 지원하지 않습니다.")
        reachable: set[str] = set()
        pending = starts[:1]
        while pending:
            node_id = pending.pop()
            if node_id not in reachable:
                reachable.add(node_id)
                pending.extend(edge["target"] for edge in outgoing[node_id])
        for node_id in nodes.keys() - reachable:
            issue("unreachable", f"nodes.{node_id}", "시작 단계에서 이어지는 경로를 연결해 주세요.")
        sources = {
            READ_SOURCES[node["parameters"]["source"]]
            for node in nodes.values()
            if node["type"] == "read"
        }
        if len(sources) > 1:
            issue(
                "mixed_sources", "nodes", "한 업무 방식에서는 한 종류의 자료만 확인할 수 있습니다."
            )
        # A merge can consume only facts available on every incoming path.
        results = set(_RESULT_FACTS.values())
        outputs: dict[str, set[str]] = {}
        for node_id in order:
            node = nodes[node_id]
            parents = [outputs.get(edge["source"], set()) for edge in incoming[node_id]]
            facts = set.intersection(*parents) if parents else set()
            # Each step needs at least one of these facts on every path that reaches it.
            required: set[str] = {
                "calculate": {f"source:{CALCULATIONS.get(node['parameters'].get('operation'))}"},
                "decide": results,
                "verify": results,
                "notify": {"verified"},
            }.get(node["type"], set())
            if node["type"] == "condition":
                required = {
                    "amount_below": {"margin"},
                    "count_above": {"shortage"},
                }.get(node["parameters"]["predicate"], {f"source:{kind}" for kind in _RESULT_FACTS})
            if required and not required & facts:
                issue(
                    "missing_input",
                    f"nodes.{node_id}",
                    "앞 경로에서 자료·계산·결과 확인을 먼저 마쳐 주세요.",
                )
            if node["type"] == "read":
                facts.add(f"source:{READ_SOURCES[node['parameters']['source']]}")
            elif node["type"] == "calculate":
                facts.add(_RESULT_FACTS[CALCULATIONS[node["parameters"]["operation"]]])
            elif node["type"] == "verify":
                facts.add("verified")
            outputs[node_id] = facts
        for kind in ("read", "calculate", "verify", "notify"):
            if not any(node["type"] == kind for node in nodes.values()):
                issue("missing_stage", "nodes", f"{NODE_LABELS[kind]} 단계를 추가해 주세요.")
        return {"valid": not issues, "issues": issues}


def validate_layout(value: Any, definition: WorkflowDefinition) -> dict[str, Any]:
    layout = _object(value, {"positions"})
    positions = layout["positions"]
    if not isinstance(positions, list) or len(positions) > 64:
        raise InvalidValue("단계 배치 목록을 확인해 주세요.")
    node_ids = {node["id"] for node in definition.payload["nodes"]}
    seen: set[str] = set()
    for position in positions:
        _object(position, {"node_id", "x", "y"})
        node_id = _identifier(position["node_id"])
        if node_id not in node_ids or node_id in seen:
            raise InvalidValue("현재 단계의 위치만 한 번씩 저장할 수 있습니다.")
        seen.add(node_id)
        for coordinate in (position["x"], position["y"]):
            if (
                type(coordinate) not in (int, float)
                or not math.isfinite(coordinate)
                or abs(coordinate) > 100_000
            ):
                raise InvalidValue("단계 위치는 유한한 화면 좌표로 지정해 주세요.")
    return deepcopy(layout)
