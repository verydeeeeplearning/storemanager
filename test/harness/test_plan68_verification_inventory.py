"""PLAN68 인수 대조표가 가리키는 시험과 증거가 실재하는가 (PLAN_68C §4 · P68-Q01).

## 🔴 왜 센서가 필요한가

`docs/release/plan68/acceptance-matrix.json` 은 요구사항 R68-NN 마다 그 요구사항을
지지하는 시험 ID(`test_nodeids`), 증거가 도달한 층(`evidence_layer`), 마지막 실행 기록
(`latest_run_id`)을 적는다. 이 값은 사람이 손으로 적는다. 따라서 시험 이름이 바뀌거나
파일이 옮겨지면 대조표는 존재하지 않는 시험을 근거로 계속 주장하게 된다. 그 상태는
실패로 나타나지 않는다. 대조표를 읽는 사람은 근거가 있다고 믿고, 실제로는 아무 시험도
그 요구사항을 지지하지 않는다.

## 🔒 이 센서가 보는 것

1. 요구사항 ID 가 중복 없이 `R68-NN` 형식이고 필드 3개가 모두 있다.
2. `test_nodeids` 의 파일이 존재하고, pytest ID 는 AST 로 함수(또는 클래스 메서드)를
   찾으며, 웹 vitest·Playwright ID 는 그 제목 문자열이 파일 안에 따옴표로 있다.
3. status 가 `verified` 이면 `acceptance_evidence` 와 `test_nodeids` 가 비어 있지 않다.
4. `evidence_layer` 는 L0~L3 또는 null 이고, 시험이 없으면 null 이다. L1 은 실 PG 또는
   실 API Playwright 시험을 하나 이상 가져야 하고, L2·L3 은 `acceptance_evidence` 를
   가져야 한다.
5. `acceptance_evidence` 와 `supporting_*` 가 실제 파일(또는 실재하는 시험)을 가리킨다.
6. `latest_run_id` 는 null 이거나 `execution-log.jsonl` 의 `run_id` 하나와 같다.

🔒 이 센서는 통과를 주장하지 않는다. 시험이 실재한다는 것과 그 시험이 통과했다는 것은
   다른 주장이다. 이 센서는 앞의 것만 본다.

🥇 각 검사 함수는 대조표 경로를 인자로 받는다. 아래 부정 대조는 `tmp_path` 의 변형
   사본으로 각 검사가 실제로 실패하는지 확인한다. 검사가 내용을 읽지 않으면 그 대조가
   빨개진다.
"""

from __future__ import annotations

import ast
import copy
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_MATRIX = _ROOT / "docs" / "release" / "plan68" / "acceptance-matrix.json"
_LOG = _ROOT / "docs" / "release" / "plan68" / "execution-log.jsonl"

_ID = re.compile(r"^R68-\d{2}$")
_FIELDS = ("test_nodeids", "evidence_layer", "latest_run_id")
_LAYERS = {"L0", "L1", "L2", "L3"}
#: 실 PG 또는 실 API 를 쓰는 시험만 L1 증거가 될 수 있다. 기본 Playwright 스위트
#: (`e2e/tests/`)는 fixture 모드라 L1 이 아니다.
_L1_PREFIXES = ("test/integration/", "e2e/manager/", "e2e/live/")


def _requirements(matrix: Path) -> list[dict[str, Any]]:
    return json.loads(matrix.read_text(encoding="utf-8"))["requirements"]


def _kind(nodeid: str) -> str | None:
    """시험 ID 의 형식을 고른다. 알 수 없는 형식이면 None."""
    file, sep, target = nodeid.partition("::")
    if not sep or not target:
        return None
    if file.startswith("test/") and file.endswith(".py"):
        return "pytest"
    if file.startswith("web/") and re.search(r"\.test\.tsx?$", file):
        return "vitest"
    if file.startswith("e2e/") and file.endswith(".spec.ts"):
        return "playwright"
    return None


def _is_l1(nodeid: str) -> bool:
    file = nodeid.partition("::")[0]
    return file.startswith(_L1_PREFIXES) or file.endswith("_pg.py")


def _pytest_target_exists(path: Path, target: str) -> bool:
    """`func` 또는 `Class::method` 를 AST 로 찾는다. 파라미터 접미사 `[...]` 는 뗀다."""
    parts = target.split("::")
    parts[-1] = parts[-1].split("[", 1)[0]
    scope: list[ast.stmt] = ast.parse(path.read_text(encoding="utf-8")).body
    for name in parts[:-1]:
        cls = next((n for n in scope if isinstance(n, ast.ClassDef) and n.name == name), None)
        if cls is None:
            return False
        scope = cls.body
    return any(
        isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name == parts[-1] for n in scope
    )


