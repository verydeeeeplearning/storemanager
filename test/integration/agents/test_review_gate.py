"""ReviewGate — 모델이 우회할 수 없는 게이트.

설계서 7.1: 게이트를 subagent로 두면 모델이 부를지 말지 정한다. 그러면 세 가지가
동시에 무너진다 — 컨텍스트가 차면 검토를 건너뛰고, 건너뛴 사실이 로그에 안 남고,
기각·강등이 원장에 안 남는다.

`wrap_tool_call`로 두면 모델이 우회할 경로가 없다. 그것을 여기서 고정한다.
"""

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from deepagents import create_deep_agent
from langchain_core.messages import ToolMessage
from langchain_core.tools import tool
from langgraph.store.memory import InMemoryStore
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.entities.ledger import LedgerEntry
from src.domain.agents.value_objects.enums import Verdict
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.review_gate import ReviewGate
from src.infrastructure.agents.middleware.tenant_scope import TenantScopeMiddleware
from src.infrastructure.agents.tools.signal import EMIT_SIGNAL_TOOL

from test.support.models import ScriptedChatModel, final_message, tool_call_message

STORE_A = StoreId("store-001")
ATTACKER_STORE = "store-999"
NOW = datetime(2026, 8, 9, 12, 0, tzinfo=UTC)

GOOD_SIGNAL: dict[str, Any] = {
    "judgment_type": "eligibility",
    "criterion_source": "statutory",
    "claim": "영업시간 게시 의무 대상이다",
    "evidence": [
        {
            "source_uri": "https://law.go.kr/x",
            "anchor": "제3조 제1항",
            "quote": "영업시간을 게시하여야 한다",
        }
    ],
    "impact_score": 0.5,
}

NO_EVIDENCE_SIGNAL = {**GOOD_SIGNAL, "evidence": []}

emitted: list[dict[str, Any]] = []


class RecordingNotifier:
    def send(self, store_id: StoreId, case_id: CaseId, candidate: JudgmentCandidate) -> None:
        emitted.append({"store_id": store_id, "case_id": case_id, "candidate": candidate})


@tool
def draft_document(title: str) -> str:
    """초안을 만든다. 게이트 대상이 아니다."""
    return title


class CapturingLedger:
    def __init__(self) -> None:
        self.entries: list[LedgerEntry] = []
        self.deliveries: list[Any] = []

    def record(self, entry: LedgerEntry) -> None:
        self.entries.append(entry)

    def record_delivery(self, record: Any) -> None:
        self.deliveries.append(record)


def seed_active_profile(store: InMemoryStore, store_id: StoreId) -> None:
    """프로필이 없으면 매장은 비활성으로 취급되어 전부 기각된다(의도된 안전 기본값)."""
    payload = json.dumps({"business_types": ["cafe"], "active": True}, ensure_ascii=False)
    store.put(
        ("store", store_id.value),
        "/profile/store.json",
        {"content": payload, "encoding": "utf-8"},
    )


def run(
    script: list[Any],
    *,
    ledger: CapturingLedger | None = None,
    store_id: StoreId = STORE_A,
    existing_case: CaseId | None = None,
    emitted_today: int = 0,
) -> tuple[dict[str, Any], CapturingLedger]:
    emitted.clear()
    captured = ledger or CapturingLedger()
    store = InMemoryStore()
    seed_active_profile(store, store_id)
    container = build_container(
        store=store,
        ledger=captured,
        similarity=_FixedSimilarity(existing_case),
        budget=_FixedBudget(emitted_today),
        clock=_FrozenClock(),
        notifier=RecordingNotifier(),
    )
    agent = create_deep_agent(
        model=ScriptedChatModel(responses=script, calls=[]),
        tools=[container.signal_tool, draft_document],
        system_prompt="test",
        middleware=[
            TenantScopeMiddleware(tool_names=container.store_scoped_tool_names),
            ReviewGate(use_cases=container.review_use_cases),
        ],
        context_schema=StoreOsContext,
    )
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "go"}]},
        context=StoreOsContext(store_id=store_id),
    )
    return result, captured


class _FrozenClock:
    def now(self) -> datetime:
        return NOW


class _FixedSimilarity:
    def __init__(self, existing: CaseId | None) -> None:
        self.existing = existing

    def find_recent_similar(self, store_id: StoreId, candidate: Any) -> CaseId | None:
        return self.existing


class _FixedBudget:
    def __init__(self, emitted_today: int) -> None:
        self.emitted_today = emitted_today

    def count_emitted(self, store_id: StoreId, on: Any) -> int:
        return self.emitted_today


def tool_messages(result: dict[str, Any]) -> list[ToolMessage]:
    return [m for m in result["messages"] if isinstance(m, ToolMessage)]


