"""배포 엔진의 남은 호출 공백과 연결된 수신함을 함께 검증한다 (PLAN_61·PLAN_66).

## 🔴 왜 문서가 아니라 테스트인가

Phase 7 은 배포 엔진을 만들었다: `distribute_declaration`(승격판)·재승인 대기·도달 확인.
미연결 경로는 아래 목록으로 유지한다. HQ02 수령 확인은 실제 API와 app-role 서비스에서
호출되므로 별도 양성 센서가 연결을 지킨다 —

  · 배포를 누르는 화면·라우트는 **Phase 8**(저작·추출·승급 표면)이 소유한다
  · 문서 개정을 감지해 `flag_revised_standards` 를 부르는 인입 훅은 **PLAN_32**(OKF)의 것이다
  · 초안 추출(`draft_declaration_from_document`)을 부르는 저작 화면은 **8.5**인데 그것이
    **D-1(기획) 결정 대기**다 — 정보구조는 코딩 에이전트가 정할 자리가 아니다
  · 도달을 찍는 알림함은 계획서 §2.2 P5 가 *"인앱 알림함"* 이라고만 적어 두었다

⚠️ 이 상태는 이 레포가 이미 두 번 겪은 모양이다: `readers-without-a-writer`(인가 근거 행을
읽는 곳 16, 쓰는 곳 0)와 `zero-firings-looks-like-idle`(주기 Job 의 *"0건"* 이 *"할 일이
없다"* 와 *"부를 사람이 없다"* 를 구별 못 한다). 둘 다 **양쪽이 자기 자리에서는 옳은데
이음매만 무검증**이었다.

🔒 그래서 공백을 산문이 아니라 **단언**으로 적는다. 이 센서는 양방향으로 말한다:
호출자가 생기면 *"목록을 지워라"*, 없어지면 *"누가 걷어냈나"*.
"""

from __future__ import annotations

import ast
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"

#: 함수 이름 → 그것을 부를 주인. 🔒 호출자가 생기면 그 줄을 **지운다** — 그때 이 파일이
#: 비어도 아래 수신함 연결 회귀는 유지한다.
_AWAITING_CALLER = {
    "distribute_declaration": "Phase 8 (저작·배포 표면)",
    # Phase 8.6. ⚠️ 부를 화면(8.5 저작 화면)이 **D-1 기획 결정 대기**라 아직 호출자가
    #    없다 — 이것은 순서이지 결함이 아니다.
    "draft_declaration_from_document": "Phase 8.5 (저작 화면 · D-1 대기)",
}

#: 정의 자체는 여기 있다. 🔒 이름을 바꾸면 이 센서가 조용해지지 않도록 파일도 함께 센다.
_DEFINED_IN = {
    "distribute_declaration": "src/application/use_cases/distribute_declaration.py",
    "flag_revised_standards": "src/application/use_cases/flag_revised_standards.py",
    "mark_reached": "src/infrastructure/persistence/declaration_distributions.py",
    "draft_declaration_from_document": (
        "src/application/use_cases/draft_declaration_from_document.py"
    ),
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


def test_distribution_engine_callers_are_still_absent() -> None:
    """⚠️ 공백을 등재한다 — 호출자가 생기면 이 테스트가 **그 사실을 알린다**."""
    appeared = {name: _call_sites(name) for name in _AWAITING_CALLER}
    found = {name: sites for name, sites in appeared.items() if sites}

    assert not found, (
        "배포 엔진에 production 호출자가 생겼다 🎉 — `_AWAITING_CALLER` 에서 그 줄을 "
        "지우고, 그 경로를 관통하는 테스트가 있는지 확인하라:\n  "
        + "\n  ".join(f"{name} ← {sorted(sites)}" for name, sites in sorted(found.items()))
    )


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
