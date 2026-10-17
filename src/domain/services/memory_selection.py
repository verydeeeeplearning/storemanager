"""모델 문맥에 넣을 기억을 고르는 규칙 (PLAN71 R1, RM-04).

옛 경로는 활성 기억 전체를 매 호출에 넣었다. 기억이 쌓일수록 무관한 문장이 문맥을 채우고,
비용이 늘며, 정작 필요한 규칙이 묻힌다. 이 모듈은 순수한 선택 규칙만 가진다.

## 세 가지 규칙

1. 점주가 승인한 행동 규칙은 질문과 무관하게 항상 넣는다. 규칙 몫의 예산을 넘으면 최근에 고친
   규칙부터 넣고, 못 넣은 규칙은 `rules_truncated`로 알린다. 조용히 빼지 않는다.
2. 사실과 선호는 질문과 겹치는 것만 관련도 순으로 예산 안에서 넣는다. 질문이 없으면 최근 것을
   작은 몫만큼 넣는다.
3. 무엇을 넣고 뺐는지 요약(`manifest`)을 남긴다. 뺀 기억은 조회 도구로 찾을 수 있다.

## 한계

관련도는 글자 두 개 단위의 어휘 겹침이다. 뜻이 같아도 낱말이 겹치지 않으면 빠진다. 그 경우를
조회 도구가 메운다. 의미 기반 검색은 이 규칙에 없고, 있는 것처럼 말하지 않는다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from src.domain.entities.manager_memory import ManagerMemory, MemoryCategory, MemoryStatus

#: 규칙이 아닌 기억에 쓸 수 있는 본문 바이트 합이다.
MEMORY_CONTEXT_BUDGET_BYTES = 6_000
#: 승인된 행동 규칙에 쓸 수 있는 본문 바이트 합이다.
REQUIRED_RULE_BUDGET_BYTES = 12_000
#: 모델이 조회 도구로 직접 찾을 때 규칙이 아닌 기억에 쓸 수 있는 본문 바이트 합이다.
MEMORY_QUERY_BUDGET_BYTES = 18_000

_WORD = re.compile(r"[0-9A-Za-z가-힣]+")
#: 뜻이 없는 어미와 조사 조각이다. 이것만 겹치는 기억은 관련 있다고 보지 않는다.
_EMPTY_BIGRAMS = frozenset(
    {
        "니다", "습니", "입니", "합니", "니까", "에서", "으로", "에는", "에도", "하는", "해서",
        "하고", "하게", "해요", "세요", "주세", "해주", "해줘", "있는", "없는", "이다", "이에",
        "에게", "한테", "이고", "지만", "까지", "부터", "보다", "처럼", "였죠", "였나", "을까",
        "할까", "인가", "인지", "어요", "아요", "겠습", "알려",
    }
)  # fmt: skip


def _terms(text: str) -> frozenset[str]:
    """낱말마다 글자 두 개 묶음을 모은다. 영문·숫자 한 글자는 그대로 둔다."""

    found: set[str] = set()
    for word in _WORD.findall(text.lower()):
        if len(word) == 1:
            if word.isascii():
                found.add(word)
            continue
        found.update(word[index : index + 2] for index in range(len(word) - 1))
    return frozenset(found - _EMPTY_BIGRAMS)


@dataclass(frozen=True)
class MemorySelection:
    included: tuple[ManagerMemory, ...]
    omitted: tuple[ManagerMemory, ...]
    reasons: Mapping[str, str]
    omit_reasons: Mapping[str, str]
    total_active: int
    rules_truncated: bool = False
    query_terms: int = field(default=0)

    def manifest(self) -> dict[str, object]:
        by_reason: dict[str, int] = {}
        for reason in self.omit_reasons.values():
            by_reason[reason] = by_reason.get(reason, 0) + 1
        return {
            "total_active": self.total_active,
            "included": len(self.included),
            "omitted": len(self.omitted),
            "omitted_by_reason": dict(sorted(by_reason.items())),
            "rules_truncated": self.rules_truncated,
        }


def _size(item: ManagerMemory) -> int:
    return len(item.text.encode())


def _recent_first(items: Iterable[ManagerMemory]) -> list[ManagerMemory]:
    return sorted(items, key=lambda item: (item.updated_at, item.memory_id), reverse=True)


def select_memories(
    memories: Sequence[ManagerMemory],
    query: str | None,
    *,
    budget_bytes: int = MEMORY_CONTEXT_BUDGET_BYTES,
) -> MemorySelection:
    """활성 기억 중 모델 문맥에 넣을 것을 고른다. 입력 순서에 따라 결과가 달라지지 않는다.

    `budget_bytes`는 규칙이 아닌 기억의 본문 합이다. 모델이 직접 찾는 조회 도구는 더 넓게 준다.
    """

    active = [item for item in memories if item.status is MemoryStatus.ACTIVE]
    rules = _recent_first(item for item in active if item.category is MemoryCategory.BEHAVIOR_RULE)
    others = [item for item in active if item.category is not MemoryCategory.BEHAVIOR_RULE]

    included: list[ManagerMemory] = []
    omitted: list[ManagerMemory] = []
    reasons: dict[str, str] = {}
    omit_reasons: dict[str, str] = {}

    rule_bytes = 0
    for item in rules:
        if rule_bytes + _size(item) <= REQUIRED_RULE_BUDGET_BYTES:
            rule_bytes += _size(item)
            included.append(item)
            reasons[item.memory_id] = "required_rule"
        else:
            omitted.append(item)
            omit_reasons[item.memory_id] = "rule_budget_exceeded"

    query_terms = _terms(query) if query and query.strip() else frozenset()
    used = 0
    if query_terms:
        scored = [(len(query_terms & _terms(item.text)), item) for item in others]
        ranked = sorted(
            ((score, item) for score, item in scored if score > 0),
            key=lambda pair: (pair[0], pair[1].updated_at, pair[1].memory_id),
            reverse=True,
        )
        for _, item in ranked:
            if used + _size(item) <= budget_bytes:
                used += _size(item)
                included.append(item)
                reasons[item.memory_id] = "relevant"
            else:
                omitted.append(item)
                omit_reasons[item.memory_id] = "budget"
        matched = {item.memory_id for _, item in ranked}
        for item in others:
            if item.memory_id not in matched:
                omitted.append(item)
                omit_reasons[item.memory_id] = "not_relevant"
    else:
        # 질문이 없으면 관련도를 잴 수 없다. 최근 기억을 작은 몫만큼만 넣는다.
        limit = budget_bytes // 2
        for item in _recent_first(others):
            if used + _size(item) <= limit:
                used += _size(item)
                included.append(item)
                reasons[item.memory_id] = "recent"
            else:
                omitted.append(item)
                omit_reasons[item.memory_id] = "budget"

    return MemorySelection(
        included=tuple(included),
        omitted=tuple(omitted),
        reasons=reasons,
        omit_reasons=omit_reasons,
        total_active=len(active),
        rules_truncated=any(reason == "rule_budget_exceeded" for reason in omit_reasons.values()),
        query_terms=len(query_terms),
    )