class TestGateCannotBeBypassed:
    def test_emit_signal_always_goes_through_the_gate(self) -> None:
        _, ledger = run([tool_call_message(EMIT_SIGNAL_TOOL, GOOD_SIGNAL), final_message()])
        assert len(ledger.entries) == 1

    def test_rejected_signal_never_reaches_the_tool(self) -> None:
        # 핵심 보증: 처분이 통과가 아니면 handler가 호출되지 않는다.
        run([tool_call_message(EMIT_SIGNAL_TOOL, NO_EVIDENCE_SIGNAL), final_message()])
        assert emitted == []

    def test_passed_signal_reaches_the_tool(self) -> None:
        run([tool_call_message(EMIT_SIGNAL_TOOL, GOOD_SIGNAL), final_message()])
        assert len(emitted) == 1

    def test_rejection_is_reported_back_to_the_model(self) -> None:
        result, _ = run([tool_call_message(EMIT_SIGNAL_TOOL, NO_EVIDENCE_SIGNAL), final_message()])
        content = str(tool_messages(result)[0].content)
        assert "reject" in content
        assert "no_evidence" in content


class TestNonGatedToolsPassThrough:
    def test_other_tools_are_not_gated(self) -> None:
        result, ledger = run(
            [tool_call_message("draft_document", {"title": "안내문"}), final_message()]
        )
        assert ledger.entries == []
        assert "안내문" in str(tool_messages(result)[0].content)


class TestEveryVerdictIsRecorded:
    def test_reject_is_recorded(self) -> None:
        _, ledger = run([tool_call_message(EMIT_SIGNAL_TOOL, NO_EVIDENCE_SIGNAL), final_message()])
        assert ledger.entries[0].disposition.verdict is Verdict.REJECT

    def test_pass_is_recorded(self) -> None:
        _, ledger = run([tool_call_message(EMIT_SIGNAL_TOOL, GOOD_SIGNAL), final_message()])
        assert ledger.entries[0].disposition.verdict is Verdict.PASS

    def test_merge_is_recorded(self) -> None:
        _, ledger = run(
            [tool_call_message(EMIT_SIGNAL_TOOL, GOOD_SIGNAL), final_message()],
            existing_case=CaseId("case-0007"),
        )
        assert ledger.entries[0].disposition.verdict is Verdict.MERGE

    def test_demote_is_recorded(self) -> None:
        _, ledger = run(
            [tool_call_message(EMIT_SIGNAL_TOOL, GOOD_SIGNAL), final_message()],
            emitted_today=99,
        )
        assert ledger.entries[0].disposition.verdict is Verdict.DEMOTE


class TestScopeAndCaseInjection:
    def test_ledger_entry_uses_the_context_store_not_the_model_supplied_one(self) -> None:
        # 미들웨어 순서 의존: TenantScope가 바깥에 있어야 ReviewGate가 올바른 매장을 본다.
        _, ledger = run(
            [
                tool_call_message(EMIT_SIGNAL_TOOL, {**GOOD_SIGNAL, "store_id": ATTACKER_STORE}),
                final_message(),
            ]
        )
        assert ledger.entries[0].store_id == STORE_A

    def test_emitted_signal_carries_the_case_id_the_gate_resolved(self) -> None:
        # thread_id = case_id 이므로 알림이 케이스에 귀속되어야 승인 대화가 이어진다.
        _, ledger = run([tool_call_message(EMIT_SIGNAL_TOOL, GOOD_SIGNAL), final_message()])
        assert emitted[0]["case_id"] == ledger.entries[0].case_id

    def test_merged_signal_is_not_emitted_but_keeps_the_existing_case(self) -> None:
        _, ledger = run(
            [tool_call_message(EMIT_SIGNAL_TOOL, GOOD_SIGNAL), final_message()],
            existing_case=CaseId("case-0007"),
        )
        assert emitted == []
        assert ledger.entries[0].case_id == CaseId("case-0007")


class TestMalformedSignalsAreNotSilent:
    def test_malformed_args_do_not_reach_the_tool(self) -> None:
        run(
            [
                tool_call_message(EMIT_SIGNAL_TOOL, {**GOOD_SIGNAL, "impact_score": "높음"}),
                final_message(),
            ]
        )
        assert emitted == []

    def test_malformed_args_are_reported_as_an_error(self) -> None:
        result, _ = run(
            [
                tool_call_message(EMIT_SIGNAL_TOOL, {**GOOD_SIGNAL, "judgment_type": "guess"}),
                final_message(),
            ]
        )
        assert tool_messages(result)[0].status == "error"

    def test_malformed_args_are_not_recorded_as_a_disposition(self) -> None:
        # 판정 후보가 되지 못한 것은 처분 대상이 아니다. 원장을 오염시키지 않는다.
        _, ledger = run(
            [
                tool_call_message(EMIT_SIGNAL_TOOL, {**GOOD_SIGNAL, "judgment_type": "guess"}),
                final_message(),
            ]
        )
        assert ledger.entries == []


