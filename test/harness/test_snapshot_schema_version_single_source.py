"""스냅샷 스키마 버전 숫자가 **한 곳에만** 있는가 (PLAN_54 C3 Phase 2).

## 왜 이 센서인가

`ACTIVE_SNAPSHOT_SCHEMA_VERSION` 은 도메인에 상수로 있는데, 그 숫자를 **리터럴로 복제한
곳이 다섯 군데** 있었다 — `run_state_store` 의 자체 상수, `approval_expiry` SQL 두 곳,
`run_queue` 의 `IN (1,2)`, `aggregate_dispatch` 의 `!= 3`. v3 → v4 로 올리면서 그 다섯이
한 번에 드러났고, 하나씩 고칠 때마다 **다른 테스트가 빨개졌다.**

증상이 조용한 것이 문제다. 예를 들어 만료 SQL 이 `=3` 으로 남으면 v4 run 의 승인은
*"만료되지 않는다"* — 오류도 로그도 없이, 그냥 영원히 대기한다. 큐 정리가 `IN (1,2)` 로
남으면 v3 행이 claim 되지도 종결되지도 않은 채 쌓인다.

## 무엇을 검사하는가

`src/` 의 파이썬 코드에서 `snapshot_schema_version` 을 **숫자와 견주는** 자리를 찾는다.
상수와 견주면 걸리지 않는다. 마이그레이션 SQL 은 대상이 아니다 — 그 파일들은 특정 버전에
묶인 산출물이고, 그것이 그 파일의 존재 이유다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"

#: `snapshot_schema_version` 뒤에 비교 연산자와 **숫자**가 오는 자리.
#: `"snapshot_schema_version"] != 3` · `snapshot_schema_version=3` · `IN (1,2)` 를 모두 잡는다.
_LITERAL = re.compile(
    r"snapshot_schema_version[\"'\]\s]*(?:!=|==|<=|>=|<|>|=|IN|NOT IN)\s*\(?\s*\d",
    re.IGNORECASE,
)


def _code_only(path: Path) -> str:
    """주석과 docstring 을 걷어낸 소스.

    🔒 이 레포는 설명 밀도가 높아 문자열 센서가 **자기 설명문에 헛맞은** 적이 있다.
       여기서도 위 상수의 docstring 이 `=3` 을 인용하고 있다.
    """

    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    spans: list[tuple[int, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            if isinstance(node.value.value, str) and node.end_lineno is not None:
                spans.append((node.lineno, node.end_lineno))
    lines = source.splitlines()
    kept = [
        line
        for index, line in enumerate(lines, start=1)
        if not line.lstrip().startswith("#")
        and not any(start <= index <= end for start, end in spans)
    ]
    return "\n".join(kept)


#: 🔒 상수를 정의하는 모듈. 아래 개체수 대조의 앵커다.
_CONSTANT_HOME = "domain/services/approval_action_policy.py"


def _scanned_files() -> list[Path]:
    """이 센서가 실제로 읽는 파일 목록.

    🔒 **판정을 함수로 뽑아 둔다.** 아래 두 규칙과 개체수 대조가 같은 목록을 보게 하기
       위해서다. 전에는 두 규칙이 각자 `rglob` 을 불렀고, 그래서 그 목록이 비었을 때
       *"위반이 없다"* 와 *"검사를 못 했다"* 가 같은 초록이 됐다.
    """
    return sorted(_SRC.rglob("*.py"))


#: 🔒 유일하게 허용되는 자리 — **상수 자신의 정의**. 파일 전체가 아니라 이 한 줄만 뺀다.
#:    파일을 통째로 빼면 그 파일 안에 리터럴이 하나 더 생겨도 조용하다.
_DEFINITION = re.compile(r"^ACTIVE_SNAPSHOT_SCHEMA_VERSION\s*=\s*\d+$")


def _offenders() -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for path in _scanned_files():
        hits = [
            line.strip()
            for line in _code_only(path).splitlines()
            if _LITERAL.search(line) and not _DEFINITION.fullmatch(line.strip())
        ]
        if hits:
            found[str(path.relative_to(_SRC)).replace("\\", "/")] = hits
    return found


def test_the_source_scan_actually_reads_the_tree() -> None:
    """🔒 양성 대조 — 이 파일의 규칙 **둘 다** `_scanned_files()` 위에 얹혀 있다.

    🔴 실측 2026-09-05(SENSOR-8). 스캔이 0 파일을 돌려주게 만들자 두 규칙이 **그대로
       초록**이었다. 위반이 없는 것과 아무것도 읽지 못한 것이 같은 색으로 보였다.
       `src/` 가 옮겨 가거나 패키지 이름이 바뀌면 그 상태가 그대로 온다.
    """
    scanned = _scanned_files()
    assert len(scanned) >= 400, (
        f"`src/` 에서 파이썬 파일을 {len(scanned)}개만 읽었다(실측 2026-09-05: 538). "
        "경로가 바뀌었을 것이다 - 이 상태에서 아래 두 규칙의 초록은 아무것도 뜻하지 않는다."
    )
    relative = {path.relative_to(_SRC).as_posix() for path in scanned}
    assert _CONSTANT_HOME in relative, (
        f"상수를 정의하는 모듈 `{_CONSTANT_HOME}` 조차 스캔에 없다 - 탐색이 깨졌다."
    )


def test_the_pattern_actually_matches_the_shapes_it_claims_to() -> None:
    """🔒 양성 대조 — 패턴이 눈멀면 아래 대조가 **공허하게** 통과한다."""

    for probe in (
        'if row["snapshot_schema_version"] != 3:',
        '"WHERE snapshot_schema_version IN (1,2) "',
        '"CASE WHEN run.snapshot_schema_version=3 "',
        "if snapshot_schema_version < 4:",
    ):
        assert _LITERAL.search(probe), f"패턴이 이 모양을 못 잡는다: {probe}"
    # 상수와 견주는 자리는 잡히면 안 된다 — 잡히면 이 센서가 정답을 오답으로 만든다.
    for allowed in (
        "if row['snapshot_schema_version'] != ACTIVE_SNAPSHOT_SCHEMA_VERSION:",
        'f"WHERE snapshot_schema_version < {ACTIVE_SNAPSHOT_SCHEMA_VERSION} "',
    ):
        assert not _LITERAL.search(allowed), f"상수 비교를 위반으로 잡았다: {allowed}"


def test_every_module_that_inserts_the_column_references_the_constant() -> None:
    """🔴 **비교만 보던 센서는 쓰는 쪽을 놓쳤다** (2026-08-22 실측).

    `run_factory` 는 `VALUES (%s,%s,%s,0,'created',%s,%s,%s,3)` 로 버전을 **자리인자
    사이에 끼워** 썼다. 비교 연산자가 없으니 위 규칙에 안 걸렸고, 그 결과 새 run 이 전부
    낡은 버전으로 만들어져 12건이 빨개졌다 — 그리고 그 실패는 factory 와 무관해 보였다.

    🔒 그래서 **INSERT 하는 파일**은 상수를 반드시 참조해야 한다. 읽기만 하는 파일
       (`manager.py` 의 SELECT)은 대상이 아니다 — 그쪽은 읽은 값을 도메인에 넘길 뿐이다.
    """

    offenders = []
    for path in _scanned_files():
        code = _code_only(path)
        flat = re.sub(r"\s+", " ", code)
        inserts = re.search(
            r"INSERT INTO graph_runs\([^)]*snapshot_schema_version", flat, re.IGNORECASE
        )
        if inserts and "ACTIVE_SNAPSHOT_SCHEMA_VERSION" not in code:
            offenders.append(str(path.relative_to(_SRC)).replace("\\", "/"))

    assert not offenders, (
        "`graph_runs` 에 스냅샷 버전을 INSERT 하면서 `ACTIVE_SNAPSHOT_SCHEMA_VERSION` 을 "
        f"참조하지 않는 모듈: {offenders}. 숫자를 박으면 버전이 오를 때 새 run 이 전부 "
        "legacy 로 만들어지고, 그 실패는 이 모듈과 상관없어 보인다."
    )


def test_no_production_module_compares_the_snapshot_version_to_a_literal() -> None:
    offenders = _offenders()

    assert not offenders, (
        "스냅샷 스키마 버전을 숫자와 직접 견주는 곳이 있다 — "
        "`ACTIVE_SNAPSHOT_SCHEMA_VERSION` 을 쓰라.\n"
        + "\n".join(f"  {path}: {hits}" for path, hits in offenders.items())
        + "\n숫자를 복제하면 버전이 오를 때 한 곳만 남고, 그 증상은 조용하다 — "
        "만료되지 않는 승인, claim 되지 않는 run."
    )
