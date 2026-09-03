"""agent 가 문서에서 선언 **초안**을 만든다 (PLAN_61 Phase 8.2).

## 🥇 지어낸 기한은 틀린 기한보다 나쁘다

틀린 값은 사람이 보고 고친다. **지어낸 값은 사람이 검토를 건너뛰게 만든다** — 칸이 채워져
있으면 다 됐다고 읽히기 때문이다. 그래서 이 초안의 규율은 *"많이 뽑는다"* 가 아니라
**"못 뽑은 것을 못 뽑았다고 말한다"** 이다.

🔒 그 규율을 산문이 아니라 **구조**로 만든다: 값이 `None` 이면 `unextracted` 에 사유가
반드시 있어야 하고, 그 반대도 성립한다. 조용한 `None` 을 만들 수 없다.

## ⚠️ 계획서의 `StandardSpan` 은 `DocumentSpan` 으로 실현됐다

Phase 5 가 인용을 `Grounding(DOCUMENT)` 로 넓혔고 Phase 7 이 `DocumentSpan`
(`doc_id`·`page_idx`·`excerpt_hash`)을 세웠다. 같은 개념이라 새로 만들지 않는다 —
`#` 금지와 해시 검증이 이미 거기 있다([[list-agreement-is-not-correctness]]).

## 🔴 범위 게이트는 Phase 5 의 것을 승계한다

모델이 문서에 없는 쪽을 가리키면 그 항목을 **버린다.** 근거를 요구하면 모델은 근거를
*만들기* 때문이다(`grounding_scope.verify_groundings` 가 판정 쪽에서 하는 일과 같다).
"""

from __future__ import annotations

import pytest
from src.domain.errors import InvalidValue

_TENANT = "11111111-1111-4111-8111-111111111111"
_DOC = "manual-2026"
_HASH_A = "a" * 64
_HASH_B = "b" * 64


def _span(page: int = 3, digest: str = _HASH_A):
    from src.domain.services.revision_impact import DocumentSpan

    return DocumentSpan(doc_id=_DOC, page_idx=page, excerpt_hash=digest)


def _ask(pages: int = 10):
    from src.application.use_cases.draft_declaration_from_document import DraftAsk

    return DraftAsk(
        # ⚠️ `WorkPlan` 이 정규 UUID 를 요구한다 — 처음엔 `"t-1"` 로 썼다가 마지막
        #    테스트에서만 터졌다. 계약이 옳고 내 픽스처가 틀렸다.
        tenant_id=_TENANT,
        store_id=None,
        operation_kind="open",
        doc_id=_DOC,
        page_count=pages,
        excerpt_hashes={3: _HASH_A, 9: _HASH_B},
    )


def _drafted(item):
    from src.application.use_cases.draft_declaration_from_document import DraftDecision

    return DraftDecision(items=(item,))


def _proposal(**overrides):
    from src.domain.services.declaration_draft import DraftProposal

    base = {
        "item_id": "fridge_temp",
        "label": "냉장고 온도 확인",
        "span": _span(),
        "due_offset_minutes": 30,
        "severity_on_miss": "warning",
        "unextracted": (),
    }
    base.update(overrides)
    return DraftProposal(**base)


def _draft(decision, ask=None):
    from src.application.use_cases.draft_declaration_from_document import (
        draft_declaration_from_document,
    )

    return draft_declaration_from_document(ask=ask or _ask(), drafter=lambda _: decision)


# ── 8.2 첫 단언: 뽑은 것은 근거를 달고 나온다 ──────────────────────────────


def test_draft_extracts_items_with_spans() -> None:
    """🔒 초안 항목이 문서의 한 조각을 **가리킨다** — 어디서 왔는지 없는 기준은 검토가 안 된다."""
    draft = _draft(_drafted(_proposal()))

    assert len(draft.items) == 1
    item = draft.items[0]
    assert item.span is not None
    assert (item.span.doc_id, item.span.page_idx) == (_DOC, 3)
    assert item.due_offset_minutes == 30


# ── 8.2 둘째 단언 (핵심): 못 뽑은 것을 지어내지 않는다 ─────────────────────


