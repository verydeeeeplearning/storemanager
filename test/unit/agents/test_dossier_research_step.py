"""조사 착수는 tick 안의 **결정론 코드 경로**다 (PLAN_46 Phase 5.2).

착수 조건은 상태기계가 이미 정해뒀다 —
`state == MATCHED_CANDIDATE AND missing_facts == ()`. 모델에게 "지금 조사할까"를 묻는
툴을 붙이면 결정론적 조건이 확률적 판단으로 바뀌고, 같은 케이스가 tick마다 다르게
판정된다. 그래서 patrol 툴이 아니라 코드가 부른다.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest
from src.infrastructure.agents.dossier_producer import (
    ResearchReadyCase,
    request_ready_research,
)

from test.builders import make_run_context


@dataclass
class _Producer:
    """`DossierResearchProducer` 자리. 무엇이 요청됐는지만 기록한다."""

    asked: list[str]

    def request(self, *, case_id: str, facts: Any, citation_refs: Any) -> str:
        del facts, citation_refs
        self.asked.append(case_id)
        return f"deep-agent-job:{case_id}"


def _case(case_id: str) -> ResearchReadyCase:
    return ResearchReadyCase(case_id=case_id, store_id="s-1", facts=(), citation_refs=())


def _ctx(capability: str = "mon03", store_id: str | None = "s-1") -> Any:
    ctx = make_run_context(capability=capability)
    return replace(ctx, identity=replace(ctx.identity, store_id=store_id))


def test_an_empty_admitted_projection_cannot_create_a_paid_job() -> None:
    from src.domain.errors import InvalidValue
    from src.domain.interfaces.ports import ContextFact
    from src.infrastructure.agents.dossier_producer import DossierResearchProducer

    class Store:
        def enqueue(self, **_kwargs: Any) -> str:
            pytest.fail("an empty projection reached enqueue")

    producer = DossierResearchProducer(
        ctx=_ctx(), scope=object(), store=Store(), link_job=lambda *_: None
    )
    for facts in ((), (ContextFact("safe-fact:private", "hidden", "", "restricted", "trusted"),)):
        with pytest.raises(InvalidValue, match="admitted facts"):
            producer.request(case_id="empty-input", facts=facts)


def test_every_ready_case_is_queued() -> None:
    """🔑 고른 대상은 **전부** 큐에 올린다 — 모델이 고르는 것이 아니다."""
    producer = _Producer(asked=[])
    refs = request_ready_research(
        ctx=_ctx(),
        scope=object(),
        select=lambda _s, _sc: (_case("c-1"), _case("c-2")),
        producer=producer,
    )
    assert producer.asked == ["c-1", "c-2"]
    assert refs == ("deep-agent-job:c-1", "deep-agent-job:c-2")


def test_the_selector_receives_the_store_from_the_stored_identity() -> None:
    """🔒 매장은 **저장된 identity**에서 온다 — 모델이나 전역이 아니라.

    다른 데서 오면 그것이 곧 권한 상승이다(F-D-2와 같은 규칙).
    """
    seen: list[Any] = []
    scope = object()

    def select(store_id: str, sc: Any) -> tuple[ResearchReadyCase, ...]:
        seen.append((store_id, sc))
        return ()

    request_ready_research(
        ctx=_ctx(store_id="store-42"), scope=scope, select=select, producer=_Producer(asked=[])
    )
    assert seen == [("store-42", scope)]


@pytest.mark.security
def test_research_never_starts_outside_mon03() -> None:
    """🚨 조사는 MON-03 계약이다 — 다른 capability에서 조용히 돌지 않는다.

    선택자조차 부르지 않는다. 부른 뒤 버리면 다른 capability의 tick이 F06 테이블을
    읽는 셈이고, 그 자체가 목적 범위를 넘는다.
    """
    called = False

    def select(_s: str, _sc: Any) -> tuple[ResearchReadyCase, ...]:
        nonlocal called
        called = True
        return (_case("c-1"),)

    producer = _Producer(asked=[])
    assert (
        request_ready_research(
            ctx=_ctx(capability="exe01"), scope=object(), select=select, producer=producer
        )
        == ()
    )
    assert not called, "MON-03이 아닌데 F06 선택자가 실행됐습니다"
    assert producer.asked == []


@pytest.mark.security
def test_a_run_without_a_store_does_not_invent_one() -> None:
    """🚨 매장이 없으면 무엇을 조사할지 정할 수 없다 — 지어내지 않는다."""
    producer = _Producer(asked=[])
    assert (
        request_ready_research(
            ctx=_ctx(store_id=None),
            scope=object(),
            select=lambda _s, _sc: (_case("c-1"),),
            producer=producer,
        )
        == ()
    )
    assert producer.asked == []


def test_no_ready_cases_is_a_quiet_no_op() -> None:
    """🔒 대상이 없으면 아무 일도 없다 — 매 tick 도는 경로라 조용해야 한다."""
    producer = _Producer(asked=[])
    assert (
        request_ready_research(
            ctx=_ctx(), scope=object(), select=lambda _s, _sc: (), producer=producer
        )
        == ()
    )
    assert producer.asked == []
