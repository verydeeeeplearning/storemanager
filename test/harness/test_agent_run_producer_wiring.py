""" "자동 처리 중" 이 왜 항상 0 인지를 **코드가 말하게** 한다 (PLAN_54 C1 Phase 6).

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

## 그래서 다음 질문 — 그 JSON 은 누가 만드나 (PLAN_54 C3 Phase 5, 2026-08-22)

답은 `.github/workflows/backend-deploy.yml` 의 **jq 한 덩어리**였다. 즉 manifest 는
*로컬에서 만들 수 없는 물건*이었고, 그래서 "설정 하나면 흐른다" 는 결론이 개발 기계에서는
실행 불가능한 조언이었다. 조립을 스키마 정본과 같은 층
(`src/infrastructure/runtime/artifact_manifest.py`)으로 옮기고, 배포와 로컬이 **같은
함수**를 부르게 했다.

⚠️ **manifest 만으로도 부족했다** (실측). 생산자는 서고 나서 **첫 사용에 죽었다**:

     manifest ✓ → `model_versions` 라우트 ✗ → `tenant_policies` 예산 ✗
     → `allowed_tools` 에 레지스트리가 모르는 이름(`mcp_notify` 등) ✗

   세 층을 다 넘겨야 `graph_runs` 에 행이 생긴다. `scripts/seed/seed_local_dev.py` 가 그 셋을
   심고, `test/integration/test_product_workflow_gateway_pg.py` 의 마지막 테스트가
   **조립 지점을 그대로 불러** 0행 → 1행을 확인한다.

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
    assert "PostgresAgentRunFactory" in composition, "생산자 조립이 composition 에서 사라졌다"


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


def test_local_development_can_actually_turn_the_producer_on() -> None:
    """🔴 이것이 Phase 5 의 전부다 — **켤 방법이 있는가.**

    없으면 `/tick` 사슬은 로컬에서 영원히 검증 불가이고, "설정 하나면 흐른다" 는 진단은
    실행할 수 없는 조언이 된다.
    """
    script = (_ROOT / "scripts" / "dev" / "run_local_dev_api.py").read_text(encoding="utf-8")
    tree = ast.parse(script)
    builder = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "build_local_dev_app"
    )
    body = ast.get_source_segment(script, builder) or ""
    assert "enable_local_run_producer()" in body, (
        "로컬 개발 조립이 run 생산자를 켜지 않는다 — manifest 가 없으면 "
        "`build_product_workflow_gateway()` 는 조용히 None 이고 `graph_runs` 는 0행이다."
    )

    seed = (_ROOT / "scripts" / "seed" / "seed_local_dev.py").read_text(encoding="utf-8")
    for table in ("tenant_policies", "model_versions"):
        assert f"INSERT INTO {table}" in seed, (
            f"로컬 시드가 `{table}` 를 심지 않는다 — 생산자는 **서고 나서 첫 사용에 죽는다**. "
            f"조립 성공과 동작을 구별하지 못하면 원인을 manifest 쪽에서만 찾게 된다."
        )
    assert "local_runtime_artifacts()" in seed, (
        "시드가 아티팩트 목록을 따로 적기 시작했다 — manifest 와 라우트가 갈라지면 "
        "resolver 는 `VersionUnavailable` 로 떨어지고, 원인이 오타인데 증상은 '런타임 미가용'이다."
    )


def test_the_manifest_composer_is_the_only_place_that_builds_a_manifest() -> None:
    """🔒 조립을 옮긴 이유는 **어휘를 하나로 만드는 것**이었다.

    옮기고 나서 옛 자리를 남기면 어휘가 오히려 셋이 된다(jq · Python · 로컬).
    그래서 여기서 호출자를 열거한다 — 늘어나면 그것이 세 번째 어휘인지 확인해야 한다.
    """
    module = "src.infrastructure.runtime.artifact_manifest"
    callers = set()
    for path in (*_SRC.rglob("*.py"), *(_ROOT / "scripts").rglob("*.py")):
        if module.replace(".", "/") in path.as_posix() or path.name == "artifact_manifest.py":
            continue
        if module in path.read_text(encoding="utf-8"):
            callers.add(path.relative_to(_ROOT).as_posix())
    workflow = (_ROOT / ".github" / "workflows" / "backend-deploy.yml").read_text(encoding="utf-8")
    if f"python -m {module}" in workflow:
        callers.add(".github/workflows/backend-deploy.yml")

    # ⚠️ `seed_local_dev.py` 는 여기 없다 — 그것은 조립이 아니라 **같은 아티팩트 목록**을
    #    `run_local_dev_api.local_runtime_artifacts()` 에서 받아 DB 라우트를 심는다.
    #    (열거를 짐작으로 적었다가 이 단언에 걸렸다 — 열거는 도구가 대답하게 한다.)
    assert callers == {
        ".github/workflows/backend-deploy.yml",
        "scripts/dev/run_local_dev_api.py",
    }, (
        f"manifest 조립 호출자가 {sorted(callers)} 로 바뀌었다. 배포와 로컬이 같은 함수를 "
        f"부르는 것이 이 Phase 의 요점이므로, 새 호출자가 생겼으면 그것이 **네 번째 어휘**가 "
        f"아닌지 확인하라."
    )

    # 🔒 양성 대조 — 열거가 공허하지 않다(0건이면 위 단언은 아무것도 재지 않는다).
    assert f"python -m {module}" in workflow


def test_the_old_jq_composition_is_gone_not_merely_unused() -> None:
    """⚠️ 옮김이 **덮어쓰기**여야 한다.

    jq 판이 남아 있으면 배포는 여전히 그것을 쓰고, Python 판은 로컬 전용 사본이 된다 —
    두 벌이 되는 것을 막으려던 변경이 정확히 두 벌을 만든다.
    """
    workflow = (_ROOT / ".github" / "workflows" / "backend-deploy.yml").read_text(encoding="utf-8")
    for fragment in (
        "{schema_version:2,deployment_id:$deployment_id,artifacts:$artifacts}",
        "map(. + {executable_digest:$executable_digest})",
    ):
        assert fragment not in workflow, (
            f"jq 조립 조각이 되살아났다: {fragment!r} — 어휘가 다시 둘이다."
        )
