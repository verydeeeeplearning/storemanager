"""대화 표면의 **경계** (PLAN_55 Phase 5.B.4 · SPEC_에이전트_대화표면_v2 §14).

## 🔒 무엇을 지키나 — 그리고 **무엇이 지키나**

이 표면의 안전은 프롬프트가 아니라 **구조**에 있다. 그래서 이 파일은 문구를 검사하지
않고 다음 넷을 단언한다:

1. 리더 포트에 **쓰기 메서드가 하나도 없다** — 도구가 없으면 모델이 아무리 시켜도 못 쓴다
2. 라우트가 **매장 범위를 본문으로 받지 않는다** — 브라우저가 범위를 정하면 그건 인가가
   아니라 제안이다
3. 범위 밖 매장은 **축소가 아니라 거절**이고, 거절은 **근거를 싣지 않는다**
4. 거절·확인불가 응답은 **승인 행을 만들 수 없다**

⚠️ **여기서 RLS 를 다시 검사하지 않는다.** 테넌트 격리는 `test/integration` 의 RLS 스위트가
   소유한다. 이 파일이 지키는 것은 *그 아래층이 옳다고 가정했을 때* 대화 표면이 자기
   경계를 넓히지 않는가다.
"""

from __future__ import annotations

import inspect
from datetime import date

import pytest
from pydantic import ValidationError
from src.application.use_cases.answer_store_query import AnswerStoreQueryUseCase
from src.domain.entities.assistant import (
    AnswerKind,
    Evidence,
    EvidenceKind,
    EvidenceLink,
    QueryAnswer,
    QueryScope,
    RefusalReason,
)
from src.domain.interfaces.ports import ClassifiedIntent, QueryIntent, StoreQueryReaderPort
from src.infrastructure.api import assistant as assistant_api
from src.infrastructure.assistant.postgres_reader import PostgresStoreQueryReader

from test.unit.application.test_answer_store_query import FakeClassifier, FakeReader

pytestmark = pytest.mark.security

#: 🔒 리더가 가져도 되는 것 — **전부 읽기**다. 하나라도 늘면 이 목록을 고치면서
#:    *"이것이 왜 읽기인가"* 를 설명하게 된다. 설명할 수 없으면 늘리면 안 되는 것이다.
_ALLOWED_READS = frozenset({"list_stores", "margin_rates", "menu_costs", "open_cases"})

#: 쓰기를 뜻하는 동사. 메서드 이름이 이걸로 시작하면 이 포트에 있어선 안 된다.
_WRITE_VERBS = (
    "write",
    "save",
    "insert",
    "update",
    "delete",
    "create",
    "send",
    "notify",
    "execute",
    "commit",
    "approve",
    "submit",
    "set_",
    "put_",
    "post_",
)


def _public_methods(obj: object) -> set[str]:
    return {
        name
        for name, member in inspect.getmembers(obj)
        if not name.startswith("_") and (inspect.isfunction(member) or inspect.ismethod(member))
    }


def test_the_reader_port_has_no_write_methods() -> None:
    """🔴 **T1~T3 의 안전은 여기서 온다.** 쓰기 도구가 없으면 프롬프트 주입이 성공해도
    쓸 것이 없다 — 프롬프트는 경계가 아니고 타입은 경계다."""

    declared = _public_methods(StoreQueryReaderPort)
    assert declared == _ALLOWED_READS, (
        f"리더 포트 표면이 바뀌었다: {sorted(declared)}. 기대: {sorted(_ALLOWED_READS)}. "
        "쓰기 메서드를 추가하려면 승인 경계(§9)를 먼저 지나야 한다."
    )


def test_the_reader_implementation_has_no_write_methods() -> None:
    """🔒 포트가 깨끗해도 **구현이 더 가질 수 있다** — 덕 타이핑이라 아무도 안 막는다."""

    extra = _public_methods(PostgresStoreQueryReader) - _ALLOWED_READS - {"resolve_scope"}
    assert extra == set(), f"리더 구현에 계약 밖 public 메서드가 있다: {sorted(extra)}"

    offenders = [
        name
        for name in _public_methods(PostgresStoreQueryReader)
        if name.lower().startswith(_WRITE_VERBS)
    ]
    assert offenders == [], f"쓰기처럼 보이는 메서드: {offenders}"

    # 🔒 양성 대조 — 이 검사가 빈 집합을 재고 있는 것이 아니다.
    assert _public_methods(PostgresStoreQueryReader) >= _ALLOWED_READS


