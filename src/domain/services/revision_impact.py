"""문서가 바뀌면 **어느 선언 항목이 흔들리는가** (PLAN_61 Phase 7.3).

## 🔴 지목하는 쪽보다 **지목하지 않는 쪽**이 어렵다

같은 문서의 다른 쪽만 바뀌었는데 그 문서를 인용한 항목을 전부 재승인 대기로 올리면,
목록이 매번 수십 줄이 되고 **아무도 안 본다.** 그때부터 이 장치는 장식이다 — 있는데
읽히지 않는 것은 없는 것보다 나쁘다(빨간 게이트가 결함을 가리는 것과 같은 모양이다).

🔒 그래서 판정 단위는 **문서가 아니라 span** 이다. `document` 근거는 `doc_id` 하나가
아니라 `(doc_id, page_idx, excerpt_hash)` 셋을 든다(`0101` 의 CHECK 가 그 셋을 함께
요구한다). 바뀐 span 을 가리키는 항목만 올라온다.

## ⚠️ 해시가 같으면 개정이 아니다

문서를 다시 올렸다고 내용이 바뀐 것은 아니다(재인입·포맷 변경). `excerpt_hash` 가 같으면
그 항목의 근거는 **한 글자도 안 바뀌었다** — 올리면 그것이 곧 소음이다.

외부 무의존(Clean Arch).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from src.domain.errors import InvalidValue

__all__ = [
    "REVISION_NAMESPACE",
    "DocumentSpan",
    "StandardRevisionReview",
    "flag_affected_items",
]

#: 🔒 재승인 id 를 **값에서** 파생시킨다. 같은 개정을 두 번 감지해도 대기가 하나다 —
#:    표에 UNIQUE 가 함께 있지만(`0105`), 파생이 먼저 수렴해야 재시도가 조용하다.
REVISION_NAMESPACE = uuid.UUID("6b1f0d3a-0000-4000-8000-0000000061d0")

_HEX64 = 64


def _hash(value: str, name: str) -> str:
    text = value.strip()
    if len(text) != _HEX64 or any(char not in "0123456789abcdef" for char in text):
        raise InvalidValue(f"{name} 는 64자리 소문자 hex 여야 한다")
    return text


@dataclass(frozen=True, slots=True)
class DocumentSpan:
    """선언 항목이 가리키는 문서의 한 조각.

    🔒 `page_idx` 까지가 정체성이다. `doc_id` 만으로 묶으면 200쪽 매뉴얼의 오탈자 하나가
    그 문서를 인용한 **모든** 항목을 흔든다.
    """

    doc_id: str
    page_idx: int
    excerpt_hash: str

    def __post_init__(self) -> None:
        if not self.doc_id.strip():
            raise InvalidValue("doc_id 가 비었다")
        if "#" in self.doc_id:
            # 🔴 `doc_id#p{n}` 접기(Phase 0.3)와 충돌한다 — 조용히 다른 span 을 가리킨다.
            raise InvalidValue("doc_id 에 '#' 을 넣을 수 없다")
        if self.page_idx < 0:
            raise InvalidValue("page_idx 는 0 이상이어야 한다")
        object.__setattr__(self, "excerpt_hash", _hash(self.excerpt_hash, "excerpt_hash"))

    @property
    def key(self) -> tuple[str, int]:
        return (self.doc_id, self.page_idx)


@dataclass(frozen=True, slots=True)
class StandardRevisionReview:
    """*"이 항목의 근거가 바뀌었다 — 사람이 다시 보라"* 한 줄."""

    tenant_id: str
    review_id: str
    template_id: str
    template_version: int
    item_id: str
    doc_id: str
    page_idx: int
    old_excerpt_hash: str
    new_excerpt_hash: str

    def __post_init__(self) -> None:
        if self.old_excerpt_hash == self.new_excerpt_hash:
            # 🔒 안 바뀐 것을 재승인 대기로 올리면 목록이 소음이 되고, 소음이 되면 읽히지
            #    않는다. DB 에도 같은 CHECK 이 있다 — 여기가 먼저 막는다.
            raise InvalidValue("바뀌지 않은 근거는 재승인 대상이 아니다")


@dataclass(frozen=True, slots=True)
class ItemGrounding:
    """선언 항목 하나가 가리키는 문서 근거. (어댑터가 표에서 읽어 온다.)"""

    template_id: str
    template_version: int
    item_id: str
    span: DocumentSpan


def flag_affected_items(
    *,
    tenant_id: str,
    groundings: Iterable[ItemGrounding],
    revised: Mapping[tuple[str, int], str],
) -> tuple[StandardRevisionReview, ...]:
    """개정된 span 을 가리키는 항목만 재승인 대기로 만든다.

    `revised` 는 `(doc_id, page_idx) -> 새 excerpt_hash`.

    🔴 **셋 중 하나라도 아니면 지목하지 않는다** — 그 문서가 아니거나, 그 쪽이 아니거나,
    해시가 같거나. 셋을 함께 묻는 것이 이 함수의 전부다.
    """
    reviews: list[StandardRevisionReview] = []
    for grounding in groundings:
        new_hash = revised.get(grounding.span.key)
        if new_hash is None or new_hash == grounding.span.excerpt_hash:
            continue
        seed = (
            f"{tenant_id}:{grounding.template_id}:{grounding.template_version}"
            f":{grounding.item_id}:{grounding.span.doc_id}:{grounding.span.page_idx}"
            f":{_hash(new_hash, 'new_excerpt_hash')}"
        )
        reviews.append(
            StandardRevisionReview(
                tenant_id=tenant_id,
                review_id=str(uuid.uuid5(REVISION_NAMESPACE, seed)),
                template_id=grounding.template_id,
                template_version=grounding.template_version,
                item_id=grounding.item_id,
                doc_id=grounding.span.doc_id,
                page_idx=grounding.span.page_idx,
                old_excerpt_hash=grounding.span.excerpt_hash,
                new_excerpt_hash=_hash(new_hash, "new_excerpt_hash"),
            )
        )
    # 🔒 정렬은 결정론을 위한 것이다 — 목록 순서가 실행마다 바뀌면 diff 가 소음이 된다.
    return tuple(sorted(reviews, key=lambda review: (review.item_id, review.review_id)))
