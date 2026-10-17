"""LangSmith 전송 경계 센서 (PLAN_71 P71-C03, C08 개정).

## 무엇을 고정하는가

LangSmith 로 나가는 길은 **한 줄**이다: composition(`composition/parts.py`) ->
`build_langsmith_span_sink`(`observability/langsmith_sink.py`) -> `build_langsmith_exporter` ->
`LangSmithTraceExporter`(명시 Client, 투영, 전선 방어). 이 센서는 다음을 막는다.

1. `langsmith` import 가 exporter 모듈과 기존 차단용, 로컬 평가 어댑터 밖으로 퍼지는 것
2. exporter 가 허용된 조립 지점 밖에서 만들어지는 것. **허용된 지점은 정확히 한 곳씩**이다:
   `build_langsmith_exporter(` 는 `langsmith_sink.py` 한 곳, `build_langsmith_span_sink(` 는
   `composition/parts.py` 한 곳. (C03 에서는 이 지점이 0건이어야 했고, C08 이 결정 D2-1 에 따라
   1곳으로 바꿨다. 지점이 둘 이상이거나 다른 파일이면 빨개진다.)
3. 투영과 전선 방어를 지나지 않는 우회 경로: LangChain 콜백 추적기(`LangChainTracer`,
   `tracing_v2_enabled`)와 `tracing_context(enabled=False)` 가 아닌 사용
4. 추적 sink 선택 환경 값(`STOREOS_TRACE_SINK`)을 읽는 곳이 선택 모듈 하나가 아닌 것
   (읽는 곳이 둘이면 서로 다른 sink 를 고를 수 있다)
5. 소스에 LangSmith 호스트 문자열이 고정되는 것(목적지는 환경 값과 배포 allowlist 로만 들어온다)
6. 도메인 계약이 SDK 나 인프라를 import 하는 것

하나의 run 이 하나의 sink 로만 가고 actor_id 가 나가지 않는다는 동작 불변식은
`test/unit/observability/test_trace_sink_router.py`,
`test/security/test_trace_sink_single_destination.py` 가 실제 코드를 구동해 고정한다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"

#: `langsmith` 를 import 해도 되는 파일. 첫째가 exporter 다. 둘째는 P71-C05 의 로컬 SDK 평가
#: 어댑터다. 상속된 LangSmith 환경을 끄던 옛 매니저 해석 단계(`manager_intelligence.py`)는
#: PLAN70 8.4에서 지웠다. `evaluate` 를 `upload_results=False` 와
#: 명시 offline client 로만 부르며, 이 조건은 `test/unit/evaluation/test_feature_eval_sensors.py`
#: 의 `test_sdk_evaluate_is_called_only_by_the_local_adapter_and_never_uploads` 가 AST 로
#: 강제한다. 따라서 이 파일은 싱크를 만들지 않는다.
_LANGSMITH_IMPORTERS = frozenset(
    {
        "src/infrastructure/observability/langsmith_exporter.py",
        "src/infrastructure/evaluation/sdk_feature_eval.py",
    }
)
_EXPORTER_MODULE = "src/infrastructure/observability/langsmith_exporter.py"
_SINK_MODULE = "src/infrastructure/observability/langsmith_sink.py"
_SELECTION_MODULE = "src/infrastructure/observability/trace_sink_selection.py"
_COMPOSITION_ROOT = "src/infrastructure/composition/parts.py"
_HOSTED_HOST_FRAGMENTS = ("smith.langchain.com",)


def _python_files() -> list[Path]:
    return [p for p in sorted(_SRC.rglob("*.py")) if "__pycache__" not in p.parts]


def _rel(path: Path) -> str:
    return path.relative_to(_REPO_ROOT).as_posix()


def test_the_scan_sees_the_source_tree_and_the_known_importers() -> None:
    """🔒 양성 대조 - 스캐너가 소스를 읽고 있고, 허용 목록의 파일이 실재합니다."""
    files = {_rel(p) for p in _python_files()}

    assert len(files) > 100
    assert _LANGSMITH_IMPORTERS <= files, (
        "허용 목록의 파일이 사라졌습니다 - 경로가 바뀌었을 것입니다"
    )


def _imports_langsmith(path: Path) -> bool:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(
            a.name == "langsmith" or a.name.startswith("langsmith.") for a in node.names
        ):
            return True
        if (
            isinstance(node, ast.ImportFrom)
            and node.module
            and (node.module == "langsmith" or node.module.startswith("langsmith."))
        ):
            return True
    return False


def test_langsmith_is_imported_only_by_the_exporter_and_the_existing_guard() -> None:
    importers = {_rel(p) for p in _python_files() if _imports_langsmith(p)}

    assert importers <= _LANGSMITH_IMPORTERS, (
        f"langsmith 를 import 하는 새 파일: {sorted(importers - _LANGSMITH_IMPORTERS)}. "
        "SDK 접점은 exporter 한 곳이어야 전송 경계를 한 곳에서 검사할 수 있습니다."
    )
    assert _EXPORTER_MODULE in importers


def _call_sites(token: str, *, skip: frozenset[str]) -> list[str]:
    return [
        _rel(path)
        for path in _python_files()
        if _rel(path) not in skip and token in path.read_text(encoding="utf-8")
    ]


def test_the_scan_finds_the_known_construction_sites() -> None:
    """🔒 양성 대조 - 아래 '정확히 한 곳' 단언이 빈 목록으로 공허하게 통과하지 않게 한다."""
    assert _call_sites("build_langsmith_exporter(", skip=frozenset({_EXPORTER_MODULE})) == [
        _SINK_MODULE
    ]
    assert _call_sites("build_langsmith_span_sink(", skip=frozenset({_SINK_MODULE})) == [
        _COMPOSITION_ROOT
    ]


def test_the_exporter_is_built_at_exactly_one_allowed_site() -> None:
    """허용된 조립 지점은 `langsmith_sink.py` 하나다. 다른 곳은 투영과 단일 목적지를 건너뛴다."""
    factory = _call_sites("build_langsmith_exporter(", skip=frozenset({_EXPORTER_MODULE}))
    constructor = _call_sites("LangSmithTraceExporter(", skip=frozenset({_EXPORTER_MODULE}))

    assert factory == [_SINK_MODULE], (
        f"build_langsmith_exporter 호출 지점이 {factory} 입니다. "
        f"허용된 지점은 {_SINK_MODULE} 하나입니다."
    )
    assert constructor == [], f"exporter 를 직접 생성하는 곳이 있습니다: {constructor}"


def test_the_sink_is_built_only_by_the_composition_root() -> None:
    builder = _call_sites("build_langsmith_span_sink(", skip=frozenset({_SINK_MODULE}))
    direct = _call_sites("LangSmithSpanSink(", skip=frozenset({_SINK_MODULE}))

    assert builder == [_COMPOSITION_ROOT], (
        f"build_langsmith_span_sink 호출 지점이 {builder} 입니다. "
        f"운영 조립은 {_COMPOSITION_ROOT} 하나입니다."
    )
    assert direct == [], f"sink 를 직접 생성하는 곳이 있습니다: {direct}"


def test_no_langchain_callback_tracer_bypasses_the_projection() -> None:
    """콜백 추적기는 그래프 안에서 원문 run 을 직접 보낸다. 투영과 전선 방어를 지나지 않는다."""
    forbidden = ("LangChainTracer", "tracing_v2_enabled", "LangSmithCallback", "RunTree(")
    offenders = [
        f"{_rel(p)} :: {token}"
        for p in _python_files()
        for token in forbidden
        if token in p.read_text(encoding="utf-8")
    ]
    assert offenders == [], f"LangChain/LangSmith 자동 추적 경로: {offenders}"

    users = [
        _rel(p) for p in _python_files() if "tracing_context(" in p.read_text(encoding="utf-8")
    ]
    # 옛 매니저 해석 단계가 유일한 사용처였고 지워졌다.
    # 새로 쓰는 곳이 생기면 추적을 끄는 쪽이어야 한다.
    for relative in users:
        text = (_REPO_ROOT / relative).read_text(encoding="utf-8")
        assert "tracing_context(enabled=False" in text, (
            f"{relative}: 추적을 켜는 사용은 투영과 전선 방어를 지나지 않습니다"
        )


def test_the_sink_choice_is_read_in_one_module() -> None:
    readers = _call_sites('"STOREOS_TRACE_SINK"', skip=frozenset())
    assert readers == [_SELECTION_MODULE], (
        f"STOREOS_TRACE_SINK 를 읽는 곳이 {readers} 입니다. "
        f"선택은 {_SELECTION_MODULE} 한 곳에서만 합니다."
    )


def test_no_langsmith_host_is_hardcoded_in_the_source() -> None:
    offenders = [
        f"{_rel(p)} :: {fragment}"
        for p in _python_files()
        for fragment in _HOSTED_HOST_FRAGMENTS
        if fragment in p.read_text(encoding="utf-8")
    ]

    assert offenders == [], f"LangSmith 호스트가 소스에 고정돼 있습니다: {offenders}"


def test_the_domain_contract_stays_free_of_the_sdk_and_infrastructure() -> None:
    path = _SRC / "domain/services/trace_projection.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)] + [
        a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
    ]

    assert modules, "도메인 계약 파일에서 import 를 하나도 못 찾았습니다 - 스캐너 점검 필요"
    assert not [
        m
        for m in modules
        if m.split(".")[0] in {"langsmith", "requests", "src"} and not m.startswith("src.domain")
    ]