def test_unextractable_fields_are_marked_not_guessed() -> None:
    """🥇 **이것이 이 Phase 의 요점이다.** 기한을 못 찾으면 `None` + 사유다.

    ⚠️ 그럴듯한 기본값(예: 30분)을 넣으면 사람이 그 칸을 **읽지 않는다**. 초안의 값어치는
    채운 칸이 아니라 *"여기는 당신이 정해야 합니다"* 라고 말하는 빈 칸에 있다.
    """
    from src.domain.services.declaration_draft import UnextractedField

    draft = _draft(
        _drafted(
            _proposal(
                due_offset_minutes=None,
                unextracted=(
                    UnextractedField(field="due_offset_minutes", reason="문서에 기한이 없다"),
                ),
            )
        )
    )

    item = draft.items[0]
    assert item.due_offset_minutes is None
    assert [(f.field, f.reason) for f in item.unextracted] == [
        ("due_offset_minutes", "문서에 기한이 없다")
    ]
    assert draft.needs_human is True


def test_a_none_field_without_a_reason_is_rejected() -> None:
    """🔒 **조용한 `None` 을 만들 수 없다.** 규율을 산문이 아니라 생성자에 둔다.

    이것이 없으면 추출기가 못 뽑은 칸을 그냥 비워 두고, 화면에는 *"기한 없음"* 이
    **정상 설정처럼** 보인다 — 사유가 없으면 그 둘을 구별할 방법이 없다.
    """
    with pytest.raises(InvalidValue, match="사유"):
        _proposal(due_offset_minutes=None, unextracted=())


def test_a_reason_for_a_field_that_was_extracted_is_rejected() -> None:
    """🔒 반대 방향도 막는다 — 값이 있는데 *"못 뽑았다"* 가 붙어 있으면 둘 중 하나가 거짓말이다."""
    from src.domain.services.declaration_draft import UnextractedField

    with pytest.raises(InvalidValue, match="값이 있는데"):
        _proposal(
            due_offset_minutes=30,
            unextracted=(UnextractedField(field="due_offset_minutes", reason="못 찾았다"),),
        )


# ── 범위 게이트 (Phase 5 승계) ────────────────────────────────────────────


def test_a_span_outside_the_document_is_dropped() -> None:
    """🔴 모델이 없는 쪽을 가리키면 그 항목을 **버린다** — 근거를 요구하면 모델은 만든다.

    ⚠️ 판정(`verify_groundings`)은 하나라도 섞이면 **전체**를 버리는데 여기서는 **그 항목만**
    버린다. 초안은 사람이 검토할 목록이라, 한 줄이 틀렸다고 나머지 열 줄을 버리면 추출
    자체가 쓸모없어진다. 대신 버렸다는 사실을 **센다**.
    """
    draft = _draft(_drafted(_proposal(span=_span(page=99))))

    assert draft.items == ()
    assert draft.dropped == 1


def test_a_span_with_the_wrong_hash_is_dropped() -> None:
    """🔒 쪽만 맞고 **해시가 다르면** 그 문서의 그 쪽이 아니다 — 개정본을 옛 쪽 번호로 가리킨다."""
    draft = _draft(_drafted(_proposal(span=_span(page=3, digest=_HASH_B))))

    assert draft.items == ()
    assert draft.dropped == 1


# ── M0 계보: 아무것도 못 뽑는 것은 오류가 아니다 ───────────────────────────


def test_an_empty_extraction_is_not_an_error() -> None:
    """🔴 문서에서 기준을 하나도 못 뽑는 것은 **정상 상태**다.

    예외로 다루면 *"이 문서로는 안 됩니다"* 가 되고, 그것은 문서를 가진 고객에게도
    fail-closed 다. 빈 초안 + `needs_human` 이 옳은 답이다.
    """
    from src.application.use_cases.draft_declaration_from_document import DraftDecision

    draft = _draft(DraftDecision(items=()))

    assert draft.items == ()
    assert draft.needs_human is True


# ── 초안은 선언이 아니다 ──────────────────────────────────────────────────


