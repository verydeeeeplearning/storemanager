"""시연 시드의 **실패가 exit code 에 도달하는가**.

## 🔴 왜 이 센서가 생겼나 (실측 2026-08-24)

시연 시드를 돌렸고 화면에 진행 줄이 죽 찍혔는데, `seed_sales_and_costs` 는 **한 번도 돌지
않았다.** 앞 단계가 죽었기 때문이다. 그런데 그 사실을 알아챌 방법이 없었다 — 마진 화면은
전날 데이터를 그대로 보여 주고 있었고(빈 화면이 아니다), 시드는 성공처럼 끝났다.

결함은 **두 겹**이고 서로를 가린다:

| 겹 | 무엇이 | 증상 |
|---|---|---|
| ① | `_api()` 가 HTTP 오류를 돌려주고 호출자는 **print 만** 한다 | 503/401 이 진행 줄처럼 생겼다 |
| ② | `verify()` 가 🔴 를 찍어도 `main()` 은 **무조건 `return 0`** | 부른 쪽이 성공으로 읽는다 |

①이 있으면 사람이 못 보고, ②가 있으면 기계가 못 본다. 그래서 아무도 못 봤다.

## 🔒 왜 "행 수를 다 세라" 가 아닌가

API 로 심는 것이 9곳인데 `verify()` 는 그중 **둘**(승인 제안·위임 정책)만 센다. 나머지
일곱을 표로 옮겨 적으면 시드를 늘릴 때마다 두 곳을 고쳐야 하고, 그러면 목록이 죽는다
(`register-gaps-as-sensors`). 대신 출처별로 신호를 나눈다:

- **API 로 심은 것** → API 가 이미 상태 코드로 말했다. 그것을 **버리지 않으면** 된다.
- **DB 로 직접 심은 것** → 되읽어 센다. 화면이 읽는 것(`sales`·`menu_costs`)이 여기다.

⚠️ **`sales`·`menu_costs` 는 지금까지 아무것도 세지 않았다** — 그 사실은
`test_demo_seed_business_date.py` 의 docstring 에 **이미 적혀 있었다.** 적어 두는 것은
지키는 것이 아니다.
"""

from __future__ import annotations

import importlib.util
import urllib.error
from collections import defaultdict
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "scripts" / "seed" / "seed_franchise_demo.py"


