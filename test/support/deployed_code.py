"""이미지에 실리는 파이썬 파일이 무엇인지 **한 곳에서** 판정한다 (2026-09-04).

## 🔴 왜 공유 모듈인가

"운영에서 실제로 실행되는 코드" 는 두 센서가 함께 묻는다.

| 센서 | 묻는 것 |
|---|---|
| `test/unit/deploy/test_gate_scope_covers_the_image.py` | 타입 게이트 범위가 그 코드를 덮는가 |
| `test/harness/test_env_key_parity.py` | 그 코드가 읽는 env 키가 문서화됐는가 |

같은 Dockerfile 파서를 양쪽에 복사하면 한쪽만 고쳐지고, 그 발산은 **양쪽 다 초록인 채로**
일어난다. 판정을 하나로 두고 둘이 같은 답을 읽는다.

🔴 **Dockerfile 마다 빌드 컨텍스트가 다르다.** `deploy/api/Dockerfile` 은 레포 루트를 쓰고
`deploy/local/kp-db/Dockerfile` 은 자기 디렉터리를 쓴다. 그래서 COPY 원본을 두 기준으로
각각 풀어 보고 실재하는 쪽을 채택한다. 컨텍스트를 하나로 가정하면 조용히 0건이 된다.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PYPROJECT = ROOT / "pyproject.toml"


def _copy_sources(dockerfile: Path) -> list[Path]:
    """이 Dockerfile 이 빌드 컨텍스트에서 가져오는 경로들 (실재하는 것만)."""
    sources: list[Path] = []
    for raw in dockerfile.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line.upper().startswith("COPY "):
            continue
        tokens = line.split()[1:]
        if any(token.startswith("--from=") for token in tokens):
            # 앞선 빌드 스테이지에서 가져오는 것이므로 레포 파일이 아니다.
            continue
        operands = [token for token in tokens if not token.startswith("--")]
        if len(operands) < 2:
            continue
        for token in operands[:-1]:  # 마지막 토큰은 이미지 안의 목적지다.
            for base in (ROOT, dockerfile.parent):
                candidate = base / token
                if candidate.exists():
                    sources.append(candidate)
                    break
    return sources


def shipped_python_paths() -> list[Path]:
    """이미지에 실리는 `.py` 파일 (정렬·중복 제거)."""
    found: set[Path] = set()
    for dockerfile in sorted(ROOT.glob("deploy/**/Dockerfile*")):
        for source in _copy_sources(dockerfile):
            targets = [source] if source.is_file() else source.rglob("*.py")
            found.update(target for target in targets if target.suffix == ".py")
    return sorted(found)


def shipped_relative_paths() -> list[str]:
    """`shipped_python_paths()` 를 레포 상대경로 문자열로."""
    return [path.relative_to(ROOT).as_posix() for path in shipped_python_paths()]


def shipped_scripts_outside_src() -> list[Path]:
    """`src/` 밖에서 이미지에 실리는 `.py` - 배포 스크립트 집합.

    🔒 `scripts/` **전체**가 아니라 실리는 것만이다. 시드·E2E·CI 보조 스크립트는
       운영자가 설정하지 않는 키(`GITHUB_OUTPUT` 등)를 읽으므로, 전체를 세면
       `.env.example` 이 운영자와 무관한 키로 오염된다(실측 13건 중 2건이 그렇다).
    """
    src = ROOT / "src"
    return [path for path in shipped_python_paths() if src not in path.parents]


def mypy_roots() -> tuple[str, ...]:
    config = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    return tuple(config["tool"]["mypy"]["files"])
