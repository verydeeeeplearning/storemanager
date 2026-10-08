"""LangChain 생태계 계약 센서 — 우리가 기대는 API가 **설치본에 실재하는가**.

규약 정본: `AGENTS.md` "항상 적용되는 규약"(요약) + `docs/agents/langchain-ecosystem.md`(근거).

**왜 필요한가.** 이 레포는 LangChain 생태계 위에 서 있다. 그런데 그 생태계는 빠르게
움직이고, 모델 weight의 지식은 낡는다. 2026-08-15 조사에서 실제로 겪은 두 가지:

1. `pyproject.toml`은 `deepagents==0.7.5`인데 맨 `python`으로 확인하니 `0.6.11`이 나왔다.
   다른 인터프리터였다. **`uv run`으로 확인하지 않으면 조사 결론이 통째로 틀린다.**
2. `create_agent`의 구조화 출력은 모델 `profile`을 보고 `ProviderStrategy`/`ToolStrategy`를
   고른다(langchain 1.3.15 `agents/factory.py`). `ToolStrategy`는 **도구 호출로** 스키마를
   받는다 — 응답에 `tool_calls`가 없으면 루프가 수렴하지 않는다(PLAN_46 F-12 재현).

두 번째가 핵심이다. 프레임워크의 계약을 **우리가 만족시켜야** 하는데, 그 계약이 어디에
적혀 있는지는 설치본에만 있다. 그래서 문서가 아니라 **설치본을 만져서** 고정한다.

**무엇을 강제하는가.**
- 선언(`pyproject.toml`)과 설치본이 어긋나지 않는다
- 우리가 의존하는 심볼·인자가 실재한다 (버전 이동 시 여기서 먼저 빨개진다)
- 아직 만족시키지 못한 계약은 **소유자와 함께 등록**돼 있다 (`_KNOWN_GAPS`)

`_KNOWN_GAPS`는 도달성 센서의 의도 목록과 같은 사상이다 — 공백을 숨기지 않고 대장에
올린다. 공백이 메워지면 이 센서가 **빨개져서** 항목 삭제를 강제한다(진척의 기록).

실행: pytest test/harness/test_langchain_ecosystem.py
"""

from __future__ import annotations

import importlib
import importlib.metadata as metadata
import inspect
import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PYPROJECT = _REPO_ROOT / "pyproject.toml"

_ECOSYSTEM = (
    "langchain",
    "langchain-core",
    "langchain-deepseek",
    "langchain-mcp-adapters",
    "langchain-tavily",
    "langgraph",
    "langgraph-checkpoint-postgres",
    "deepagents",
)
"""이 레포가 **직접** 의존하는 생태계 배포본. 전이 의존은 대상이 아니다."""


def _declared() -> dict[str, Requirement]:
    data = tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))
    out: dict[str, Requirement] = {}
    for raw in data["project"]["dependencies"]:
        req = Requirement(raw)
        out[req.name.lower()] = req
    return out


# ---------------------------------------------------------------------------
# 1. 선언과 설치본
# ---------------------------------------------------------------------------


def test_every_ecosystem_package_is_declared_with_a_bound() -> None:
    """생태계 의존은 **하한 없이** 들어오지 않는다 — 이동이 조용히 일어나면 안 된다."""
    declared = _declared()

    missing = [name for name in _ECOSYSTEM if name not in declared]
    assert not missing, (
        f"생태계 의존이 pyproject에 선언되지 않았다: {missing}. "
        "직접 import하는 배포본은 하한과 함께 선언한다"
        '(AGENTS.md "항상 적용되는 규약")'
    )

    unbounded = [name for name in _ECOSYSTEM if not declared[name].specifier]
    assert not unbounded, f"버전 제약이 없는 생태계 의존: {unbounded}"


def test_the_installed_version_satisfies_the_declaration() -> None:
    """⚠️ 선언 ≠ 설치본이면 조사·구현 결론이 통째로 틀린다 (2026-08-15 실측).

    **이 테스트가 무엇을 잡고 무엇을 못 잡는지** (뮤테이션 실측, 2026-08-15):

    - ❌ `uv run pytest`에서는 선언을 흔들어도 **잡지 못한다**. `uv run`이 실행 전에
      환경을 선언에 맞춰 **재동기화**하기 때문이다(뮤테이션 MB: pyproject를 `0.7.4`로
      바꿨더니 uv가 그 버전을 설치하고 통과시켰다 — `Uninstalled 1 / Installed 1`).
      즉 `uv run` 아래에서 이 단언은 uv가 이미 보장하는 성질이다.
    - ✅ **`uv run`을 거치지 않은 실행**에서는 잡는다. 활성화된 stale venv에서
      맨 `pytest`를 돌리는 경우가 그것이고, 실제로 그 경로에서 `deepagents 0.6.11`을
      보고 "버전 드리프트다"라고 잘못 결론 낸 사고가 있었다.

    그래서 이 테스트의 값은 "드리프트 탐지"가 아니라 **"우리가 보고 있는 것이 선언된
    환경임을 실행 시점에 확인"** 이다. 과장하지 않고 그대로 적어 둔다.

    `pyproject` ↔ `uv.lock` 동기화는 별개의 게이트다 — CI `Lock check` 단계가 소유한다.
    """
    declared = _declared()
    drift: list[str] = []

    for name in _ECOSYSTEM:
        installed = metadata.version(name)
        if not declared[name].specifier.contains(installed, prereleases=True):
            drift.append(f"{name}: 선언 {declared[name].specifier} · 설치 {installed}")

    assert not drift, "선언과 설치본이 어긋난다:\n  " + "\n  ".join(drift)


