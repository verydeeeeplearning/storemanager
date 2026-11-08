"""Bounded edit operations so the manager changes a workflow without rewriting the graph.

Existing node and edge identifiers are preserved. The result is schema-checked here;
graph completeness is left to the standard checks, which block an incomplete draft.
"""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from typing import Any

from src.domain.entities.store_workflow import NODE_PARAMETERS, WorkflowDefinition
from src.domain.errors import InvalidValue

MAX_EDIT_OPERATIONS = 32
_BRANCH_LABELS = {"next": "다음", "yes": "예", "no": "아니요"}
_KEYS = {
    "add_node": ({"op", "node"}, {"insert_after"}),
    "update_node": ({"op", "node_id"}, {"label", "parameters"}),
    "remove_node": ({"op", "node_id"}, {"reconnect"}),
    "connect": ({"op", "source", "branch", "target"}, set()),
    "disconnect": ({"op", "source", "branch"}, set()),
    "set_title": ({"op", "title"}, set()),
    "set_trigger": ({"op", "trigger"}, set()),
}


def _node(draft: dict[str, Any], node_id: Any) -> dict[str, Any]:
    for node in draft["nodes"]:
        if node["id"] == node_id:
            return node
    raise InvalidValue("수정할 단계를 찾을 수 없습니다.")


def _branch(value: Any) -> str:
    if value not in _BRANCH_LABELS:
        raise InvalidValue("지원하지 않는 연결 경로입니다.")
    return str(value)


def _edge_id(draft: dict[str, Any], source: str, branch: str) -> str:
    used = {edge["id"] for edge in draft["edges"]}
    stem = f"e_{source}_{branch}"[:60]
    candidate, suffix = stem, 2
    while candidate in used:
        candidate, suffix = f"{stem}_{suffix}", suffix + 1
    return candidate


def _outgoing(kind: str) -> tuple[str, ...]:
    if kind in ("condition", "decide"):
        return ("yes", "no")
    return () if kind == "notify" else ("next",)


def _add(draft: dict[str, Any], operation: dict[str, Any], original_ids: set[str]) -> str:
    node = operation["node"]
    if (
        not isinstance(node, dict)
        or not {"id", "type", "label"} <= set(node)
        or set(node) - {"id", "type", "label", "parameters"}
        or not isinstance(node["id"], str)
    ):
        raise InvalidValue("추가할 단계의 식별자, 종류, 이름을 보내 주세요.")
    if (
        not isinstance(node["type"], str)
        or node["type"] not in NODE_PARAMETERS
        or node["type"] == "start"
    ):
        raise InvalidValue("추가할 수 없는 단계 종류입니다.")
    if node["id"] in original_ids or any(item["id"] == node["id"] for item in draft["nodes"]):
        raise InvalidValue("이미 쓰인 단계 식별자입니다. 새 식별자로 추가해 주세요.")
    added = {
        "id": node["id"],
        "type": node["type"],
        "label": node["label"],
        "parameters": deepcopy(node.get("parameters", NODE_PARAMETERS[node["type"]])),
    }
    anchor = operation.get("insert_after")
    if anchor is None:
        draft["nodes"].append(added)
        return f"'{added['label']}' 단계 추가"
    if not isinstance(anchor, dict) or set(anchor) != {"source", "branch"}:
        raise InvalidValue("추가할 위치는 앞 단계와 경로로 지정해 주세요.")
    source, branch = _node(draft, anchor["source"]), _branch(anchor["branch"])
    edge = next(
        (
            item
            for item in draft["edges"]
            if item["source"] == source["id"] and item["branch"] == branch
        ),
        None,
    )
    if edge is None:
        raise InvalidValue("추가할 위치의 연결을 찾을 수 없습니다.")
    draft["nodes"].append(added)
    target, edge["target"] = edge["target"], added["id"]
    for outgoing in _outgoing(added["type"]):
        draft["edges"].append(
            {
                "id": _edge_id(draft, added["id"], outgoing),
                "source": added["id"],
                "target": target,
                "branch": outgoing,
            }
        )
    return f"'{added['label']}' 단계를 '{source['label']}' 다음에 추가"


def _update(draft: dict[str, Any], operation: dict[str, Any], original_ids: set[str]) -> str:
    node = _node(draft, operation["node_id"])
    if not {"label", "parameters"} & set(operation):
        raise InvalidValue("바꿀 이름이나 설정을 보내 주세요.")
    if "label" in operation:
        node["label"] = operation["label"]
    if "parameters" not in operation:
        return f"'{node['label']}' 단계 이름 변경"
    node["parameters"] = deepcopy(operation["parameters"])
    return f"'{node['label']}' 단계 설정 변경"


