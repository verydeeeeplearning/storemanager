"""인입 워커 이미지가 **실행 번들 전부**를 싣는가 (PLAN_52 Phase 3).

## 🔴 왜 이 센서가 생겼나 (실측 2026-08-19)

인입 워커가 뜨지 못하고 있었다. `_ingest_identity` → `current_executable_digest()` 는
`EXECUTABLE_BUNDLE_FILES` 를 **전부 읽어** 다이제스트를 만드는데, 이미지에 그중 8개가
없어서 `ExecutableDigestError` 로 죽었다. run context 를 **조립조차 못 했다.**

**그런데 pytest 4,343건은 초록이었다.** pytest 는 레포 루트에서 도니 그 파일들이 항상
있기 때문이다. 없는 곳은 **이미지 안**뿐이고, 그 이미지를 빌드하거나 돌리는 CI 잡은
0개였다. 초록은 "된다" 가 아니라 "여기서는 문제가 안 보인다" 였다.

## 🔒 이 센서가 하는 일과 못 하는 일

**한다**: Dockerfile 이 선언한 `COPY` 가 번들 allowlist 를 덮는지 — 목록 대 목록.
**못 한다**: 이미지가 실제로 떠서 다이제스트를 계산하는 것. 그건 조립 스모크가 소유한다
(`test_ci_has_an_assembly_smoke`). 정적 대조는 값싸고 빠르지만 **문법만 본다.**

⚠️ 대조 대상(`EXECUTABLE_BUNDLE_*`)은 **바깥에서 읽는다** — 여기서 목록을 다시 적으면
검사가 아니라 정의가 된다.
"""

from __future__ import annotations

import re
from pathlib import Path

from src.infrastructure.runtime.executable_digest import (
    EXECUTABLE_BUNDLE_FILES,
    EXECUTABLE_BUNDLE_TREES,
)

# 마커 없음 — 상시 실행되는 배포 계약 센서다(다른 deploy 테스트와 같다).

_REPO = Path(__file__).resolve().parents[3]
WORKER_DOCKERFILE = _REPO / "deploy/local/ingest-worker/Dockerfile"

#: 이미지 안의 레포 루트. `WORKDIR /app` 이고 워커는 거기서 다이제스트를 계산한다.
_IMAGE_ROOT = "/app"


def _copy_pairs(dockerfile: str) -> list[tuple[str, str]]:
    """`COPY a b dest` → [(a, dest), (b, dest)]. 여러 줄로 이어진 COPY 를 먼저 편다."""
    joined = re.sub(r"\\s*\n\s*", " ", dockerfile)
    pairs: list[tuple[str, str]] = []
    for line in joined.splitlines():
        stripped = line.strip()
        if not stripped.upper().startswith("COPY "):
            continue
        tokens = [t for t in stripped.split()[1:] if not t.startswith("--")]
        if len(tokens) < 2:
            continue
        *sources, dest = tokens
        pairs.extend((source, dest) for source in sources)
    return pairs


def _lands_at_repo_root(source: str, dest: str) -> bool:
    """이미지 안에서 이 파일이 **레포와 같은 상대경로**에 놓이는가.

    🔒 존재만으로는 부족하다. 다이제스트는 상대경로를 키로 쓰므로 `pyproject.toml` 이
    `/app/other.toml` 로 들어가면 파일은 있는데 번들은 여전히 깨진다.
    """
    if dest.endswith("/"):  # `COPY a b /app/` — 원본 basename 이 그대로 붙는다
        return dest.rstrip("/") == _IMAGE_ROOT and "/" not in source
    return dest == f"{_IMAGE_ROOT}/{source}"


def _covered(path: str, pairs: list[tuple[str, str]]) -> bool:
    for source, dest in pairs:
        if source == path and _lands_at_repo_root(source, dest):
            return True
        # 디렉터리 통째 복사 — `COPY docs/release/lab01 /app/docs/release/lab01`
        if path.startswith(f"{source}/") and dest == f"{_IMAGE_ROOT}/{source}":
            return True
    return False


def test_the_dockerfile_exists_at_the_path_this_sensor_watches() -> None:
    """🔒 양성 대조의 전제 — 파일이 없으면 아래 검사가 전부 공허해진다."""
    assert WORKER_DOCKERFILE.is_file(), f"워커 Dockerfile 이 없다: {WORKER_DOCKERFILE}"


def test_every_bundle_file_is_copied_into_the_image() -> None:
    """번들 allowlist 전부가 이미지에 있어야 워커가 신원을 만들 수 있다."""
    pairs = _copy_pairs(WORKER_DOCKERFILE.read_text(encoding="utf-8"))
    assert pairs, "COPY 를 하나도 못 읽었다 — 파서가 Dockerfile 문법을 놓쳤다"

    missing = [p for p in EXECUTABLE_BUNDLE_FILES if not _covered(p, pairs)]
    assert not missing, (
        f"워커 이미지에 실행 번들 파일이 빠졌다: {missing}\n"
        "→ ExecutableDigestError 로 워커가 뜨지 못한다. "
        "`deploy/api/Dockerfile` 이 같은 목록을 담고 있으니 그것을 보라."
    )


