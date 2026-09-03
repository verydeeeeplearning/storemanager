"""인입 워커 이미지 **안에서** 조립이 서는지 확인한다 (PLAN_52 Phase 3).

## 왜 이 스크립트가 이미지 안에서 도는가

로컬 pytest 는 레포 루트에서 돌기 때문에, *"이미지 안에서만 없는 것"* 을 구조적으로 볼 수
없다. 2026-08-19 에 실제로 그렇게 벌어졌다:

- 실행 번들 8파일이 이미지에 없어 `ExecutableDigestError` 로 워커가 못 떴다
- `langchain_deepseek` 이 없어 추출 LLM 이 구성조차 안 됐다

두 번 다 **pytest 4,343건이 초록**이었다. 그 이미지를 빌드하거나 돌리는 CI 잡이 0개였다.

## 🔒 시크릿을 요구하지 않는다

DB·API 키가 필요한 검사는 여기 넣지 않는다. 그런 검사는 시크릿이 없는 PR 에서 조용히
건너뛰어지고, 그러면 이 스모크가 *"통과했다"* 와 *"돌지 않았다"* 를 구별 못 하게 된다.
여기서 보는 것은 **조립 가능성**뿐이다: 파일이 있는가, 의존이 있는가, import 가 서는가.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

# 🔒 이 스크립트는 이미지 안 `/app/scripts/` 에서 실행된다 — `src` 를 import 하려면
#    레포 루트가 `sys.path` 에 있어야 하고, 실행 번들 다이제스트는 **상대경로**를 키로
#    쓰므로 작업 디렉터리도 거기여야 한다. 둘 중 하나만 하면 조용히 다른 것을 잰다.
_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))
os.chdir(_ROOT)


def check_executable_bundle() -> str:
    """실행 번들이 온전한가 — 이것이 실패하면 워커는 신원을 못 만든다."""
    from src.infrastructure.runtime.executable_digest import current_executable_digest

    digest = current_executable_digest()
    assert digest, "다이제스트가 비었다"
    return f"executable digest OK ({digest[:16]}…)"


def check_worker_dependencies() -> str:
    """`src/` 가 런타임에 쓰는 패키지와 워커 전용 스택이 **같은 이미지에** 있는가."""
    missing = [
        name
        for name in (
            "langchain_deepseek",
            "langchain_core",
            "openai",
            "lightrag",
            "raganything",
            "mineru",
            "psycopg",
        )
        if importlib.util.find_spec(name) is None
    ]
    assert not missing, f"이미지에 없는 패키지: {missing}"
    return "worker dependencies OK"


def check_composition_imports() -> str:
    """조립 진입점이 이 환경에서 import 되는가(부르지는 않는다 — 시크릿이 필요하다)."""
    from src.infrastructure.composition import build_okf_ingest_callbacks
    from src.infrastructure.okf.ingest_handler import build_ingest_handler

    assert callable(build_okf_ingest_callbacks) and callable(build_ingest_handler)
    return "composition imports OK"


def check_status_mirror_is_still_a_mirror() -> str:
    """🥇 **LightRAG `DocStatus` 를 우리 `IngestStatus` 가 덮는가.**

    PLAN_52 Phase 1 이 상태 미러를 설치하며 남긴 빚이다. 로컬 스위트는 `lightrag` 를
    import 할 수 없어서 두 열거를 대조할 수 없고, 값을 베껴 적어 비교하면 그것은 검사가
    아니라 정의가 된다(대조 대상을 센서가 재구성한 꼴). **여기서만 진짜 대조가 된다.**

    라이브러리가 상태를 하나 늘리면 우리 잡 상태기계에 그 값이 없어 `IngestNotConfirmed`
    로 떨어진다 — 안전한 방향이지만, 그것을 **모르고** 있으면 안 된다.
    """
    from lightrag.base import DocStatus
    from src.domain.value_objects.knowledge import IngestStatus

    ours = {status.value for status in IngestStatus}
    theirs = {status.value for status in DocStatus}
    unmirrored = theirs - ours
    assert not unmirrored, (
        f"LightRAG DocStatus 에 우리가 모르는 값이 생겼다: {sorted(unmirrored)}\n"
        "→ domain/value_objects/knowledge.py 의 IngestStatus 를 갱신하라."
    )
    return f"status mirror OK (DocStatus {len(theirs)}값 ⊆ IngestStatus {len(ours)}값)"


CHECKS = (
    check_executable_bundle,
    check_worker_dependencies,
    check_composition_imports,
    check_status_mirror_is_still_a_mirror,
)


def main() -> int:
    failures = 0
    for check in CHECKS:
        try:
            print(f"[ok]   {check()}")
        except Exception as exc:  # noqa: BLE001 - 스모크는 전부 돌고 나서 판정한다
            failures += 1
            # ⚠️ 첫 실패에서 멈추지 않는다. 멈추면 뒤 검사는 "실패"가 아니라 "실행된 적
            #    없음"이 되고, 잡 결과에서 그 둘이 구별되지 않는다.
            print(f"[FAIL] {check.__name__}: {type(exc).__name__}: {exc}", file=sys.stderr)
    print(f"\n{len(CHECKS) - failures}/{len(CHECKS)} 통과")
    return 1 if failures else 0


if __name__ == "__main__":  # pragma: no cover - 진입점
    raise SystemExit(main())