def _title_exists(path: Path, title: str) -> bool:
    text = path.read_text(encoding="utf-8")
    return any(f"{q}{title}{q}" in text for q in ("'", '"', "`"))


def _nodeid_problem(nodeid: str, root: Path) -> str | None:
    kind = _kind(nodeid)
    if kind is None:
        return f"{nodeid!r}: 알 수 없는 시험 ID 형식"
    file, _, target = nodeid.partition("::")
    path = root / file
    if not path.is_file():
        return f"{nodeid!r}: 파일이 없다"
    found = _pytest_target_exists(path, target) if kind == "pytest" else _title_exists(path, target)
    return None if found else f"{nodeid!r}: 파일에 해당 시험이 없다"


def check_requirement_ids(matrix: Path) -> list[str]:
    """(a) ID 형식·중복, 필드 3개의 존재."""
    problems: list[str] = []
    seen: set[str] = set()
    for req in _requirements(matrix):
        rid = req.get("id")
        if not isinstance(rid, str) or not _ID.match(rid):
            problems.append(f"{rid!r}: R68-NN 형식이 아니다")
        elif rid in seen:
            problems.append(f"{rid}: 중복된 요구사항 ID")
        else:
            seen.add(rid)
        missing = [field for field in _FIELDS if field not in req]
        if missing:
            problems.append(f"{rid}: 필드 없음 {missing}")
    return problems


def check_test_nodeids(matrix: Path, root: Path = _ROOT) -> list[str]:
    """(b) 각 시험 ID 가 실재하는 파일·함수·제목을 가리킨다."""
    problems: list[str] = []
    for req in _requirements(matrix):
        nodeids = req.get("test_nodeids")
        if not isinstance(nodeids, list) or not all(isinstance(n, str) for n in nodeids):
            problems.append(f"{req.get('id')}: test_nodeids 는 문자열 목록이어야 한다")
            continue
        if len(set(nodeids)) != len(nodeids):
            problems.append(f"{req['id']}: test_nodeids 에 중복이 있다")
        for nodeid in nodeids:
            problem = _nodeid_problem(nodeid, root)
            if problem:
                problems.append(f"{req['id']}: {problem}")
    return problems


def check_verified_has_evidence(matrix: Path) -> list[str]:
    """(c) verified 는 인수 증거와 시험 ID 를 둘 다 가져야 한다."""
    return [
        f"{req['id']}: 근거 없이 verified 다"
        for req in _requirements(matrix)
        if req.get("status") == "verified"
        and (not req.get("acceptance_evidence") or not req.get("test_nodeids"))
    ]


def check_evidence_layer(matrix: Path) -> list[str]:
    """(d) 층 어휘, 빈 목록의 null, 층이 요구하는 근거."""
    problems: list[str] = []
    for req in _requirements(matrix):
        rid, layer = req.get("id"), req.get("evidence_layer")
        nodeids = req.get("test_nodeids") or []
        if layer is not None and layer not in _LAYERS:
            problems.append(f"{rid}: 허용되지 않은 층 {layer!r}")
        elif not nodeids and layer is not None:
            problems.append(f"{rid}: 시험이 없는데 층이 {layer!r} 다")
        elif nodeids and layer is None:
            problems.append(f"{rid}: 시험이 있는데 층이 null 이다")
        elif layer == "L1" and not any(_is_l1(n) for n in nodeids):
            problems.append(f"{rid}: L1 인데 실 PG·실 API 시험이 하나도 없다")
        elif layer in {"L2", "L3"} and not req.get("acceptance_evidence"):
            problems.append(f"{rid}: {layer} 인데 acceptance_evidence 가 비어 있다")
    return problems


def check_evidence_paths(matrix: Path, root: Path = _ROOT) -> list[str]:
    """(e) acceptance_evidence·supporting_* 가 실재하는 파일 또는 시험을 가리킨다."""
    problems: list[str] = []
    for req in _requirements(matrix):
        keys = [k for k in req if k == "acceptance_evidence" or k.startswith("supporting_")]
        for key in keys:
            for ref in req[key]:
                if "::" in ref:
                    problem = _nodeid_problem(ref, root)
                elif not (root / ref).is_file():
                    problem = f"{ref!r}: 파일이 없다"
                else:
                    problem = None
                if problem:
                    problems.append(f"{req['id']}.{key}: {problem}")
    return problems