def test_the_route_does_not_accept_a_store_scope_from_the_client() -> None:
    """🔴 범위를 본문으로 받으면 **인가 판정이 두 곳**(멤버십 · 요청 본문)이 된다.

    이 레포는 그 모양으로 이미 한 번 다쳤다 — 소비자가 범위를 정하면 서버는 그것을
    검증하는 쪽이 아니라 **믿는 쪽**이 된다.
    """

    fields = set(assistant_api.ConversationBody.model_fields)
    assert fields == {"message", "screenContext"}, (
        f"요청 본문 필드가 바뀌었다: {sorted(fields)}. 매장 범위는 서버가 멤버십에서 만든다."
    )
    # `extra="forbid"` 라 모르는 필드는 **거부**된다 — 조용히 무시되지 않는다.
    # 🔒 `Exception` 이 아니라 `ValidationError` 로 좁힌다. 넓게 잡으면 오타나 import 오류도
    #    "거부됐다" 로 읽혀 이 테스트가 아무것도 지키지 않게 된다.
    with pytest.raises(ValidationError):
        assistant_api.ConversationBody(message="칠곡점 마진", storeIds=["s-foreign"])  # type: ignore[call-arg]


def test_a_foreign_store_is_refused_and_the_refusal_carries_no_data() -> None:
    """🔒 거절이 데이터를 실으면 그것은 거절이 아니라 **유출**이다."""

    reader = FakeReader()
    use_case = AnswerStoreQueryUseCase(
        reader=reader,
        classifier=FakeClassifier(ClassifiedIntent(QueryIntent.STORE_MARGIN, ("s-foreign",))),
    )
    answer = use_case.execute(
        question="경쟁 매장 마진 알려줘",
        scope=QueryScope(tenant_id="t1", store_ids=("s-mine",)),
        business_date=date(2026, 8, 25),
    )

    assert answer.kind is AnswerKind.REFUSAL
    assert answer.refusal_reason is RefusalReason.FOREIGN_STORE
    assert answer.evidence is None
    assert "s-foreign" not in answer.text
    # 🔒 데이터 조회 자체가 일어나지 않았다.
    assert [name for name, _ in reader.calls if name != "list_stores"] == []


def test_no_answer_kind_can_smuggle_an_approval_row() -> None:
    """🔒 자동 제출 금지(T3)의 이 표면 판.

    T1~T3 경로에는 승인 행을 만드는 도구가 아예 없다. 그래도 **응답 계약 쪽에서** 한 번 더
    막는다 — 나중에 T4 가 붙을 때 거절·확인불가로 승인 행이 새는 것이 가장 조용한 실패다.
    """

    with pytest.raises(ValueError, match="approval_request_id"):
        QueryAnswer(kind=AnswerKind.UNKNOWN, text="확인 못 했어요", approval_request_id="ap-1")

    # REFUSAL 은 근거조차 못 싣는다 — 승인 행은 근거 없이 성립하지 않으므로 더 강한 금지다.
    with pytest.raises(ValueError, match="evidence"):
        QueryAnswer(
            kind=AnswerKind.REFUSAL,
            text="답하지 않습니다",
            refusal_reason=RefusalReason.OUT_OF_SCOPE,
            evidence=Evidence(
                kind=EvidenceKind.ROWS,
                summary="x",
                links=(EvidenceLink("a", "/b"),),
            ),
        )

    # 🔒 양성 대조 — 승인 행을 실을 수 있는 유형이 **실재한다**. 없으면 위 두 금지는
    #    "아무도 승인 행을 못 만든다" 와 구별되지 않는다.
    proposal = QueryAnswer(
        kind=AnswerKind.PROPOSAL,
        text="승인 대기 1건을 만들었어요",
        evidence=Evidence(kind=EvidenceKind.ROWS, summary="x", links=(EvidenceLink("a", "/b"),)),
        approval_request_id="ap-1",
    )
    assert proposal.approval_request_id == "ap-1"
