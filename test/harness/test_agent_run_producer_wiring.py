""""자동 처리 중" 이 왜 항상 0 인지를 **코드가 말하게** 한다 (PLAN_54 C1 Phase 6).

🔴 브리핑 헤더에 `자동 처리 중 0` 이 뜨고 그 아래 "지금 처리 중인 일은 없습니다." 가
   붙는다. 이 문장은 *"에이전트가 보고 할 일이 없었다"* 로 읽히는데, 실제로는
   **에이전트가 한 번도 돌지 않았다** — 실 DB `graph_runs` 0행.

⚠️ **진단서(2026-08-21)는 이 원인을 *"`graph_runs` 를 만드는 production 경로가 없다"* 로
   적었다. 그것은 틀렸다.** 실측(2026-08-21, 이 파일 작성 시점):

     · `PostgresAgentRunFactory` 가 `INSERT INTO graph_runs` 를 한다(`run_factory.py`).
     · `build_product_workflow_gateway()` 가 그것을 조립하고,
       `main.py` 가 `schedule_service` 에 주입한다 — **배선은 서 있다.**
     · 그런데 그 빌더는 세 가지 전제 중 하나라도 없으면 **조용히 `None` 을 돌려준다**
       (dev 에서는 raise 하지 않는다).

   `.env` 를 얹고 실제로 불러 본 결과 막고 있는 것은 **하나**였다:

     DSN ✓ · RUNTIME_CANARY_SALT_VERSION ✓ · **artifact manifest ✗**
     (`RUNTIME_ARTIFACT_MANIFEST_JSON` + `SERVICE_VERSION` 미설정)

🔒 **이 차이가 중요하다.** "경로가 없다" 면 M4 는 생산자를 새로 만들어야 하고,
   "env 로 fail-closed" 면 **설정 하나**면 큐가 흐르기 시작한다. 두 판단은 dev-day 가
   자릿수로 다르다.

🔒 **공백을 센서로 등재한다.** 이 사실을 문서에 적으면 잊힌다. 여기 단언으로 두면
   누군가 생산자를 옮기거나 전제를 바꾸는 순간 빨개지고, 그때 이 설명을 갱신하는 것이
   그 작업의 일부가 된다. 이 레포의 *"빨간 게이트가 결함을 가린다"* 와 짝이다 —
   막고 있는 것이 무엇인지가 아니라 **그것이 없어져도 막히나**를 물어야 한다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
_COMPOSITION = _SRC / "infrastructure" / "composition.py"
_MAIN = _SRC / "infrastructure" / "api" / "main.py"

# 🔒 `graph_runs` 에 행을 만드는 **모든** 자리. 늘어나면 어느 것이 production 경로인지
#    다시 판단해야 한다 — 그때 이 문서가 낡는다.
_EXPECTED_INSERT_SITES = {
    "src/infrastructure/kernel/run_state_store.py",
    "src/infrastructure/runtime/run_factory.py",
}

# 생산자를 막는 env 전제. 하나라도 없으면 `build_product_workflow_gateway()` 는 None 이다.
_PRODUCER_PRECONDITIONS = (
    "RUNTIME_CANARY_SALT_VERSION",
    "RUNTIME_ARTIFACT_MANIFEST_JSON",
    "SERVICE_VERSION",
)


def _insert_sites() -> set[str]:
    found: set[str] = set()
    for path in _SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "INSERT INTO graph_runs" in text:
            found.add(path.relative_to(_ROOT).as_posix())
    return found


def test_the_only_graph_run_writers_are_the_two_we_know_about() -> None:
    """🔒 열거가 넓어지면 "유일한 생산자" 라는 주석이 조용히 거짓이 된다."""
    sites = _insert_sites()
    assert sites == _EXPECTED_INSERT_SITES, (
        f"`INSERT INTO graph_runs` 자리가 {sorted(sites)} 로 바뀌었다. 등재된 것은 "
        f"{sorted(_EXPECTED_INSERT_SITES)} — 새 생산자가 생겼다면 "
        f"`main.py` 의 '유일한 production 생산자' 주석과 이 파일의 설명을 함께 갱신하라."
    )


def test_the_producer_is_actually_wired_into_the_app() -> None:
    """🔴 진단서의 *"production 경로가 없다"* 를 정정하는 단언이다.

    배선은 서 있다 — 없는 것은 배선이 아니라 **설정**이다.
    """
    main = _MAIN.read_text(encoding="utf-8")
    assert "build_product_workflow_gateway(" in main, (
        "`main.py` 가 더 이상 run 생산자를 주입하지 않는다 — `/tick` 이 claim 할 run 이 "
        "하나도 생기지 않고, 큐가 빈 것은 '할 일이 없다' 와 구별되지 않는다."
    )

    composition = _COMPOSITION.read_text(encoding="utf-8")
    assert "PostgresAgentRunFactory" in composition, (
        "생산자 조립이 composition 에서 사라졌다"
    )


def test_the_producer_fails_closed_on_configuration_not_on_code() -> None:
    """🔒 세 전제를 **이름으로** 못박는다.

    `graph_runs` 가 0행인 이유를 물었을 때 답이 되는 것이 이 목록이다. 전제가 바뀌면
    빨개지고, 그때 "무엇을 채우면 흐르기 시작하나" 를 다시 적게 된다.
    """
    tree = ast.parse(_COMPOSITION.read_text(encoding="utf-8"))
    builder = next(
        (
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "build_product_workflow_gateway"
        ),
        None,
    )
    assert builder is not None, "`build_product_workflow_gateway` 가 없다"

    body = ast.get_source_segment(_COMPOSITION.read_text(encoding="utf-8"), builder) or ""
    assert body.count("return None") == 3, (
        f"조용히 None 을 돌려주는 자리가 3곳(DSN·salt·artifact)이 아니라 "
        f"{body.count('return None')}곳이다. 전제가 늘거나 줄었으면 이 파일의 설명과 "
        f"`_PRODUCER_PRECONDITIONS` 를 함께 갱신하라."
    )

    # 🔒 세 이름 중 salt 는 이 빌더가 직접 읽고, 나머지 둘은 artifact resolver 가 읽는다.
    #    양쪽을 합쳐 대조한다 — 한쪽만 보면 "전제가 둘" 로 잘못 적힌다.
    resolver_source = re.search(
        r"def build_runtime_artifact_resolver[\s\S]*?\n(?=def )",
        _COMPOSITION.read_text(encoding="utf-8"),
    )
    assert resolver_source, "artifact resolver 빌더를 찾지 못했다"
    combined = body + resolver_source.group(0)
    for key in _PRODUCER_PRECONDITIONS:
        assert key in combined, (
            f"`{key}` 가 더 이상 생산자 전제가 아니다 — `graph_runs` 가 왜 비는지에 대한 "
            f"이 파일의 설명이 낡았다."
        )


def test_the_briefing_does_not_claim_the_agent_looked_and_found_nothing() -> None:
    """⚠️ 화면 쪽 잔여를 등재한다.

    실행 층이 꺼져 있다는 사실을 **브리핑 계약이 실어 보내지 않는다** — 웹은 조립 상태를
    볼 수 없으므로 "0건" 과 "아직 안 켰다" 를 구별할 방법이 지금은 없다. 그래서 화면은
    최소한 *"에이전트가 확인했다"* 고 주장하지 않는 문구를 쓴다.

    🔒 계약에 신호가 생기면(예: `connection_warnings` 에 런타임 항목) 이 검사를 지우고
       화면이 그 신호를 읽게 하는 것이 M4 의 일이다.
    """
    manager = (_SRC / "infrastructure" / "api" / "manager.py").read_text(encoding="utf-8")
    warnings = set(re.findall(r'warnings\.append\("([a-z_]+)"\)', manager))
    assert warnings == {
        "unknown_capability_approval_hidden",
        "approval_missing_frozen_expiry_or_preview",
        "unknown_capability_run_hidden",
    }, (
        f"`connection_warnings` 어휘가 {sorted(warnings)} 로 바뀌었다. 런타임 비가동 신호가 "
        f"생겼다면 브리핑 화면이 '자동 처리 중 0' 을 그 신호로 설명하게 하라 — 지금 그 0 은 "
        f"'에이전트가 보고 없었다' 로 읽힌다."
    )

    board = (_ROOT / "web" / "components" / "BriefingBoard.tsx").read_text(encoding="utf-8")
    assert "지금 처리 중인 일은 없습니다." in board, (
        "빈 상태 문구가 바뀌었다 — *에이전트가 확인했다*고 주장하는 문장이 되지 않았는지 "
        "확인하라. 실행 층은 아직 켜지지 않았다."
    )