def check_latest_run_id(matrix: Path, log: Path = _LOG) -> list[str]:
    """(f) latest_run_id 는 실행 기록에 있는 run_id 여야 한다."""
    lines = log.read_text(encoding="utf-8").splitlines()
    run_ids = {json.loads(line).get("run_id") for line in lines if line.strip()}
    return [
        f"{req['id']}: 실행 기록에 없는 run_id {req['latest_run_id']!r}"
        for req in _requirements(matrix)
        if req.get("latest_run_id") is not None and req["latest_run_id"] not in run_ids
    ]


_CHECKS: dict[str, Callable[[Path], list[str]]] = {
    "ids": check_requirement_ids,
    "nodeids": check_test_nodeids,
    "verified": check_verified_has_evidence,
    "layer": check_evidence_layer,
    "paths": check_evidence_paths,
    "run_id": check_latest_run_id,
}


@pytest.mark.parametrize("name", sorted(_CHECKS))
def test_the_plan68_matrix_passes_each_inventory_check(name: str) -> None:
    problems = _CHECKS[name](_MATRIX)
    assert not problems, f"PLAN68 대조표 검사 {name!r} 실패:\n  " + "\n  ".join(problems)


def test_the_matrix_exercises_every_nodeid_form() -> None:
    """🥇 **양성 대조.** 한 형식도 없으면 그 분기의 검사는 0건을 비교하며 통과한다."""
    nodeids = [n for req in _requirements(_MATRIX) for n in req["test_nodeids"]]
    kinds = {_kind(n) for n in nodeids}

    assert len(_requirements(_MATRIX)) >= 1, "요구사항을 읽지 못했다"
    assert {"pytest", "vitest", "playwright"} <= kinds, f"대조표에 있는 형식: {kinds}"
    assert any("::" in n.partition("::")[2] for n in nodeids if _kind(n) == "pytest"), (
        "클래스 메서드 ID 가 없으면 Class::method 분기를 검증하지 못한다"
    )


def test_pytest_parameter_suffix_is_ignored(tmp_path: Path) -> None:
    """파라미터 사례 ID 는 함수 이름으로 해석한다."""
    source = tmp_path / "test_sample.py"
    source.write_text("def test_case(x):\n    pass\n", encoding="utf-8")

    assert _pytest_target_exists(source, "test_case[first-x]")
    assert not _pytest_target_exists(source, "test_other[first-x]")


# ── 부정 대조: 변형 사본에서 해당 검사가 실패해야 한다 ──────────────────────────