def _load() -> ModuleType:
    """시드 모듈을 부작용 없이 import 한다 (`main()` 은 `__main__` 가드 뒤에 있다).

    🔒 매번 새 모듈이라 `API_FAILURES` 같은 모듈 상태가 테스트 사이에 새지 않는다.
    """
    spec = importlib.util.spec_from_file_location("demo_seed_loudness", SEED)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _stub_every_seeder(module: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    """DB·API 에 닿는 단계를 전부 무해하게 만든다 — 여기서 재는 것은 **배선**이다.

    🔒 이름으로 훑는다. 새 `seed_*` 가 늘어도 따라오며, 빠뜨리면 실 DB 접속으로 죽어서
       조용히 통과하지 않는다.

    🔴 **`purge_*` 가 빠져 있었다** (실측 2026-08-25). 시드가 케이스를 지우고 다시
       만드는 단계를 얻자 그 단계가 스텁 없이 실 DB 로 갔고, `sys.argv[1]`(pytest 인자)을
       DSN 으로 읽어 `missing "=" after "test/harness"` 로 죽었다. 예고된 실패 모양이
       그대로 나온 것이니 **접두사를 늘리는 것이 맞다** — 목록을 손으로 적지 않는다.

    🔴 **같은 일이 한 번 더 일어났다** (실측 2026-08-26). 시드가 에이전트 run 을 만드는
       단계(`trigger_agent_run`)를 얻자 그것이 실 API 를 찔러 `agent run idempotency key
       was reused with different authority` 로 죽었다. 위 문단이 예고한 그대로다 —
       접두사를 하나 더 늘린다. ⚠️ 이 목록이 낡으면 **유닛 테스트가 시연 DB 를 건드린다.**

    🔴 **세 번째다** (실측 2026-08-29). 시드가 에이전트를 한 번 구동하는 단계(`_tick_once`)
       를 얻었고, 그 이름은 어느 접두사에도 안 걸려 `127.0.0.1:8080` 으로 **실제 연결을
       시도했다.** 붙는 서버가 없어 `ConnectionRefusedError` 로 죽었는데, 그 실패는
       *"시드 배선이 깨졌다"* 처럼 생겨서 원인을 안 닮는다.

    🔒 **그래서 이번엔 접두사만 늘리지 않았다.** 같은 자리에서 세 번 새면 그것은 사고가
       아니라 **부류**다(`test_agent_container_wiring.py` 의 *"개별 시정으로는 네 번째가
       온다"* 와 같은 판단). 이름 훑기 **뒤에 경계 차단기**를 하나 둔다 — 어떤 단계든
       네트워크에 닿으면 *무엇이 샜는지 말하며* 죽는다. 이름을 못 맞혀도 진단이 남는다.
    """
    # `ids["수성점"]` 처럼 이름으로 꺼내 쓰므로 어떤 키에도 답하는 사전을 준다.
    ids: Any = defaultdict(lambda: "00000000-0000-0000-0000-000000000000")
    for name, value in list(vars(module).items()):
        if callable(value) and (
            name.startswith(("seed_", "purge_", "trigger_", "_tick")) or name == "guard"
        ):
            monkeypatch.setattr(module, name, lambda *a, _r=ids, **k: _r)

    def _escaped(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError(
            "시드 단계가 스텁을 빠져나가 네트워크에 닿았다 — 위 이름 훑기가 낡았다.\n"
            f"요청: {args[0] if args else kwargs}\n"
            "새 단계의 이름을 접두사 목록에 넣어라(그 목록은 이 파일 위쪽에 있다). "
            "이 단언이 없으면 대신 `ConnectionRefusedError` 가 나고, 그것은 원인을 "
            "전혀 가리키지 않는다."
        )

    monkeypatch.setattr(module.urllib.request, "urlopen", _escaped)


def test_a_failing_step_makes_the_run_exit_nonzero(monkeypatch: pytest.MonkeyPatch) -> None:
    """🔴 이것이 겹 ② 다. 🔴 를 찍고도 0 으로 끝나면 부른 쪽은 성공으로 읽는다."""

    module = _load()
    _stub_every_seeder(module, monkeypatch)
    monkeypatch.setattr(module, "verify", lambda *a, **k: ["stores: 0행 (기대 12)"])

    assert module.main() != 0, "verify 가 문제를 보고했는데 exit code 가 0이다"


def test_a_clean_run_still_exits_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    """🔒 양성 대조 — 위 테스트가 *"항상 실패한다"* 로 통과하는 것이 아니다."""

    module = _load()
    _stub_every_seeder(module, monkeypatch)
    monkeypatch.setattr(module, "verify", lambda *a, **k: [])

    assert module.main() == 0


def _http_error(status: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url="http://127.0.0.1:8080/v1/actions", code=status, msg="x", hdrs=None, fp=None
    )


def test_an_http_error_is_registered_not_only_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    """🔴 겹 ① — 503(기능 플래그 꺼짐)은 **영구 차단**이지 진행 줄이 아니다."""

    module = _load()
    monkeypatch.setattr(
        module.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(_http_error(503))
    )

    status, _ = module._api("/v1/actions", {})

    assert status == 503
    assert module.API_FAILURES, "HTTP 오류가 어디에도 기록되지 않았다 — print 는 기록이 아니다"
    assert any("503" in note for note in module.API_FAILURES)


def test_a_registered_api_failure_reaches_the_exit_code(monkeypatch: pytest.MonkeyPatch) -> None:
    """두 겹을 잇는다 — 기록만 하고 exit code 에 안 실으면 여전히 아무도 못 본다."""

    module = _load()
    _stub_every_seeder(module, monkeypatch)
    monkeypatch.setattr(module, "verify", lambda *a, **k: [])
    module.API_FAILURES.append("/v1/actions → 401")

    assert module.main() != 0


def test_an_idempotent_conflict_is_not_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """🔒 시드는 **다시 돌릴 수 있어야** 한다.

    409 를 실패로 세면 두 번째 실행이 항상 빨개지고, 빨간 것이 정상이 되면 이 센서 전체가
    죽는다. `seed_policies` 가 이미 `(200, 201, 409)` 를 정상으로 취급하고 있었다.
    """

    module = _load()
    monkeypatch.setattr(
        module.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(_http_error(409))
    )

    status, _ = module._api("/v1/manager/policies", {})

    assert status == 409
    assert module.API_FAILURES == [], "재실행(409)을 실패로 세면 두 번째 실행이 늘 빨갛다"


def test_connection_refused_still_stops_the_run_immediately(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🔒 기존 동작 보존 — API 가 아예 없으면 계속 시도해 봐야 전부 같은 실패다."""

    module = _load()
    monkeypatch.setattr(
        module.urllib.request,
        "urlopen",
        lambda *a, **k: (_ for _ in ()).throw(urllib.error.URLError("refused")),
    )

    with pytest.raises(SystemExit):
        module._api("/v1/actions", {})


def test_verify_counts_the_rows_the_margin_screen_reads() -> None:
    """🔴 `sales`·`menu_costs` 는 지금껏 아무것도 세지 않았다 — 그런데 그 둘이

    마진 화면과 대화 표면이 **실제로 읽는** 행이다. 비면 화면은 오류가 아니라
    *"판매 기록이 아직 없습니다"* 라는 정상 문구를 띄운다.
    """

    module = _load()
    counted = {check.table for check in module.CHECKS}

    missing = {"sales", "menu_costs"} - counted
    assert missing == set(), f"화면이 읽는데 시드가 세지 않는 테이블: {sorted(missing)}"


#: 기대값이 **0인 것이 옳은** Check. 부재를 세는 것이 그 줄의 요점이다.
#:
#: 🔒 목록으로 둔다 — 그냥 `>= 0` 으로 풀면 아래 양성 대조가 통째로 죽는다. 시드가
#:    전부 `count == 0` 을 세도 초록이 되고, 그러면 이 파일은 아무 말도 안 한다.
_ABSENCE_CHECKS = frozenset({"그 밖의 미종료 실행"})


def test_the_check_table_is_not_empty_and_names_real_tables() -> None:
    """🔒 양성 대조 — 위 검사가 빈 집합끼리 비교하고 있는 것이 아니다."""

    module = _load()
    assert len(module.CHECKS) >= 6
    assert {"stores", "manager_cases"} <= {check.table for check in module.CHECKS}
    assert all(
        check.expected > 0 for check in module.CHECKS if check.label not in _ABSENCE_CHECKS
    ), "기대값 0인 Check 가 늘었다 — 부재를 세는 것이 맞으면 `_ABSENCE_CHECKS` 에 등재해라"


def test_every_registered_absence_check_still_exists() -> None:
    """🔒 면제 목록은 **양방향**이어야 한다.

    `_ABSENCE_CHECKS` 에 이름만 남고 그 Check 가 사라지면 면제는 조용히 아무것도
    가리키지 않게 되고, 나중에 같은 이름의 다른 Check 가 생기면 **의도치 않게 면제**된다
    ([[register-gaps-as-sensors]] — 열거 0건이면 전부 공허하다).
    """

    module = _load()
    labels = {check.label for check in module.CHECKS}
    orphans = _ABSENCE_CHECKS - labels
    assert orphans == set(), f"면제 목록에만 남은 이름: {sorted(orphans)}"


def test_the_network_tripwire_actually_fires(monkeypatch: pytest.MonkeyPatch) -> None:
    """🔒 대조군 — 경계 차단기가 **실제로 잡는다**.

    `_api` 는 접두사 어디에도 안 걸리므로 이름 훑기를 통과한다. 그것이 곧 미래의 새
    단계가 놓일 자리다 — 여기서 네트워크로 나가면 차단기가 *무엇이 샜는지 말하며* 죽어야
    한다.

    ⚠️ 이 대조가 없으면 차단기가 오타로 무력화돼도 위 9건은 전부 초록이다 — 그것들은
    애초에 네트워크에 닿지 않기 때문이다.
    """
    module = _load()
    _stub_every_seeder(module, monkeypatch)

    with pytest.raises(AssertionError, match="네트워크에 닿았다"):
        module._api("/v1/actions", {})


class _StoreRows:
    """`seed_stores` 가 읽는 매장 행을 흉내 내는 커서다. 실행한 SQL 도 적어 둔다."""

    def __init__(self, rows: list[tuple[str, str]]) -> None:
        self.rows = rows
        self.statements: list[str] = []

    def execute(self, sql: str, params: Any = None) -> _StoreRows:
        self.statements.append(sql)
        return self

    def fetchall(self) -> list[tuple[str, str]]:
        return self.rows

    # 🔒 `with psycopg.connect(dsn) as conn, conn.cursor() as cur:` 자리에도 넣을 수 있게
    #    연결과 커서 역할을 함께 맡는다.
    def __enter__(self) -> _StoreRows:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def cursor(self) -> _StoreRows:
        return self


def test_a_store_seeded_under_the_old_namespace_stops_the_seed() -> None:
    """🔴 **옛 네임스페이스로 시드한 DB 에 재시드하면 행이 두 벌이 된다** (2026-09-15).

    식별자 네임스페이스를 고객사 이름에서 `franchise-demo` 로 바꿨다.
    따라서 그 전에 시드한 DB 에는 같은 이름의 매장이 다른 id 로 남아 있고,
    upsert 는 그 매장을 새 id 로 한 번 더 만든다. 화면은 그 상태를 오류가
    아니라 늘어난 숫자로 보여주므로, 시드가 먼저 멈춰야 한다.
    """
    module = _load()
    cursor = _StoreRows([("범어점", "11111111-2222-4333-8444-555555555555")])

    with pytest.raises(SystemExit) as stopped:
        module.refuse_stores_from_an_old_namespace(cursor)

    assert "범어점" in str(stopped.value.code), "어느 매장이 옛 id 인지 말하지 않는다"
    assert "tenant_id" in cursor.statements[0], "테넌트를 좁히지 않고 매장을 센다"


def test_a_database_seeded_under_the_current_namespace_is_not_refused() -> None:
    """🥇 **양성 대조.** 무엇이든 거부하는 구현도 위 테스트는 통과한다.

    새 네임스페이스로 이미 시드한 DB 와 매장이 하나도 없는 새 DB 는 둘 다
    통과해야 한다. 첫 매장만 `DEV_STORE_ID` 를 재사용하므로, 기대 id 도 시드와
    같은 규칙으로 만든다.
    """
    module = _load()
    current = [
        (name, module.DEV_STORE_ID if index == 0 else module.store_uuid(name))
        for index, (name, _region, _address) in enumerate(module.STORES)
    ]

    module.refuse_stores_from_an_old_namespace(_StoreRows(current))
    module.refuse_stores_from_an_old_namespace(_StoreRows([]))


def test_purging_foreign_cases_stops_on_a_database_seeded_under_the_old_namespace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🔴 **시연 리셋이 옛 네임스페이스 DB 의 시드 케이스를 지울 수 있었다** (리뷰 2026-09-15).

    `purge_foreign_cases` 는 새 접두사로 시작하지 않는 케이스를 지운다. 옛 네임스페이스로
    시드한 DB 에서는 시드 케이스 3건도 삭제 조건에 해당한다. 시드 경로는 `seed_stores` 의
    가드가 먼저 중단하지만, 시연 리셋(`reset_demo_runs.py`)은 삭제 함수를 바로 호출한다.
    따라서 삭제 함수가 삭제 전에 직접 확인하고 중단해야 한다.
    """
    module = _load()
    old_store = [("범어점", "11111111-2222-4333-8444-555555555555")]
    deleted: list[str] = []

    def record(dsn: str, where: str, params: tuple[Any, ...]) -> int:
        deleted.append(where)
        return 0

    monkeypatch.setattr(module.psycopg, "connect", lambda *a, **k: _StoreRows(old_store))
    monkeypatch.setattr(module, "_delete_cases", record)

    with pytest.raises(SystemExit):
        module.purge_foreign_cases("postgresql://not-used")

    assert deleted == [], "옛 네임스페이스 DB 에서 케이스 삭제가 실행됐다"


def test_purging_foreign_cases_still_deletes_on_a_current_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🥇 **양성 대조.** 모든 DB 를 거부하는 구현도 위 테스트는 통과한다.

    새 네임스페이스로 시드한 DB 에서는 삭제가 그대로 실행되어야 한다. 삭제가 실행되지
    않으면 리셋이 리허설 케이스를 정리하지 못하고, 시연 브리핑에 리허설 케이스가 다시
    표시된다.
    """
    module = _load()
    current = [
        (name, module.DEV_STORE_ID if index == 0 else module.store_uuid(name))
        for index, (name, _region, _address) in enumerate(module.STORES)
    ]
    deleted: list[tuple[Any, ...]] = []

    def record(dsn: str, where: str, params: tuple[Any, ...]) -> int:
        deleted.append(params)
        return 2

    monkeypatch.setattr(module.psycopg, "connect", lambda *a, **k: _StoreRows(current))
    monkeypatch.setattr(module, "_delete_cases", record)

    assert module.purge_foreign_cases("postgresql://not-used") == 2
    assert deleted == [(module.DEMO_CASE_SOURCE_PREFIX + "%",)]


# ── PLAN_70 D-25: tick 은 프로세스 안에서 돌린다 ──────────────────────────────────────────
#
# `/tick` 은 worker 앱이 소유한다(`worker_main.py`). 시드가 쏘는 `API_BASE` 는 api 앱이라 404 였고,
# 404 본문에는 `errors` 목록이 없어서 매번 '골든 평가 외 오류' 로 실패했다. 시드는
# `build_tick_runtime()` 이 돌려주는 1회 실행 함수를 프로세스 안에서 부른다.


def _forbid_http(module: ModuleType, monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """HTTP 호출이 일어나면 기록하고 죽는다. 경로가 사라졌음을 단언하는 데 쓴다."""
    calls: list[object] = []

    def spy(*args: Any, **kwargs: Any) -> Any:
        calls.append(args[0] if args else kwargs)
        raise AssertionError("tick 이 HTTP 로 나갔다 - 프로세스 안에서 돌려야 한다")

    monkeypatch.setattr(module.urllib.request, "urlopen", spy)
    return calls


def _run_tick_once(
    monkeypatch: pytest.MonkeyPatch, result: Any
) -> tuple[ModuleType, list[object], list[str]]:
    """`_build_tick_runner` 가 `result` 를 내는 실행 함수를 주게 하고 `_tick_once` 를 부른다."""
    module = _load()
    http_calls = _forbid_http(module, monkeypatch)
    ticks: list[str] = []

    def runner() -> Any:
        ticks.append("ran")
        return result

    monkeypatch.setattr(module, "_build_tick_runner", lambda: runner)

    module._tick_once()

    return module, http_calls, ticks


def test_a_tick_without_errors_is_not_a_failure_and_never_touches_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module, http_calls, ticks = _run_tick_once(monkeypatch, {"errors": []})

    assert ticks == ["ran"], "tick 실행 함수가 불리지 않았다 - 아래 단언이 공허하다"
    assert http_calls == []
    assert module.API_FAILURES == []


def test_a_result_without_an_errors_key_is_not_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """worker 의 `/tick` 도 `errors` 키가 없으면 오류 없음으로 읽는다(`worker_main.py`)."""
    module, _, ticks = _run_tick_once(monkeypatch, {"driver_kind": "agent"})

    assert ticks == ["ran"]
    assert module.API_FAILURES == []


def test_golden_evaluation_errors_do_not_fail_the_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    """골든 평가(`golden:` 접두사)는 시드의 run 과 무관하다.

    에이전트가 일했는지는 verify 가 센다.
    """
    module, _, ticks = _run_tick_once(monkeypatch, {"errors": ["golden:t1 boom"]})

    assert ticks == ["ran"]
    assert module.API_FAILURES == []


def test_a_non_golden_tick_error_fails_the_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    """🥇 양성 대조 - 위 두 시험이 *오류를 모두 무시한다* 로 통과하는 것이 아니다."""
    module, http_calls, _ = _run_tick_once(
        monkeypatch, {"errors": ["golden:t1 boom", "agent:run-1 boom"]}
    )

    assert http_calls == []
    assert len(module.API_FAILURES) == 1
    assert "agent:run-1 boom" in module.API_FAILURES[0]
    assert "golden:t1" not in module.API_FAILURES[0]


def test_a_missing_tick_runtime_is_registered_not_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    """상태 DB 가 없어 런타임이 `None` 이면 조용히 지나가지 않는다 - 에이전트가 돌지 못했다."""
    module = _load()
    http_calls = _forbid_http(module, monkeypatch)
    monkeypatch.setattr(module, "_build_tick_runner", lambda: None)

    module._tick_once()

    assert http_calls == []
    assert len(module.API_FAILURES) == 1
    assert "tick" in module.API_FAILURES[0]


def test_a_tick_that_raises_is_registered_with_its_cause(monkeypatch: pytest.MonkeyPatch) -> None:
    """실행 함수가 예외를 던지면 시드가 죽는 대신 원인을 적어 실패로 올린다."""
    module = _load()
    http_calls = _forbid_http(module, monkeypatch)

    def boom() -> Any:
        raise RuntimeError("model gateway down")

    monkeypatch.setattr(module, "_build_tick_runner", lambda: boom)

    module._tick_once()

    assert http_calls == []
    assert len(module.API_FAILURES) == 1
    assert "RuntimeError" in module.API_FAILURES[0]
    assert "model gateway down" in module.API_FAILURES[0]