# ---------------------------------------------------------------------------
# 2. 우리가 기대는 API가 실재하는가
# ---------------------------------------------------------------------------

_REQUIRED_SYMBOLS = {
    # 구조화 출력의 정본. 파서를 손으로 짜지 않는 근거가 여기 있다.
    "langchain.agents.structured_output": (
        "ToolStrategy",
        "ProviderStrategy",
        "AutoStrategy",
        "OutputToolBinding",
        "ProviderStrategyBinding",
        "StructuredOutputValidationError",
    ),
    "langchain.agents": ("create_agent",),
    "langchain.agents.middleware": ("AgentMiddleware", "HumanInTheLoopMiddleware"),
    # general-purpose 하위 에이전트를 끄는 하네스 프로필 API. 설치본 docstring 이 beta 라고
    # 표시하므로 버전이 움직이면 조립 직후 검사보다 먼저 여기서 빨개져야 한다.
    # `deep_agent_assembly.py` 가 이 셋과 아래 `deepagents._models` 의 두 함수에 기댄다.
    "deepagents": (
        "create_deep_agent",
        "SubAgent",
        "HarnessProfile",
        "GeneralPurposeSubagentProfile",
        "register_harness_profile",
    ),
    "deepagents._models": ("get_model_provider", "get_model_identifier"),
    # 하위 에이전트 spec 의 자체 `permissions` 가 원장 쓰기 거부를 잃지 않았는지 조립이 판정할 때
    # deepagents 가 규칙을 평가하는 함수를 그대로 쓴다(`deep_agent_assembly.py`, PLAN_70 4.12).
    "deepagents.middleware.filesystem": ("FilesystemPermission", "_check_fs_permission"),
    "langgraph.checkpoint.base": ("BaseCheckpointSaver",),
    "langchain_core.messages": ("AIMessage", "BaseMessage"),
    "langchain_core.outputs": ("ChatGeneration", "ChatResult"),
}


@pytest.mark.parametrize(("module_name", "symbols"), sorted(_REQUIRED_SYMBOLS.items()))
def test_the_symbols_we_depend_on_exist(module_name: str, symbols: tuple[str, ...]) -> None:
    """버전이 움직여 심볼이 사라지면 **여기서 먼저** 빨개진다.

    mock이 두꺼운 하류 테스트는 사라진 심볼을 못 잡는다 — 우리가 만든 fake가
    없어진 계약을 계속 흉내내기 때문이다.
    """
    module = importlib.import_module(module_name)
    absent = [name for name in symbols if not hasattr(module, name)]
    assert not absent, f"{module_name}에 없는 심볼: {absent} (생태계 버전 이동 의심)"


def test_the_agent_factories_still_take_response_format() -> None:
    """구조화 출력의 진입 인자가 유지되는가 — `analyst`/`searcher`가 이것을 쓴다."""
    from deepagents import create_deep_agent
    from langchain.agents import create_agent

    for factory in (create_agent, create_deep_agent):
        params = inspect.signature(factory).parameters
        assert "response_format" in params, (
            f"{factory.__name__}에 response_format이 없다 — "
            "구조화 출력 진입점이 바뀌었다. AGENTS.md 규약대로 파서를 손으로 짜지 말고 "
            "새 계약을 확인한다(context7 → 공식 docs)"
        )


def test_our_json_schemas_are_accepted_by_the_framework_binding() -> None:
    """도메인에서 파생한 dict 스키마가 프레임워크 바인딩을 통과하는가.

    `schemas.py`는 JSON Schema를 **도메인에서 뽑아** 만든다(enum·필수필드 드리프트 방지).
    프레임워크가 dict 스키마 형식 요건을 바꾸면(예: top-level title/description 요구)
    그 순간 판정 경로가 죽는다 — 그것을 여기서 잡는다.

    ⚠️ `_SchemaSpec`은 **의도적으로** private 심볼을 쓴다. dict 스키마의 형식 요건이
    검증되는 자리가 정확히 거기이기 때문이다(`create_agent` 내부에서 호출된다).
    이름이 바뀌어 이 테스트가 빨개지면 그것도 유효한 신호다 — 구조화 출력 내부가
    움직였다는 뜻이므로 AGENTS.md 규약대로 라이브 재확인이 필요하다.
    """
    from langchain.agents.structured_output import OutputToolBinding, _SchemaSpec
    from src.infrastructure.agents.schemas import JUDGMENT_SCHEMA, SEARCH_RESULT_SCHEMA

    for schema in (JUDGMENT_SCHEMA, SEARCH_RESULT_SCHEMA):
        binding = OutputToolBinding.from_schema_spec(_SchemaSpec(schema))
        assert binding.tool is not None


