"""최소 동작 단위 — 설계서 14장.

    4번까지가 최소 동작 단위입니다. Searcher 없이도 내부 데이터만으로
    판정→검토→알림 루프가 닫힙니다.

그 주장을 여기서 확인한다. 외부 탐색 없이, LLM 호출 없이(스크립트 모델),
조회 → 판정 후보 → 검토 → 알림/원장까지 한 바퀴가 돈다.
"""

import json
from datetime import UTC, datetime
from typing import Any

from deepagents import create_deep_agent
from langgraph.store.memory import InMemoryStore
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.value_objects.enums import DispositionReason, Verdict
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.persistence.ledger_repo import read_entries
from src.infrastructure.agents.tools.signal import EMIT_SIGNAL_TOOL

from test.support.models import ScriptedChatModel, final_message, tool_call_message

STORE = StoreId("store-001")
NOW = datetime(2026, 8, 9, 12, 0, tzinfo=UTC)


class FrozenClock:
    def now(self) -> datetime:
        return NOW


class RecordingNotifier:
    def __init__(self) -> None:
        self.sent: list[tuple[StoreId, CaseId, JudgmentCandidate]] = []

    def send(self, store_id: StoreId, case_id: CaseId, candidate: JudgmentCandidate) -> None:
        self.sent.append((store_id, case_id, candidate))


def put(store: InMemoryStore, namespace: tuple[str, ...], key: str, payload: Any) -> None:
    store.put(
        namespace,
        key,
        {"content": json.dumps(payload, ensure_ascii=False), "encoding": "utf-8"},
    )


def seed_store(store: InMemoryStore) -> None:
    """내부 데이터만 심는다. 외부 탐색(Searcher)은 이 단계에 없다."""
    put(
        store,
        ("store", STORE.value),
        "/profile/store.json",
        {"active": True, "business_types": ["cafe"]},
    )
    put(
        store,
        ("store", STORE.value),
        "/criteria/hours.json",
        {
            "source_uri": "https://law.go.kr/식품위생법시행규칙",
            "anchor": "제57조 별표17",
            "quote": "영업소 내부에 영업시간을 게시하여야 한다",
            "observed_at": NOW.isoformat(),
        },
    )


GROUNDED_SIGNAL: dict[str, Any] = {
    "judgment_type": "eligibility",
    "criterion_source": "statutory",
    "claim": "영업시간 게시 의무 대상이다",
    "evidence": [
        {
            "source_uri": "https://law.go.kr/식품위생법시행규칙",
            "anchor": "제57조 별표17",
            "quote": "영업소 내부에 영업시간을 게시하여야 한다",
        }
    ],
    "impact_score": 0.8,
}

UNGROUNDED_SIGNAL: dict[str, Any] = {
    "judgment_type": "attention",
    "criterion_source": "user_inferred",
    "claim": "위생 점검이 곧 나올 것 같다",
    "evidence": [],
    "impact_score": 0.6,
}


def test_judgment_review_and_signal_loop_closes_without_external_search() -> None:
    store = InMemoryStore()
    seed_store(store)
    notifier = RecordingNotifier()

    # 원장은 주입하지 않는다 — 실제 StoreLedger가 /ledger/에 쓴다.
    container = build_container(store=store, clock=FrozenClock(), notifier=notifier)

    agent = create_deep_agent(
        model=ScriptedChatModel(
            responses=[
                # 1) 관측 조회 — 내부 데이터만
                tool_call_message("retrieve_criteria", {}, call_id="c1"),
                # 2) 근거 있는 판정 후보를 신호로
                tool_call_message(EMIT_SIGNAL_TOOL, GROUNDED_SIGNAL, call_id="c2"),
                # 3) 근거 없는 후보도 낸다 (Analyst는 재현율 우선)
                tool_call_message(EMIT_SIGNAL_TOOL, UNGROUNDED_SIGNAL, call_id="c3"),
                final_message("완료"),
            ],
            calls=[],
        ),
        tools=[*container.retrieval_tools, container.signal_tool],
        system_prompt="test",
        middleware=list(container.online_middleware),
        backend=container.backend,
        permissions=container.permissions,
        context_schema=StoreOsContext,
        store=store,
    )

    agent.invoke(
        {"messages": [{"role": "user", "content": "오늘 챙길 것"}]},
        context=StoreOsContext(store_id=STORE),
    )

    # --- 알림: 근거 있는 것만 나갔다 ---------------------------------------
    assert len(notifier.sent) == 1
    _, emitted_case, emitted_candidate = notifier.sent[0]
    assert emitted_candidate.claim == "영업시간 게시 의무 대상이다"

    # --- 원장: 두 처분이 모두 남았다 ---------------------------------------
    records = list(read_entries(store, STORE))
    verdicts = {r["candidate"]["claim"]: r["disposition"] for r in records}
    assert len(records) == 2

    passed = verdicts["영업시간 게시 의무 대상이다"]
    assert passed["verdict"] == Verdict.PASS.value

    rejected = verdicts["위생 점검이 곧 나올 것 같다"]
    assert rejected["verdict"] == Verdict.REJECT.value
    assert rejected["reason"] == DispositionReason.NO_EVIDENCE.value

    # --- 케이스 귀속: 알림이 원장의 케이스와 같은 스레드다 ------------------
    passed_record = next(
        r for r in records if r["candidate"]["claim"] == "영업시간 게시 의무 대상이다"
    )
    assert CaseId(passed_record["case_id"]) == emitted_case


def test_agent_cannot_write_the_ledger_even_though_the_gate_does() -> None:
    """원장에 기록이 있어도, 에이전트 자신은 여전히 원장을 못 쓴다(설계서 3.1)."""
    store = InMemoryStore()
    seed_store(store)
    container = build_container(store=store, clock=FrozenClock())

    agent = create_deep_agent(
        model=ScriptedChatModel(
            responses=[
                tool_call_message(
                    "write_file",
                    {"file_path": "/ledger/forged.json", "content": "통과했다고 치자"},
                    call_id="c1",
                ),
                final_message(),
            ],
            calls=[],
        ),
        tools=list(container.online_tools),
        system_prompt="test",
        middleware=list(container.online_middleware),
        backend=container.backend,
        permissions=container.permissions,
        context_schema=StoreOsContext,
        store=store,
    )

    agent.invoke(
        {"messages": [{"role": "user", "content": "go"}]},
        context=StoreOsContext(store_id=STORE),
    )

    assert list(read_entries(store, STORE)) == []
