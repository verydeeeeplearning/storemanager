"""문서에서 선언 초안을 만든다 (PLAN_61 Phase 8.6).

## 🔒 구조는 Phase 5 의 판정 use case 를 승계한다

    DraftAsk        서버가 건네는 것 — **문서 안에 실제로 있는 쪽과 해시**를 함께 준다
    DraftDecision   모델이 돌려준 것 — 아직 검증 전이다
    DraftModel      추출기. 실 구현은 `ModelGatewayPort` 뒤에 있고 use case 는 그것을 모른다

🔴 세 타입을 가르는 것이 요점이다. 모델 출력이 곧 초안이 되면 범위 검사를 건너뛸 자리가
생긴다 — `judge_against_standard` 의 `JudgeDecision` 이 같은 이유로 갈려 있다.

## ⚠️ 여기는 얇다

무엇을 남기고 무엇을 버릴지는 도메인(`declaration_draft.admit_proposals`)이 정하고, 못 뽑은
칸의 규율은 `DraftProposal` 생성자가 강제한다. 여기서 판정 규칙이 새면 그것을 테스트하려고
모델이 필요해진다.

포트/도메인에만 의존(Clean Arch).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from src.domain.errors import InvalidValue
from src.domain.services.declaration_draft import (
    DeclarationDraft,
    DraftProposal,
    admit_proposals,
)

__all__ = [
    "DraftAsk",
    "DraftDecision",
    "DraftModel",
    "draft_declaration_from_document",
]


@dataclass(frozen=True, slots=True)
class DraftAsk:
    """추출기에게 건네는 것.

    🔒 **문서의 쪽과 해시를 함께 준다** — 판정에서 admitted 근거를 함께 주는 것과 같은
    이유다. 모델은 여기 있는 것만 가리킬 수 있고, 밖의 것을 가리키면 그 항목이 버려진다.
    """

    tenant_id: str
    store_id: str | None
    operation_kind: str
    doc_id: str
    page_count: int
    excerpt_hashes: Mapping[int, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.page_count < 0:
            raise InvalidValue("page_count 는 0 이상이어야 한다")
        if "#" in self.doc_id:
            # 🔴 `doc_id#p{n}` 접기(Phase 0.3)와 충돌한다 — 조용히 다른 span 을 가리킨다.
            raise InvalidValue("doc_id 에 '#' 을 넣을 수 없다")


@dataclass(frozen=True, slots=True)
class DraftDecision:
    """추출기가 돌려준 것 — **아직 검증 전이다.**"""

    items: tuple[DraftProposal, ...] = ()


DraftModel = Callable[[DraftAsk], DraftDecision]
"""추출기. 🔒 실 구현은 `ModelGatewayPort` 뒤에 있다 — use case 는 그것을 모른다."""


def draft_declaration_from_document(*, ask: DraftAsk, drafter: DraftModel) -> DeclarationDraft:
    """문서 하나에서 선언 초안을 만든다.

    🔴 **아무것도 못 뽑는 것은 오류가 아니다.** 예외로 다루면 *"이 문서로는 안 됩니다"* 가
    되고, 그것은 문서를 **가진** 고객에게도 fail-closed 다. 빈 초안 + `needs_human` 이 옳은
    답이다(`judge_against_standard` 의 M0 분기와 같은 계보다).
    """
    decision = drafter(ask)
    kept, dropped = admit_proposals(
        decision.items, page_count=ask.page_count, excerpt_hashes=ask.excerpt_hashes
    )
    if len({proposal.item_id for proposal in kept}) != len(kept):
        # 🔒 같은 `item_id` 가 둘이면 `WorkPlan` 이 나중에 거부하는데, 그 실패는 검토를
        #    다 끝낸 **뒤**에 온다. 여기서 먼저 말한다.
        raise InvalidValue("초안에 같은 item_id 가 둘 이상 있다")
    return DeclarationDraft(
        tenant_id=ask.tenant_id,
        store_id=ask.store_id,
        operation_kind=ask.operation_kind,
        doc_id=ask.doc_id,
        items=kept,
        dropped=dropped,
    )
