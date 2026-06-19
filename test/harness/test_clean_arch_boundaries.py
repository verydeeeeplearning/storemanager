"""Clean Architecture 종속규칙 강제 — AST import-guard (회귀가드).

CLAUDE.md/AGENTS.md "클린 아키텍처" 절의 prose 권고를 코드 강제로 승격한다.
import를 정적(AST) 분석해 의존 방향(domain ← application ← infrastructure)을 검증한다:

  - src/domain/**      : stdlib + src.domain 만 (그 외 일절 금지)
  - src/application/** : stdlib + src.domain + src.application 만 (infrastructure 금지)

domain·application 은 현재 외부의존 0으로 이미 클린이므로 이 테스트는 즉시 GREEN이며,
"위반을 고치는" 테스트가 아니라 "위반이 다시 들어오는 것을 막는" 회귀가드다.
infrastructure(어댑터) 는 외부 의존이 합법이라 검사 대상에서 제외한다.
실행: pytest test/harness/test_clean_arch_boundaries.py
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"
# 외부 vs 표준라이브러리 판별 (Python 3.10+). __future__ 는 명시적으로 포함.
_ALLOWED_NONSRC = set(sys.stdlib_module_names) | {"__future__"}


def _containing_package(path: Path) -> list[str]:
    """모듈 파일이 속한 패키지의 점표기 분절. relative import 해석의 기준점."""
    parts = list(path.relative_to(_REPO_ROOT).with_suffix("").parts)
    return parts[:-1]  # 파일명 제거 → 부모 패키지 (예: src/domain/x.py → [src, domain])


def _imported_modules(path: Path) -> list[str]:
    """파일의 모든 import(절대·상대·함수 내부 포함)를 절대 점표기 모듈명으로 반환."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    pkg = _containing_package(path)
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:  # 상대 import → 절대 경로로 해석
                base = pkg[: len(pkg) - (node.level - 1)]
                tail = node.module.split(".") if node.module else []
                modules.append(".".join(base + tail))
            elif node.module:
                modules.append(node.module)
    return modules


def _violations(layer: str, allowed_src_prefixes: tuple[str, ...]) -> list[str]:
    """layer 아래 파일들에서 종속규칙 위반(외부 의존/허용외 src 레이어)을 수집."""
    out: list[str] = []
    for path in sorted((_SRC / layer).rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(_REPO_ROOT).as_posix()
        for mod in _imported_modules(path):
            top = mod.split(".")[0]
            if top == "src":
                if not any(mod == p or mod.startswith(p + ".") for p in allowed_src_prefixes):
                    out.append(f"{rel}  →  import {mod}  (레이어 위반)")
            elif top not in _ALLOWED_NONSRC:
                out.append(f"{rel}  →  import {mod}  (외부 패키지 — 안쪽 레이어 금지)")
    return out


def test_domain_has_no_outward_or_external_imports():
    """domain 은 stdlib + src.domain 만 import한다 (외부·application·infrastructure 0)."""
    violations = _violations("domain", allowed_src_prefixes=("src.domain",))
    assert not violations, (
        "domain 레이어 종속규칙 위반 (stdlib + src.domain 만 허용):\n  "
        + "\n  ".join(violations)
        + "\ndomain(엔티티·계약)은 외부 의존 0이어야 한다 (CLAUDE.md 클린 아키텍처)."
    )


def test_application_does_not_import_infrastructure():
    """application 은 stdlib + src.domain + src.application 만 import한다 (infra·외부 금지)."""
    violations = _violations("application", allowed_src_prefixes=("src.domain", "src.application"))
    assert not violations, (
        "application 종속규칙 위반 "
        "(허용: stdlib + src.domain + src.application):\n  "
        + "\n  ".join(violations)
        + "\nuse case 는 포트·도메인에만 의존하고 infrastructure 를 "
        "직접 import하지 않는다 (외부 배선은 composition root에서만)."
    )
