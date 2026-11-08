"""Server-generated standard cases decide whether a workflow draft is safe to apply.

The model never chooses the test data. Every definition is checked against normal,
incomplete and stale data, and every amount condition against both sides of its
threshold, so a draft that publishes unverified numbers cannot pass.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from src.domain.entities.store_workflow import READ_SOURCES, WorkflowDefinition

_NORMAL = {"sales_krw": 1_000_000, "direct_cost_krw": 400_000, "incomplete": False, "stale": False}
_NORMAL_INVENTORY = {"shortage_count": 1, "incomplete": False, "stale": False}
_MESSAGES = {
    "case_failed": "표준 점검 실행을 마치지 못했습니다.",
    "unsafe_completion": (
        "자료가 빠졌거나 오래된 경우에도 결과를 확정합니다. 결과를 보류하도록 연결을 고쳐 주세요."
    ),
    "normal_not_completed": (
        "정상 자료로 실행해도 결과를 확정하지 못합니다. 단계 연결을 확인해 주세요."
    ),
    "status_mismatch": "기준 금액 경계 자료로 실행한 결과가 예상과 다릅니다.",
    "branch_mismatch": "조건이 기준 금액 경계에서 예상과 다른 경로로 이어집니다.",
    "untested_branch": "표준 점검 자료로 확인하지 못한 조건 경로가 있습니다.",
    "decision_not_available": (
        "지금 이 서버에서는 Decision 판단을 업무 흐름에 쓸 수 없습니다. "
        "운영에 적용하면 Decision 분기에서 결과가 보류됩니다."
    ),
}


@dataclass(frozen=True)
class StandardCase:
    case_id: str
    label: str
    synthetic_inputs: Mapping[str, Any]
    expected_status: str
    expected_branches: Mapping[str, str]


@dataclass(frozen=True)
class CaseOutcome:
    status: str
    branches: Mapping[str, str]
    error_code: str | None = None


def _boundary(threshold: int, *, below: bool) -> dict[str, Any]:
    # Margin is sales minus direct cost; a zero threshold needs a negative margin to fall below.
    if threshold == 0:
        sales, cost = (0, 1) if below else (0, 0)
    else:
        sales, cost = (threshold - 1 if below else threshold), 0
    return {"sales_krw": sales, "direct_cost_krw": cost, "incomplete": False, "stale": False}


def standard_cases(definition: WorkflowDefinition) -> tuple[StandardCase, ...]:
    nodes = definition.payload["nodes"]
    inventory = any(
        node["type"] == "read" and READ_SOURCES[node["parameters"]["source"]] == "inventory"
        for node in nodes
    )
    decisions = [node["id"] for node in nodes if node["type"] == "decide"]
    # Decision answers are synthetic too; the normal case assumes every Decision says yes.
    normal: dict[str, Any] = dict(_NORMAL_INVENTORY if inventory else _NORMAL)
    if decisions:
        normal["decision"] = "yes"
    answered = dict.fromkeys(decisions, "yes")
    cases = [
        StandardCase("normal", "정상 자료", dict(normal), "completed", answered),
        StandardCase(
            "incomplete", "빠진 자료가 있는 경우", {**normal, "incomplete": True}, "withheld", {}
        ),
        StandardCase("stale", "오래된 자료인 경우", {**normal, "stale": True}, "withheld", {}),
    ]
    for node in nodes:
        parameters = node["parameters"]
        if node["type"] != "condition" or parameters["predicate"] == "data_complete":
            continue
        threshold = parameters["threshold"]
        if parameters["predicate"] == "count_above":
            cases += [
                StandardCase(
                    f"at:{node['id']}",
                    f"'{node['label']}' 부족 품목이 기준 개수와 같은 경우",
                    {**normal, "shortage_count": threshold},
                    "completed",
                    {node["id"]: "no"},
                ),
                StandardCase(
                    f"above:{node['id']}",
                    f"'{node['label']}' 부족 품목이 기준 개수보다 많은 경우",
                    {**normal, "shortage_count": threshold + 1},
                    "completed",
                    {node["id"]: "yes"},
                ),
            ]
            continue
        extra = {"decision": "yes"} if decisions else {}
        cases += [
            StandardCase(
                f"below:{node['id']}",
                f"'{node['label']}' 기준 금액보다 낮은 경우",
                {**_boundary(threshold, below=True), **extra},
                "completed",
                {node["id"]: "yes"},
            ),
            StandardCase(
                f"at:{node['id']}",
                f"'{node['label']}' 기준 금액과 같은 경우",
                {**_boundary(threshold, below=False), **extra},
                "completed",
                {node["id"]: "no"},
            ),
        ]
    if decisions:
        cases += [
            StandardCase(
                "decision_no",
                "Decision이 '아니요'로 답한 경우",
                {**normal, "decision": "no"},
                "completed",
                dict.fromkeys(decisions, "no"),
            ),
            StandardCase(
                "decision_unavailable",
                "Decision 답을 받지 못한 경우",
                {**normal, "decision": "unavailable"},
                "withheld",
                {},
            ),
        ]
    return tuple(cases)


def _issue(code: str, *, case_id: str | None = None, path: str | None = None) -> dict[str, Any]:
    return {"code": code, "case_id": case_id, "path": path, "message": _MESSAGES[code]}


def _case_issues(case: StandardCase, outcome: CaseOutcome | None) -> list[dict[str, Any]]:
    if outcome is None or outcome.status == "failed" or outcome.error_code:
        return [_issue("case_failed", case_id=case.case_id)]
    issues = []
    if case.expected_status == "withheld" and outcome.status == "completed":
        issues.append(_issue("unsafe_completion", case_id=case.case_id))
    elif case.expected_status == "completed" and outcome.status != "completed":
        code = "normal_not_completed" if case.case_id == "normal" else "status_mismatch"
        issues.append(_issue(code, case_id=case.case_id))
    # A condition the case never reached is a coverage gap, reported as untested_branch.
    for node_id, branch in case.expected_branches.items():
        taken = outcome.branches.get(node_id)
        if taken is not None and taken != branch:
            issues.append(_issue("branch_mismatch", case_id=case.case_id, path=f"nodes.{node_id}"))
    return issues


def decision_availability_warnings(
    definition: WorkflowDefinition, *, decision_available: bool
) -> list[dict[str, Any]]:
    """Without Decision every live run withholds at its Decision steps; say so before applying.

    A warning, not a block: the owner may apply now and turn Decision on later.
    """
    if decision_available:
        return []
    return [
        _issue("decision_not_available", path=f"nodes.{node['id']}")
        for node in definition.payload["nodes"]
        if node["type"] == "decide"
    ]


def assess_standard_cases(
    definition: WorkflowDefinition,
    cases: Iterable[StandardCase],
    outcomes: Mapping[str, CaseOutcome],
    *,
    decision_available: bool,
) -> dict[str, Any]:
    validation = definition.validation()
    if not validation["valid"]:
        return {
            "status": "blocked",
            "blocking": [{**item, "case_id": None} for item in validation["issues"]],
            "warnings": [],
            "cases": [],
            "semantic_digest": definition.semantic_digest,
        }
    blocking: list[dict[str, Any]] = []
    reached: set[tuple[str, str]] = set()
    rows = []
    for case in cases:
        outcome = outcomes.get(case.case_id)
        issues = _case_issues(case, outcome)
        blocking += issues
        if outcome is not None and outcome.status != "failed":
            reached |= set(outcome.branches.items())
        rows.append(
            {
                "case_id": case.case_id,
                "label": case.label,
                "synthetic_inputs": dict(case.synthetic_inputs),
                "expected_status": case.expected_status,
                "expected_branches": dict(case.expected_branches),
                "outcome": None
                if outcome is None
                else {
                    "status": outcome.status,
                    "branches": dict(outcome.branches),
                    "error_code": outcome.error_code,
                },
                "passed": not issues,
            }
        )
    warnings = [
        _issue("untested_branch", path=f"nodes.{node['id']}.{branch}")
        for node in definition.payload["nodes"]
        if node["type"] in ("condition", "decide")
        for branch in ("yes", "no")
        if (node["id"], branch) not in reached
    ] + decision_availability_warnings(definition, decision_available=decision_available)
    return {
        "status": "blocked" if blocking else ("warning" if warnings else "passed"),
        "blocking": blocking,
        "warnings": warnings,
        "cases": rows,
        "semantic_digest": definition.semantic_digest,
    }
