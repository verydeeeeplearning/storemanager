"""외부 자원이 **없을 때의 동작**을 선언한다 (PLAN_60 P7 · §1 T2).

## T2 가 요구하는 것

> 외부 자원(MCP·샌드박스·kp-db·Langfuse)이 없을 때의 동작이 **선언돼 있다** —
> 조용한 fail-open 도, 전체 기동 실패도 아닌 **명시된 상태**.

무엇이 옳은지 이 파일이 정하지 않는다. **먼저 재고**(2026-08-29 실측) 그 결과를 계약으로
고정한다. 다음에 누군가 이 동작을 바꾸면 여기가 빨개지고, 그때 그것이 **의도인지**를
묻게 된다.

## 🔴 실측이 P1.2 의 미결 판정을 끝냈다

계획서는 이렇게 남겨 두었다:

> *"'서버 0개 = prod 기동 거부' 가 옳은가, 아니면 '0개 = 그 도구가 없는 것' 이 옳은가.
>   전자면 GCP 없이 T1 이 불가능하고, 후자면 U4 가 성립한다."*

측정한 답은 **거부**다 — `APP_ENV=prod requires MCP_ENABLED=true`.

🔒 그런데 **U4 는 그래도 성립한다.** 요구되는 것은 살아 있는 서비스가 아니라 **검수
산출물**(MCP 매니페스트 JSON·샌드박스 프로필·control endpoint origin)이기 때문이다.
GCP 없이 이 파일에서 만들어 통과시킬 수 있고, 실제로 그렇게 하고 있다. *"조립이
성립한다"* 와 *"동작한다"* 는 여전히 다른 문장이다([[wiring-exists-vs-wiring-runs]]).

## 왜 자식 프로세스 하나인가

env 는 프로세스 전역이라 케이스마다 바꿔야 한다. 프로세스를 케이스마다 나누면 앱
import 가 N 번이고, 그 비용이 CI 를 30분 한도로 밀어낸 전례가 있다
(`test_prod_assembly` 의 주석). 여기서는 **한 자식 안에서 `os.environ` 을 갈아 끼우며**
빌더만 부른다 — `create_app` 은 부르지 않으므로 가볍다.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from test.readiness.test_prod_assembly import _prod_env

pytestmark = [pytest.mark.readiness]

_PY = sys.executable

_CHILD = r"""
import io, os, sys, traceback
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
import json

CASES = json.loads(os.environ.pop("ABSENCE_CASES_JSON"))
BASE = dict(os.environ)


def builder(name):
    from src.infrastructure import composition

    return {
        "mcp": composition.build_secure_mcp_runtime_from_env,
        "sandbox": composition.build_remote_sandbox_from_env,
        "trace": composition.build_trace_exporter,
    }[name]


for case in CASES:
    os.environ.clear()
    os.environ.update(BASE)
    for key in case["remove"]:
        os.environ.pop(key, None)
    for key, value in case.get("set", {}).items():
        os.environ[key] = value
    print("### " + case["name"])
    try:
        result = builder(case["builder"])()
        print("RESULT=OK")
        print("VALUE=" + ("None" if result is None else type(result).__name__))
    except BaseException as exc:
        print("RESULT=FAIL")
        print("TYPE=" + type(exc).__name__)
        print("MSG=" + " ".join(str(exc).split())[:200])
