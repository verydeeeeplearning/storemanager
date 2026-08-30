"""대화 표면 유스케이스 (PLAN_55 Phase 5.B · SPEC_에이전트_대화표면_v2 §5·§6).

🔒 **여기서 지키는 것은 "무엇을 말해도 되는가"다.** 모델은 질문을 열거된 조회로 옮기는
   일까지만 하고, 숫자는 조회 결과에서 결정론적으로 계산된다. 그래서 답에 들어간 수치는
   *반드시* 계산된 것이다 — 근거 없는 단정이 프롬프트가 아니라 **구조로** 불가능하다.

✅ **문장은 2026-08-29 에 열렸다** (PLAN_60 P5.1). 계산이 끝난 뒤 `phrasing` 이 문장을
   다시 쓴다. 🔒 그 보장은 프롬프트로 옮겨 가지 않았다 — 이 파일의 마지막 절이 **유스케이스
   자신이** 인용 안 된 숫자를 버리는지 확인한다. 어댑터가 아니라 여기가 막는 자리다.
"""

from __future__ import annotations

from datetime import date

from src.application.use_cases.answer_store_query import AnswerStoreQueryUseCase
from src.domain.entities.assistant import (
    AnswerKind,
    EvidenceKind,
    ObservationStatus,
    QueryScope,
    RefusalReason,
)
from src.domain.interfaces.ports import (
    CaseRef,
    ClassifiedIntent,
    MenuCostLine,
    QueryIntent,
    ReadResult,
    StoreMarginRate,
    StoreRef,
)

_TODAY = date(2026, 8, 24)
_SCOPE = QueryScope(tenant_id="t1", store_ids=("s-chilgok", "s-namcheon", "s-haeundae"))

_STORES = (
    StoreRef("s-chilgok", "칠곡점", "대구"),
    StoreRef("s-namcheon", "남천점", "부산"),
    StoreRef("s-haeundae", "해운대점", "부산"),
)
_RATES = (
    StoreMarginRate("s-chilgok", "칠곡점", 8_200_000, 5_890_000, 0.2817),
    StoreMarginRate("s-namcheon", "남천점", 12_400_000, 7_900_000, 0.3629),
    StoreMarginRate("s-haeundae", "해운대점", 9_100_000, 6_100_000, 0.3297),
)


class FakeClassifier:
    def __init__(self, result: ClassifiedIntent) -> None:
        self.result = result
        self.seen: list[str] = []

    def classify(self, question, scope, stores):  # noqa: ANN001, ANN201
        self.seen.append(question)
        return self.result


class FakeReader:
    """🔒 기본값은 **전부 FOUND** 다 — 테스트마다 필요한 것만 비운다."""

    def __init__(self, **overrides: ReadResult) -> None:
        self.calls: list[tuple[str, tuple[str, ...]]] = []
        self._r = {
            "list_stores": ReadResult(ObservationStatus.FOUND, _STORES),
            "margin_rates": ReadResult(ObservationStatus.FOUND, _RATES),
            "menu_costs": ReadResult(
                ObservationStatus.FOUND,
                (
                    MenuCostLine("americano", "아메리카노", 1_247, 3_500, 108),
                    MenuCostLine("cafe-latte", "카페라떼", 1_689, 4_500, 58),
                ),
            ),
            "open_cases": ReadResult(
                ObservationStatus.FOUND,
                (
                    CaseRef(
                        "c1", "s-chilgok", "마진이 표준 대비 낮습니다", "attention", "executing"
                    ),
                ),
            ),
            **overrides,
        }

    def list_stores(self, scope):  # noqa: ANN001, ANN201
        self.calls.append(("list_stores", ()))
        return self._r["list_stores"]

    def margin_rates(self, scope, store_ids, business_date):  # noqa: ANN001, ANN201
        self.calls.append(("margin_rates", store_ids))
        return self._r["margin_rates"]

    def menu_costs(self, scope, store_id, business_date):  # noqa: ANN001, ANN201
        self.calls.append(("menu_costs", (store_id,)))
        return self._r["menu_costs"]

    def open_cases(self, scope, store_ids):  # noqa: ANN001, ANN201
        self.calls.append(("open_cases", store_ids))
        return self._r["open_cases"]


def _data_calls(reader: FakeReader) -> list[str]:
    """실제 **데이터** 조회만 센다.

    `list_stores` 는 데이터가 아니라 범위 메타다 — 분류기가 *"칠곡점"* 을 id 로 풀려면
    이름 목록이 먼저 필요하다. 그것까지 0건으로 재면 분류 자체가 불가능해진다.
    """
    return [name for name, _ in reader.calls if name != "list_stores"]


