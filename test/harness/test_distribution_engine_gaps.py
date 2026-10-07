"""배포 엔진의 연결된 수신함과 개정 재검토 경로를 검증한다 (PLAN_61·PLAN_66).

## 🔴 왜 문서가 아니라 테스트인가

Phase 7 은 배포 엔진을 만들었다. 재승인 대기와 도달 확인은 실제 API와 app-role 서비스에서
호출되므로 이 센서가 그 연결을 지킨다 —

  · 문서 개정을 감지해 `flag_revised_standards` 를 부르는 인입 훅은 **PLAN_32**(OKF)의 것이다
  · 도달을 찍는 알림함은 계획서 §2.2 P5 가 *"인앱 알림함"* 이라고만 적어 두었다

2026-10-07 PLAN_70 Phase 2 에서 호출자가 없던 `distribute_declaration` 과
`draft_declaration_from_document` 를 지웠다. 그 둘의 '호출자 대기' 등재와 부재 단언도 함께
지웠다. 실제 배포와 재승인은 `work_plan_authoring.py` 가 한다.

⚠️ 호출자 없는 공백을 산문으로만 두면 이 레포가 이미 두 번 겪은 모양이 된다:
`readers-without-a-writer`(인가 근거 행을 읽는 곳 16, 쓰는 곳 0)와
`zero-firings-looks-like-idle`(주기 Job 의 *"0건"* 이 *"할 일이 없다"* 와 *"부를 사람이
없다"* 를 구별 못 한다). 둘 다 **양쪽이 자기 자리에서는 옳은데 이음매만 무검증**이었다.

🔒 그래서 연결을 산문이 아니라 **단언**으로 적는다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"

#: 정의 자체는 여기 있다. 🔒 이름을 바꾸면 이 센서가 조용해지지 않도록 파일도 함께 센다.
_DEFINED_IN = {
    "flag_revised_standards": "src/application/use_cases/flag_revised_standards.py",
    "mark_reached": "src/infrastructure/persistence/declaration_distributions.py",
}


def _python_files() -> list[Path]:
    return [p for p in _SRC.rglob("*.py") if "__pycache__" not in p.parts]


def _call_sites(name: str) -> set[str]:
    """`name(...)` 을 **호출**하는 모듈. 정의·import 는 세지 않는다."""
    sites: set[str] = set()
    for path in _python_files():
        rel = path.relative_to(_SRC.parent).as_posix()
        if rel == _DEFINED_IN.get(name):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError:  # pragma: no cover - 구문 오류는 다른 게이트가 잡는다
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            called = (
                func.id
                if isinstance(func, ast.Name)
                else func.attr
                if isinstance(func, ast.Attribute)
                else None
            )
            if called == name:
                sites.add(rel)
    return sites


def test_the_distribution_engine_is_defined_where_the_register_says() -> None:
    """🔒 **먼저 존재를 확인한다.** 이름이 바뀌면 아래 센서가 *"호출자 0건"* 을 계속
    보고하는데, 그것은 공백이 아니라 **센서가 과녁을 잃은 것**이다 — 같은 문장으로 보인다.
    """
    for name, rel in _DEFINED_IN.items():
        path = _SRC.parent / rel
        assert path.exists(), f"{rel} 이 사라졌다 — 이 센서의 과녁이 없어졌다"
        source = path.read_text(encoding="utf-8")
        assert f"def {name}(" in source, f"{rel} 에 `{name}` 정의가 없다 — 이름이 바뀌었나?"


def test_document_revision_connects_the_existing_use_case_and_parser_evidence() -> None:
    assert _call_sites("flag_revised_standards") == {
        "src/infrastructure/persistence/document_revisions.py"
    }
    assert _call_sites("capture_document_manifest") == {
        "src/infrastructure/okf/ingest_processor.py"
    }
    worker = _SRC.parent / "scripts/workers/run_okf_ingest_worker.py"
    tree = ast.parse(worker.read_text(encoding="utf-8"))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "drain_document_revisions"
    ]
    assert len(calls) == 2  # normal ingestion runner plus explicit provider-free revision drain


def test_receipt_ingress_keeps_the_production_reached_caller_and_shared_cursor() -> None:
    """HQ02 closes only receipt ingress; other distribution/derivation gaps stay listed."""
    service_path = "src/infrastructure/persistence/declaration_inbox.py"
    assert _call_sites("mark_reached") == {service_path}
    tree = ast.parse((_SRC.parent / service_path).read_text(encoding="utf-8"))
    service = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "PostgresDeclarationInboxService"
    )
    acknowledge = next(
        node
        for node in service.body
        if isinstance(node, ast.FunctionDef) and node.name == "acknowledge"
    )
    calls = [
        node
        for node in ast.walk(acknowledge)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "mark_reached"
    ]
    assert len(calls) == 1
    assert any(
        keyword.arg == "cursor" and isinstance(keyword.value, ast.Name)
        for keyword in calls[0].keywords
    ), "receipt and reached projection must use the same transaction cursor"
    assert _call_sites("create_declaration_inbox_router") == {"src/infrastructure/api/main.py"}
    assert _call_sites("PostgresDeclarationInboxService") == {
        "src/infrastructure/composition/parts.py"
    }
