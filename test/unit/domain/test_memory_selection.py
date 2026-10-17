"""기억 선택: 필수 규칙은 항상, 나머지는 질문에 관련된 것만 예산 안에서 (PLAN71 R1, RM-04).

옛 경로는 활성 기억 전체를 매 호출에 넣었다. 기억이 늘면 무관한 문장이 문맥을 채우고 비용이
커지며 정작 필요한 규칙이 묻힌다. 새 규칙은 세 가지다.

- 점주가 승인한 행동 규칙은 질문과 무관하게 항상 넣는다. 예산 때문에 못 넣으면 숨기지 않고 알린다.
- 사실과 선호는 질문과 겹치는 것만 관련도 순으로 예산 안에서 넣는다.
- 무엇을 넣고 무엇을 뺐는지 요약(manifest)을 남긴다. 뺀 기억은 조회 도구로 찾을 수 있다고 알린다.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from src.domain.entities.manager_memory import (
    ManagerMemory,
    MemoryCategory,
    MemoryReviewStatus,
    MemoryStatus,
)
from src.domain.services.memory_selection import (
    MEMORY_CONTEXT_BUDGET_BYTES,
    REQUIRED_RULE_BUDGET_BYTES,
    select_memories,
)

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "aaaaaaaa-1111-1111-1111-111111111111"
ACTOR = "33333333-3333-3333-3333-333333333333"
NOW = datetime(2026, 10, 15, tzinfo=UTC)


def memory(text, category=MemoryCategory.STORE_FACT, *, age_days=0, status=MemoryStatus.ACTIVE):
    return ManagerMemory(
        memory_id=str(uuid4()),
        tenant_id=TENANT,
        store_id=STORE,
        category=category,
        text=text,
        version=1,
        status=status,
        created_at=NOW - timedelta(days=age_days + 1),
        updated_at=NOW - timedelta(days=age_days),
        expires_at=NOW + timedelta(days=30),
        retention_policy_ref="policy:memory:v1",
        acting_for_actor_id=ACTOR,
        review_status=MemoryReviewStatus.APPROVED
        if category is MemoryCategory.BEHAVIOR_RULE
        else MemoryReviewStatus.NOT_REQUIRED,
    )


def rule(text, **kwargs):
    return memory(text, MemoryCategory.BEHAVIOR_RULE, **kwargs)


def included_texts(selection):
    return [item.text for item in selection.included]


# ── 필수 규칙 ───────────────────────────────────────────────────────────────────────


def test_an_approved_rule_is_included_even_when_the_question_never_mentions_it():
    must = rule("직원 연락은 오후 2시 이후에만 합니다")
    selection = select_memories([must, memory("메뉴 원가표는 월요일에 갱신")], "오늘 날씨 어때요")
    assert must in selection.included
    assert selection.reasons[must.memory_id] == "required_rule"


def test_a_flood_of_unrelated_memories_never_pushes_out_the_rule_or_the_relevant_fact():
    must = rule("발주는 반드시 점주 확인 뒤에 합니다")
    relevant = memory("라떼 원가는 잔당 1,200원입니다")
    noise = [
        memory(f"무관한 잡다한 사실 {index} 번째 항목입니다 가나다라마바사") for index in range(300)
    ]
    selection = select_memories([*noise, must, relevant], "라떼 원가가 얼마였죠")
    assert must in selection.included and relevant in selection.included
    assert selection.total_active == 302
    assert sum(len(item.text.encode()) for item in selection.included) <= (
        MEMORY_CONTEXT_BUDGET_BYTES + REQUIRED_RULE_BUDGET_BYTES
    )
    assert len(selection.included) < 10


def test_rules_that_do_not_fit_are_reported_as_truncated_never_silently_dropped():
    big = "규칙" * 300
    rules = [rule(f"{index} {big}", age_days=index) for index in range(40)]
    selection = select_memories(rules, "아무 질문")
    assert selection.rules_truncated is True
    assert len(selection.included) + len(selection.omitted) == 40
    assert all(
        selection.omit_reasons[item.memory_id] == "rule_budget_exceeded"
        for item in selection.omitted
    )
    newest_first = sorted(rules, key=lambda item: item.updated_at, reverse=True)
    assert selection.included[0].memory_id == newest_first[0].memory_id


# ── 관련 기억 ───────────────────────────────────────────────────────────────────────


def test_only_facts_that_share_terms_with_the_question_are_selected():
    cost = memory("라떼 원가는 잔당 1,200원입니다")
    unrelated = memory("가게 앞 주차는 두 대까지 가능합니다")
    selection = select_memories([unrelated, cost], "라떼 원가 알려줘")
    assert included_texts(selection) == [cost.text]
    assert selection.omit_reasons[unrelated.memory_id] == "not_relevant"


def test_relevance_orders_by_overlap_then_recency():
    weak = memory("원가 기록은 엑셀로 관리합니다", age_days=0)
    strong = memory("라떼 원가는 잔당 1,200원입니다", age_days=5)
    selection = select_memories([weak, strong], "라떼 원가")
    assert [item.memory_id for item in selection.included] == [strong.memory_id, weak.memory_id]


def test_non_rule_memory_stops_at_the_budget_and_the_rest_is_counted_as_omitted():
    topic = "라떼 원가 관련 메모"
    items = [memory(f"{topic} {index} " + "가" * 200) for index in range(100)]
    selection = select_memories(items, topic)
    used = sum(len(item.text.encode()) for item in selection.included)
    assert used <= MEMORY_CONTEXT_BUDGET_BYTES
    assert selection.omitted and set(selection.omit_reasons.values()) == {"budget"}


def test_english_and_numbers_match_too():
    wifi = memory("Wi-Fi password rotates monthly, ticket 4412")
    selection = select_memories([wifi], "wifi password")
    assert wifi in selection.included


# ── 상태·결정성 ──────────────────────────────────────────────────────────────────────


def test_forgotten_and_pending_memory_is_never_selected():
    active = memory("라떼 원가는 1,200원")
    pending = rule("승인 전 규칙 라떼", status=MemoryStatus.PENDING_APPROVAL)
    forgotten = memory("", status=MemoryStatus.FORGOTTEN)
    selection = select_memories([active, pending, forgotten], "라떼 원가")
    assert selection.included == (active,)
    for hidden in (pending, forgotten):
        assert hidden.memory_id not in selection.omit_reasons
    assert selection.total_active == 1


def test_without_a_question_only_rules_and_a_small_recent_slice_are_included():
    must = rule("직원 연락은 오후에만")
    recent = [memory(f"최근 사실 {index} " + "나" * 100, age_days=index) for index in range(80)]
    selection = select_memories([*recent, must], None)
    used = sum(len(item.text.encode()) for item in selection.included if item is not must)
    assert must in selection.included
    assert used <= MEMORY_CONTEXT_BUDGET_BYTES // 2
    assert selection.included[1].memory_id == recent[0].memory_id


def test_selection_is_deterministic_for_equal_scores():
    items = [memory("라떼 원가 메모", age_days=0) for _ in range(5)]
    first = select_memories(items, "라떼")
    second = select_memories(list(reversed(items)), "라떼")
    assert [i.memory_id for i in first.included] == [i.memory_id for i in second.included]


def test_manifest_counts_add_up():
    items = [rule("규칙 하나"), memory("라떼 원가 1"), memory("전혀 다른 이야기")]
    selection = select_memories(items, "라떼 원가")
    manifest = selection.manifest()
    assert manifest["total_active"] == 3
    assert manifest["included"] == len(selection.included) == 2
    assert manifest["omitted"] == len(selection.omitted) == 1
    assert manifest["omitted_by_reason"] == {"not_relevant": 1}
    assert manifest["rules_truncated"] is False


def test_memory_sharing_only_sentence_endings_with_the_question_is_not_relevant():
    """'입니다'와 '습니다'처럼 뜻 없는 어미만 겹쳐도 관련 있다고 보면 거의 모든 기억이 걸린다."""
    sentence = memory("라떼 원가는 1,200원입니다")
    selection = select_memories([sentence], "그렇게 하겠습니다")
    assert selection.included == ()
    assert selection.omit_reasons[sentence.memory_id] == "not_relevant"