def _run(intent: QueryIntent, *, store_ids=(), question="질문", **reader_kw):  # noqa: ANN001, ANN202
    reader = FakeReader(**reader_kw)
    use_case = AnswerStoreQueryUseCase(
        reader=reader, classifier=FakeClassifier(ClassifiedIntent(intent, tuple(store_ids)))
    )
    return use_case.execute(question=question, scope=_SCOPE, business_date=_TODAY), reader


# ── 거절 — 셋의 사유가 각각 다르다 ───────────────────────────────────────────


def test_out_of_scope_refuses_without_evidence() -> None:
    answer, reader = _run(QueryIntent.OUT_OF_SCOPE)
    assert answer.kind is AnswerKind.REFUSAL
    assert answer.refusal_reason is RefusalReason.OUT_OF_SCOPE
    assert answer.evidence is None
    # 🔒 거절했으면 **그 데이터를 읽지 않는다** — 답을 안 줄 것을 읽을 이유가 없다.
    assert _data_calls(reader) == []


def test_foreign_store_is_refused_not_narrowed_away() -> None:
    """🔒 **보안.** 범위 밖 매장을 조용히 빼고 다른 매장 답을 주면 점주는 그 답을 그 매장
    것으로 읽는다. 축소가 아니라 **거절**이다."""
    answer, reader = _run(QueryIntent.STORE_MARGIN, store_ids=["s-foreign"])
    assert answer.kind is AnswerKind.REFUSAL
    assert answer.refusal_reason is RefusalReason.FOREIGN_STORE
    assert answer.evidence is None
    assert _data_calls(reader) == []


def test_foreign_store_refusal_does_not_name_the_store() -> None:
    """존재 여부 자체를 흘리지 않는다."""
    answer, _ = _run(QueryIntent.STORE_MARGIN, store_ids=["s-secret-competitor"])
    assert "s-secret-competitor" not in answer.text


def test_unclear_question_is_unknown_not_a_guess() -> None:
    answer, reader = _run(QueryIntent.UNCLEAR, question="음")
    assert answer.kind is AnswerKind.UNKNOWN
    assert _data_calls(reader) == []


# ── UNKNOWN — 확인 못 한 것과 없는 것 ────────────────────────────────────────


def test_unknown_read_status_forces_unknown_answer() -> None:
    """🔴 조회가 불확실하면 답도 불확실하다. 확실한 쪽만 보고 답하지 않는다."""
    answer, _ = _run(
        QueryIntent.MARGIN_RANKING,
        margin_rates=ReadResult(ObservationStatus.UNKNOWN, ()),
    )
    assert answer.kind is AnswerKind.UNKNOWN
    assert answer.approval_request_id is None


def test_absent_is_an_answer_not_an_unknown() -> None:
    """전수 확인이 된 조회가 비면 *"없습니다"* 가 참이다 — 그것도 답이다."""
    answer, _ = _run(QueryIntent.OPEN_CASES, open_cases=ReadResult(ObservationStatus.ABSENT, ()))
    assert answer.kind is AnswerKind.ANSWER
    assert answer.evidence is not None
    # 🔒 빈 결과의 근거는 **어디를 봤는지**다. 링크가 없으면 확인할 방법이 없다.
    assert answer.evidence.links


def test_absent_and_unknown_produce_different_text() -> None:
    """이 둘이 같은 문장으로 나가는 것이 UNKNOWN 을 1급으로 둔 이유다."""
    absent, _ = _run(QueryIntent.OPEN_CASES, open_cases=ReadResult(ObservationStatus.ABSENT, ()))
    unknown, _ = _run(QueryIntent.OPEN_CASES, open_cases=ReadResult(ObservationStatus.UNKNOWN, ()))
    assert absent.text != unknown.text


# ── T1 조회 ──────────────────────────────────────────────────────────────────


def test_store_margin_answers_with_computation_evidence() -> None:
    answer, _ = _run(QueryIntent.STORE_MARGIN, store_ids=["s-chilgok"])
    assert answer.kind is AnswerKind.ANSWER
    assert answer.evidence is not None
    assert answer.evidence.kind is EvidenceKind.COMPUTATION
    # 🔒 사용자 결정(2026-08-25) — 입력 + **계산식**.
    assert answer.evidence.method
    assert answer.evidence.table is not None


def test_store_margin_text_carries_the_computed_number() -> None:
    """답의 숫자는 조회 결과에서 온다 — 모델이 지어낼 자리가 없다."""
    answer, _ = _run(QueryIntent.STORE_MARGIN, store_ids=["s-chilgok"])
    assert "28.2%" in answer.text
    assert "칠곡점" in answer.text