def test_every_bundle_tree_is_copied_into_the_image() -> None:
    pairs = _copy_pairs(WORKER_DOCKERFILE.read_text(encoding="utf-8"))
    missing = [t for t in EXECUTABLE_BUNDLE_TREES if not _covered(t, pairs)]
    assert not missing, f"워커 이미지에 실행 번들 트리가 빠졌다: {missing}"


def test_the_api_image_still_carries_the_same_bundle() -> None:
    """⚠️ 두 이미지가 같은 목록을 진다 — 한쪽만 고치면 다른 쪽이 조용히 뒤처진다.

    실제로 그렇게 벌어졌다: `deploy/api/Dockerfile` 은 처음부터 정확했고 워커만 빠져
    있었다. 한 센서가 둘 다 보게 해서 다음번엔 함께 걸리게 한다.
    """
    pairs = _copy_pairs((_REPO / "deploy/api/Dockerfile").read_text(encoding="utf-8"))
    missing = [
        p for p in (*EXECUTABLE_BUNDLE_FILES, *EXECUTABLE_BUNDLE_TREES) if not _covered(p, pairs)
    ]
    assert not missing, f"API 이미지에 실행 번들이 빠졌다: {missing}"


# ── 워커 이미지 의존성 드리프트 (PLAN_52 Phase 3 · 실측 2026-08-19) ────────────────
#
# 🔴 이미지는 `src/` 를 싣지만 **`src/` 의 의존은 안 싣고 있었다.** 추출 LLM 이 구성조차
#    되지 않았고(`No module named 'langchain_deepseek'`), 그 사실은 LightRAG 의
#    `doc_status.error_msg` 에만 적힌 채 잡은 성공으로 닫혔다.
#
# 🔒 이제 싣되, **버전 지정자가 `pyproject.toml` 과 같은지**를 여기서 고정한다. 다르면
#    워커가 호스트와 다른 라이브러리로 같은 코드를 돌리고, 그 차이는 프로덕션 첫 요청에서만
#    드러난다. ⚠️ 이 센서는 "같은가" 만 본다 — "충분한가"(빠진 의존)는 조립 스모크가 본다.

_PYPROJECT = _REPO / "pyproject.toml"


def _normalize(name: str) -> str:
    return name.strip().lower().replace("_", "-")


def _split_requirement(raw: str) -> tuple[str, str]:
    """`"langchain-core>=1.4,<2"` → `("langchain-core", ">=1.4,<2")`. extras 는 이름에 남긴다."""
    token = raw.strip().strip('"').strip("'")
    for index, char in enumerate(token):
        if char in "<>=!~":
            return _normalize(token[:index]), token[index:]
    return _normalize(token), ""


def _dockerfile_requirements(text: str) -> dict[str, str]:
    joined = re.sub(r"\\s*\n\s*", " ", text)
    found: dict[str, str] = {}
    for line in joined.splitlines():
        stripped = line.strip()
        if not stripped.startswith("RUN pip install"):
            continue
        for token in stripped.split()[3:]:
            if token.startswith("-"):
                continue
            name, spec = _split_requirement(token)
            if name:
                found[name] = spec
    return found


def _pyproject_requirements() -> dict[str, str]:
    import tomllib

    data = tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))
    return dict(_split_requirement(item) for item in data["project"]["dependencies"])


def test_the_worker_image_installs_what_the_extraction_path_needs() -> None:
    """🔒 추출 LLM 이 구성되려면 이 셋이 있어야 한다 — 없으면 인입이 조용히 반쪽이 된다."""
    found = _dockerfile_requirements(WORKER_DOCKERFILE.read_text(encoding="utf-8"))
    for package in ("langchain-deepseek", "langchain-core", "openai"):
        assert package in found, (
            f"워커 이미지가 {package} 를 설치하지 않는다 — "
            "추출 LLM 이 ModuleNotFoundError 로 죽고 그 사실은 LightRAG 로그에만 남는다"
        )


def test_worker_image_deps_match_pyproject() -> None:
    """겹치는 패키지의 **버전 지정자가 글자 그대로 같은가.**

    ⚠️ 겹치지 않는 것(raganything·lightrag-hku·mineru·torch)은 대상이 아니다 — 워커
    전용이라 `pyproject.toml` 에 없다. 이 비대칭 자체가 이 이미지의 성질이다.
    """
    docker = _dockerfile_requirements(WORKER_DOCKERFILE.read_text(encoding="utf-8"))
    project = _pyproject_requirements()
    shared = sorted(set(docker) & set(project))
    assert shared, "겹치는 패키지가 0개다 — 파서가 둘 중 하나를 못 읽었다(공허한 통과)"

    drift = {
        name: (docker[name], project[name]) for name in shared if docker[name] != project[name]
    }
    assert not drift, (
        f"워커 이미지와 pyproject 의 버전 지정자가 다르다 (패키지: 이미지 vs pyproject): {drift}"
    )