def _remove(draft: dict[str, Any], operation: dict[str, Any], original_ids: set[str]) -> str:
    node = _node(draft, operation["node_id"])
    if node["type"] == "start":
        raise InvalidValue("시작 단계는 삭제할 수 없습니다.")
    reconnect = operation.get("reconnect", False)
    if type(reconnect) is not bool:
        raise InvalidValue("이어 붙이기 여부는 참/거짓으로 보내 주세요.")
    node_id = node["id"]
    targets = {edge["target"] for edge in draft["edges"] if edge["source"] == node_id}
    if reconnect and len(targets) != 1:
        raise InvalidValue("다음 단계가 하나일 때만 앞뒤 단계를 이어 붙일 수 있습니다.")
    edges = []
    for edge in draft["edges"]:
        if edge["source"] == node_id:
            continue
        if edge["target"] == node_id:
            if not reconnect:
                continue
            # The incoming edge keeps its identifier and now points past the removed node.
            edge = {**edge, "target": next(iter(targets))}
        edges.append(edge)
    draft["nodes"].remove(node)
    draft["edges"] = edges
    return f"'{node['label']}' 단계 삭제"


def _connect(draft: dict[str, Any], operation: dict[str, Any], original_ids: set[str]) -> str:
    source, target = _node(draft, operation["source"]), _node(draft, operation["target"])
    branch = _branch(operation["branch"])
    same = [
        edge
        for edge in draft["edges"]
        if edge["source"] == source["id"] and edge["branch"] == branch
    ]
    if same:
        same[0]["target"] = target["id"]
        draft["edges"] = [edge for edge in draft["edges"] if edge not in same[1:]]
    else:
        draft["edges"].append(
            {
                "id": _edge_id(draft, source["id"], branch),
                "source": source["id"],
                "target": target["id"],
                "branch": branch,
            }
        )
    return (
        f"'{source['label']}' 단계의 {_BRANCH_LABELS[branch]} 경로를 "
        f"'{target['label']}' 단계에 연결"
    )


def _disconnect(draft: dict[str, Any], operation: dict[str, Any], original_ids: set[str]) -> str:
    source, branch = _node(draft, operation["source"]), _branch(operation["branch"])
    kept = [
        edge
        for edge in draft["edges"]
        if not (edge["source"] == source["id"] and edge["branch"] == branch)
    ]
    if len(kept) == len(draft["edges"]):
        raise InvalidValue("해제할 연결이 없습니다.")
    draft["edges"] = kept
    return f"'{source['label']}' 단계의 {_BRANCH_LABELS[branch]} 경로 연결 해제"


def _title(draft: dict[str, Any], operation: dict[str, Any], original_ids: set[str]) -> str:
    draft["title"] = operation["title"]
    return f"업무 이름 변경: '{operation['title']}'"


def _trigger(draft: dict[str, Any], operation: dict[str, Any], original_ids: set[str]) -> str:
    trigger = deepcopy(operation["trigger"])
    draft["trigger"] = trigger
    if not isinstance(trigger, dict) or trigger.get("kind") != "daily":
        return "실행 방식 변경: 직접 실행"
    days = "선택한 요일" if trigger.get("weekdays") else "매일"
    friday = f", 금요일 {trigger['friday_time']}" if trigger.get("friday_time") else ""
    return f"실행 시각 변경: {days} {trigger.get('time')}{friday}"


_HANDLERS: dict[str, Callable[[dict[str, Any], dict[str, Any], set[str]], str]] = {
    "add_node": _add,
    "update_node": _update,
    "remove_node": _remove,
    "connect": _connect,
    "disconnect": _disconnect,
    "set_title": _title,
    "set_trigger": _trigger,
}


def apply_edits(
    definition: WorkflowDefinition, operations: Any
) -> tuple[WorkflowDefinition, list[str]]:
    """Apply operations in order and return the schema-checked result with a summary."""
    if not isinstance(operations, list) or not 1 <= len(operations) <= MAX_EDIT_OPERATIONS:
        raise InvalidValue(f"수정 연산은 1~{MAX_EDIT_OPERATIONS}개로 보내 주세요.")
    draft = definition.to_dict()
    original_ids = {node["id"] for node in draft["nodes"]}
    summary = []
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("op") not in _KEYS:
            raise InvalidValue("지원하지 않는 수정 연산입니다.")
        required, optional = _KEYS[operation["op"]]
        if not required <= set(operation) or set(operation) - required - optional:
            raise InvalidValue("수정 연산에 필요한 값만 보내 주세요.")
        summary.append(_HANDLERS[operation["op"]](draft, operation, original_ids))
    return WorkflowDefinition.from_dict(draft), summary