def test_store_list_answers_with_the_count() -> None:
    answer, _ = _run(QueryIntent.STORE_LIST)
    assert answer.kind is AnswerKind.ANSWER
    assert "3" in answer.text


# ── T2 분석 — 화면이 못 하는 일 ──────────────────────────────────────────────


def test_ranking_compares_every_store_in_scope() -> None:
    answer, reader = _run(QueryIntent.MARGIN_RANKING)
    assert answer.kind is AnswerKind.ANSWER
    called = dict(reader.calls)["margin_rates"]
    assert set(called) == set(_SCOPE.store_ids)


def test_ranking_table_lists_every_store_and_names_the_worst() -> None:
    answer, _ = _run(QueryIntent.MARGIN_RANKING)
    table = answer.evidence.table  # type: ignore[union-attr]
    assert table is not None
    assert len(table.rows) == len(_RATES)
    assert "칠곡점" in answer.text  # 28.17% 로 가장 낮다


def test_ranking_highlights_the_asked_store() -> None:
    """🔒 12행 중 자기 매장을 눈으로 찾게 하지 않는다."""
    answer, _ = _run(QueryIntent.MARGIN_RANKING, store_ids=["s-haeundae"])
    table = answer.evidence.table  # type: ignore[union-attr]
    assert table is not None and table.highlight_row is not None
    assert table.rows[table.highlight_row][0] == "해운대점"


def test_ranking_needs_at_least_two_stores_to_compare() -> None:
    """비교 대상이 하나면 *"제일 나쁘다"* 는 공허하게 참이다."""
    answer, _ = _run(
        QueryIntent.MARGIN_RANKING,
        margin_rates=ReadResult(ObservationStatus.FOUND, _RATES[:1]),
    )
    assert answer.kind is AnswerKind.UNKNOWN


def test_cause_breaks_the_margin_into_menu_lines() -> None:
    answer, reader = _run(QueryIntent.MARGIN_CAUSE, store_ids=["s-chilgok"])
    assert answer.kind is AnswerKind.ANSWER
    assert dict(reader.calls)["menu_costs"] == ("s-chilgok",)
    table = answer.evidence.table  # type: ignore[union-attr]
    assert table is not None and len(table.rows) == 2


def test_cause_without_a_store_uses_the_only_one_in_scope() -> None:
    """매장이 하나뿐이면 *"왜 낮아요?"* 에 되묻지 않는다."""
    scope = QueryScope(tenant_id="t1", store_ids=("s-chilgok",))
    reader = FakeReader()
    use_case = AnswerStoreQueryUseCase(
        reader=reader, classifier=FakeClassifier(ClassifiedIntent(QueryIntent.MARGIN_CAUSE))
    )
    answer = use_case.execute(question="왜 낮아요?", scope=scope, business_date=_TODAY)
    assert answer.kind is AnswerKind.ANSWER


def test_cause_with_many_stores_and_no_target_asks_which_one() -> None:
    """🔒 되묻는 것이 아무 매장이나 고르는 것보다 낫다."""
    answer, _ = _run(QueryIntent.MARGIN_CAUSE)
    assert answer.kind is AnswerKind.UNKNOWN


# ── 구조적 안전 ──────────────────────────────────────────────────────────────


def test_use_case_never_produces_a_proposal_without_an_approval_id() -> None:
    """T1~T3 경로는 승인 행을 만들지 않는다 — PROPOSAL 이 나올 수 없다."""
    for intent in QueryIntent:
        answer, _ = _run(intent, store_ids=["s-chilgok"] if "margin" in intent else [])
        assert answer.kind is not AnswerKind.PROPOSAL


def test_empty_scope_answers_without_touching_the_reader() -> None:
    reader = FakeReader()
    use_case = AnswerStoreQueryUseCase(
        reader=reader, classifier=FakeClassifier(ClassifiedIntent(QueryIntent.STORE_LIST))
    )
    answer = use_case.execute(
        question="매장 몇 개예요?",
        scope=QueryScope(tenant_id="t1", store_ids=()),
        business_date=_TODAY,
    )
    assert answer.kind is AnswerKind.UNKNOWN
    assert reader.calls == []  # 범위가 비면 이름 목록조차 읽지 않는다


# ── 문장 다시 쓰기 — 막는 자리는 **여기**다 ─────────────────────────────────