# ── 파서 모델을 이미지에 굽는다 (PLAN_52 Phase 5 · 실측 2026-08-19) ─────────────────
#
# 같은 컨테이너에서 같은 PDF 를 두 번 파싱해 잰 값:
#
#     1회차  316.2s  (모델 다운로드 포함)   2회차  29.4s  (순수 파싱)   캐시 2.4 GB
#
# 콜드 비용의 **91%가 다운로드**다. Cloud Run Job 은 인스턴스가 매번 새로 뜨므로 굽지
# 않으면 문서 한 건마다 2.4 GB 를 받는다. 그리고 그것은 `PLAN_32:38`("parser backend
# 모두 로컬")에 걸린다 — ⚠️ 다만 나가는 것은 **가중치 요청**이지 테넌트 문서가 아니다.

_PREFETCH = "mineru-models-download"
_OFFLINE = "HF_HUB_OFFLINE=1"


def test_the_image_prefetches_the_parser_models() -> None:
    text = WORKER_DOCKERFILE.read_text(encoding="utf-8")
    assert _PREFETCH in text, (
        "이미지가 MinerU 모델을 미리 받지 않는다 — Cloud Run Job 은 매번 새 인스턴스라 "
        "문서 한 건마다 2.4 GB 를 내려받게 된다"
    )
    assert "-m pipeline" in text, (
        "`-m all` 은 우리가 안 쓰는 VLM 가중치까지 받는다 — backend=pipeline 고정이다"
    )


def test_runtime_is_pinned_offline_so_a_missing_cache_fails_loudly() -> None:
    """🥇 '받아 놨다' 가 아니라 '없이도 된다' 가 증거다.

    오프라인을 안 걸면 캐시가 빠졌을 때 **조용히 재다운로드**하고, 그러면 이 Phase 가
    무엇을 고쳤는지 아무도 모르게 된다(느려질 뿐 초록이다).
    """
    assert _OFFLINE in WORKER_DOCKERFILE.read_text(encoding="utf-8"), (
        "런타임 오프라인이 안 걸려 있다 — 캐시 누락이 조용한 재다운로드로 덮인다"
    )


def test_the_prefetch_runs_before_the_offline_pin() -> None:
    """🔒 **순서 함정** — 오프라인을 먼저 걸면 프리페치 자신이 막혀 빌드가 죽는다.

    두 줄 다 있는 것만 보면 이 실수를 못 잡는다. 위치를 본다.
    """
    text = WORKER_DOCKERFILE.read_text(encoding="utf-8")
    assert text.index(_PREFETCH) < text.index(_OFFLINE), (
        "오프라인 핀이 모델 프리페치보다 앞에 있다 — 프리페치가 자기 발을 밟는다"
    )


def test_the_parser_backend_is_actually_pinned_in_code() -> None:
    """🔴 **주석이 주장하던 핀이 코드에 없었다** (실측 2026-08-19).

    Dockerfile 은 *"backend=pipeline 고정"* 이라고 적고 있었는데 `build_rag_anything` 도
    `ingest_parsed_document` 도 backend 를 설정하지 않았다. MinerU 기본값은
    `hybrid-engine` 이라 런타임에 VLM(`MinerU2.5-Pro-2605-1.2B`)을 받는다 — 네트워크를
    끊은 컨테이너에서 파싱을 돌려 보고서야 드러났다. 문서가 **미구현을 정책처럼** 적고
    있었던 것이다.

    🔒 이미지가 `-m pipeline` 만 굽는 것과 **같은 전제**다. 한쪽만 바뀌면 오프라인에서
    파싱이 죽는다. 그래서 이 센서가 이미지 센서와 같은 파일에 산다.
    """
    import ast

    source = (_REPO / "src/infrastructure/okf/raganything_ingest.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    func = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "ingest_parsed_document"
    )
    # ⚠️ 다른 기본값에는 상수 이름이 섞여 있다(`DEFAULT_MAX_INDEXED_BLOCKS`) — 전부
    #    literal_eval 하면 그 인자 때문에 센서가 터진다. 우리가 볼 것은 backend 하나다.
    slot = dict(zip([a.arg for a in func.args.kwonlyargs], func.args.kw_defaults, strict=True)).get(
        "backend"
    )
    assert isinstance(slot, ast.Constant) and slot.value == "pipeline", (
        f"parser backend 가 pipeline 으로 핀되지 않았다: {ast.dump(slot) if slot else None} — "
        "MinerU 기본값(hybrid-engine)은 런타임에 VLM 을 받는다(PLAN_32 D7 위반)"
    )

    calls = [
        node
        for node in ast.walk(func)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "parse_document"
    ]
    assert calls, "parse_document 호출을 못 찾았다 — 센서가 눈멀었다"
    assert any(kw.arg == "backend" for kw in calls[0].keywords), (
        "backend 기본값은 있는데 parse_document 로 **넘기지 않는다** — 죽은 인자다"
    )
