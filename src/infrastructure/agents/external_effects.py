"""외부 효과 등록부 조회 (PLAN_70 Phase 4.11, 설계 A6).

에이전트가 쥘 수 있는 도구마다 외부 효과 종류(없음, 게시, 발송, 지출)를 한곳에서 찾는다.
등록부는 두 표로 이루어진다.

- 서버 도구 표: `kernel/policy_hook.py`의 `TOOL_SPECS`(`ToolSpec.external_effect`)다.
  커널 도구, 조회 도구, 집행 도구가 여기에 있다.
- 프레임워크 도구 표: 이 모듈의 `FRAMEWORK_TOOL_EFFECTS`다.
  `create_deep_agent`가 자동으로 붙이는 내장 도구가 여기에 있다.

내장 도구는 게이트웨이 경로를 타지 않고 스키마 해시도 없으므로 `TOOL_SPECS`에 넣을 수 없다.
그래서 이 모듈에 작은 표를 따로 둔다.

## 이 모듈이 하지 않는 것

- 실행을 막지 않는다. 승인 없이 실행되지 않는다는 규칙은 `KernelToolMiddleware`(승인 종류 결정은
  실행하지 않음)와 HITL(`apps.py`의 `EXECUTE_INTERRUPT_CONFIG`)이 지키고,
  `test/harness/test_external_effect_registry.py`가 조립된 그래프에서 확인한다.
- 런타임에 만들어지는 MCP 도구 스펙을 모으지 않는다. 그 스펙은 `secure_runtime.py`가
  고정된 부작용 선언에서 `external_effect`를 정한다. 하위 에이전트 봉인처럼 실제로 바인딩되는
  스펙을 가진 쪽은 `ToolSpec.external_effect`를 직접 읽고, 이 모듈에 없는 이름은 효과가 있는
  것으로 간주해야 한다(`effect_of`가 `None`을 돌려준다).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import MappingProxyType

from src.domain.interfaces.ports import ExternalEffect
from src.infrastructure.kernel.policy_hook import TOOL_SPECS

FRAMEWORK_TOOL_EFFECTS: Mapping[str, ExternalEffect] = MappingProxyType(
    {
        # 읽기 도구다.
        "ls": ExternalEffect.NONE,
        "read_file": ExternalEffect.NONE,
        "glob": ExternalEffect.NONE,
        "grep": ExternalEffect.NONE,
        # 에이전트 저장소에만 쓴다. `/ledger/`와 `/shared/` 쓰기는 `FilesystemPermission`이 막는다
        # (`persistence/backend.py`의 `agent_permissions`).
        "write_file": ExternalEffect.NONE,
        "edit_file": ExternalEffect.NONE,
        "delete": ExternalEffect.NONE,
        # 셸 실행 도구다. 기본 백엔드(`StateBackend`)가 샌드박스가 아니어서 실행할 수 없으므로
        # '없음'이다. 이 근거가 유지되는지는 `test_external_effect_registry.py`가 확인한다.
        # 도구 자체를 모델 목록에서 빼는 일은 조립 단계(4.7)가 맡는다.
        "execute": ExternalEffect.NONE,
        # 하위 에이전트를 호출한다. 하위 에이전트가 받는 도구의 효과는 하위 에이전트 봉인(4.12)이
        # 맡는다.
        "task": ExternalEffect.NONE,
    }
)


def merge_effect_tables(
    *tables: Mapping[str, ExternalEffect],
) -> Mapping[str, ExternalEffect]:
    """표를 합친다. 같은 이름이 두 표에 있으면 한쪽이 조용히 가려지므로 거부한다."""
    merged: dict[str, ExternalEffect] = {}
    duplicated: set[str] = set()
    for table in tables:
        for name, effect in table.items():
            if name in merged:
                duplicated.add(name)
            merged[name] = effect
    if duplicated:
        raise ValueError(f"두 표에 같은 도구 이름이 있다: {sorted(duplicated)}")
    return MappingProxyType(merged)


def registered_tool_effects() -> Mapping[str, ExternalEffect]:
    """등록된 모든 도구의 이름과 효과 종류. 서버 도구 표와 프레임워크 도구 표를 합친 것이다."""
    server = {name: spec.external_effect for name, spec in TOOL_SPECS.items()}
    return merge_effect_tables(server, FRAMEWORK_TOOL_EFFECTS)


def effect_of(tool_name: str) -> ExternalEffect | None:
    """도구의 효과 종류. 등록되지 않은 이름이면 `None`이다."""
    return registered_tool_effects().get(tool_name)


def tools_with_external_effect() -> frozenset[str]:
    """효과 종류가 '없음'이 아닌 도구 이름. 하위 에이전트 봉인이 이 집합을 쓴다."""
    return frozenset(
        name for name, effect in registered_tool_effects().items() if effect.requires_approval
    )


def unregistered_tools(tool_names: Iterable[str]) -> frozenset[str]:
    """등록부에 없는 도구 이름. 효과 종류를 모르는 도구는 효과가 있는 것으로 간주해야 한다."""
    registered = registered_tool_effects()
    return frozenset(name for name in tool_names if name not in registered)