def test_structured_output_resolves_to_the_langchain_side_parser() -> None:
    """🔒 파싱은 **LangChain 쪽**으로 한다 — provider native를 쓰지 않는다 (결정 2026-08-15).

    `AutoStrategy`는 `model.profile`이 native structured output을 광고할 때만
    `ProviderStrategy`를 고른다(`langchain/agents/factory.py`). 우리가 원하는 것은
    **`ToolStrategy`** — provider를 바꿔도 파싱 계약이 그대로여야 하기 때문이다
    (NVIDIA→DeepSeek 전환을 이미 겪었다, PLAN_44).

    두 가지를 동시에 고정한다:

    1. `create_agent`가 실제로 보는 모델(`GatewayBoundModel`)이 native를 광고하지 않는다
       → 결정과 현 동작이 일치한다. 어긋나면 **의식적 재결정**을 강제한다.
    2. `profile` 속성이 **존재한다** — `factory.py`가 기본값 없이 `model.profile`을
       직접 읽으므로, 상류가 이 속성을 없애면 `AttributeError`로 에이전트가 깨진다.
    """
    from src.infrastructure.agents.model_seam import GatewayBoundModelFactory
    from test.builders import make_run_context

    class _Gateway:
        def complete(self, request: object, policy: object, budget: object) -> object:
            raise AssertionError("이 테스트는 모델을 호출하지 않는다")

    model = GatewayBoundModelFactory(ctx=make_run_context(), gateway=_Gateway())("deepseek-chat")

    assert hasattr(model, "profile"), (
        "`profile` 속성이 사라졌다 — `create_agent`가 기본값 없이 읽으므로 "
        "에이전트 조립이 AttributeError로 깨진다(langchain 상류 변경 의심)"
    )

    profile = model.profile
    advertises_native = bool(profile is not None and profile.get("structured_output"))
    assert not advertises_native, (
        "게이트웨이 모델이 native structured output을 광고하기 시작했다 → "
        "`AutoStrategy`가 `ProviderStrategy`로 간다. 우리는 `ToolStrategy`를 쓰기로 했다 "
        '(AGENTS.md "항상 적용되는 규약" 2번). 의도한 변경이면 규약부터 고쳐라'
    )


# ---------------------------------------------------------------------------
# 3. 아직 만족시키지 못한 계약 — 대장
# ---------------------------------------------------------------------------

_KNOWN_GAPS: dict[str, str] = {
    # 비어 있음 = 알려진 계약 공백 0.
    # (닫힌 항목) tool_schemas_dropped_at_model_boundary — PLAN_46 Phase 3B에서 해소.
    #   이 센서가 설계대로 빨개져 삭제를 강제했다(2026-08-15). 아래 테스트가 그 자리에
    #   **반대 방향 단언**으로 남아 회귀를 지킨다.
}
"""**공백을 숨기지 않는다.** 메워지면 관련 테스트가 빨개져 항목 삭제를 강제한다."""


def test_known_gaps_carry_an_owner() -> None:
    """사유·소유 PLAN 없는 등록을 막는다 — 대장이 쓰레기통이 되지 않게."""
    for key, reason in _KNOWN_GAPS.items():
        assert "PLAN_" in reason, f"{key}: 소유 PLAN이 없다"


def test_the_model_boundary_carries_tool_schemas_whole() -> None:
    """✅ F-11 해소 회귀가드 (PLAN_46 Phase 3B, 2026-08-15).

    **이 테스트는 원래 반대 방향이었다.** "경계가 아직 도구를 이름만 싣는다"를 고정해
    결함을 대장에 올려두는 역할이었고, Phase 3B가 고치는 순간 빨개져 갱신을 강제했다.
    지금은 같은 자리에서 회귀를 지킨다.

    도구 스키마는 `messages`가 아니라 `ModelRequest.tool_schemas`로 흐른다 —
    메시지가 아니라 **호출의 권위 축**이기 때문이다.
    """
    from langchain_core.messages import HumanMessage
    from langchain_core.tools import tool
    from src.infrastructure.agents.model_seam import _messages_payload, _tool_schemas

    @tool
    def lookup_store(store_id: str, since: str) -> str:
        """조회 툴 — 인자 2개를 가진다."""
        return ""

    payload = _messages_payload([HumanMessage("무엇을 해야 하나")], [lookup_store])
    assert "tools" not in payload, (
        "도구가 다시 messages payload로 샜다 — PII 스캐너 형상 계약이 흔들린다"
    )

    schemas = _tool_schemas([lookup_store])
    params = schemas[0]["function"]["parameters"]
    assert set(params["properties"]) == {"store_id", "since"}, (
        f"도구 스키마가 다시 이름만 남았다 — 모델이 도구 호출을 만들 수 없다(F-11 회귀): {params}"
    )
