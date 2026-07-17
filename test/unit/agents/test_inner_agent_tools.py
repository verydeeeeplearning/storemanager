"""inner-agent 스키마 툴 계약 — 진단 #22 추출분.

composition root에서 추출된 4개 스키마 툴이 (1) 이름·주입 순서를 보존하고,
(2) 직접 실행 시 fail-closed(RuntimeError)임을 고정한다. 실행 권한은 policy
middleware가 소유하므로 이 스텁이 우회 실행 경로가 되면 안 된다.
"""

from __future__ import annotations

import pytest
from src.infrastructure.agents.inner_agent_tools import (
    INNER_AGENT_SCHEMA_TOOLS,
    check_manual_submission,
    okf_search,
    propose_soft_memory,
    review_labor_calculation,
)


def test_tool_names_and_injection_order_are_frozen() -> None:
    assert [t.name for t in INNER_AGENT_SCHEMA_TOOLS] == [
        "okf_search",
        "check_manual_submission",
        "review_labor_calculation",
        "propose_soft_memory",
    ]


@pytest.mark.parametrize(
    ("tool", "kwargs"),
    [
        (okf_search, {"query": "임금"}),
        (check_manual_submission, {"check_id": "c1"}),
        (review_labor_calculation, {"calculation_id": "l1"}),
        (
            propose_soft_memory,
            {"kind": "preference", "key": "k", "value": "v", "confidence": 0.5, "ttl_days": 7},
        ),
    ],
)
def test_direct_invocation_fails_closed(tool: object, kwargs: dict[str, object]) -> None:
    with pytest.raises(RuntimeError):
        tool.invoke(kwargs)  # type: ignore[attr-defined]