"""

_CASES = [
    {
        "name": "mcp_disabled",
        "builder": "mcp",
        "remove": ["MCP_MANIFEST_JSON"],
        "set": {"MCP_ENABLED": "false"},
    },
    {"name": "mcp_enabled_but_no_manifest", "builder": "mcp", "remove": ["MCP_MANIFEST_JSON"]},
    {
        "name": "sandbox_disabled",
        "builder": "sandbox",
        "remove": ["SANDBOX_CONTROL_ENDPOINT"],
        "set": {"SANDBOX_ENABLED": "false"},
    },
    {
        "name": "sandbox_enabled_but_no_endpoint",
        "builder": "sandbox",
        "remove": ["SANDBOX_CONTROL_ENDPOINT"],
    },
    {
        "name": "trace_sink_unset",
        "builder": "trace",
        "remove": ["OTEL_EXPORTER_OTLP_ENDPOINT", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"],
    },
    # ── 🔒 **있을 때** — 대조군 (PLAN_60 P1.5 Exit 3) ─────────────────────────
    # 🔴 부재 테스트만 있으면 *"부재라서 죽었다"* 와 *"원래 죽는다"* 가 구별되지 않는다.
    #    같은 자식·같은 빌더로 **아무것도 빼지 않고** 불러 OK 를 확인한다. 이게 없으면
    #    빌더가 통째로 고장나도 위 네 케이스는 전부 초록이다.
    # ⚠️ 소스 뮤테이션 대신 이 방식을 쓴 이유: `composition.py` 는 다른 세션이 미커밋으로
    #    잡고 있어 건드리면 남의 작업을 깨뜨린다. 그리고 대조군은 **매번 돌지만**
    #    뮤테이션은 한 번 돌고 사라진다.
    {"name": "mcp_present", "builder": "mcp", "remove": []},
    {"name": "sandbox_present", "builder": "sandbox", "remove": []},
]


def _run_absence_cases() -> dict[str, dict[str, str]]:
    env = _prod_env()
    env["ABSENCE_CASES_JSON"] = json.dumps(_CASES)
    proc = subprocess.run(
        [_PY, "-c", _CHILD],
        cwd=None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=300,
    )
    results: dict[str, dict[str, str]] = {}
    current: dict[str, str] | None = None
    for line in (proc.stdout or "").splitlines():
        if line.startswith("### "):
            current = {}
            results[line[4:].strip()] = current
        elif current is not None and "=" in line and line.split("=", 1)[0].isupper():
            key, value = line.split("=", 1)
            current.setdefault(key, value)
    if not results:  # 자식이 아예 못 떴다 — 값을 지어내지 않는다
        crash = {"RESULT": "CRASH", "MSG": " ".join((proc.stderr or "").split())[-300:]}
        results = {case["name"]: crash for case in _CASES}
    return results


@pytest.fixture(scope="module")
def absence() -> dict[str, dict[str, str]]:
    """🔒 모듈당 한 번. 이 파일의 비용 전부가 여기 있다."""
    return _run_absence_cases()


def test_every_case_actually_ran(absence: dict[str, dict[str, str]]) -> None:
    """🔒 양성 대조 — 자식이 죽으면 아래 단언들이 **전부 공허**하다.

    `KeyError` 로 죽는 것이 아니라 여기서 먼저, 읽을 수 있는 문장으로 실패해야 한다.
    """
    missing = [case["name"] for case in _CASES if case["name"] not in absence]
    assert missing == [], f"탐침이 돌지 않은 케이스: {missing}"
    crashed = {name: row for name, row in absence.items() if row.get("RESULT") == "CRASH"}
    assert crashed == {}, f"자식 프로세스가 못 떴다: {crashed}"


@pytest.mark.parametrize(
    ("case", "expected_message"),
    [
        ("mcp_disabled", "requires MCP_ENABLED=true"),
        ("mcp_enabled_but_no_manifest", "requires MCP_MANIFEST_JSON"),
        ("sandbox_disabled", "requires SANDBOX_ENABLED=true"),
        ("sandbox_enabled_but_no_endpoint", "requires SANDBOX_CONTROL_ENDPOINT"),
    ],
)
def test_prod_refuses_to_assemble_without_the_reviewed_artifacts(
    absence: dict[str, dict[str, str]], case: str, expected_message: str
) -> None:
    """🔒 **거부가 선언된 동작이다.** 조용히 도구 없이 뜨지 않는다.

    ⚠️ 이것이 왜 중요한가: MCP·샌드박스가 없는데 프로세스가 뜨면, 에이전트는 도구를
    못 찾고 *"할 수 없습니다"* 라고 답한다. 그 화면은 **정상처럼 보인다** — 배포가
    반쯤 된 것과 기능이 없는 것이 구별되지 않는다.

    🔒 요구되는 것은 **검수 산출물**이지 살아 있는 서비스가 아니다. 그래서 이 테스트는
    GCP 없이 돈다 — U4(게이트 열리면 즉시 뜬다)가 성립하는 이유가 정확히 그것이다.
    """
    row = absence[case]
    # 🔒 실패가 **다음 할 일**을 말하게 한다 (T3 가 이 파일에 요구한 것).
    #    경보만 남기면 게이트가 열리는 날 *"이게 왜 빨갛지"* 만 알게 된다.
    _next = "\n".join(
        (
            "",
            "이 동작을 **의도적으로** 바꾼 것이라면 함께 할 일:",
            "  1. `composition.py` 의 prod 요구 조건이 왜 완화됐는지 근거를 남긴다",
            "  2. 도구가 없는 채로 뜨는 것이 제품에서 무엇으로 보이는지 적는다",
            "     (에이전트는 *'할 수 없습니다'* 라고 답하고, 그 화면은 정상처럼 보인다)",
            "  3. `test_gate_activation_map` 의 해당 게이트 설명을 갱신하라",
        )
    )
    assert row["RESULT"] == "FAIL", f"{case} 가 거부되지 않았다: {row}{_next}"
    assert row["TYPE"] == "RuntimeError", f"{case} 의 예외 종류가 바뀌었다: {row}{_next}"
    assert expected_message in row["MSG"], (
        f"{case} 의 거부 사유가 바뀌었다. 기대={expected_message!r} 실제={row['MSG']!r}{_next}"
    )


@pytest.mark.parametrize("case", ["mcp_present", "sandbox_present"])
def test_the_same_builder_succeeds_when_the_artifact_is_there(
    absence: dict[str, dict[str, str]], case: str
) -> None:
    """🔒 **양성 대조 — 부재가 원인임을 이것이 증명한다** (PLAN_60 P1.5 Exit 3).

    🔴 위 네 케이스는 *"빌더가 죽는다"* 를 본다. 그런데 빌더가 **무엇을 주든 죽는다면**
    그 넷은 전부 초록인 채로 아무것도 증명하지 않는다 — 부재 테스트의 고질적 실패 모양이다.

    같은 자식 프로세스·같은 빌더에 **아무것도 빼지 않고** 물어 OK 를 받는다. 그래야
    위쪽 `FAIL` 이 *"이것이 없어서"* 라고 말할 수 있다.

    ⚠️ 이것이 뮤테이션을 대신한다. 그리고 더 낫다 — 뮤테이션은 한 번 돌고 사라지지만
    대조군은 **매번 돈다**([[mutation-instrument-lies]] 도 있다).
    """
    row = absence[case]
    assert row.get("RESULT") == "OK", (
        f"{case}: 검수 산출물이 다 있는데도 빌더가 실패했다 — "
        f"{row.get('TYPE')}: {row.get('MSG', '')[:160]}\n"
        "🔴 그렇다면 위 부재 테스트들은 **아무것도 증명하지 않는다**(무엇을 줘도 죽는다).\n"
        "먼저 이 빌더가 정상 입력에 대해 서는지 고쳐라 — 부재 계약은 그 다음이다."
    )
    assert row.get("VALUE", "") not in ("", "None"), (
        f"{case}: 빌더가 성공했다면서 아무것도 돌려주지 않았다: {row}"
    )


def test_the_trace_sink_absence_is_not_an_assembly_failure(
    absence: dict[str, dict[str, str]],
) -> None:
    """🔒 트레이스 싱크는 **다르게 취급된다** — 없어도 조립은 성립한다.

    ⚠️ 그리고 그것이 fail-open 이 아니다. 조립은 되고 **readiness 가 따로 말한다**
    (`_trace_sink_configured()` → False, `test_trace_sink_destination` 이 고정).
    관측이 없다고 매장 운영을 멈추는 것은 균형이 맞지 않지만, 없는 것을 **있다고
    보고하는 것**은 롤아웃을 거짓 초록으로 통과시킨다 — 그래서 둘을 갈랐다.

    🔴 이 구별이 T2 의 핵심이다: *"조용한 fail-open 도, 전체 기동 실패도 아닌 명시된 상태."*
    """
    row = absence["trace_sink_unset"]
    assert row["RESULT"] == "OK", (
        f"싱크 미설정이 조립을 죽였다: {row} — "
        "관측이 없다고 매장 운영을 멈추는 것은 균형이 맞지 않는다. 정말 막아야 한다면 "
        "`test_gate_activation_map` 의 트레이스 싱크 게이트 설명을 함께 고쳐라."
    )
    assert row["VALUE"] == "OtelTraceExporter"


def test_the_readiness_probe_does_not_claim_an_unset_sink() -> None:
    """위 관용의 **대가를 누가 치르는지** 고정한다 — readiness 다.

    조립이 관대한 만큼 보고는 엄격해야 한다. 둘 다 관대하면 싱크 없이 배포가 통과한다.
    """
    import os

    from src.infrastructure.composition import _trace_sink_configured

    saved = os.environ.pop("OTEL_EXPORTER_OTLP_ENDPOINT", None)
    try:
        assert _trace_sink_configured() is False
    finally:
        if saved is not None:
            os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = saved
