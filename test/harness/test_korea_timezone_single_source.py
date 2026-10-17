"""매장의 시간대를 **한 곳에서만** 만드는가 (백엔드).

## 왜 이 센서인가 (실측 2026-08-23)

서버는 UTC 로 돌고 매장은 서울에 있다. KST = UTC+9 이므로 **KST 00:00~09:00 에는 UTC
날짜가 하루 뒤처진다.** 🔒 틀려도 예외가 나지 않는다 — 완벽히 정상인 날짜가 나오고,
하루 중 9시간만 틀리며 15시간은 맞다. 낮에 확인하면 영원히 정상으로 보인다.

이 레포는 같은 병을 **다섯 번** 앓았고(정본 표는 `TESTING.md` §3 ⑥), 그때마다 고친 자리는
**자기만의 상수**를 만들었다. 통합 직전 `src/` 에는 이 개념이 여섯 군데·네 이름
(`KST`·`_SEOUL`·`_STORE_TIMEZONE`·`_KOREA_TIMEZONE`)으로 있었고, 타입도
`timezone(timedelta(hours=9))` 와 `ZoneInfo("Asia/Seoul")` 로 갈려 있었다.

🔴 **여섯 곳이 같은 값을 만들면 그중 하나만 UTC 로 바뀌어도 그 기능 하나만 하루씩 밀린다.**
   나머지 다섯이 옳으므로 화면끼리 비교해도 드러나지 않는다.

## 🔴 한국의 하루를 정하는 곳은 **두 매체**에 있다

이 센서를 별칭에 강하게 고치자 **다섯 곳**이 더 나왔다 — 전부 **SQL** 이었다
(`timezone('Asia/Seoul', now())::date`). DB 안에서 날짜 버킷을 만드는 것은 옳은 자리이고
파이썬 상수를 import 할 수도 없다. 그래서 **숨기지 않고 등재한다** — 두 매체가 같은
날짜 경계를 봐야 한다는 사실 자체가 이 파일이 남길 가치가 있는 정보다.

## 무엇을 검사하는가

1. 파이썬에서 한국 시간대를 **만드는** 자리가 정확히 하나 — `src/domain/services/korea_time.py`.
2. SQL 로 같은 판단을 하는 자리가 **선언된 목록과 정확히 일치**하는가(집합 차집합 양방향).
3. 🔒 **양성 대조** — 그 하나를 파서가 실제로 찾아내는가(못 찾으면 1·2가 공허하다).
4. 소비자가 실재하는가 — *"파일 하나, 사용자 0명"* 이면 합친 것이 아니라 버린 것이다.

⚠️ **AST 로 본다.** 이 계약을 설명하는 주석·docstring 이 같은 낱말(`Asia/Seoul`)을 쓰기
   때문에 문자열로 세면 설명이 대상 행세를 한다 — 이 레포에서 다섯 번 반복된 실패 모양이다.
   `ast.Call` 의 **인자**만 보면 주석은 애초에 노드가 아니고 docstring 은 `Call` 이 아니다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
_HOME = "src/domain/services/korea_time.py"
_MODULE = "src.domain.services.korea_time"

#: DB 안에서 한국 날짜 경계를 잡는 자리. 파이썬 상수를 쓸 수 없으므로 예외지만,
#: **파이썬 쪽과 같은 경계를 본다는 전제**가 여기 걸려 있다. 새로 생기면 그 전제를
#: 다시 확인하라는 뜻으로 이 목록이 빨개진다.
_SQL_SITES = frozenset(
    {
        "src/infrastructure/api/control_plane.py",  # 오늘의 사용량 usage_date
        "src/infrastructure/api/dashboard.py",  # 같은 usage_date 를 읽는 쪽
        "src/infrastructure/api/finance.py",  # 매출의 영업일 버킷 (sold_at → KST date)
        "src/infrastructure/kernel/tool_quota.py",  # 도구 일일 한도 — "오늘" 이 한국의 하루
        # BUD-01: DB clock을 서울 시각으로 바꾼 뒤 월 첫날로 절삭한다.
        # korea_time.KST와 같은 월 경계이며 서버/호출자의 시간대를 사용하지 않는다.
        "src/infrastructure/model/monthly_budget.py",
        "src/infrastructure/runtime/tenant_quota.py",  # 테넌트 일일 사용량 usage_date
        # P71-F051 매출 원천 대사: finance.py 의 영업일 버킷과 같은 식
        # `COALESCE(business_date, timezone('Asia/Seoul', sold_at)::date)` 로 날짜를 묶는다.
        "src/infrastructure/persistence/sales_import_repository.py",
        # P71-F027 세무 전달 파일: 입고 시각의 영업일을 `timezone('Asia/Seoul', arrived_at)::date`로
        # 묶는다. 매출 일별 값은 finance.py 의 같은 함수를 호출하므로 같은 경계다.
        "src/infrastructure/persistence/tax_handoff_repository.py",
    }
)

#: 🔴 이 목록은 처음에 **셋이었다.** 별칭에 강하게 고친 파서가 둘을 더 찾아냈고, 그 둘은
#:    일일 **한도·사용량**을 세는 자리다 — "오늘 몇 번 썼는가" 가 UTC 하루로 세어지면
#:    한국의 새벽 9시간이 어제 몫에 얹힌다. 사람 열거로는 이 둘을 놓쳤다.


def _modules() -> tuple[Path, ...]:
    return tuple(sorted(_SRC.rglob("*.py")))


def _kinds(tree: ast.AST) -> set[str]:
    """이 모듈이 한국 시간대를 만드는가 — 그리고 **어느 매체로**.

    🔒 **호출되는 이름이 아니라 인자를 본다.** 처음에는 `ZoneInfo`/`timedelta` 라는
       이름으로 찾았는데, 뮤테이션에서 `from datetime import timezone as _tz` 형태가
       **그대로 빠져나갔다**. 별칭은 이름을 지우지만 인자는 지우지 못한다 —
       `"Asia/Seoul"` 문자열과 `hours=9` 키워드가 이 개념의 지문이다.

    구분은 문자열의 모양으로 한다: 정확히 `"Asia/Seoul"` 이면 파이썬 시간대 객체,
    그것을 **품고 있는 더 긴 문자열**이면 SQL 이다.
    """

    found: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for arg in node.args:
            if not isinstance(arg, ast.Constant) or not isinstance(arg.value, str):
                continue
            if arg.value == "Asia/Seoul":
                found.add("python")
            elif "Asia/Seoul" in arg.value:
                found.add("sql")
        for keyword in node.keywords:
            if (
                keyword.arg == "hours"
                and isinstance(keyword.value, ast.Constant)
                and keyword.value.value == 9
            ):
                found.add("python")
    return found


def _by_kind() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {"python": set(), "sql": set()}
    for path in _modules():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:  # pragma: no cover - 문법 오류는 다른 게이트가 잡는다
            continue
        rel = path.relative_to(_ROOT).as_posix()
        for kind in _kinds(tree):
            out[kind].add(rel)
    return out


def test_the_parser_finds_the_one_we_know_about() -> None:
    """🔒 양성 대조 — 못 찾는 파서는 아래 단언들을 **공허하게** 통과시킨다."""

    assert _HOME in _by_kind()["python"], (
        f"`{_HOME}` 에서 한국 시간대 생성을 못 찾았다 — 파서가 고장 났거나 그 파일이 "
        "다른 방식으로 바뀌었다. 어느 쪽이든 이 센서의 전제가 무너졌다."
    )


def test_only_one_module_builds_the_store_timezone_in_python() -> None:
    others = sorted(_by_kind()["python"] - {_HOME})
    assert others == [], (
        "매장 시간대를 만드는 자리가 또 생겼다:\n  "
        + "\n  ".join(others)
        + f"\n\n`{_MODULE}` 의 `KST`/`kst_date` 를 쓰라. 같은 값을 여러 곳에서 만들면 "
        "그중 하나만 UTC 로 바뀌어도 **그 기능 하나만** 하루씩 밀리고, 나머지가 옳으므로 "
        "비교로도 드러나지 않는다(이 레포가 다섯 번 겪었다 — `TESTING.md` §3 ⑥)."
    )


def test_the_sql_side_matches_what_we_declared() -> None:
    """양방향 차집합 — 새로 생겨도, 사라져도 이 목록을 갱신하게 만든다."""

    actual = _by_kind()["sql"]
    assert actual, "SQL 쪽 열거가 비었다 — 파서가 SQL 형태를 더 이상 못 본다"
    added = sorted(actual - _SQL_SITES)
    gone = sorted(_SQL_SITES - actual)
    assert not added, (
        f"SQL 로 한국 날짜를 정하는 자리가 새로 생겼다: {added}. 옳은 선택일 수 있지만 "
        "**파이썬 쪽과 같은 경계를 보는지** 확인하고 `_SQL_SITES` 에 이유와 함께 등재하라."
    )
    assert not gone, (
        f"등재된 SQL 자리가 사라졌다: {gone}. 목록에서 지워라 — 남겨 두면 다음 사람이 "
        "있지도 않은 곳을 찾는다."
    )


def test_the_single_source_actually_has_consumers() -> None:
    """*"파일 하나, 사용자 0명"* 이면 합친 것이 아니라 버린 것이다."""

    consumers = []
    for path in _modules():
        rel = path.relative_to(_ROOT).as_posix()
        if rel == _HOME:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:  # pragma: no cover
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == _MODULE:
                consumers.append(rel)
                break
    assert len(consumers) >= 9, (
        f"`{_MODULE}` 를 쓰는 모듈이 {len(consumers)}개뿐이다 — 2026-08-23 통합 시점에 "
        f"10곳이었다. 줄었다면 누군가 자기 상수로 되돌아간 것이다: {sorted(consumers)}"
    )
