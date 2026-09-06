"""Readiness manifest drift checks for PLAN_06/28/29/34."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

import pytest
from scripts.checks.check_readiness_manifest import only_external_approvals_pending

pytestmark = [pytest.mark.readiness]

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "test" / "readiness" / "readiness_manifest.json"

REQUIRED_FIELDS = {
    "test_id",
    "marker",
    "source_plan",
    "w12_requirement",
    "owner",
    "active_now",
    "blocking",
    "command",
    "implementation_state",
    "awaiting_impl_source",
    "collected_by_readiness",
    "last_result",
    "release_claim_allowed",
}

REQUIRED_REQUIREMENTS = {
    "production_readiness_gate",
    "runbooks_minimal",
    "quality_readiness",
    "slo_readiness",
    "trace_schema",
    "trace_redaction",
    "metric_dimensions",
    "cost_budget",
    "eval_sampling_retention",
    "agent_trace_spans",
    "model_gateway_privacy",
    "connector_credentials_no_trace",
    "tenant_trace_isolation",
    "tool_gateway_policy",
    "online_eval_automation",
    "triage_inbox_routing",
    "automation_unattended_guardrails",
    "health_liveness_no_dependency",
    "readiness_reflects_dependencies",
    "graceful_drain_no_inflight_loss",
    "tick_idempotent_claim",
    "checkpoint_schema_rollback_compatible",
    "secret_not_baked_in_image",
    "service_role_path_isolated",
}


def _entries() -> list[dict[str, Any]]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _split_test_id(test_id: str) -> tuple[Path, str] | None:
    if test_id.startswith("planned/"):
        return None
    path, _, test_name = test_id.partition("::")
    return ROOT / path, test_name


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _has_readiness_marker(tree: ast.Module) -> bool:
    return any(
        isinstance(node, ast.Attribute) and node.attr == "readiness" for node in ast.walk(tree)
    )


def _module_has_readiness_marker(tree: ast.Module) -> bool:
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == "pytestmark" for target in node.targets
        ):
            continue
        if any(
            isinstance(child, ast.Attribute) and child.attr == "readiness"
            for child in ast.walk(node.value)
        ):
            return True
    return False


def _has_test_function(tree: ast.Module, test_name: str) -> bool:
    return any(isinstance(node, ast.FunctionDef) and node.name == test_name for node in tree.body)


def _node_has_readiness_marker(node: ast.FunctionDef) -> bool:
    return any(
        isinstance(child, ast.Attribute) and child.attr == "readiness"
        for decorator in node.decorator_list
        for child in ast.walk(decorator)
    )


def _readiness_node_ids() -> set[str]:
    node_ids: set[str] = set()
    for path in (ROOT / "test").rglob("test_*.py"):
        rel_path = path.relative_to(ROOT).as_posix()
        if rel_path == "test/readiness/test_readiness_manifest.py":
            continue

        tree = _tree(path)
        module_ready = _module_has_readiness_marker(tree)
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                if module_ready or _node_has_readiness_marker(node):
                    node_ids.add(f"{rel_path}::{node.name}")
    return node_ids


def test_readiness_manifest_schema_and_required_entries():
    entries = _entries()
    assert entries
    assert {entry["w12_requirement"] for entry in entries} >= REQUIRED_REQUIREMENTS
    assert len({entry["test_id"] for entry in entries}) == len(entries)

    for entry in entries:
        assert set(entry) >= REQUIRED_FIELDS
        if entry["release_claim_allowed"]:
            assert entry["implementation_state"] == "passing"
            assert entry["collected_by_readiness"] is True
            assert entry["last_result"] == "passing"
        else:
            assert entry["implementation_state"] != "passing" or entry["blocking"] is False


def test_collected_readiness_entries_have_real_readiness_tests():
    for entry in _entries():
        if not entry["collected_by_readiness"]:
            continue

        split = _split_test_id(entry["test_id"])
        assert split is not None, entry["test_id"]
        path, test_name = split
        assert path.exists(), entry["test_id"]
        tree = _tree(path)
        assert _has_test_function(tree, test_name), entry["test_id"]
        assert _has_readiness_marker(tree), entry["test_id"]


def test_readiness_marker_collection_matches_manifest():
    expected = {entry["test_id"] for entry in _entries() if entry["collected_by_readiness"]}
    assert _readiness_node_ids() == expected


def test_unimplemented_blocking_entries_cannot_claim_release_ready():
    for entry in _entries():
        if entry["blocking"] and entry["implementation_state"] != "passing":
            assert entry["release_claim_allowed"] is False, entry["test_id"]


_BLOCKING_GAPS_TODAY = frozenset(
    {
        "lab01_calc_accuracy",
        "lab01_eligibility_exposure",
    }
)
"""지금 열려 있는 blocking 공백 — **둘**이다 (실측 2026-09-06, 전에는 셋이었다).

