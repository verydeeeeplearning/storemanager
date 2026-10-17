"""매니저의 매장 조회 도구. 모델은 조회 종류, 대상 매장 id, 영업일만 정하고 범위는 서버가 정한다.

질문 패널이 답하던 다섯 조회(매장 목록, 마진, 순위, 메뉴별 원인, 미해결 업무)를 같은 계산과 같은
거절 규칙으로 돌려준다. 읽기 전용이며 쓰기 경로가 없다.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Literal, Protocol

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.manager_store_query import (
    MAX_STORE_IDS,
    StoreQueryOutcome,
)
from src.domain.entities.assistant import Evidence
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id
from src.infrastructure.assistant.manager_store_query import MANAGER_STORE_QUERY_ROLES

TOOL_NAME = "manager_store_query"
AUTHORITY = "server_computed_read"


class StoreQuery(Protocol):
    def run(
        self, *, kind: str, store_ids: tuple[str, ...], business_date: date | None
    ) -> StoreQueryOutcome: ...


class ManagerStoreQueryArguments(BaseModel):
    """🔒 테넌트, 행위자, 역할, 범위 필드가 없다. 알 수 없는 필드는 거부한다."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    kind: Literal["store_list", "store_margin", "margin_ranking", "margin_cause", "open_cases"]
    store_ids: list[str] = Field(
        default_factory=list, max_length=MAX_STORE_IDS, description="store_list의 stores[].store_id"
    )
    business_date: str | None = Field(default=None, max_length=10)
    runtime: ToolRuntime[StoreOsContext]


def _evidence_payload(evidence: Evidence | None) -> dict[str, object] | None:
    if evidence is None:
        return None
    table = evidence.table
    return {
        "kind": evidence.kind.value,
        "summary": evidence.summary,
        "method": evidence.method,
        "table": None
        if table is None
        else {
            "columns": [{"label": c.label, "numeric": c.numeric} for c in table.columns],
            "rows": [list(row) for row in table.rows],
            "highlight_row": table.highlight_row,
        },
        "links": [{"label": link.label, "href": link.href} for link in evidence.links],
    }


def store_query_payload(outcome: StoreQueryOutcome) -> dict[str, object]:
    """모델이 읽는 결과. 질문 패널 응답(`answer`, `refusal`, `unknown`)과 같은 필드를 싣는다."""
    answer = outcome.answer
    return {
        "authority": AUTHORITY,
        "answer_kind": answer.kind.value,
        "text": answer.text,
        "refusal_reason": None if answer.refusal_reason is None else answer.refusal_reason.value,
        "evidence": _evidence_payload(answer.evidence),
        # 🔒 키는 `store_name`이다. 일반 `name` 키는 모델 전송 경계가
        #    사람 이름 필드로 보고 호출 전체를 막는다.
        "stores": [
            {"store_id": s.store_id, "store_name": s.name, "region": s.region}
            for s in outcome.stores
        ],
    }


def _canonical_day(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        day = date.fromisoformat(value)
    except (TypeError, ValueError):
        raise InvalidValue("business_date must be canonical YYYY-MM-DD") from None
    if day.isoformat() != value:
        raise InvalidValue("business_date must be canonical YYYY-MM-DD")
    return day


def build_manager_store_query_tool(
    query: StoreQuery, *, context: RunContext, access: ConversationAccess
) -> BaseTool:
    if access.role not in MANAGER_STORE_QUERY_ROLES:
        raise PermissionDenied("store query requires a manager role")

    def manager_store_query(
        kind: str,
        runtime: ToolRuntime[StoreOsContext],
        store_ids: list[str] | None = None,
        business_date: str | None = None,
    ) -> str:
        call_id = runtime.tool_call_id
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("store query requires its injected runtime call identity")
        if resolve_store_id(runtime).value != context.identity.store_id:
            raise PermissionDenied("store query runtime differs from the bound manager store")
        outcome = query.run(
            kind=kind, store_ids=tuple(store_ids or ()), business_date=_canonical_day(business_date)
        )
        return json.dumps(store_query_payload(outcome), ensure_ascii=False, sort_keys=True)

    return StructuredTool.from_function(
        func=manager_store_query,
        name=TOOL_NAME,
        args_schema=ManagerStoreQueryArguments,
        description=(
            "점주 질문 패널이 답하던 매장 조회를 읽습니다. "
            "kind는 store_list(매장 목록과 store_id), "
            "store_margin(한 매장 마진과 다른 매장 중앙값 비교), "
            "margin_ranking(매장 마진 순위), margin_cause(한 매장의 메뉴별 원가율), "
            "open_cases(미해결 업무 최대 20건) 중 하나입니다. "
            "마진 조회는 business_date(YYYY-MM-DD)를 명시해야 하며 날짜가 없으면 확인 불가입니다. "
            "store_ids는 store_list가 준 id만 쓰고, 권한 밖 매장을 넣으면 거절됩니다. "
            "숫자와 근거 표는 서버가 계산한 값이므로 그대로 인용합니다."
        ),
    )
