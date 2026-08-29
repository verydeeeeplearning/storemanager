"""커널 도구의 **스키마 전용 스텁** (PLAN_60 P2.5 · 진단 A5/A6).

## 왜 스키마만인가

모델에게는 도구의 **이름·설명·인자 스키마**만 있으면 된다. 실제 인가와 실행은
`KernelToolMiddleware` 가 소유한다 — 게이트웨이 결정 없이는 아무것도 실행되지 않는다.

🔒 **본문에서 레지스트리를 부르면 두 안전장치가 서로를 상쇄한다.** HITL 은 도구 실행
*전에* 멈추는데, 인가·집행이 도구 안에 있으면 그 멈춤이 이미 늦다
([[two-guards-cancel-each-other]]). 그래서 본문은 **닿으면 죽는다** — 미들웨어가 빠진
조립을 조용히 통과시키지 않는다.

🔴 **이 구조는 새로 지은 것이 아니라 되살린 것이다.** `inner_agent_tools.py` 가 정확히
이 모양이었고(`raise RuntimeError("... must be executed by the Store OS policy
middleware")`), PLAN_44(`d009c83`)가 에이전트 실행 층을 걷어낼 때 함께 사라졌다.

## 🔒 목록도 스키마도 **registry** 에서 온다

손으로 옮겨 적으면 목록이 두 벌이 되고, 한쪽만 자란 것을 아무도 못 본다
([[sync-list-cannot-count-itself]]).

🔴 **처음엔 `TOOL_SPECS` 에서 읽었는데 그것이 틀렸다.** MCP 매니페스트의 `exposed_name` 은
이름 **규칙**만 검사받고 그 31개 표와는 대조되지 않는다(`secure_runtime._require_name`).
그래서 매니페스트가 표 밖의 이름을 노출하면 조립이 죽고 봉투는 `KeyError` 를 낸다 —
로컬에는 MCP 가 꺼져 있어 안 보이지만 production 은 MCP 를 **요구**한다.

🔒 스펙을 푸는 authority 는 registry 다(`CompositeToolRegistry` = 로컬 + MCP). 그래서 이
모듈은 이름이 아니라 **스펙을 받는다** — 무엇이 실재하는 도구인지는 호출자가 registry 로
이미 물었고, 여기서 다시 판단하면 두 판정이 갈린다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Final

from langchain_core.tools import BaseTool, StructuredTool

KERNEL_TOOL_STUB_ERROR: Final = "kernel tool must be executed by the Store OS policy middleware"
"""스텁 본문이 실행됐을 때의 사유. **조립 결함의 이름**이지 사용자 오류가 아니다."""

_DESCRIPTIONS: Final[Mapping[str, str]] = {
    "okf_search": "승인된 사내 지식에서 근거를 찾습니다. 결과는 참조로 돌아옵니다.",
    "draft_grant_match": "지원사업 적합 후보를 초안으로 만듭니다. 제출하지는 않습니다.",
    "check_manual_submission": "수동 제출 점검 한 건의 상태를 읽습니다.",
    "propose_schedule": "근무표 후보를 제안합니다. 확정은 사람이 합니다.",
    "notify_attendance": "근태 관련 알림을 냅니다. 발신 경계는 서버가 소유합니다.",
    "review_labor_calculation": "노무 계산 한 건을 검토용 투영으로 읽습니다.",
}
"""도구 설명. 없으면 스펙에서 만든 일반 문구를 쓴다 — 설명이 없다고 도구를 빼지 않는다."""


def _json_schema(spec: Any) -> dict[str, Any]:
    """`ToolSpec.arguments_schema` 를 LangChain 이 받는 평범한 dict 로 만든다.

    ⚠️ `required` 가 튜플이고 전체가 `mappingproxy` 라 그대로는 pydantic 이 거부한다.
    """
    schema = {key: value for key, value in dict(spec.arguments_schema).items()}
    required = schema.get("required")
    if isinstance(required, tuple):
        schema["required"] = list(required)
    properties = schema.get("properties")
    if isinstance(properties, Mapping):
        schema["properties"] = {k: dict(v) for k, v in properties.items()}
    return schema


def build_kernel_tools(specs: Sequence[Any]) -> list[BaseTool]:
    """도구 **스펙** 목록을 스키마 전용 도구로 만든다. 순서를 보존한다.

    🔴 **이름이 아니라 스펙을 받는다.** 이름을 받아 `TOOL_SPECS` 에서 찾으면 MCP 매니페스트
    가 노출한 도구에서 죽는다 — `exposed_name` 은 이름 **규칙**만 검사받고 그 31개 표와는
    대조되지 않기 때문이다(`secure_runtime._require_name`). 스펙을 푸는 authority 는
    registry(`CompositeToolRegistry` = 로컬 + MCP)이고, 호출자가 이미 그것으로 걸렀다.
    """
    tools: list[BaseTool] = []
    for spec in specs:

        def _stub(**_kwargs: Any) -> str:
            raise RuntimeError(KERNEL_TOOL_STUB_ERROR)

        tools.append(
            StructuredTool.from_function(
                func=_stub,
                name=spec.name,
                description=_DESCRIPTIONS.get(spec.name, f"Store OS {spec.category} 도구입니다."),
                args_schema=_json_schema(spec),
            )
        )
    return tools