def test_a_draft_with_holes_cannot_become_a_plan() -> None:
    """🔴 **구멍이 남은 초안은 심을 수 없다.** 사람이 그 칸을 채우기 전까지.

    🔒 이것이 *"지어내지 않는다"* 를 끝까지 지키는 자리다. 여기서 통과시키면 앞의 규율이
    전부 장식이 된다 — 빈 칸이 기본값으로 조용히 바뀌어 심긴다.
    """
    from src.domain.services.declaration_draft import UnextractedField

    draft = _draft(
        _drafted(
            _proposal(
                due_offset_minutes=None,
                unextracted=(UnextractedField(field="due_offset_minutes", reason="문서에 없다"),),
            )
        )
    )

    with pytest.raises(InvalidValue, match="검토"):
        draft.to_work_plan(
            template_id="00000000-0000-4000-8000-000000000001",
            version=1,
            effective_from=None,
            created_by="hq-1",
        )


def test_a_complete_draft_becomes_a_plan_that_says_it_is_provisional() -> None:
    """🔒 구멍이 없으면 선언이 된다 — 다만 **임시 기준**으로. 출처는 추출기다.

    ⚠️ `provisional=True` 로 심어야 화면이 *"임시"* 라고 말하고(6.13), 성숙도가 M1 이라
    **차단 권한을 얻지 못한다**. 문서에서 뽑았다는 것은 사람이 확인했다는 뜻이 아니다.
    """
    from datetime import UTC, datetime

    draft = _draft(_drafted(_proposal()))

    plan = draft.to_work_plan(
        template_id="00000000-0000-4000-8000-000000000001",
        version=1,
        effective_from=datetime(2026, 8, 31, tzinfo=UTC),
        created_by="hq-1",
    )

    assert len(plan.items) == 1
    assert plan.items[0].provisional is True
    assert plan.items[0].default_source is not None
    assert plan.store_id is None


def test_an_unknown_severity_is_refused_at_the_draft_boundary() -> None:
    """🔴 **모델은 아무 문자열이나 돌려준다.**

    `OperationItemDefinition` 은 `info`·`warning`·`critical` 셋만 받는다. 여기서 안 막으면
    *"매우 심각"* 같은 값이 **사람이 검토를 다 끝낸 뒤** 심는 순간에 터진다 — 시간을 전부
    쓴 다음에 오는 실패다.

    🔒 mypy 가 먼저 말해 줬다. 이 테스트가 없었으면 타입만 좁히고 런타임은 열린 채였다.
    """
    with pytest.raises(InvalidValue, match="심각도"):
        _proposal(severity_on_miss="매우 심각")


def test_an_item_that_says_it_found_no_span_is_kept_not_dropped() -> None:
    """🔴 **버리는 것과 구멍으로 남기는 것은 다르다.**

    근거를 *지어낸* 항목(문서 밖 span)은 버린다. 근거를 **못 찾았다고 말한** 항목은
    남긴다 — 그것은 사람이 채울 칸이고, 버리면 *"문서에 그 항목이 아예 없었다"* 와
    구별되지 않는다.

    ⚠️ 이 구별이 없으면 추출기가 근거를 못 찾을 때마다 항목이 조용히 사라져, 초안이
    **실제보다 짧아 보인다** — 그리고 짧은 초안은 다 됐다고 읽힌다.
    """
    from src.domain.services.declaration_draft import UnextractedField

    draft = _draft(
        _drafted(
            _proposal(
                span=None,
                unextracted=(UnextractedField(field="span", reason="이 항목의 근거를 못 찾았다"),),
            )
        )
    )

    assert len(draft.items) == 1
    assert draft.dropped == 0
    assert draft.holes == (("fridge_temp", "span"),)


def test_the_page_after_the_last_one_is_outside_the_document() -> None:
    """🔒 경계는 `page_idx < page_count` 다 — `==` 은 **밖**이다(0-기반).

    한 칸 차이는 조용하다: 마지막 쪽 다음을 가리키는 인용이 통과하면 그 근거는
    **존재하지 않는 쪽**을 가리키는데 화면에서는 정상 인용과 똑같이 생겼다.
    """
    ask_five_pages = _ask(pages=5)
    draft = _draft(_drafted(_proposal(span=_span(page=5))), ask=ask_five_pages)

    assert draft.items == ()
    assert draft.dropped == 1
