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


def _containing_package(path: Path, root: Path | None = None) -> list[str]:
    """모듈 파일이 속한 패키지의 점표기 분절. relative import 해석의 기준점."""
    parts = list(path.relative_to(_REPO_ROOT if root is None else root).with_suffix("").parts)
    return parts[:-1]  # 파일명 제거 → 부모 패키지 (예: src/domain/x.py → [src, domain])


def _imported_modules(path: Path, root: Path | None = None) -> list[str]:
    """파일의 모든 import(절대·상대·함수 내부 포함)를 절대 점표기 모듈명으로 반환."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    pkg = _containing_package(path, root)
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


def _layer_files(layer: str, root: Path | None = None) -> list[Path]:
    """검사 대상 파일 목록.

    🔒 **따로 뽑는 이유는 셀 수 있게 하기 위해서다.** `rglob` 이 0개를 돌려주면
    `_violations` 도 빈 목록이고 가드는 **영원히 초록**이다 — 그것이 이 파일이 지키는
    규칙(Clean Architecture)을 통째로 무력화한다([[register-gaps-as-sensors]]).
    """
    base = (_SRC if root is None else root / "src") / layer
    return [p for p in sorted(base.rglob("*.py")) if "__pycache__" not in p.parts]


def _violations(
    layer: str, allowed_src_prefixes: tuple[str, ...], root: Path | None = None
) -> list[str]:
    """layer 아래 파일들에서 종속규칙 위반(외부 의존/허용외 src 레이어)을 수집.

    ⚠️ `root` 는 **양성 대조 전용**이다(기본값이 실제 레포 루트). 심어 둔 위반을 이 함수가
    실제로 잡는지 확인하려면 검사 대상을 바꿔 볼 수 있어야 한다.

    🔒 `root` 는 **`src/` 의 부모**다(레포 루트와 같은 층). 그 아래를 `src/<layer>/` 로
    똑같이 만들어야 상대 import 해석(`_containing_package`)이 실제와 같은 답을 낸다 —
    한 층 어긋나면 `from ..infrastructure` 가 `src.infrastructure` 가 아니라
    `infrastructure` 로 풀려, 대조가 **다른 것을 재고도 초록**이 된다.
    """
    out: list[str] = []
    base_root = _REPO_ROOT if root is None else root
    for path in _layer_files(layer, root):
        rel = path.relative_to(base_root).as_posix()
        for mod in _imported_modules(path, root):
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


# ─────────────────────────────────────────────────────────────────────────────
# 🔴 양성 대조 (PLAN_60 P6.7 · R5)
#
# 위 두 테스트는 `assert not violations` 다 — **스캐너가 아무것도 못 찾아도 통과한다.**
# 경로가 바뀌거나 `rglob` 이 빈 목록을 주면 이 파일은 영원히 초록이고, AGENTS.md 가
# *"코드가 강제한다"* 고 적은 규칙이 조용히 사라진다.
#
# 🥇 이 레포에서 **첫 실명 센서가 보안 가드**였다. 그래서 두 번째를 찾아 나섰고, 그것이
#    하필 아키텍처 가드였다.
# ─────────────────────────────────────────────────────────────────────────────


def test_the_guard_actually_walks_both_layers():
    """스캐너가 **실제로 파일을 본다**.

    숫자를 못박지 않고 하한만 둔다 — 레이어는 자라므로 정확한 수를 고정하면 관계없는
    변경마다 빨개진다. 여기서 막고 싶은 것은 **0** 이다.
    """
    for layer in ("domain", "application"):
        found = _layer_files(layer)
        assert len(found) >= 10, (
            f"{layer} 레이어에서 파이썬 파일을 {len(found)}개만 찾았다 — "
            "스캐너가 경로를 잃었을 수 있다. 그러면 아래 종속규칙 검사는 "
            "**아무것도 검사하지 않으면서** 통과한다."
        )


def _plant(root: Path, layer: str, name: str, source: str) -> None:
    """가짜 레포를 실제와 **같은 모양**으로 만든다 — `<root>/src/<layer>/<name>`."""
    target = root / "src" / layer / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding="utf-8")


def test_the_guard_catches_a_planted_external_import(tmp_path):
    """domain 이 외부 패키지를 import 하면 **잡힌다**."""
    _plant(tmp_path, "domain", "bad.py", "import httpx\n")
    found = _violations("domain", allowed_src_prefixes=("src.domain",), root=tmp_path)
    assert len(found) == 1, f"심어 둔 외부 import 를 못 잡았다: {found}"
    assert "httpx" in found[0]


def test_the_guard_catches_a_planted_layer_violation(tmp_path):
    """application 이 infrastructure 를 import 하면 **잡힌다**."""
    _plant(tmp_path, "application", "bad.py", "from src.infrastructure.x import Y\n")
    found = _violations(
        "application",
        allowed_src_prefixes=("src.domain", "src.application"),
        root=tmp_path,
    )
    assert len(found) == 1, f"심어 둔 레이어 위반을 못 잡았다: {found}"
    assert "src.infrastructure" in found[0]


def test_the_guard_does_not_cry_wolf(tmp_path):
    """음성 대조 — 합법 import 는 **잡지 않는다**.

    ⚠️ 이것이 없으면 위 둘은 *"무엇이든 위반이라고 부르는"* 구현으로도 통과한다.
    """
    _plant(
        tmp_path,
        "domain",
        "good.py",
        "from __future__ import annotations\nimport json\nfrom src.domain.errors import X\n",
    )
    assert _violations("domain", allowed_src_prefixes=("src.domain",), root=tmp_path) == []


def test_relative_imports_are_resolved_before_judging(tmp_path):
    """상대 import 도 절대 경로로 풀어서 판정한다.

    🔒 풀지 않으면 `from ..infrastructure import x` 가 **모듈명 없이** 지나가고, 위반이
    상대 문법 하나로 가드를 우회한다.
    """
    _plant(tmp_path, "application", "rel.py", "from ..infrastructure.db import conn\n")
    found = _violations(
        "application",
        allowed_src_prefixes=("src.domain", "src.application"),
        root=tmp_path,
    )
    assert len(found) == 1, f"상대 import 위반을 못 잡았다: {found}"
    # 🥇 개수만 세면 부족하다 — 풀린 **이름**을 봐야 "해석했다"를 말할 수 있다.
    #    안 풀면 `infrastructure`(외부 패키지)로 오분류되고 그래도 개수는 1이다.
    assert "src.infrastructure.db" in found[0], f"절대 경로로 풀리지 않았다: {found[0]}"
