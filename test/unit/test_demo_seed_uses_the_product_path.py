"""시연 시드가 **제품 경로로** 증빙을 만든다 — PLAN_57 Phase 6.

## 🔴 왜 이것이 센서가 되어야 하나

시드가 `INSERT INTO manual_checks` 로 점검 사진을 심던 시절, 그것은 게으름이 아니라
**유일한 방법**이었다 — 쓰는 경로가 아예 없었기 때문이다(`web_upload` ·
`receive_manual_photo` 둘 다 호출자 0건). 그 결과 시연은 **제품이 하지 못하는 일**을
보여 주고 있었고, 화면은 그것을 정상으로 그렸다([[readers-without-a-writer]]).

경로가 생긴 지금, raw INSERT 로 되돌아가는 것은 그 상태로 되돌아가는 것이다. 그리고
되돌아간 것을 알아챌 방법이 **없다** — 시드는 초록이고 화면도 똑같이 그려진다.

## 🥇 왜 grep 이 아니라 AST 인가

이 파일에는 `manual_checks` 라는 글자가 주석·docstring·DELETE 문에 여러 번 나온다.
문자열 검사는 그 셋을 구별하지 못한다([[grep-shaped-conclusions]] · 설명은 대상 안에 산다).
`ast` 로 **SQL 문자열 리터럴**만 골라 `INSERT` 인지 묻는다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SEED = _REPO_ROOT / "scripts" / "seed" / "seed_cheongsolro9_demo.py"

#: 시드가 **직접 만들면 안 되는** 표 → 대신 무엇을 써야 하는가.
_PRODUCT_PATH_ONLY = {
    "manual_checks": "PostgresOperationsService.submit_manual_check",
    "manual_check_judgments": "PostgresOperationsService.judge_manual_check",
}


#: docstring 을 들고 있을 수 있는 노드들.
_DOCSTRING_OWNERS = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


def _docstring_nodes(tree: ast.AST) -> set[int]:
    """**설명은 대상 안에 산다.**

    🔴 이 검사를 처음 썼을 때 곧바로 자기 자신에 걸렸다 — 새로 쓴 `seed_manual_checks` 의
       docstring 이 *"예전에는 `INSERT INTO manual_checks` 였다"* 라고 **설명**하고 있었고,
       리터럴 스캔은 설명과 실행을 구별하지 못했다([[grep-shaped-conclusions]]).

    ⚠️ 주석(`#`)은 AST 에 없으므로 따로 걷어낼 필요가 없다. 걸리는 것은 docstring 뿐이다.
    """
    skip: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, _DOCSTRING_OWNERS):
            continue
        body = getattr(node, "body", None)
        if not body:
            continue
        first = body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
            if isinstance(first.value.value, str):
                skip.add(id(first.value))
    return skip


def _sql_literals(tree: ast.AST) -> list[str]:
    """소스에 있는 문자열 리터럴 중 **docstring 이 아닌 것**.

    ⚠️ 인접 리터럴 연결(`"INSERT INTO x " "VALUES …"`)은 파서가 하나로 합쳐 주므로
       여기서 다시 이을 필요가 없다. 반대로 `+` 로 이은 것은 안 합쳐지는데, 이 파일은
       그렇게 쓰지 않는다 — 그 사실 자체를 아래 양성 대조가 지킨다.
    """
    skip = _docstring_nodes(tree)
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip
    ]


def _inserts(source: str) -> set[str]:
    """`INSERT INTO <table>` 로 시작하는 SQL 이 겨냥한 표 이름들."""
    tree = ast.parse(source)
    targets: set[str] = set()
    for literal in _sql_literals(tree):
        for match in re.finditer(r"\bINSERT\s+INTO\s+([a-z_][a-z0-9_]*)", literal, re.IGNORECASE):
            targets.add(match.group(1).lower())
    return targets


def test_the_seed_does_not_write_evidence_by_hand() -> None:
    source = _SEED.read_text(encoding="utf-8")
    offenders = _inserts(source) & set(_PRODUCT_PATH_ONLY)
    assert offenders == set(), (
        "시드가 증빙을 직접 INSERT 한다: "
        + " · ".join(
            f"{table} → {_PRODUCT_PATH_ONLY[table]} 를 써라" for table in sorted(offenders)
        )
        + ". raw INSERT 는 업로드 검증·서버 시각·판정 전이를 전부 건너뛴다 — "
        "시연이 제품보다 관대해진다."
    )


def test_the_probe_can_actually_see_an_insert() -> None:
    """🥇 **양성 대조.** 이 탐침이 아무것도 못 찾는 것이라면 위 단언은 공허하다.

    두 방향을 함께 본다 — 지어낸 소스에서는 찾고, 실제 시드에서도 (다른 표를) 찾는다.
    한쪽만 보면 *"항상 빈다"* 와 *"항상 찬다"* 를 구별하지 못한다.
    """
    assert _inserts('cur.execute("INSERT INTO manual_checks (id) VALUES (%s)")') == {
        "manual_checks"
    }
    # 🔒 **설명은 세지 않는다.** docstring 으로 옛 방식을 인용하는 것은 정상이고, 그것을
    #    위반으로 세면 사람은 그 설명을 지우게 된다 — 검사가 문서를 깎는다.
    documented = "\n".join(
        [
            "def f():",
            '    """예전에는 INSERT INTO manual_checks 였다."""',
            "    pass",
        ]
    )
    assert _inserts(documented) == set()
    # 실제 시드도 여전히 무언가는 직접 넣는다(구성원·매장 등) — 그것은 정상이다.
    assert _inserts(_SEED.read_text(encoding="utf-8")), (
        "시드에서 INSERT 를 하나도 못 찾았다 — 탐침이 빗나갔다"
    )


def test_the_seed_calls_the_product_service() -> None:
    """🔒 *"raw INSERT 를 안 한다"* 와 *"제품 경로로 만든다"* 는 다른 사실이다.

    ⚠️ 앞의 검사만 두면, 시드가 그 데이터를 **아예 안 만드는** 상태에서도 초록이다 —
       그리고 그때 시연 화면은 빈 표가 되는데 빈 표는 오류처럼 보이지 않는다
       ([[empty-table-hides-a-false-green]]).
    """
    tree = ast.parse(_SEED.read_text(encoding="utf-8"))
    called = {
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    }
    for method in ("submit_manual_check", "judge_manual_check", "auto_assign_staff_task"):
        assert method in called, f"시드가 {method} 를 부르지 않는다 — 그 화면은 빈 채로 남는다"
