"""라이브 E2E 하네스가 의존하는 **사실들** (PLAN_53 Phase 7).

## 왜 이 파일이 있나 — 그 스위트는 CI 에서 돌지 않는다

`pnpm run e2e:live` 는 사용자 결정으로 **로컬 전용**이다(2026-08-20). 즉 아래 배선이
어긋나도 **아무 잡도 빨개지지 않는다.** 그리고 어긋났을 때의 증상은 원인과 전혀 닮지
않았다 — 토큰이 갈리면 "화면은 로그인됐는데 전부 401", 스크립트 이름이 바뀌면 "리셋이
조용히 아무것도 안 지움".

그래서 **상시 도는 pytest** 가 그 사실들을 대신 붙잡는다. 여기서 검사하는 것은 문구가
아니라 값과 존재다 — 프로즈를 지키는 센서는 만들지 않는다.

⚠️ 이 파일은 라이브 스위트를 **실행하지 않는다.** 실행에는 Postgres·Next·브라우저가
   필요하고 그건 CI 밖에 두기로 한 결정 그 자체다. 여기가 지키는 것은 *"돌렸을 때
   엉뚱한 이유로 죽지 않는다"* 까지다.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]

_SESSION_ROUTE = _REPO_ROOT.joinpath("web", "app", "api", "test", "session", "route.ts")
_HARNESS_TS = _REPO_ROOT.joinpath("e2e", "live", "harness.ts")
_RESET_SETUP_TS = _REPO_ROOT.joinpath("e2e", "live", "fixtures", "reset.setup.ts")
_LIVE_CONFIG = _REPO_ROOT.joinpath("playwright.live.config.ts")
_HQ02_PROBE = _REPO_ROOT.joinpath("scripts", "e2e", "hq02_distribution_probe.py")
_HQ02_HELPER_TS = _REPO_ROOT.joinpath("e2e", "hq", "hq02-distribution-helper.ts")
_HQ02_SPEC_TS = _REPO_ROOT.joinpath("e2e", "hq", "hq02-distribution-inbox.spec.ts")


def _strip_ts_comments(source: str) -> str:
    """🔴 **설명은 대상 안에 산다.**

    이 파일의 첫 판에서 `reuseExistingServer: false` 를 그냥 세었더니 **3** 이 나왔다 —
    설정 파일의 docstring 이 그 규칙을 *설명하면서* 같은 문자열을 적고 있었기 때문이다.
    즉 검사가 코드가 아니라 주석을 세고 있었고, 주석 한 줄만 지워도 빨개졌을 것이다.

    문자열로 코드를 검사할 때는 **먼저 설명을 걷어낸다.** 같은 이유로 웹 쪽에도
    `stripComments()` 가 이미 있다(`web/lib/e2e-mock.test.mjs`).
    """
    without_blocks = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", without_blocks)


def _script_path(name: str) -> Path:
    """`scripts/` 하위 어디에 있든 이름으로 찾는다.

    🔴 파일명을 f-string 으로 조립하므로 소스 어디에도 `scripts/<name>.py` 라는 문자열이
       없다. 2026-09-03 에 scripts/ 가 용도별 폴더로 갈릴 때 텍스트 치환이 이 자리를
       보지 못했고, 실패는 이 파일 전체의 import 오류로 나타났다. 이름은 전역에서
       유일하므로 재귀 탐색이 안전하고, 다음에 그룹이 바뀌어도 따라간다.
    """
    matches = sorted((_REPO_ROOT / "scripts").rglob(f"{name}.py"))
    assert len(matches) == 1, f"{name}.py 를 하나로 특정하지 못했다: {matches}"
    return matches[0]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, _script_path(name))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_RESET_SOURCE = _REPO_ROOT.joinpath("scripts", "e2e", "reset_live_e2e.py").read_text(
    encoding="utf-8"
)


def test_the_backend_accepts_exactly_the_token_the_web_issues() -> None:
    """🔒 **두 상수가 갈리면 화면은 로그인된 것처럼 보이는데 백엔드가 전부 401 이다.**

    `run_local_dev_api.py` 가 자기 docstring 에 *"지금까지가 정확히 그 상태였다"* 라고
    적어 둔 함정이다. 한쪽만 바꾸는 것은 **아무 테스트도 실패시키지 않으면서** 라이브
    스위트를 통째로 무력화한다 — 그 스위트가 CI 밖이라 더더욱.

    여기서 웹 쪽 값을 **파일에서 직접 읽는다.** 파이썬 상수를 복제해 두면 그 복제본이
    셋째 출처가 되고, 검사는 자기 자신을 비교하게 된다.
    """
    dev_api = _load("run_local_dev_api")
    source = _SESSION_ROUTE.read_text(encoding="utf-8")

    # 🔒 **두 사람 몫을 각각 센다** (PLAN_54 C4 Phase 2). 초대 흐름에는 점주와 초대받는
    #    사람 둘이 필요하고, 한쪽만 맞아도 다른 쪽은 통째로 401 이 된다.
    issued = dict(
        re.findall(
            r"const (DEFAULT_ACCESS_TOKEN|INVITEE_ACCESS_TOKEN|MANAGER_ACCESS_TOKEN|"
            r"STAFF_B_ACCESS_TOKEN) = '([^']+)'",
            source,
        )
    )
    assert set(issued) == {
        "DEFAULT_ACCESS_TOKEN",
        "INVITEE_ACCESS_TOKEN",
        "MANAGER_ACCESS_TOKEN",
        "STAFF_B_ACCESS_TOKEN",
    }, (
        f"{_SESSION_ROUTE.name} 에서 발급 토큰 상수를 {sorted(issued)} 만 찾았다 — "
        "세션 발급 형태가 바뀌었다면 이 센서도 함께 갱신하라"
    )
    assert issued["DEFAULT_ACCESS_TOKEN"] == dev_api.DEV_BEARER_TOKEN, (
        f"웹이 발급하는 점주 토큰({issued['DEFAULT_ACCESS_TOKEN']!r})과 로컬 dev API 가 받는 "
        f"토큰({dev_api.DEV_BEARER_TOKEN!r})이 다르다 — 라이브 E2E 는 전부 401 이 된다"
    )
    # ⚠️ **사본이 셋이다.** spec 이 세션을 심을 때 쓰는 하네스 상수까지 같아야 한다 —
    #    셋 중 둘만 맞으면 수락 단계에서만 401 이 나고, 그 실패는 제품 결함처럼 보인다.
    harness = _REPO_ROOT.joinpath("e2e", "live", "harness.ts").read_text(encoding="utf-8")
    in_harness = re.search(r"INVITEE_ACCESS_TOKEN = '([^']+)'", harness)
    assert in_harness, "라이브 하네스에서 초대 토큰 상수를 찾지 못했다"
    assert in_harness.group(1) == dev_api.DEV_INVITEE_TOKEN, (
        f"하네스의 초대 토큰({in_harness.group(1)!r})이 백엔드가 받는 값"
        f"({dev_api.DEV_INVITEE_TOKEN!r})과 다르다"
    )
    assert issued["INVITEE_ACCESS_TOKEN"] == dev_api.DEV_INVITEE_TOKEN, (
        f"웹이 발급하는 초대 토큰({issued['INVITEE_ACCESS_TOKEN']!r})과 로컬 dev API 가 받는 "
        f"토큰({dev_api.DEV_INVITEE_TOKEN!r})이 다르다 — 수락만 401 이 되고, 화면에는 "
        f"'초대를 수락할 수 없습니다' 로만 보인다."
    )
    in_manager_harness = re.search(r"MANAGER_ACCESS_TOKEN = '([^']+)'", harness)
    assert in_manager_harness, "라이브 하네스에서 manager 토큰 상수를 찾지 못했다"
    assert in_manager_harness.group(1) == dev_api.DEV_MANAGER_TOKEN
    assert issued["MANAGER_ACCESS_TOKEN"] == dev_api.DEV_MANAGER_TOKEN, (
        f"웹이 발급하는 manager 토큰({issued['MANAGER_ACCESS_TOKEN']!r})과 로컬 dev API 가 받는 "
        f"토큰({dev_api.DEV_MANAGER_TOKEN!r})이 다르다 — "
        "manager 브라우저 경로가 백엔드에서 401 이 된다"
    )

    in_staff_b_harness = re.search(r"STAFF_B_ACCESS_TOKEN = '([^']+)'", harness)
    assert in_staff_b_harness, "store B staff token is missing from the live harness"
    assert in_staff_b_harness.group(1) == dev_api.DEV_STAFF_B_TOKEN
    assert issued["STAFF_B_ACCESS_TOKEN"] == dev_api.DEV_STAFF_B_TOKEN


def test_the_session_route_mints_only_known_tokens() -> None:
    """🔒 임의의 accessToken 을 실어 주면 이 테스트 표면이 **토큰 전달 장치**가 된다.

    게이트(비-prod + `E2E_MOCK=1` + 시크릿)가 있어도, 켜진 인스턴스에서 아무 토큰이나
    쿠키에 실을 수 있게 두는 것과 아는 두 개만 실을 수 있게 두는 것은 다르다.
    """

    source = _SESSION_ROUTE.read_text(encoding="utf-8")
    assert "ISSUABLE_TOKENS" in source and ".has(" in source, (
        "발급 토큰이 허용목록이 아니라 통과 방식으로 바뀌었다 — 요청 본문이 세션에 실릴 "
        "토큰을 자유롭게 정하게 된다."
    )


def test_the_scripts_the_harness_shells_out_to_exist() -> None:
    """🔒 TS 가 `uv run python scripts/<name>.py` 로 부르는 파일들이 실재하는가.

    이름을 바꾸면 mypy 도 tsc 도 모른다 — 문자열이기 때문이다. 실행하면 죽지만, 그
    실행이 CI 에 없으므로 **아무도 모른 채 머지된다.**
    """
    referenced = set()
    for source in (_HARNESS_TS, _RESET_SETUP_TS):
        referenced.update(re.findall(r"'(scripts/[\w./-]+\.py)'", source.read_text("utf-8")))

    # 🔒 공허한 통과 방지 — 열거가 0건이면 아래 루프가 전부 통과한다.
    assert len(referenced) >= 2, f"하네스가 부르는 스크립트를 찾지 못했다: {referenced}"
    for path in sorted(referenced):
        assert _REPO_ROOT.joinpath(*path.split("/")).is_file(), f"하네스가 부르는 {path} 가 없다"


@pytest.mark.parametrize(
    "prefix",
    ["E2E", "", "  ", "E2E-LIVE_", "E2E-LIVE%"],
    ids=["짧음", "빈값", "공백만", "언더스코어", "퍼센트"],
)
def test_reset_refuses_a_prefix_that_could_delete_too_much(prefix: str) -> None:
    """🔒 넓은 접두사 하나가 시드 매장까지 지운다. 안전장치를 뮤테이션으로 확인한다."""
    reset = _load("reset_live_e2e")
    with pytest.raises(SystemExit):
        reset.guard_prefix(prefix)


def test_reset_accepts_the_prefix_the_live_suite_actually_uses() -> None:
    """🔒 **양성 대조.** 위 거부 검사만 있으면 "전부 거부" 도 통과한다.

    그리고 이건 형식 검사가 아니다 — 스위트가 쓰는 접두사가 가드에 걸리면 리셋이 매번
    죽고, 그러면 라이브 스위트는 첫 단계에서 못 넘어간다.
    """
    reset = _load("reset_live_e2e")
    declared = re.search(r"LIVE_STORE_PREFIX\s*=\s*'([^']+)'", _HARNESS_TS.read_text("utf-8"))
    assert declared, "harness.ts 에서 LIVE_STORE_PREFIX 를 찾지 못했다"
    assert reset.guard_prefix(declared.group(1)) == declared.group(1)


@pytest.mark.parametrize(
    "dsn",
    [
        "postgresql://postgres:postgres@127.0.0.1:5433/storeos",
        "postgresql://postgres:postgres@127.0.0.1:5433/postgres",
    ],
    ids=["pytest 공유 DB", "기본 DB"],
)
def test_reset_refuses_databases_that_are_not_the_dev_one(dsn: str) -> None:
    """🔒 pytest 공유 DB(`storeos`)를 지우면 **다른 세션의 스위트가 깨진다.**

    이 레포는 이미 그 사고를 한 번 겪었다(`DROP SCHEMA public CASCADE`). 리셋 스크립트가
    같은 문을 하나 더 여는 일이 없어야 한다.
    """
    reset = _load("reset_live_e2e")
    with pytest.raises(SystemExit):
        reset.guard_dsn(dsn)


def test_reset_accepts_the_dev_database() -> None:
    """🔒 양성 대조 — 위 거부가 "전부 거부" 가 아님을 보인다."""
    reset = _load("reset_live_e2e")
    reset.guard_dsn("postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev")


def test_the_live_suite_talks_to_localhost_not_loopback_ip() -> None:
    """🔴 **`127.0.0.1` 로 접속하면 페이지가 하이드레이션되지 않는다** (실측 2026-08-20).

    Next 16 dev 는 `/_next/*` 개발 리소스에 대해 교차 출처 요청을 기본 차단한다. 차단의
    결과는 오류 페이지가 아니라 **조용한 미하이드레이션**이고, 그 증상은 "입력이 안
    먹는다"로 나타나 원인을 전혀 가리키지 않는다. 되돌리기 쉬운 한 글자짜리 변경이라
    여기서 못박는다.
    """
    base = re.search(r"LIVE_BASE_URL\s*=\s*`http://([^:]+):", _HARNESS_TS.read_text("utf-8"))
    assert base, "harness.ts 에서 LIVE_BASE_URL 을 찾지 못했다"
    assert base.group(1) == "localhost", (
        f"라이브 스위트가 {base.group(1)!r} 로 접속한다 — Next dev 가 교차 출처로 보고 "
        "클라이언트 번들을 막아 하이드레이션이 조용히 실패한다"
    )


def test_the_live_suite_never_reuses_an_existing_dev_server() -> None:
    """🔒 손으로 띄워 둔 `pnpm dev`(fixture 켜짐)를 재사용하면 이 스위트는 **통과하면서
    아무것도 검증하지 않는다.** 거짓 GREEN 중 가장 오래 숨는 종류다.
    """
    config = _strip_ts_comments(_LIVE_CONFIG.read_text(encoding="utf-8"))
    declared = config.count("reuseExistingServer:")
    refused = config.count("reuseExistingServer: false")

    # 🔒 `== 2` 로 못박지 않는다 — 서버가 하나 늘면 그건 갱신할 일이지 실패할 일이 아니다.
    #    지켜야 할 불변식은 **개수가 둘** 이 아니라 **선언된 것이 전부 false** 다.
    assert declared >= 2, f"webServer 선언을 찾지 못했다({declared}개) — 설정 형태가 바뀌었다"
    assert refused == declared, (
        f"webServer {declared}개 중 {refused}개만 reuseExistingServer: false 다 — "
        "하나라도 재사용하면 라이브 스위트가 fixture 를 검증하면서 통과할 수 있다"
    )


def test_the_tick_token_the_harness_sends_is_the_one_the_local_worker_accepts() -> None:
    """🔒 **두 상수가 갈리면 `/tick` 이 401 이다** (PLAN_70 D-56).

    웹 세션 토큰과 같은 모양의 함정이다. 값은 하네스가 `e2e/live/harness.ts` 에 두고, 로컬 worker
    가 `scripts/dev/run_local_dev_worker.py` 에 둔다. 한쪽만 바꾸면 아무 잡도 빨개지지 않고(스위트가
    CI 밖이다) 라이브 실행에서야 `runTick` 이 401 로 죽는다. 하네스 값은 **파일에서 직접** 읽는다.
    """
    worker = _load("run_local_dev_worker")
    declared = re.search(r"LIVE_TICK_TOKEN = '([^']+)'", _HARNESS_TS.read_text("utf-8"))
    assert declared, "harness.ts 에서 LIVE_TICK_TOKEN 을 찾지 못했다"
    assert declared.group(1) == worker.LOCAL_DEV_TICK_TOKEN, (
        f"하네스가 보내는 tick 토큰({declared.group(1)!r})과 로컬 worker 가 받는 토큰"
        f"({worker.LOCAL_DEV_TICK_TOKEN!r})이 다르다 - 라이브 스펙의 `/tick` 이 401 이 된다"
    )


def test_the_live_suite_starts_the_worker_that_the_spec_calls_tick_on() -> None:
    """🔴 **`/tick` 은 api 앱에 없다** - 라이브 스위트는 worker 도 띄우고 그 포트로 쏜다 (D-56).

    예전 `runTick` 은 api 포트로 쏘았고 404 였다. 응답의 성패를 판정에 쓰지 않는 스펙이라
    tick 이 한 번도 돌지 않은 채 뒤 단언만 빨개졌고, 그 증상은 원인(표면 오류)을 가리키지 않는다.
    여기서 고정하는 것은 세 가지다. (1) 설정이 worker 진입점을 띄운다 (2) 설정의 포트 변수와
    스펙이 부르는 포트가 같다 (3) 스펙이 보내는 토큰이 하네스 상수다.
    """
    config = _strip_ts_comments(_LIVE_CONFIG.read_text(encoding="utf-8"))
    assert "uv run python scripts/dev/run_local_dev_worker.py" in config, (
        "라이브 설정이 로컬 worker 를 띄우지 않는다 - `/tick` 을 받을 서버가 없다"
    )
    assert "LOCAL_DEV_WORKER_PORT: String(LIVE_WORKER_PORT)" in config, (
        "worker 가 하네스의 LIVE_WORKER_PORT 와 다른 포트에 뜬다 - 스펙이 부르는 포트에 서버가 없다"
    )
    raw_config = _LIVE_CONFIG.read_text(encoding="utf-8")
    assert re.search(r"url: `http://127\.0\.0\.1:\$\{LIVE_WORKER_PORT\}/healthz`", raw_config), (
        "worker 서버의 준비 확인 주소가 LIVE_WORKER_PORT 가 아니다"
    )
    # 🔒 api 와 worker 가 같은 DB 를 본다. 다르면 worker 가 claim 하는 run 이 스위트 것이 아니다.
    assert config.count("DATABASE_URL: DEV_DSN_APP") >= 2, (
        "worker 와 api 가 같은 DATABASE_URL(DEV_DSN_APP)을 받지 않는다"
    )

    spec = _REPO_ROOT.joinpath("e2e", "live", "tests", "08-schedule-and-payroll.spec.ts")
    body = re.search(r"async function runTick\(.*?\n\}\n", spec.read_text("utf-8"), flags=re.DOTALL)
    assert body, "08 스펙에서 runTick 을 찾지 못했다"
    call = body.group(0)
    assert "${LIVE_WORKER_PORT}/tick" in call, "runTick 이 worker 포트로 쏘지 않는다"
    assert "LIVE_API_PORT" not in call, "runTick 이 api 포트를 가리킨다 - 거기에는 /tick 이 없다"
    assert "LIVE_TICK_TOKEN" in call, "runTick 이 하네스의 tick 토큰을 보내지 않는다"

    harness = _HARNESS_TS.read_text("utf-8")
    ports = dict(re.findall(r"LIVE_(API|WORKER)_PORT = Number\([^?]+\?\? (\d+)\)", harness))
    assert set(ports) == {"API", "WORKER"}, f"하네스 포트 선언을 찾지 못했다: {ports}"
    assert ports["API"] != ports["WORKER"], "api 와 worker 의 기본 포트가 같다"


def test_the_mock_suite_does_not_depend_on_an_untracked_local_env_file() -> None:
    """🔴 **기본 스위트 결과가 기계 상태에 대한 진술이 돼 있었다** (실측 2026-08-20).

    `shouldServeFixture` 는 `STOREOS_API_URL` 이 있으면 fixture 를 끈다(Phase 3). 그런데
    `AGENTS.md` §C·§D 는 관통 스모크·로컬 실데이터 작업을 위해 **`web/.env.local` 에 그
    값을 넣으라고 지시한다.** 그 파일은 gitignore 대상이라 CI 에는 없다.

    결과: 레포 문서를 따른 개발자만 로컬에서 **65건 실패**를 보고, 그 실패는 제품 결함처럼
    생겼다(파일을 치우면 90 passed — A/B 로 확인). 즉 같은 커밋이 기계에 따라 초록도 되고
    빨강도 됐다.

    `playwright.config.ts` 의 `webServer.env` 가 그 값을 빈 문자열로 덮어 의존을 끊는다.
    🔒 이 한 줄이 사라지면 CI 는 여전히 초록이고 **로컬만** 깨진다 — CI 가 볼 수 없는
    사실이므로 여기서 붙잡는다.
    """
    config = _strip_ts_comments(_REPO_ROOT.joinpath("playwright.config.ts").read_text("utf-8"))
    assert "STOREOS_API_URL: ''" in config, (
        "playwright.config.ts 의 webServer 가 STOREOS_API_URL 을 무력화하지 않는다 — "
        "web/.env.local 이 있는 기계에서만 fixture 가 꺼져 스위트가 대량 실패한다"
    )


def _ts_type_keys(source: str, name: str) -> frozenset[str]:
    """`export type <name> = { ... }` 의 최상위 필드 이름."""

    match = re.search(rf"export type {name} = \{{(?P<body>.*?)\n\}};", source, re.DOTALL)
    assert match, f"{name} 타입을 harness.ts 에서 찾지 못했다 — 이름이 바뀌었나?"
    return frozenset(re.findall(r"^\s*(\w+)\??:", match.group("body"), re.M))


def _probe_return_keys() -> frozenset[str]:
    """`live_e2e_probe.probe()` 가 실제로 돌려주는 dict 키 — AST 로 읽는다."""

    import ast

    probe_path = _REPO_ROOT.joinpath("scripts", "e2e", "live_e2e_probe.py")
    tree = ast.parse(probe_path.read_text(encoding="utf-8"))
    function = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "probe"
    )
    returns = [node for node in ast.walk(function) if isinstance(node, ast.Return)]
    assert len(returns) == 1, f"probe() 에 return 이 {len(returns)}개다 — 추출 가정이 깨졌다"
    literal = returns[0].value
    assert isinstance(literal, ast.Dict), "probe() 가 dict 리터럴을 돌려주지 않는다"
    return frozenset(
        key.value
        for key in literal.keys
        if isinstance(key, ast.Constant) and isinstance(key.value, str)
    )


def test_the_probe_returns_exactly_the_keys_the_harness_type_declares() -> None:
    """🔴 **키가 갈리면 빨개지지 않고 단언이 공허해진다.**

    Python 이 키를 빼면 TS 는 `undefined` 를 받고, `probeMargin()` 은 전부 0 인 기본값으로
    떨어진다 — 그러면 *"이번 실행이 아무것도 남기지 않았다"* 와 *"프로브가 그 칸을 잃었다"*
    가 같은 모양이 된다. 그 둘을 구별하는 것이 이 센서의 일이다(PLAN_54 C2 Phase 7).
    """
    declared = _ts_type_keys(_HARNESS_TS.read_text(encoding="utf-8"), "LiveProbe")
    emitted = _probe_return_keys()

    assert emitted == declared, (
        "라이브 프로브의 JSON 키와 `LiveProbe` 타입이 어긋난다.\n"
        f"파이썬에만: {sorted(emitted - declared)}\n"
        f"타입에만: {sorted(declared - emitted)}"
    )


def test_the_margin_counts_type_matches_what_the_probe_counts() -> None:
    """마진 칸 이름도 같은 이유로 두 언어에 걸쳐 있다."""
    probe = _load("live_e2e_probe")
    counted = frozenset(label for label, _ in probe._MARGIN_COUNTS)
    declared = _ts_type_keys(_HARNESS_TS.read_text(encoding="utf-8"), "LiveMarginCounts")

    assert counted == declared, (
        "프로브가 세는 표와 `LiveMarginCounts` 가 어긋난다.\n"
        f"파이썬에만: {sorted(counted - declared)}\n"
        f"타입에만: {sorted(declared - counted)}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 공유 DB 보호 (PLAN_54 C4 Phase 2 — 실측으로 두 번 당한 뒤)
# ─────────────────────────────────────────────────────────────────────────────
def test_the_reset_refuses_to_run_on_a_database_that_holds_someone_elses_stores() -> None:
    """🔴 **같은 `storeos_dev` 를 다른 세션의 데모가 쓴다** (2026-08-22, 두 번 겪음).

    라이브 리셋은 `billing_subscriptions` 와 F05 관찰 근거를 **테넌트 단위로** 지운다.
    매장 단위로 좁힐 수가 없다 — 구독은 테넌트 것이고, 스위트 01 이 "미결제" 를 전제하기
    때문이다. 즉 두 스위트는 이 DB 를 **구조적으로 공유할 수 없다.**

    그래서 "조심하자" 가 아니라 **못 하게** 만든다. 나는 이 사실을 알고도 두 번 지웠다 —
    아는 것은 가드가 아니다.
    """
    reset = _load("reset_live_e2e")

    with pytest.raises(SystemExit) as refused:
        reset.guard_foreign_stores(11, allow=False)
    assert "11" in str(refused.value), "몇 건이 남의 것인지 말해 주지 않으면 판단할 수 없다"

    # 🔒 양성 대조 — 깨끗한 dev DB 에서는 통과해야 한다. 아니면 스위트가 영영 못 돈다.
    reset.guard_foreign_stores(0, allow=False)


def test_the_foreign_data_guard_can_be_overridden_only_explicitly() -> None:
    """⚠️ 막기만 하면 진짜로 리셋하려는 사람이 길을 잃는다.

    다만 **기본값은 거부**여야 한다 — 실수는 조용하고, 의도는 시끄러워야 한다.
    """
    reset = _load("reset_live_e2e")

    reset.guard_foreign_stores(11, allow=True)
    assert reset.FOREIGN_DATA_OVERRIDE_ENV in _RESET_SOURCE, (
        "override 를 읽는 env 이름이 스크립트에 없다 — 문서와 코드가 갈라졌다"
    )


def test_the_live_suite_and_the_demo_do_not_share_a_database() -> None:
    """🔴 **두 스위트는 같은 DB 를 쓸 수 없다** — 구조적으로 그렇다.

    라이브 리셋은 구독·F05 근거를 테넌트 단위로 지운다. 데모 시드는 같은 테넌트에 그
    데이터를 만든다. 그래서 둘을 같은 DB 에 두면 라이브 실행 한 번이 데모를 파괴한다.

    ⚠️ 이 검사는 **문구가 아니라 DSN 을 본다.** 주석으로 "섞지 말 것" 이라 적어 두는 것은
       두 번 파괴되는 동안 아무것도 막지 못했다.
    """

    live = _REPO_ROOT.joinpath("playwright.live.config.ts").read_text(encoding="utf-8")
    # 🔴 **DSN 정본이 옮겨 다닌다.** 2026-08-25 에 데모 DSN 이 설정 파일에서
    #    `e2e/demo/harness.ts` 로 내려갔다(리셋 setup 과 같은 값을 써야 해서). 그러자 이
    #    검사가 데모 쪽에서 **0개**를 뽑았다 — 위반이 없어진 것이 아니라 눈이 감긴 것이다
    #    (`[[refactor-blinds-the-sensor]]`). 바로 아래 양성 대조가 그것을 잡았다.
    # 🥇 그래서 **한 파일이 아니라 데모 하네스 전체**를 읽는다. 어디에 적히든 잡힌다.
    demo = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (
            _REPO_ROOT.joinpath("playwright.demo.config.ts"),
            _REPO_ROOT.joinpath("e2e", "demo", "harness.ts"),
        )
    )

    def databases(source: str) -> set[str]:
        return set(re.findall(r"postgresql://[^/]+/([A-Za-z0-9_]+)'", source))

    live_dbs, demo_dbs = databases(live), databases(demo)
    assert live_dbs and demo_dbs, "DSN 추출이 죽었다 — 아래 대조가 공허해진다"
    assert not (live_dbs & demo_dbs), (
        f"라이브와 데모가 같은 DB 를 쓴다: {sorted(live_dbs & demo_dbs)}. 라이브 리셋 한 번이 "
        f"데모의 구독·F05 근거를 지운다(실측 2026-08-22, 두 번)."
    )
    assert live_dbs == {"storeos_live"}, f"라이브 DSN 이 {sorted(live_dbs)} 로 바뀌었다"


def test_the_destructive_scripts_accept_exactly_the_named_local_databases() -> None:
    """🔒 허용 목록은 **정확한 이름 집합**이다.

    예전에는 `startswith("storeos_dev")` 였다 — `storeos_dev_backup` 같은 이름이 조용히
    통과한다. 그리고 pytest 공유 DB(`storeos`)는 어느 쪽으로도 통과하면 안 된다.
    """

    dev_api = _load("run_local_dev_api")
    assert dev_api.LOCAL_DEV_DATABASES == frozenset(
        {"storeos_dev", "storeos_live", "storeos_qa", "storeos_dev_plan68_e2e"}
    )

    reset = _load("reset_live_e2e")
    for refused in (
        "postgresql://x@h/storeos",
        "postgresql://x@h/storeos_dev_backup",
        "postgresql://x@h/storeos_dev_plan68_e2e_backup",
    ):
        with pytest.raises(SystemExit):
            reset.guard_dsn(refused)
    for accepted in (
        "postgresql://x@h/storeos_dev",
        "postgresql://x@h/storeos_live",
        "postgresql://x@h/storeos_qa",
        "postgresql://x@h/storeos_dev_plan68_e2e",
    ):
        reset.guard_dsn(accepted)


def test_every_declared_qa_project_owns_at_least_one_spec() -> None:
    """🔒 선언만 된 빈 project 는 **초록을 보고한다**.

    `playwright.qa.config.ts` 는 project 8종을 선언한다. spec 이 하나도 없는 project 를
    돌리면 Playwright 는 의존성(`setup`)만 실행하고 **exit 0 · "2 passed"** 를 낸다
    (실측 2026-08-24). 즉 `--project=frontend` 가 프론트 테스트 0건인 채로 통과처럼 보인다.

    그것을 "프론트 E2E 통과" 로 읽는 것은 자연스럽고, 아무도 막지 않는다. 그래서 여기서
    막는다 — project 를 선언하면 spec 을 갖거나, 이 목록에서 내려가야 한다.

    ⚠️ 이 센서는 QA 스위트 **밖**(상시 도는 pytest)에 둔다. 자기가 설명하는 잡 안에 두면
       그 잡이 안 돌 때 함께 침묵한다.
    """
    config = _REPO_ROOT.joinpath("playwright.qa.config.ts").read_text(encoding="utf-8")
    declared = set(re.findall(r"name: '([a-z0-9-]+)'", config))
    assert declared, "project 를 하나도 못 읽었다 — 정규식이 형태를 놓쳤다(양성 대조 실패)"

    # `setup` 은 픽스처 전용이고 `agent-live` 는 승인 없이는 목록에 나타나지도 않는다.
    exempt = {"setup", "agent-live"}
    qa_root = _REPO_ROOT.joinpath("e2e", "qa")

    populated = {path.parent.name for path in qa_root.rglob("*.spec.ts")}
    # project 이름과 디렉터리 이름이 1:1 이라는 규약에 기댄다. 어긋나면 아래가 알려 준다.
    empty = sorted(p for p in declared - exempt if p not in populated)

    assert not empty, (
        "spec 이 없는 project: "
        + ", ".join(empty)
        + " — 이 상태로 `--project=<이름>` 을 돌리면 0건 실행인데 exit 0 이다. "
        "spec 을 넣거나 config 에서 그 project 를 내려라."
    )


def test_the_runtime_route_pin_is_refreshed_by_every_local_reset() -> None:
    """🔴 **핀 갱신이 한 DB 에만 걸려 있었다.**

    `model_versions.version_bundle.executable_digest` 는 시드 시점의 트리 해시다.
    백엔드 소스를 한 줄 고치면 manifest 와 갈리고, 그러면 run 을 만드는 모든 제품 동작이
    막힌다. 갱신 코드는 `reset_live_e2e.py` 안에만 있어서 `storeos_live` 만 지켜졌고,
    데모·리허설이 쓰는 `storeos_dev` 는 무방비였다 — 리허설 R5 가
    *"집행 연결이 열리지 않았습니다 — 실행 연결 없음"* 으로 죽었다(실측 2026-08-25,
    라우트 5행 전부 어긋남). **화면 문구는 제품 결함처럼 생겼다.**

    🔒 계산은 **하나**가 소유한다(`run_local_dev_api.refresh_runtime_routes`).
       사본을 만들면 다음에 한쪽만 고쳐지고 둘 다 맞아 보인다.
    """
    scripts = _REPO_ROOT / "scripts"

    definitions = sorted(
        path.name
        for path in scripts.rglob("*.py")
        if "def refresh_runtime_routes(" in path.read_text(encoding="utf-8")
    )
    assert definitions == ["run_local_dev_api.py"], (
        f"핀 갱신 정의가 {definitions} 에 있다 — 사본이 생기면 한쪽만 고쳐진다"
    )

    for name in ("reset_live_e2e", "reset_demo_runs"):
        source = _script_path(name).read_text(encoding="utf-8")
        assert "refresh_runtime_routes(cur)" in source, (
            f"{name}.py 가 핀을 갱신하지 않는다 — 그 DB 는 소스를 한 줄만 고쳐도 "
            "run 생성이 통째로 막히고, 화면에는 제품 결함처럼 보인다"
        )


_AUTH_NEEDS_RESET = r"name: 'auth'.*?dependencies: \['reset'\]"


def test_both_demo_suites_reset_before_they_log_in() -> None:
    """🔴 **리허설이 리셋 없이 돌고 있었다.**

    데모 스위트는 `reset` 프로젝트가 `auth` 앞에 서는데 리허설 설정에는 그 줄이 없었다.
    두 스위트가 **같은 DB** 를 쓰므로 출발 상태를 만드는 자리도 같아야 한다.

    🥇 이름이 아니라 **의존 관계**를 본다. `reset` 을 선언만 하고 `auth` 가 그것에
       매달리지 않으면 Playwright 는 그 프로젝트를 **돌리지 않는다** — 선언은 있고
       실행은 없는 상태가 가장 조용하다.
    """
    for name in ("playwright.demo.config.ts", "playwright.rehearsal.config.ts"):
        stripped = _strip_ts_comments(_REPO_ROOT.joinpath(name).read_text(encoding="utf-8"))
        assert "name: 'reset'" in stripped, f"{name} 에 reset 프로젝트가 없다"
        assert re.search(_AUTH_NEEDS_RESET, stripped, re.S), (
            f"{name} 의 auth 가 reset 에 매달리지 않는다 — 선언만 있고 안 돈다"
        )


def test_the_capture_server_hides_the_next_dev_badge() -> None:
    """🔴 **Next 개발 인디케이터가 시연 캡처 30장 전부에 찍혀 있었다** (실측 2026-08-25).

    화면 좌하단에 검은 원 하나가 제품 아바타(`.pos-avatar`) 위에 겹쳐 앉는다. Next 가
    DOM 밖에 그리므로 `elementsFromPoint` 조차 그것을 보지 못한다 — 실제로 그 자리를
    찔러 봤고 돌아온 것은 `.pos-rail-foot` 이었다. **사람이 그림을 열어야만 보인다.**

    🔒 그래서 그림을 검사하는 대신 **배지를 끄는 설정**을 고정한다. 픽셀 센서를 만드는
       것보다 정직하다 — 검사할 수 있는 것은 사실이고, 사실은 *"시연 서버가 그것을
       껐는가"* 다.
    ⚠️ 짝이 둘이다. 설정이 env 를 넣어도 `next.config.ts` 가 그것을 읽지 않으면 아무
       일도 일어나지 않고, 그 침묵은 배지가 그대로 뜨는 것으로만 드러난다.
    """
    flag = "STOREOS_HIDE_DEV_INDICATOR"
    demo = _strip_ts_comments(
        (_REPO_ROOT.joinpath("playwright.demo.config.ts")).read_text(encoding="utf-8")
    )
    assert f"{flag}: '1'" in demo, (
        f"시연 설정이 {flag} 를 켜지 않는다 — 캡처에 Next 개발 배지가 남는다"
    )
    config = _strip_ts_comments(
        _REPO_ROOT.joinpath("web", "next.config.ts").read_text(encoding="utf-8")
    )
    assert flag in config and "devIndicators" in config, (
        f"`web/next.config.ts` 가 {flag} 를 읽지 않는다 — 설정만 켜고 아무 일도 안 일어난다"
    )


def test_the_reset_dependency_sensor_can_fail() -> None:
    """🔒 양성 대조 — 위 검사가 **없는 것도 통과**시키지 않는지 본다.

    ⚠️ 열거·정규식 센서는 대상 형태가 바뀌면 **0건을 찾고 조용히 통과**한다. 그래서
       "걸려야 하는 입력" 을 하나 들고 있는다.
    """
    assert not re.search(_AUTH_NEEDS_RESET, "projects: [{ name: 'auth' }]", re.S)
    assert re.search(
        _AUTH_NEEDS_RESET,
        "projects: [{ name: 'auth', testMatch: /x/, dependencies: ['reset'] }]",
        re.S,
    )


#: 데모 리셋이 반드시 부르는 것 — 각각 **리허설이 실제로 막혔던 자리**다.
_DEMO_RESET_DUTIES = (
    ("cancel_abandoned_runs", "버려진 run 이 남으면 다음 실행의 브리핑이 `자동 처리 중 1` 이 된다"),
    (
        "refresh_runtime_routes",
        "핀이 낡으면 run 생성이 통째로 막히고 화면 문구는 제품 결함처럼 보인다",
    ),
    ("purge_foreign_cases", "스위트가 만든 카드가 남으면 브리핑 3건이 밀려난다"),
    ("reset_margin_observations", "오늘 근거가 남으면 R1 이 `이미 기록이 있다` 로 죽는다"),
    ("reset_schedules", "주기는 주 단위로 유일해서 네 번 돌면 고를 주가 없어진다"),
    # 🔴 이 줄만 증상이 다르다 — 막히는 것이 아니라 **시연 화면에 남의 줄이 뜬다.**
    #    실측 2026-08-25: 수성점 마진표 12줄 중 5줄이 `리허설 적자메뉴` 였다.
    ("reset_rehearsal_menus", "R1 이 만든 적자 메뉴가 누적돼 시연 마진표에 그대로 뜬다"),
    # 🔴 같은 모양이 하나 더 있었다 (2026-08-25): 릴레이가 만드는 업무 지시 한 건이
    #    실행마다 쌓여, 캡처를 두 번 돌리자 같은 제목이 둘이 되어 죽었다.
    ("reset_relay_tasks", "릴레이 업무 지시가 누적돼 같은 제목이 두 줄이 된다"),
)


def test_the_demo_reset_clears_everything_the_suites_write() -> None:
    """🔴 **리허설을 두 번 돌릴 수 없었다.**

    처방이 *"DB 를 통째로 다시 만들어라"* (`docs/agents/e2e-control.md` §B)였다 — 시연 전날
    두 번 돌려 보는 것이 큰 일이 된다는 뜻이다. 막힌 자리는 넷이었고 **넷 다 제품 결함처럼
    생긴 증상**을 냈다(옵션 없음 · 이미 기록됨 · 실행 연결 없음 · 자동 처리 중 1).

    🔒 각 책임은 **한 임자**가 계산하고 리셋은 그것을 부른다. 사본을 만들면 다음에
       한쪽만 고쳐지고 둘 다 맞아 보인다.
    """
    source = _REPO_ROOT.joinpath("scripts", "e2e", "reset_demo_runs.py").read_text(encoding="utf-8")
    missing = [(fn, why) for fn, why in _DEMO_RESET_DUTIES if f"{fn}(" not in source]
    assert not missing, "데모 리셋이 안 하는 일: " + " · ".join(
        f"{fn} ({why})" for fn, why in missing
    )


def test_the_demo_reset_leaves_the_seeded_demo_data_alone() -> None:
    """🔒 리셋은 **스위트가 만든 것만** 걷는다.

    🔴 시연 시드가 만드는 것을 함께 지우면 화면이 비고, **빈 화면은 오류가 아니라
       정상처럼 보인다.** 케이스는 `source_ref` 접두사로 가르고(시드와 같은 함수),
       점검·업무 지시는 아예 건드리지 않는다(시드가 수성점 업무 4건을 만든다).

    🥇 이 검사는 이름을 세지 않고 **부재를 단언한다** — 나중에 누가 "정리를 더 하자" 며
       테넌트 단위 삭제를 늘리면 여기서 걸린다.
    """
    source = _REPO_ROOT.joinpath("scripts", "e2e", "reset_demo_runs.py").read_text(encoding="utf-8")
    code = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("#"))
    # 🔴 시연 시드는 이제 **살아 있는 에이전트 run 하나**도 만든다(PLAN_58 Phase 7).
    #    그것을 취소하면 검토함의 에이전트 요청이 사라져 시연에서 가장 중요한 한 줄이
    #    빈다 — 그리고 빈 검토함은 오류가 아니라 정상처럼 보인다.
    # 🥇 주석을 걷어낸 뒤 본다(설명은 대상 안에 산다 — [[grep-shaped-conclusions]]).
    assert "AND NOT (" in code and "run.status = 'waiting_approval'" in code, (
        "리셋이 승인 대기 run 을 살려 두지 않는다 — 시드가 만든 에이전트 요청이 "
        "매 실행마다 취소되고, 그 run 의 승인 행은 화면에 보이지 않는 고아가 된다"
    )
    for forbidden, why in (
        ("_reset_operations", "점검·업무 지시는 시드가 만든다 — 지우면 시연 화면이 빈다"),
        ("purge_seeded_cases", "시드 케이스 3건은 리셋이 지울 것이 아니다"),
        ("_reset_margin_evidence", "그것은 F05 카드까지 지운다 — 시연 마진 카드가 사라진다"),
    ):
        assert forbidden not in code, f"{forbidden} 를 부르면 안 된다: {why}"


def test_the_reset_keep_list_covers_every_task_the_seed_creates() -> None:
    """🔴 **리셋이 시드가 만든 자동배정 업무를 지웠다** (실측 2026-08-25).

    `reset_relay_tasks(keep_titles=SEED_TASK_TITLES)` 는 그 목록에 **없는** 업무를
    *"스위트가 만든 것"* 으로 보고 지운다. 그런데 새로 만든 자동배정 업무의 제목은
    함수 안 리터럴이라 그 목록에 들어가지 못했고, 데모 스위트를 돌릴 때마다 조용히
    사라졌다 — 화면에서는 `자동으로 배정된 업무` 구획이 통째로 없어지는데, **빈 구획은
    오류가 아니라 정상처럼 보인다**([[sync-list-cannot-count-itself]]).

    🥇 그래서 두 가지를 함께 못박는다:

    1. 목록이 자동배정 제목을 **담는다** (담지 않으면 지워진다).
    2. 그 제목이 소스에 **한 번만** 적혀 있다 — 함수 안에 다시 타이핑하면 1번이 참인
       채로 실제 행은 다른 제목이 되어, 검사가 통과하면서 데이터가 사라진다.
    """
    seed = _load("seed_franchise_demo")
    assert seed.AUTO_ASSIGNED_TASK_TITLE in seed.SEED_TASK_TITLES, (
        "자동배정 업무 제목이 `SEED_TASK_TITLES` 에 없다 — 데모 리셋이 매 실행 앞에서 "
        "그것을 지우고, 시연에서는 `자동으로 배정된 업무` 구획이 사라진다"
    )
    # 🔒 손으로 지시한 업무도 함께 남아야 한다 — 한쪽만 확인하면 나머지가 조용히 빠진다.
    for title in seed.SEED_MANUAL_TASK_TITLES:
        assert title in seed.SEED_TASK_TITLES, f"시드 업무 {title!r} 가 리셋 보존 목록에 없다"

    seed_path = _REPO_ROOT.joinpath("scripts", "seed", "seed_franchise_demo.py")
    source = seed_path.read_text(encoding="utf-8")
    literal = f'"{seed.AUTO_ASSIGNED_TASK_TITLE}"'
    assert source.count(literal) == 1, (
        f"자동배정 제목이 소스에 {source.count(literal)}번 적혀 있다 — 상수 하나만 두어라. "
        "두 곳이 되면 목록은 옛 제목을 지키고 실제 행은 새 제목이 되어 다시 지워진다"
    )

    reset_path = _REPO_ROOT.joinpath("scripts", "e2e", "reset_demo_runs.py")
    reset_source = reset_path.read_text(encoding="utf-8")
    assert "keep_titles=SEED_TASK_TITLES" in reset_source, (
        "리셋이 공유 목록이 아니라 자기 목록으로 업무를 남긴다 — 두 목록은 반드시 갈린다"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 시연 매장 id — 두 언어에 걸친 값 (PLAN_56 Phase 7)
# ─────────────────────────────────────────────────────────────────────────────
def test_the_demo_suite_targets_the_store_the_seed_actually_fills() -> None:
    """🔴 **직원·근무표·근태 시드는 매장 한 곳에만 붙는다.**

    다른 매장이 선택된 채로 허브를 열면 카드가 비는데, 그 빈 화면은 **결함처럼 보이지
    않는다** — *"오늘은 배정이 없나 보다"* 로 읽힌다. 그래서 spec 은 매 테스트에서 매장을
    고정하고, 그 값은 시드가 채운 매장과 **같아야** 한다.

    🔴 이 값은 이름에서 유도할 수 없다. 첫 매장만 기존 `DEV_STORE_ID` 를 재사용하므로
       `store_uuid("수성점")` 은 **다른 uuid** 다 — 시드의 `verify()` 가 실제로 그 오답으로
       세 줄이 빨개졌다(2026-08-25). 그래서 두 값을 **코드로** 맞춘다.

    🥇 이 검사는 Python 에 산다. vitest 는 `.py` 를 읽을 수 없다
       (`[[sensor-cannot-reach-across-the-boundary]]`).
    """
    seed = _load("seed_franchise_demo")
    declared = re.findall(
        r"^export const DEMO_STORE_ID = '([0-9a-f-]{36})';$",
        (_REPO_ROOT.joinpath("e2e", "demo", "harness.ts")).read_text(encoding="utf-8"),
        flags=re.MULTILINE,
    )

    assert len(declared) == 1, (
        "`e2e/demo/harness.ts` 에서 `DEMO_STORE_ID` 선언을 정확히 하나 찾지 못했다 — "
        f"{len(declared)}개. 이름이 바뀌었으면 이 센서도 함께 옮긴다."
    )
    assert declared[0] == seed.DEMO_STORE_ID, (
        f"데모 spec 은 {declared[0]} 를 보는데 시드는 {seed.DEMO_STORE_ID} 를 채운다 — "
        "허브·근무표 카드가 빈 채로 통과한다."
    )


def test_the_demo_reset_spares_what_the_seed_planted() -> None:
    """🔴 **리셋이 시연 근무표를 지우면 그 실패는 빈 보드로만 보인다** (PLAN_56 Phase 7).

    `clear_suite_writes` 옆에는 *"시연 시드는 근무표를 만들지 않는다(실측: `schedule_`
    0건)"* 라고 적혀 있었고, 그 사실 위에서 테넌트 전체를 지웠다. 시드가 주간 근무표를
    만들기 시작하면서 **그 문장이 거짓이 됐다** — 문장은 아무 소리도 내지 않는다.

    🥇 그래서 문장 대신 **호출 형태**를 고정한다: 데모 리셋은 보존 인자를 **둘 다** 넘겨야
    한다. 하나만 넘기면 근무표는 남고 근태는 지워지는데, 그 절반은 화면에서
    *"근태 예외 0건"* 이라는 **정상적인 문장**으로 나온다.

    ⚠️ 라이브 리셋은 반대다 — 그 DB(`storeos_live`)에는 시연 시드가 없어야 하고,
       있으면 `test_the_live_suite_and_the_demo_do_not_share_a_database` 가 먼저 잡는다.
    """
    source = _REPO_ROOT.joinpath("scripts", "e2e", "reset_demo_runs.py").read_text(encoding="utf-8")

    calls = re.findall(r"reset_schedules\((.*?)\)\n", source, flags=re.DOTALL)
    assert len(calls) == 1, f"데모 리셋의 `reset_schedules` 호출이 {len(calls)}개다"
    args = calls[0]
    for keyword, why in (
        ("keep_cycles", "시연 근무 주기·초안이 매 실행 앞에서 지워진다"),
        ("keep_staff", "시연 근태 5건이 지워져 허브 근태 카드가 0건이 된다"),
    ):
        assert keyword in args, f"데모 리셋이 `{keyword}` 를 안 넘긴다 — {why}"


def test_the_seed_and_the_reset_agree_on_how_seeded_cycles_are_recognised() -> None:
    """🔒 판별 접두사는 **한 곳**이 소유한다.

    시드가 붙이는 멱등키와 리셋이 찾는 접두사가 갈리면, 리셋은 아무것도 못 찾아
    **전부 지운다** — 0건과 못 찾은 것이 같은 모양이라 어떤 신호도 나지 않는다.
    """
    seed = _load("seed_franchise_demo")
    reset = _load("reset_demo_runs")
    assert reset.SEED_CYCLE_PREFIX == seed.SEED_CYCLE_PREFIX
    # 🥇 양성 대조 — 접두사가 시드의 실제 멱등키와 맞는가(상수만 같고 사용처가 다르면
    #    두 값은 일치하면서 아무것도 가리키지 않는다).
    seed_path = _REPO_ROOT.joinpath("scripts", "seed", "seed_franchise_demo.py")
    source = seed_path.read_text(encoding="utf-8")
    assert 'f"{SEED_CYCLE_PREFIX}' in source, "시드가 그 접두사로 멱등키를 만들지 않는다"


def test_the_demo_reset_closes_every_state_a_run_can_be_abandoned_in() -> None:
    """🔴 **버려진 실행의 목록을 손으로 적으면 조용히 빗나간다** (실측 2026-08-25).

    `reset_demo_runs` 는 *"아직 끝나지 않은 상태"* 를 상수 넷으로 적어 뒀는데,
    도메인과 대조해 보니 **`leased` 는 `RunStatus` 에 없는 값**이었고(그러니 그 항목은
    영원히 0건을 닫는다) 진짜 열린 상태 다섯(`context_loading`·`planning`·
    `dispatching`·`resuming`·`cancelling`)이 빠져 있었다.

    ## 왜 위험한가 — 증상이 원인을 안 닮는다

    하네스가 서버를 죽일 때 run 이 어느 상태에 있을지는 **타이밍이 정한다**. 이번엔
    `created` 라 리셋이 닫았지만, 한 tick 만 더 갔으면 `context_loading` 이고 그것은
    영원히 열린 채 남는다. 그 한 줄이 다음 시연의 브리핑에서
    *"자동 처리 중 1"* 이 되고, **15분이 지나면 브리핑 전체가 `source_freshness:
    stale`** 로 뒤집힌다 — 화면에는 *"오래된 자료"* 로만 보인다.

    🥇 그래서 목록을 **도메인에서 파생**한다. 새 `RunStatus` 가 생기면 이 단언이 아니라
       리셋이 자동으로 그것을 포함한다([[sync-list-cannot-count-itself]]).
    """
    from src.domain.value_objects.run_state import TERMINAL_STATES, RunStatus

    reset = _load("reset_demo_runs")
    expected = {status.value for status in RunStatus} - {status.value for status in TERMINAL_STATES}

    # 🥇 양성 대조 — 열린 상태가 하나도 없으면 아래 단언은 공허하다.
    assert expected, "도메인에 열린 상태가 하나도 없다 — 대조 대상이 비었다"
    assert set(reset._OPEN_STATUSES) == expected, (
        "리셋이 닫는 상태와 도메인의 비-terminal 이 어긋난다 — "
        f"빠진 것 {sorted(expected - set(reset._OPEN_STATUSES))} · "
        f"없는 상태 {sorted(set(reset._OPEN_STATUSES) - expected)}"
    )


def test_the_seed_notices_a_run_that_was_left_open() -> None:
    """🔒 시드는 스스로 `source_freshness: fresh` 를 약속한다 — 그러면 세야 한다.

    시드 마지막 줄이 *"→ `decision_items` 3 · `source_freshness` fresh"* 라고 적어
    두는데, **시드만 돌려서는 그 상태를 만들 수 없다.** 버려진 run 한 줄이 남아 있으면
    브리핑은 `stale` 이고 `자동 처리 중 1` 이다(실측 2026-08-25 — 그 문장을 실제로
    쳐 봐서 드러났다, [[red-gate-hides-defects]]).

    시드가 그 run 을 만들지는 않지만 **약속한 것은 시드**이므로, 어긋나면 시드가 말한다.

    ## ✅ 세는 방식이 둘로 갈렸다 (PLAN_58 Phase 6·7, 2026-08-26)

    이제 시드가 **자기 run 을 하나 만든다** — `exe01` 자율 run 이 점주 승인을 기다리며
    살아 있는 것이 정상이다. 그래서 *"미종료 실행 0"* 하나로는 셀 수 없게 됐고, 둘로
    갈랐다: **그 하나는 있어야** 하고, **그 밖에는 없어야** 한다.

    ⚠️ 개수만 세면 잔여 run 이 섞여도 1 이 되어 옛 문제가 그대로 돌아온다 — 그래서
       `capability` 로 가른다.
    """
    seed = _load("seed_franchise_demo")
    by_label = {check.label: check for check in seed.CHECKS}

    expected = {"에이전트 자율 run": 1, "그 밖의 미종료 실행": 0}
    missing = sorted(set(expected) - set(by_label))
    assert not missing, (
        f"시드가 {missing} 를 세지 않는다 — 그러면 마지막 줄의 `fresh` 약속이 검증되지 않는다. "
        "살아 있어야 하는 run 과 남아 있으면 안 되는 run 을 **따로** 세야 한다."
    )
    for label, count in expected.items():
        check = by_label[label]
        assert check.expected == count, f"{label} 의 기대값이 {check.expected} 다(기대 {count})"
        # 🥇 양성 대조 — 세는 대상이 실제로 `graph_runs` 인가(라벨만 맞고 딴 표를 세면 공허하다).
        assert "graph_runs" in check.sql, f"{label} Check 가 graph_runs 를 세지 않는다"

    # 🔒 **둘이 서로를 배제해야** 합계가 의미를 갖는다. 한쪽이 `capability` 로 가르지
    #    않으면 같은 run 이 양쪽에 세어지거나 어느 쪽에도 안 세어진다.
    for label in expected:
        assert "capability" in by_label[label].sql, (
            f"{label} 이 capability 로 가르지 않는다 — 두 검사가 겹치거나 빈다"
        )


# ---------------------------------------------------------------------------
# PLAN_60 P6.6 · 진단 R4 — B등급 sweep 이 **실재하는 문구**를 세는가
# ---------------------------------------------------------------------------

_SWEEP_SPEC = _REPO_ROOT.joinpath("e2e", "live", "tests", "13-screen-sweep.spec.ts")
_WEB_SOURCE_DIRS = ("app", "components", "lib")


def _sweep_absent_phrases() -> list[str]:
    """sweep 이 *"뜨면 안 된다"* 고 선언한 문구들."""
    source = _strip_ts_comments(_SWEEP_SPEC.read_text(encoding="utf-8"))
    phrases: list[str] = []
    for block in re.findall(r"absent:\s*\[([^\]]*)\]", source):
        phrases.extend(re.findall(r"'([^']+)'", block))
    phrases.extend(re.findall(r"GLOBAL_FAILURE\s*=\s*'([^']+)'", source))
    return phrases


def test_the_screen_sweep_watches_phrases_that_still_exist_in_the_product() -> None:
    """🔴 **문구가 바뀌면 sweep 은 실패하지 않고 조용해진다.**

    `toHaveCount(0)` 은 *"이 글자가 화면에 없다"* 를 말한다. 제품이 그 문구를 다른 말로
    바꾸면 단언은 **영원히 참**이 되고, 그 화면의 저하는 아무도 세지 않는다 — 실패가 아니라
    **검사 대상에서 조용히 빠지는 것**이다([[red-gate-hides-defects]] 의 정적인 사촌).

    ⚠️ 그리고 그 스위트는 CI 에서 안 돈다. 그러니 이 대조는 여기서 해야 한다.
    """
    phrases = _sweep_absent_phrases()
    assert len(phrases) >= 6, f"sweep 이 세는 저하 문구가 너무 적다: {phrases}"

    haystack = "\n".join(
        path.read_text(encoding="utf-8")
        for directory in _WEB_SOURCE_DIRS
        for path in sorted((_REPO_ROOT / "web" / directory).rglob("*.tsx"))
        if ".test." not in path.name
    )
    haystack += "\n".join(
        path.read_text(encoding="utf-8")
        for directory in _WEB_SOURCE_DIRS
        for path in sorted((_REPO_ROOT / "web" / directory).rglob("*.ts"))
        if ".test." not in path.name
    )

    missing = [phrase for phrase in phrases if phrase not in haystack]
    assert not missing, (
        f"sweep 이 제품에 없는 문구를 세고 있다 — 그 화면의 저하는 이제 검사되지 않는다: {missing}"
    )


def test_the_phrase_sensor_can_fail() -> None:
    """양성 대조 — 대조군이 **같은 haystack 조립**을 쓰는지까지 확인한다.

    🔒 판정 로직을 대조군이 복제하면 둘이 같이 틀려도 둘 다 초록이다.
    """
    haystack = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted((_REPO_ROOT / "web" / "app").rglob("*.tsx"))
    )
    assert "이 문구는 제품 어디에도 없습니다 (센서 양성 대조)" not in haystack


def test_no_e2e_spec_pins_a_docker_container_name() -> None:
    """🔴 컨테이너 **이름**을 박으면 스위트가 기계 상태에 대한 진술이 된다.

    ## 실측 2026-08-30 — `e2e:rehearsal`

    `relay.spec.ts` 가 `docker exec storeos-db psql …` 로 DB 를 되읽었다. 그런데 이
    기계에서 5433 을 서비스하는 것은 `storeos-test-pg` 였고 `storeos-db` 는 35시간 전에
    멈춘 **다른** 컨테이너였다. 결과는 `3 passed · 1 failed · 7 did not run` —
    뒤 7건은 *"통과 못 함"* 이 아니라 **실행된 적 없음**이다
    ([[red-gate-hides-defects]]).

    🥇 스위트가 신경 쓰는 것은 이름이 아니라 **5433 을 서비스하는 Postgres** 다. DSN
       상수들이 이미 포트로 적혀 있으므로, 그 포트를 단일 출처로 삼으면 컨테이너를
       어떻게 띄웠든(compose · 손으로 `docker run` · 이름 변경) 따라간다.

    🔒 그 조회는 `e2e/fixtures/db.ts` 하나가 소유한다. 이 센서는 **사본이 생기는 것**을
       막는다 — 두 곳이 각자 이름을 박으면 한쪽만 고쳐지고 둘 다 맞아 보인다
       ([[sync-list-cannot-count-itself]]).
    """
    owner = _REPO_ROOT.joinpath("e2e", "fixtures", "db.ts")
    assert owner.exists(), (
        "`e2e/fixtures/db.ts` 가 없다 — 컨테이너 조회의 단일 소유자가 사라졌다. "
        "이 센서가 지키려는 대상 자체가 없으므로 아래 단언은 공허하다."
    )

    offenders: list[str] = []
    for path in sorted((_REPO_ROOT / "e2e").rglob("*.ts")):
        if path == owner:
            continue
        text = path.read_text(encoding="utf-8")
        # 🔒 `docker exec <이름>` 형태만 본다 — 문서·주석의 언급까지 세면 센서가 프로즈를
        #    지키게 되고, 그러면 설명을 쓸 수 없다.
        if re.search(r"['\"]exec['\"]\s*,\s*['\"][A-Za-z0-9_.-]+['\"]", text):
            offenders.append(path.relative_to(_REPO_ROOT).as_posix())

    assert not offenders, (
        f"컨테이너 이름을 박은 spec: {offenders}.\n"
        "`e2e/fixtures/db.ts` 의 `dbContainer()`/`psql()` 을 써라 — 이름이 아니라 "
        "포트(5433)로 찾는다. 이름을 박으면 그 spec 은 **이 기계에 무엇이 떠 있는지**에 "
        "대한 진술이 되고, 어긋났을 때 뒤 테스트는 실행조차 되지 않는다."
    )


def test_the_container_name_sensor_can_fail() -> None:
    """양성 대조 — 위 정규식이 실제로 그 모양을 잡는가.

    대조가 없으면 정규식이 망가져도 *"위반 0건"* 으로 초록이다.
    """
    pattern = re.compile(r"['\"]exec['\"]\s*,\s*['\"][A-Za-z0-9_.-]+['\"]")
    assert pattern.search("['exec', 'storeos-db', 'psql']")
    assert pattern.search('["exec", "storeos-db"]')
    # 소유자가 쓰는 모양(변수)은 잡지 않는다.
    assert not pattern.search("['exec', dbContainer(), 'psql']")


def test_hq02_distribution_probe_matches_the_actual_persistence_contract() -> None:
    source = _HQ02_PROBE.read_text(encoding="utf-8")

    assert "from scripts.dev.run_local_dev_api import" in source
    assert "DEV_MANAGER_ACTOR_ID as MANAGER_ACTOR_ID" in source
    assert "DEV_STORE_ID as STORE_A_ID" in source
    assert "conninfo_to_dict" in source
    assert source.index("_validate_admin_dsn(ADMIN_DSN)") < source.index(
        "psycopg.connect(ADMIN_DSN"
    ), "HQ02 probe must reject non-local DSNs before opening a connection"
    assert "tpl.version = d.template_version" in source
    assert "tpl.template_version" not in source
    assert '"scope": "distribution_receipt"' in source
    assert 'row["scope"]' not in source and "row['scope']" not in source
    assert '"membershipId": str(row["membership_id"])' in source


def test_hq02_manager_browser_path_uses_a_real_store_manager_identity() -> None:
    helper = _HQ02_HELPER_TS.read_text(encoding="utf-8")
    spec = _HQ02_SPEC_TS.read_text(encoding="utf-8")

    assert "MANAGER_ACCESS_TOKEN" in helper
    assert "HQ02_MANAGER_ACTOR_ID" in helper
    assert "role: 'store_manager'" in helper
    assert "export async function newManagerPage" in helper
    assert "myManagerReceipt" in helper
    assert "expectedActor: { actorId: string; role: 'owner' | 'store_manager' | 'staff' }" in helper
    assert "/notifications/standards?distribution=" in spec
    assert "expectForeignStoreDenied(managerPage" in spec
    assert "expect(afterAck.receiptCount).toBe(2)" in spec
    assert "expect(storeATarget?.confirmationCount).toBe(2)" in spec
    assert "expect(storeATarget?.myManagerReceipt?.actorId).toBe(HQ02_MANAGER_ACTOR_ID)" in spec


def test_hq04_staff_b_helper_uses_the_distinct_fixed_product_principal() -> None:
    dev = _load("run_local_dev_api")
    helper = _strip_ts_comments((_REPO_ROOT / "e2e/hq/hq04-staff-b-helper.ts").read_text("utf-8"))
    actor = re.search(r"HQ04_STAFF_B_ACTOR_ID = '([^']+)'", helper)
    assert actor and actor.group(1) == dev.DEV_STAFF_B_ACTOR_ID
    assert "accessToken: STAFF_B_ACCESS_TOKEN" in helper
    assert "email: HQ04_STAFF_B_ACTOR_ID" in helper
    assert "HQ04_STAFF_B_STORE_ID = HQ02_STORE_B_ID" in helper
    assert "scripts/e2e/hq04_staff_b_probe.py" in helper
    probe = _load("hq04_staff_b_probe")
    assert probe.DEV_STAFF_B_STORE_ID == _load("hq02_distribution_probe").STORE_B_ID
    dockerfile = (_REPO_ROOT / "deploy/api/Dockerfile").read_text("utf-8")
    copied = [line.split()[1] for line in dockerfile.splitlines() if line.startswith("COPY ")]
    assert "scripts" not in copied
    assert "scripts/e2e" not in copied
    assert "scripts/e2e/hq04_staff_b_probe.py" not in copied
