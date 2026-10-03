"""테스트 DSN 을 기본값 없이 읽는 자리를 막는다 (PLAN_66 §8.4 재현성).

## 🔴 왜 문서가 아니라 테스트인가

`test/conftest.py` 는 DB 가 없으면 **조용히 skip** 한다. 그것이 이 레포의 규약이고,
그래서 DB 없는 기계에서도 나머지 스위트가 초록이다. 문제는 그 규약을 깨는 파일이
하나만 있어도 **전체 스위트의 재현이 문서에 적히지 않은 환경변수에 묶인다**는 것이다.

2026-09-12 실측이 정확히 그랬다. 대장이 적은 *"backend 8,535 passed / errors 0"* 을
재현하려고 `docker compose -f deploy/local/compose.yaml up -d storeos-db kp-db` 까지
맞췄는데도 **3 errors** 가 났다. 원인은 제품 코드가 아니라
`test/integration/test_consent_upgrade_consumers_pg.py` 의 `os.environ[...]` 한 줄이었다.
`STOREOS_TEST_ADMIN_DSN` 을 내보내면 그 8건이 통과하고 총계가 대장과 정확히 일치한다.

⚠️ 증상이 원인을 닮지 않는다. `KeyError` 는 **setup error** 로 나오므로 코드 결함과
구별되지 않고, 무관한 파일을 먼저 읽게 만든다.

🔒 그래서 규약을 산문이 아니라 **단언**으로 적는다. 기본값 없는 읽기는 두 모양이다.
먼저 `os.environ[NAME]` 은 KeyError 로 죽는다. 다음으로 `os.environ.get(NAME)` 은
`None` 을 조용히 돌려주므로 더 나쁘다. 둘 다 잡는다.

⚠️ **인자 하나짜리 `get` 이 항상 결함인 것은 아니다.** `A or B` 의 왼쪽은 뒤가 받아
주므로 안전하다(`test_connection_pool_pg.py` 가 그 모양이다). 첫 판에서 이 센서가 그
파일을 지목했는데, 고쳐야 할 쪽은 코드가 아니라 **경계**였다. 그래서 `or` 사슬의
마지막이 아닌 자리는 면제하고, 마지막 자리는 그 자체로 다시 검사한다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_TEST_ROOT = Path(__file__).resolve().parents[1]

#: 이 접두/접미를 가진 이름은 전부 로컬 DB 연결 문자열이다. conftest 가 기본값을 갖는
#: 것과 같은 부류이므로, 개별 파일이 그 규약에서 이탈하면 안 된다.
_PREFIX = "STOREOS_TEST_"
_SUFFIX = "_DSN"


def _is_dsn_name(node: ast.expr) -> bool:
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value.startswith(_PREFIX)
        and node.value.endswith(_SUFFIX)
    )


def _is_os_environ(node: ast.expr) -> bool:
    """`os.environ` 과 `environ` 둘 다 센다, import 형태로 빠져나가지 못하게 한다."""
    if isinstance(node, ast.Attribute) and node.attr == "environ":
        return True
    return isinstance(node, ast.Name) and node.id == "environ"


def _python_files() -> list[Path]:
    return [p for p in _TEST_ROOT.rglob("*.py") if "__pycache__" not in p.parts]


def _covered_by_an_or_fallback(tree: ast.AST) -> set[int]:
    """`A or B` 에서 **마지막이 아닌** 피연산자의 id 집합.

    그 자리는 뒤 피연산자가 값을 대신 공급하므로 기본값이 없어도 안전하다. 마지막
    피연산자는 면제하지 않는다, 거기서 끊기면 그대로 `None` 이 흘러간다.
    """
    excused: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
            excused.update(id(operand) for operand in node.values[:-1])
    return excused


def _reads(*, with_default: bool) -> dict[str, list[int]]:
    """기본값이 있는/없는 DSN 읽기 자리를 파일별 줄번호로 모은다."""
    found: dict[str, list[int]] = {}
    for path in _python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        excused = _covered_by_an_or_fallback(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Subscript | ast.Call):
                continue
            hit = False
            if isinstance(node, ast.Subscript) and _is_os_environ(node.value):
                # os.environ[NAME], 기본값이 있을 수 없는 형태다.
                hit = _is_dsn_name(node.slice) and not with_default
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get"
                and _is_os_environ(node.func.value)
                and node.args
                and _is_dsn_name(node.args[0])
            ):
                # os.environ.get(NAME) 는 None 을 돌려준다, 인자 둘이어야 기본값이다.
                # 단, `or` 사슬의 앞자리는 뒤가 받아 주므로 기본값이 있는 것으로 센다.
                supplied = len(node.args) >= 2 or id(node) in excused
                hit = supplied is with_default
            if hit:
                rel = path.relative_to(_TEST_ROOT.parent).as_posix()
                found.setdefault(rel, []).append(node.lineno)
    return found


def test_the_search_actually_finds_dsn_reads() -> None:
    """🥇 **양성 대조.** 이름이 바뀌거나 파서가 빗나가면 아래 단언이 공허하게 통과한다."""
    with_default = _reads(with_default=True)

    assert with_default, "DSN 읽기를 한 군데도 못 찾았다, 이 센서가 과녁을 잃었다"
    assert "test/conftest.py" in with_default, (
        "conftest 의 기본값 읽기가 안 잡힌다, 규약의 원본을 못 보는 센서다"
    )


def test_no_test_reads_a_database_dsn_without_a_default() -> None:
    """⚠️ 기본값이 없으면 그 파일이 전체 스위트의 재현 조건을 혼자 바꾼다."""
    offenders = _reads(with_default=False)

    assert not offenders, (
        "테스트 DSN 을 기본값 없이 읽는 자리가 있다. `os.environ.get(이름, 기본값)` 으로 "
        "바꿔 conftest 와 같은 로컬 기본값(127.0.0.1:5433)을 쓰게 하라. DB 가 없으면 "
        "KeyError 로 죽는 대신 기존 규약대로 skip 돼야 한다:\n  "
        + "\n  ".join(f"{name}:{sorted(lines)}" for name, lines in sorted(offenders.items()))
    )
