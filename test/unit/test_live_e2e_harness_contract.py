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
_SESSION_ROUTE = _REPO_ROOT / "web" / "app" / "api" / "test" / "session" / "route.ts"
_HARNESS_TS = _REPO_ROOT / "e2e" / "live" / "harness.ts"
_RESET_SETUP_TS = _REPO_ROOT / "e2e" / "live" / "fixtures" / "reset.setup.ts"
_LIVE_CONFIG = _REPO_ROOT / "playwright.live.config.ts"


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


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, _REPO_ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_RESET_SOURCE = (_REPO_ROOT / "scripts" / "reset_live_e2e.py").read_text(encoding="utf-8")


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
        re.findall(r"const (DEFAULT_ACCESS_TOKEN|INVITEE_ACCESS_TOKEN) = '([^']+)'", source)
    )
    assert set(issued) == {"DEFAULT_ACCESS_TOKEN", "INVITEE_ACCESS_TOKEN"}, (
        f"{_SESSION_ROUTE.name} 에서 발급 토큰 상수를 {sorted(issued)} 만 찾았다 — "
        "세션 발급 형태가 바뀌었다면 이 센서도 함께 갱신하라"
    )
    assert issued["DEFAULT_ACCESS_TOKEN"] == dev_api.DEV_BEARER_TOKEN, (
        f"웹이 발급하는 점주 토큰({issued['DEFAULT_ACCESS_TOKEN']!r})과 로컬 dev API 가 받는 "
        f"토큰({dev_api.DEV_BEARER_TOKEN!r})이 다르다 — 라이브 E2E 는 전부 401 이 된다"
    )
    # ⚠️ **사본이 셋이다.** spec 이 세션을 심을 때 쓰는 하네스 상수까지 같아야 한다 —
    #    셋 중 둘만 맞으면 수락 단계에서만 401 이 나고, 그 실패는 제품 결함처럼 보인다.
    harness = (_REPO_ROOT / "e2e" / "live" / "harness.ts").read_text(encoding="utf-8")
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
        assert (_REPO_ROOT / path).is_file(), f"하네스가 부르는 {path} 가 없다"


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
    config = _strip_ts_comments((_REPO_ROOT / "playwright.config.ts").read_text("utf-8"))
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

    tree = ast.parse((_REPO_ROOT / "scripts" / "live_e2e_probe.py").read_text(encoding="utf-8"))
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

    live = (_REPO_ROOT / "playwright.live.config.ts").read_text(encoding="utf-8")
    demo = (_REPO_ROOT / "playwright.demo.config.ts").read_text(encoding="utf-8")

    def databases(source: str) -> set[str]:
        return set(re.findall(r"postgresql://[^/]+/([A-Za-z0-9_]+)'", source))

    live_dbs, demo_dbs = databases(live), databases(demo)
    assert live_dbs and demo_dbs, "DSN 추출이 죽었다 — 아래 대조가 공허해진다"
    assert not (live_dbs & demo_dbs), (
        f"라이브와 데모가 같은 DB 를 쓴다: {sorted(live_dbs & demo_dbs)}. 라이브 리셋 한 번이 "
        f"데모의 구독·F05 근거를 지운다(실측 2026-08-22, 두 번)."
    )
    assert live_dbs == {"storeos_live"}, f"라이브 DSN 이 {sorted(live_dbs)} 로 바뀌었다"


def test_the_destructive_scripts_accept_exactly_the_two_local_databases() -> None:
    """🔒 허용 목록은 **정확한 이름 집합**이다.

    예전에는 `startswith("storeos_dev")` 였다 — `storeos_dev_backup` 같은 이름이 조용히
    통과한다. 그리고 pytest 공유 DB(`storeos`)는 어느 쪽으로도 통과하면 안 된다.
    """

    dev_api = _load("run_local_dev_api")
    assert dev_api.LOCAL_DEV_DATABASES == frozenset(
        {"storeos_dev", "storeos_live", "storeos_qa"}
    )

    reset = _load("reset_live_e2e")
    for refused in ("postgresql://x@h/storeos", "postgresql://x@h/storeos_dev_backup"):
        with pytest.raises(SystemExit):
            reset.guard_dsn(refused)
    for accepted in (
        "postgresql://x@h/storeos_dev",
        "postgresql://x@h/storeos_live",
        "postgresql://x@h/storeos_qa",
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
    config = (_REPO_ROOT / "playwright.qa.config.ts").read_text(encoding="utf-8")
    declared = set(re.findall(r"name: '([a-z0-9-]+)'", config))
    assert declared, "project 를 하나도 못 읽었다 — 정규식이 형태를 놓쳤다(양성 대조 실패)"

    # `setup` 은 픽스처 전용이고 `agent-live` 는 승인 없이는 목록에 나타나지도 않는다.
    exempt = {"setup", "agent-live"}
    qa_root = _REPO_ROOT / "e2e" / "qa"

    populated = {
        path.parent.name
        for path in qa_root.rglob("*.spec.ts")
    }
    # project 이름과 디렉터리 이름이 1:1 이라는 규약에 기댄다. 어긋나면 아래가 알려 준다.
    empty = sorted(p for p in declared - exempt if p not in populated)

    assert not empty, (
        "spec 이 없는 project: "
        + ", ".join(empty)
        + " — 이 상태로 `--project=<이름>` 을 돌리면 0건 실행인데 exit 0 이다. "
        "spec 을 넣거나 config 에서 그 project 를 내려라."
    )