둘 다 독립 노무 전문가의 Ed25519 서명 대기이고, 코드 잔여가 아니다.

✅ **2026-09-06 에 `prod_assembly_from_reviewed_artifacts` 가 빠졌다(소유자 승인).**
그 행은 `implementation_state="awaiting_impl"` · `last_result="blocked"` 로 적혀 있었는데
그 주장에 근거가 없었다. 해당 테스트는 실제로 통과하고(로컬 exit 0 · CI `Readiness gate`
59 passed), 등재 사유였던 `PAYMENT_GATEWAY_VENDOR` 결정은 2026-09-04 에 토스페이먼츠로
끝나 커밋 `b19d8328` 이 빌링키 전송까지 배선했다. 즉 공백이 메워진 것이 아니라 **처음부터
공백이 아니었던 것이 뒤늦게 드러났다.**

🔒 `blocking` 은 `true` 로 남겨 두었다. 세 정적 필드가 통과이고 신선 결과도 통과라 실패로
잡히지 않으면서, 나중에 회귀하면 다시 빨개진다. `false` 로 내리면 그 감시가 사라진다.
"""


def test_todays_blocking_gaps_are_exactly_the_deferrable_external_approvals():
    """🔒 `release-readiness` 는 **지금 초록이고**, 그 초록이 무엇을 뜻하는지 여기 고정한다.

    ## 이 센서가 뒤집힌 경위 (실측 2026-09-06)

    전에는 이름이 `..._make_the_technical_ci_gate_red` 였고 *"지금 빨갛다, 그리고 그것이
    설계다"* 를 등재했다. 그 전제가 뒤집혔으므로 옛 docstring 이 지시한 대로 함께 갱신한다.

    뒤집힌 이유는 공백이 메워져서가 아니다. `prod_assembly_from_reviewed_artifacts` 의
    `awaiting_impl` 주장에 **처음부터 근거가 없었다**. 그 테스트는 통과하고 있었고, 등재
    사유였던 벤더 결정은 2026-09-04 에 끝나 있었다. 아무도 그 칸을 다시 재지 않았을 뿐이다
    ([[register-is-not-falsifiable]]).

    ⚠️ **그 사실이 6일 동안 보이지 않은 데는 두 겹이 있었다.** 첫째로 CI 가 앞 단계에서
    먼저 빨개져 이 게이트까지 도달한 적이 없었다. 둘째로 도달했을 때는 junit 아티팩트가
    숨김 이름이라 업로드되지 않아 `release-readiness` 잡이 skip 됐다. 두 겹 모두 *"판정이
    없었다"* 를 *"판정이 빨갛다"* 와 구별되지 않게 만들었다([[red-gate-hides-defects]]).

    ## 이 센서가 하는 일

    **한다** — 남은 blocking 공백이 **정확히 LAB01 둘**임을 고정한다. 그 둘은 외부 노무
    전문가 서명이라 기술 CI 가 유예할 수 있는 유일한 종류다. 셋째가 다시 생기면 이 테스트가
    빨개지며 *"CI 4단계가 다시 빨개진다"* 를 미리 말한다.

    **하지 않는다** — 게이트를 넓히지 않는다. 지연 허용을 코드 공백까지 덮게 만들면
    **초록이 곧 미준비**가 된다. 그것은 출시 정책 판단이지 센서가 정할 일이 아니다.

    🔴 **초록을 출시 승인으로 읽으면 안 된다.** 이 잡의 초록은 *"기술적으로 준비됐고 외부
    서명만 남았다"* 이지 *"출시해도 된다"* 가 아니다. 서명 둘은 여전히 비어 있다.
    """
    gaps = {
        entry["w12_requirement"]
        for entry in _entries()
        if entry["blocking"] and entry["implementation_state"] != "passing"
    }
    assert gaps == set(_BLOCKING_GAPS_TODAY), (
        f"blocking 공백 집합이 바뀌었다: {sorted(gaps)}.\n"
        "`_BLOCKING_GAPS_TODAY` 를 갱신하고, CI `backend-tests` 의 `release-readiness` "
        "잡이 여전히 초록일 수 있는지 다시 판단하라 — 그 잡은 실패가 정확히 LAB01 "
        "둘일 때만 지연 허용된다."
    )
    assert only_external_approvals_pending(
        {"ready": False, "failures": tuple(sorted(gaps)), "missing": ()}
    ), (
        "지연 허용이 더 이상 참이 아니다 — 즉 `release-readiness` 잡이 빨개진다. "
        "코드 공백이 새로 등재됐다면 그것을 닫아라. 닫을 수 없다면 이 테스트의 전제가 "
        "다시 뒤집힌 것이므로 위 docstring 과 함께 갱신하라."
    )