class TestHoldIsReportedWithItsReviewTime:
    def test_hold_message_carries_next_review_at(self) -> None:
        # 사장님이 "그때 왜 안 알려줬냐"고 물으면 "언제 다시 본다"가 답이 된다.
        far_deadline = {**GOOD_SIGNAL, "deadline": "2026-12-01"}
        result, ledger = run([tool_call_message(EMIT_SIGNAL_TOOL, far_deadline), final_message()])
        content = str(tool_messages(result)[0].content)
        assert "hold" in content
        assert "next_review_at" in content
        assert ledger.entries[0].disposition.verdict is Verdict.HOLD

    def test_merge_message_names_the_case_it_joined(self) -> None:
        result, _ = run(
            [tool_call_message(EMIT_SIGNAL_TOOL, GOOD_SIGNAL), final_message()],
            existing_case=CaseId("case-0007"),
        )
        assert "case-0007" in str(tool_messages(result)[0].content)


class TestAsyncPathHasTheSameGuarantee:
    async def test_async_rejected_signal_never_reaches_the_tool(self) -> None:
        # 비동기 경로가 빠지면 Concierge의 async 호출에서만 게이트가 새어나간다.
        emitted.clear()
        store = InMemoryStore()
        seed_active_profile(store, STORE_A)
        ledger = CapturingLedger()
        container = build_container(
            store=store, ledger=ledger, clock=_FrozenClock(), notifier=RecordingNotifier()
        )
        agent = create_deep_agent(
            model=ScriptedChatModel(
                responses=[
                    tool_call_message(EMIT_SIGNAL_TOOL, NO_EVIDENCE_SIGNAL),
                    final_message(),
                ],
                calls=[],
            ),
            tools=[container.signal_tool, draft_document],
            system_prompt="test",
            middleware=[
                TenantScopeMiddleware(tool_names=container.store_scoped_tool_names),
                ReviewGate(use_cases=container.review_use_cases),
            ],
            context_schema=StoreOsContext,
        )
        await agent.ainvoke(
            {"messages": [{"role": "user", "content": "go"}]},
            context=StoreOsContext(store_id=STORE_A),
        )
        assert emitted == []
        assert ledger.entries[0].disposition.verdict is Verdict.REJECT

    async def test_async_passed_signal_reaches_the_tool_with_its_case_id(self) -> None:
        emitted.clear()
        store = InMemoryStore()
        seed_active_profile(store, STORE_A)
        ledger = CapturingLedger()
        container = build_container(
            store=store, ledger=ledger, clock=_FrozenClock(), notifier=RecordingNotifier()
        )
        agent = create_deep_agent(
            model=ScriptedChatModel(
                responses=[tool_call_message(EMIT_SIGNAL_TOOL, GOOD_SIGNAL), final_message()],
                calls=[],
            ),
            tools=[container.signal_tool, draft_document],
            system_prompt="test",
            middleware=[
                TenantScopeMiddleware(tool_names=container.store_scoped_tool_names),
                ReviewGate(use_cases=container.review_use_cases),
            ],
            context_schema=StoreOsContext,
        )
        await agent.ainvoke(
            {"messages": [{"role": "user", "content": "go"}]},
            context=StoreOsContext(store_id=STORE_A),
        )
        assert len(emitted) == 1
        assert emitted[0]["case_id"] == ledger.entries[0].case_id

    async def test_async_non_gated_tool_passes_through(self) -> None:
        emitted.clear()
        store = InMemoryStore()
        seed_active_profile(store, STORE_A)
        ledger = CapturingLedger()
        container = build_container(
            store=store, ledger=ledger, clock=_FrozenClock(), notifier=RecordingNotifier()
        )
        agent = create_deep_agent(
            model=ScriptedChatModel(
                responses=[
                    tool_call_message("draft_document", {"title": "안내문"}),
                    final_message(),
                ],
                calls=[],
            ),
            tools=[container.signal_tool, draft_document],
            system_prompt="test",
            middleware=[ReviewGate(use_cases=container.review_use_cases)],
            context_schema=StoreOsContext,
        )
        await agent.ainvoke(
            {"messages": [{"role": "user", "content": "go"}]},
            context=StoreOsContext(store_id=STORE_A),
        )
        assert ledger.entries == []


class TestMiddlewareOrder:
    def test_tenant_scope_must_precede_the_review_gate(self) -> None:
        # 순서가 뒤집히면 게이트가 모델이 준 매장으로 판정한다 — 조용한 오적격.
        container = build_container(store=InMemoryStore())
        order = container.online_middleware
        names = [type(m).__name__ for m in order]
        assert names.index("TenantScopeMiddleware") < names.index("ReviewGate")


@pytest.mark.parametrize("payload", [GOOD_SIGNAL, NO_EVIDENCE_SIGNAL])
def test_exactly_one_tool_message_per_call(payload: dict[str, Any]) -> None:
    result, _ = run([tool_call_message(EMIT_SIGNAL_TOOL, payload), final_message()])
    assert len(tool_messages(result)) == 1