class FakePhraser:
    """정해진 문장을 돌려주는 대역. 🔒 이 대역은 검증을 **하지 않는다**.

    ⚠️ 그것이 요점이다 — 실물 어댑터도 같은 검사를 하지만 그것은 로그용이다. 어떤
       어댑터를 꽂아도 보장이 유지되는지 확인하려면 **검사하지 않는 대역**이 필요하다.
    """

    def __init__(self, text: str | None) -> None:
        self.text = text
        self.seen: list[str] = []

    def rephrase(self, *, question, answer):  # noqa: ANN001, ANN202
        self.seen.append(answer.text)
        return self.text


def _phrased(text: str | None, intent=QueryIntent.MARGIN_RANKING):  # noqa: ANN001, ANN202
    phraser = FakePhraser(text)
    use_case = AnswerStoreQueryUseCase(
        reader=FakeReader(),
        classifier=FakeClassifier(ClassifiedIntent(intent, ())),
        phrasing=phraser,
    )
    return use_case.execute(
        question="어디가 제일 안 남아요", scope=_SCOPE, business_date=_TODAY
    ), phraser


def test_a_faithful_rephrase_replaces_the_computed_sentence() -> None:
    """막는 것이 목적이 아니다 — 계산된 숫자만 쓴 문장은 그대로 나간다."""
    baseline, _ = _run(QueryIntent.MARGIN_RANKING)
    numbers = "28.2% · 36.3% · 8.1%p · 3곳"
    answer, phraser = _phrased(f"칠곡점이 제일 안 남아요 ({numbers}).")
    assert phraser.seen == [baseline.text], "다시 쓰기가 계산된 문장을 받지 못했다"
    assert answer.text != baseline.text
    assert answer.evidence == baseline.evidence, "근거는 바뀌면 안 된다"


def test_an_invented_number_is_rejected_by_the_use_case_itself() -> None:
    """🚨 **봉인의 새 자리.** 검증하지 않는 어댑터를 꽂아도 지어낸 숫자는 못 나간다."""
    baseline, _ = _run(QueryIntent.MARGIN_RANKING)
    answer, _ = _phrased("칠곡점이 제일 안 남아요. 지난달보다 12%p 떨어졌습니다.")
    assert answer.text == baseline.text, "계산하지 않은 숫자가 답변으로 나갔다"


def test_a_refusal_is_never_rephrased() -> None:
    """🔒 거절은 **권한에 대한 진술**이다 — 말투를 부드럽게 하면 뜻이 바뀐다.

    *"권한이 없어요"* 가 *"곧 보여드릴게요"* 가 되면 점주는 기다린다.
    """
    phraser = FakePhraser("곧 보여드릴게요.")
    use_case = AnswerStoreQueryUseCase(
        reader=FakeReader(),
        classifier=FakeClassifier(ClassifiedIntent(QueryIntent.OUT_OF_SCOPE, ())),
        phrasing=phraser,
    )
    answer = use_case.execute(question="급여 얼마?", scope=_SCOPE, business_date=_TODAY)
    assert answer.kind is AnswerKind.REFUSAL
    assert answer.refusal_reason is RefusalReason.OUT_OF_SCOPE
    assert phraser.seen == [], "거절이 모델에게 넘어갔다"


def test_an_unknown_is_never_rephrased() -> None:
    """UNKNOWN 은 **부재에 대한 진술**이다 — 같은 이유로 넘기지 않는다."""
    phraser = FakePhraser("자료를 찾아볼게요!")
    use_case = AnswerStoreQueryUseCase(
        reader=FakeReader(
            margin_rates=ReadResult(ObservationStatus.UNKNOWN, ()),
        ),
        classifier=FakeClassifier(ClassifiedIntent(QueryIntent.MARGIN_RANKING, ())),
        phrasing=phraser,
    )
    answer = use_case.execute(question="어디가 제일 안 남아요", scope=_SCOPE, business_date=_TODAY)
    assert answer.kind is AnswerKind.UNKNOWN
    assert phraser.seen == []


def test_a_silent_phraser_leaves_the_computed_sentence() -> None:
    """`None` 은 정상 응답이다 — 모델이 막히거나 죽으면 계산된 문장이 나간다."""
    baseline, _ = _run(QueryIntent.MARGIN_RANKING)
    for value in (None, "", "   "):
        answer, _ = _phrased(value)
        assert answer.text == baseline.text


def test_without_a_phraser_nothing_changes() -> None:
    """🔒 키가 없는 환경(로컬·CI)에서도 이 표면은 **답을 한다**."""
    answer, _ = _run(QueryIntent.MARGIN_RANKING)
    assert answer.kind is AnswerKind.ANSWER
    assert "칠곡점" in answer.text