def _first(doc: dict[str, Any], predicate: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
    req = next((r for r in doc["requirements"] if predicate(r)), None)
    assert req is not None, "부정 대조에 쓸 요구사항을 찾지 못했다. 대조표가 바뀌었나?"
    return req


def _with_kind(kind: str) -> Callable[[dict[str, Any]], bool]:
    return lambda r: any(_kind(n) == kind for n in r["test_nodeids"])


def _replace_nodeid(doc: dict[str, Any], kind: str, make: Callable[[str], str]) -> None:
    req = _first(doc, _with_kind(kind))
    index = next(i for i, n in enumerate(req["test_nodeids"]) if _kind(n) == kind)
    req["test_nodeids"][index] = make(req["test_nodeids"][index])


def _empty_nodeids_keep_layer(doc: dict[str, Any]) -> None:
    _first(doc, lambda r: r["evidence_layer"] is not None)["test_nodeids"] = []


def _missing_pytest_function(doc: dict[str, Any]) -> None:
    _replace_nodeid(doc, "pytest", lambda n: n.rsplit("::", 1)[0] + "::test_no_such_function")


def _missing_class_method(doc: dict[str, Any]) -> None:
    req = _first(doc, lambda r: any(n.count("::") == 2 for n in r["test_nodeids"]))
    index = next(i for i, n in enumerate(req["test_nodeids"]) if n.count("::") == 2)
    file, cls, _ = req["test_nodeids"][index].split("::")
    req["test_nodeids"][index] = f"{file}::{cls}::test_no_such_method"


def _missing_web_title(doc: dict[str, Any]) -> None:
    _replace_nodeid(doc, "vitest", lambda n: n.partition("::")[0] + "::no such test title")


def _missing_playwright_title(doc: dict[str, Any]) -> None:
    _replace_nodeid(doc, "playwright", lambda n: n.partition("::")[0] + "::없는 시험 제목")


def _missing_file(doc: dict[str, Any]) -> None:
    _replace_nodeid(doc, "pytest", lambda _: "test/unit/domain/test_no_such_file.py::test_x")


def _verified_without_evidence(doc: dict[str, Any]) -> None:
    req = _first(doc, lambda r: bool(r["test_nodeids"]))
    req["status"], req["acceptance_evidence"] = "verified", []


def _verified_without_tests(doc: dict[str, Any]) -> None:
    req = _first(doc, lambda r: not r["test_nodeids"])
    req["status"] = "verified"
    req["acceptance_evidence"] = ["docs/release/plan68/acceptance-matrix.json"]


def _unknown_layer(doc: dict[str, Any]) -> None:
    _first(doc, lambda r: bool(r["test_nodeids"]))["evidence_layer"] = "L4"


def _l1_without_l1_test(doc: dict[str, Any]) -> None:
    req = _first(doc, lambda r: bool(r["test_nodeids"]))
    req["test_nodeids"] = [n for n in req["test_nodeids"] if not _is_l1(n)] or [
        "test/harness/test_plan68_verification_inventory.py::test_the_matrix_exercises_every_nodeid_form"
    ]
    req["evidence_layer"] = "L1"


def _duplicate_id(doc: dict[str, Any]) -> None:
    doc["requirements"][1]["id"] = doc["requirements"][0]["id"]


def _malformed_id(doc: dict[str, Any]) -> None:
    doc["requirements"][0]["id"] = "R68-1"


def _missing_field(doc: dict[str, Any]) -> None:
    del doc["requirements"][0]["latest_run_id"]


def _missing_acceptance_path(doc: dict[str, Any]) -> None:
    doc["requirements"][0]["acceptance_evidence"] = ["docs/release/plan68/evidence/no-such.xml"]


def _missing_supporting_path(doc: dict[str, Any]) -> None:
    doc["requirements"][0]["supporting_intake_evidence"] = ["docs/release/plan68/no-such.xml"]


def _missing_supporting_test(doc: dict[str, Any]) -> None:
    doc["requirements"][0]["supporting_contract_tests"] = [
        "test/unit/domain/test_manager_conversation_contracts.py::test_no_such_contract"
    ]


def _unknown_run_id(doc: dict[str, Any]) -> None:
    doc["requirements"][0]["latest_run_id"] = "run-that-was-never-recorded"


_MUTATIONS: dict[str, tuple[str, Callable[[dict[str, Any]], None]]] = {
    "empty_nodeids_keep_layer": ("layer", _empty_nodeids_keep_layer),
    "missing_pytest_function": ("nodeids", _missing_pytest_function),
    "missing_class_method": ("nodeids", _missing_class_method),
    "missing_web_title": ("nodeids", _missing_web_title),
    "missing_playwright_title": ("nodeids", _missing_playwright_title),
    "missing_file": ("nodeids", _missing_file),
    "verified_without_evidence": ("verified", _verified_without_evidence),
    "verified_without_tests": ("verified", _verified_without_tests),
    "unknown_layer": ("layer", _unknown_layer),
    "l1_without_l1_test": ("layer", _l1_without_l1_test),
    "duplicate_id": ("ids", _duplicate_id),
    "malformed_id": ("ids", _malformed_id),
    "missing_field": ("ids", _missing_field),
    "missing_acceptance_path": ("paths", _missing_acceptance_path),
    "missing_supporting_path": ("paths", _missing_supporting_path),
    "missing_supporting_test": ("paths", _missing_supporting_test),
    "unknown_run_id": ("run_id", _unknown_run_id),
}


@pytest.mark.parametrize("mutation", sorted(_MUTATIONS))
def test_each_check_fails_on_a_mutated_copy(tmp_path: Path, mutation: str) -> None:
    """원본은 건드리지 않고 사본만 바꾼다. 같은 검사가 원본에서는 통과해야 대조가 성립한다."""
    check_name, mutate = _MUTATIONS[mutation]
    check = _CHECKS[check_name]
    original = json.loads(_MATRIX.read_text(encoding="utf-8"))
    changed = copy.deepcopy(original)
    mutate(changed)
    assert changed != original, "부정 대조가 대조표를 실제로 바꾸지 않았다"

    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")
    candidate = tmp_path / "acceptance-matrix.json"
    candidate.write_text(json.dumps(changed, ensure_ascii=False), encoding="utf-8")

    assert not check(baseline), f"변형 전 사본이 이미 {check_name!r} 검사에 실패한다"
    assert check(candidate), f"{mutation!r} 변형을 {check_name!r} 검사가 잡지 못했다"
