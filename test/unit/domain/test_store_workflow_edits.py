"""Small edit operations change a definition without the model rewriting the whole graph."""

import pytest
from src.domain.entities.store_workflow import WorkflowDefinition
from src.domain.errors import InvalidValue
from src.domain.services.store_workflow_edits import MAX_EDIT_OPERATIONS, apply_edits

from test.unit.domain.test_store_workflow import margin_definition


def base() -> WorkflowDefinition:
    return WorkflowDefinition.from_dict(margin_definition())


def edges(definition: WorkflowDefinition) -> set[tuple[str, str, str]]:
    return {(e["source"], e["branch"], e["target"]) for e in definition.payload["edges"]}


LOW = {
    "id": "low",
    "type": "condition",
    "label": "마진이 낮은가",
    "parameters": {"predicate": "amount_below", "threshold": 50_000},
}


def test_insert_after_reroutes_the_existing_path_through_a_new_condition():
    result, summary = apply_edits(
        base(),
        [{"op": "add_node", "node": LOW, "insert_after": {"source": "n2", "branch": "next"}}],
    )
    assert ("n2", "next", "n3") not in edges(result)
    assert {("n2", "next", "low"), ("low", "yes", "n3"), ("low", "no", "n3")} <= edges(result)
    assert result.validation()["valid"] is True
    assert summary == ["'마진이 낮은가' 단계를 'calculate' 다음에 추가"]


def test_existing_node_and_edge_ids_are_preserved():
    before = base()
    result, _ = apply_edits(before, [{"op": "update_node", "node_id": "n4", "label": "앱 알림"}])
    assert [n["id"] for n in result.payload["nodes"]] == [n["id"] for n in before.payload["nodes"]]
    assert [e["id"] for e in result.payload["edges"]] == [e["id"] for e in before.payload["edges"]]
    assert result.payload["nodes"][4]["label"] == "앱 알림"


def test_update_changes_parameters_but_never_the_node_type():
    added, _ = apply_edits(
        base(),
        [{"op": "add_node", "node": LOW, "insert_after": {"source": "n2", "branch": "next"}}],
    )
    result, summary = apply_edits(
        added,
        [
            {
                "op": "update_node",
                "node_id": "low",
                "parameters": {"predicate": "amount_below", "threshold": 10},
            }
        ],
    )
    assert (
        next(n for n in result.payload["nodes"] if n["id"] == "low")["parameters"]["threshold"]
        == 10
    )
    assert summary == ["'마진이 낮은가' 단계 설정 변경"]
    with pytest.raises(InvalidValue):
        apply_edits(added, [{"op": "update_node", "node_id": "low", "type": "verify"}])


def test_remove_with_reconnect_keeps_the_graph_connected():
    added, _ = apply_edits(
        base(),
        [{"op": "add_node", "node": LOW, "insert_after": {"source": "n2", "branch": "next"}}],
    )
    result, summary = apply_edits(
        added, [{"op": "remove_node", "node_id": "low", "reconnect": True}]
    )
    assert edges(result) == edges(base())
    assert "low" not in {n["id"] for n in result.payload["nodes"]}
    assert summary == ["'마진이 낮은가' 단계 삭제"]


def test_remove_without_reconnect_leaves_an_incomplete_draft_for_the_check_to_block():
    result, _ = apply_edits(base(), [{"op": "remove_node", "node_id": "n3"}])
    assert not result.validation()["valid"]
    assert all("n3" not in (e["source"], e["target"]) for e in result.payload["edges"])


def test_connect_replaces_the_same_branch_and_disconnect_removes_it():
    result, summary = apply_edits(
        base(),
        [
            {"op": "disconnect", "source": "n3", "branch": "next"},
            {"op": "connect", "source": "n2", "branch": "next", "target": "n4"},
        ],
    )
    assert ("n3", "next", "n4") not in edges(result)
    assert ("n2", "next", "n4") in edges(result)
    assert ("n2", "next", "n3") not in edges(result)
    assert summary == [
        "'verify' 단계의 다음 경로 연결 해제",
        "'calculate' 단계의 다음 경로를 'notify' 단계에 연결",
    ]
    ids = [e["id"] for e in result.payload["edges"]]
    assert len(ids) == len(set(ids))


def test_title_and_trigger_edits():
    trigger = {"kind": "daily", "time": "09:00", "timezone": "Asia/Seoul"}
    result, summary = apply_edits(
        base(),
        [{"op": "set_title", "title": "아침 마진 확인"}, {"op": "set_trigger", "trigger": trigger}],
    )
    assert result.payload["title"] == "아침 마진 확인"
    assert result.payload["trigger"] == trigger
    assert summary == ["업무 이름 변경: '아침 마진 확인'", "실행 시각 변경: 매일 09:00"]


def test_the_input_definition_is_not_mutated_and_same_edits_are_deterministic():
    before = base()
    snapshot = before.to_dict()
    operation = [
        {"op": "add_node", "node": LOW, "insert_after": {"source": "n2", "branch": "next"}}
    ]
    first, _ = apply_edits(before, operation)
    second, _ = apply_edits(before, operation)
    assert before.to_dict() == snapshot
    assert first.semantic_digest == second.semantic_digest
    assert first.to_dict() == second.to_dict()


@pytest.mark.parametrize(
    "operations",
    [
        [],
        [{"op": "rewrite_everything", "definition": {}}],
        [{"op": "add_node", "node": {**LOW, "id": "n1"}}],
        [{"op": "add_node", "node": {**LOW, "type": "payment"}}],
        [{"op": "update_node", "node_id": "missing", "label": "x"}],
        [{"op": "update_node", "node_id": "n1"}],
        [{"op": "remove_node", "node_id": "n0"}],
        [{"op": "disconnect", "source": "n1", "branch": "yes"}],
        [{"op": "connect", "source": "n1", "branch": "next", "target": "missing"}],
        [{"op": "set_title", "title": "x", "extra": 1}],
        [{"op": "add_node", "node": LOW, "insert_after": {"source": "n4", "branch": "next"}}],
        [{"op": "remove_node", "node_id": "n1"}, {"op": "add_node", "node": {**LOW, "id": "n1"}}],
        [{"op": "set_title", "title": "x"}] * (MAX_EDIT_OPERATIONS + 1),
    ],
)
def test_unsupported_or_unsafe_operations_are_rejected(operations):
    with pytest.raises(InvalidValue):
        apply_edits(base(), operations)
