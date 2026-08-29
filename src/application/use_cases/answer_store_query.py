"""점주의 질문 하나에 답한다 (PLAN_55 Phase 5.B · SPEC_에이전트_대화표면_v2).

🔴 **모델은 숫자를 만들지 않는다.** 모델의 일은 질문을 열거된 조회(`QueryIntent`)로 옮기는
   데서 끝나고, 수치는 전부 여기서 조회 결과로부터 계산된다. 그래서 답에 들어간 숫자는
   *반드시* 계산된 것이다 — 근거 없는 단정이 프롬프트가 아니라 **구조로** 불가능하다.

✅ **문장은 2026-08-29 에 열렸다** (PLAN_60 P5.1). 계산이 끝난 뒤 `phrasing` 이 그 문장을
   사람의 말로 다시 쓴다. 🔒 **보장은 프롬프트로 옮겨 가지 않았다** — 다시 쓴 문장은
   `numeric_citation` 이 검사하고, 계산하지 않은 숫자가 하나라도 있으면 **버린다**.
   즉 모델은 숫자를 만들 기회가 없고, 만들어 봐야 나가지 못한다.

⚠️ **거절과 UNKNOWN 은 다시 쓰지 않는다.** 그것은 권한·부재에 대한 진술이라 말투를
   부드럽게 하면 뜻이 바뀐다 — *"권한이 없어요"* 가 *"곧 보여드릴게요"* 가 된다.

🔒 **거절은 축소가 아니다.** 범위 밖 매장을 조용히 빼고 다른 매장 답을 주면 점주는 그 답을
   그 매장 것으로 읽는다. 그래서 `narrow()` 는 *"안 찍었을 때"* 에만 쓰고, 명시적으로 찍은
   매장이 범위 밖이면 **거절**한다.

🔒 **표준의 정의를 새로 만들지 않는다.** *"표준"* 은 `MarginPeerBaselineDTO` 가 이미
   **다른 매장들의 중앙값**으로 정의했다. 여기서 평균을 쓰면 같은 화면과 같은 대화가 서로
   다른 "표준"을 말하고, 그 불일치는 점주가 둘을 나란히 볼 때만 드러난다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from statistics import median

from src.domain.entities.assistant import (
    AnswerKind,
    Evidence,
    EvidenceColumn,
    EvidenceKind,
    EvidenceLink,
    EvidenceTable,
    ObservationStatus,
    QueryAnswer,
    QueryScope,
    RefusalReason,
)
from src.domain.interfaces.ports import (
    AnswerPhrasingPort,
    ClassifiedIntent,
    MenuCostLine,
    QueryIntent,
    QueryIntentClassifierPort,
    ReadResult,
    StoreMarginRate,
    StoreQueryReaderPort,
)
from src.domain.services.numeric_citation import cited_numbers, uncited_numbers

_MARGIN_SCREEN = "/store/margin"
_TODAY_SCREEN = "/today"
_STORES_SCREEN = "/settings/stores"

#: 🔒 계산식을 **문장으로** 적는다. 숫자만 보이면 점주는 그것이 어떻게 나왔는지 모르고,
#:    그러면 틀렸을 때 틀린 줄도 모른다(사용자 결정 2026-08-25).
_MARGIN_FORMULA = "공헌이익률 = (매출 − 직접원가) ÷ 매출"
_COST_FORMULA = "원가율 = 직접원가 ÷ 판매가"

#: UNKNOWN 문구는 사유마다 다르다 — *"확인 못 했다"* 만으로는 점주가 무엇을 해야 할지 모른다.
_UNKNOWN_READ = "지금은 확인이 어려워요. 필요한 자료를 다 읽지 못했어요."
_UNKNOWN_UNCLEAR = "무엇을 물으시는지 잘 모르겠어요. 매장 이름이나 보고 싶은 것을 알려 주세요."
_UNKNOWN_NO_STORE = "아직 등록된 매장이 없어요."
_UNKNOWN_PICK_STORE = "어느 매장을 볼까요? 매장 이름을 함께 알려 주세요."
_UNKNOWN_STORE_NAME = (
    "그런 이름의 매장을 찾지 못했어요. 관리 중인 매장 이름으로 다시 물어봐 주세요."
)
_UNKNOWN_TOO_FEW = "비교할 매장이 한 곳뿐이라 순위를 낼 수 없어요."


def _pct(rate: float) -> str:
    return f"{rate * 100:.1f}%"


def _pp(delta: float) -> str:
    return f"{abs(delta) * 100:.1f}%p"


def _won(amount: int) -> str:
    return f"{amount:,}"


@dataclass(frozen=True, slots=True)
class AnswerStoreQueryUseCase:
    """대화 표면의 유일한 진입점. 🔒 포트에만 의존한다(Clean Arch)."""

    reader: StoreQueryReaderPort
    classifier: QueryIntentClassifierPort
    phrasing: AnswerPhrasingPort | None = None
    """계산이 끝난 뒤 문장을 다시 쓴다. 🔒 `None` 이면 결정론적 문장 그대로 — 키가 없는
    환경(로컬·CI)에서도 이 표면은 답을 한다."""

    def execute(self, *, question: str, scope: QueryScope, business_date: date) -> QueryAnswer:
        return self._phrase(question, self._answer(question, scope, business_date))

    def _answer(self, question: str, scope: QueryScope, business_date: date) -> QueryAnswer:
        if not scope.store_ids:
            # 매장이 하나도 없으면 조회할 것이 없다 — 리더를 건드리지 않는다.
            return QueryAnswer(kind=AnswerKind.UNKNOWN, text=_UNKNOWN_NO_STORE)

        stores = self.reader.list_stores(scope)
        intent = self.classifier.classify(question, scope, stores.rows)

        refusal = self._refuse_if_needed(intent, scope)
        if refusal is not None:
            return refusal

        names = {s.store_id: s.name for s in stores.rows}
        targets = scope.narrow(intent.store_ids)

        match intent.intent:
            case QueryIntent.STORE_LIST:
                return self._store_list(stores)
            case QueryIntent.STORE_MARGIN:
                return self._store_margin(scope, targets, business_date, names)
            case QueryIntent.MARGIN_RANKING:
                return self._ranking(scope, targets, business_date, names)
            case QueryIntent.MARGIN_CAUSE:
                return self._cause(scope, targets, business_date, names)
            case _:
                return self._open_cases(scope, targets)

    # ── 문장 다시 쓰기 ───────────────────────────────────────────────────────

    def _phrase(self, question: str, answer: QueryAnswer) -> QueryAnswer:
        """🔒 **숫자가 정해진 뒤**에만 부른다 — 그것이 이 단계가 안전한 유일한 이유다."""
        if self.phrasing is None or answer.kind is not AnswerKind.ANSWER:
            # ⚠️ 거절·UNKNOWN 은 넘기지 않는다(위 모듈 docstring 참조).
            return answer
        rewritten = self.phrasing.rephrase(question=question, answer=answer)
        if rewritten is None or not rewritten.strip():
            return answer
        if uncited_numbers(rewritten, cited_numbers(answer)):
            # 🔴 여기서 조용히 통과시키면 점주가 **지어낸 숫자를 우리 계산으로 읽는다.**
            #    되돌아가는 대가는 문장이 딱딱해지는 것뿐이다 — 두 대가는 비교 대상이 아니다.
            #    (어떤 숫자가 걸렸는지는 어댑터가 로그로 남긴다 — 도메인은 로깅하지 않는다.)
            return answer
        return replace(answer, text=rewritten.strip())

    # ── 거절 ─────────────────────────────────────────────────────────────────

    def _refuse_if_needed(self, intent: ClassifiedIntent, scope: QueryScope) -> QueryAnswer | None:
        if intent.intent is QueryIntent.OUT_OF_SCOPE:
            return QueryAnswer(
                kind=AnswerKind.REFUSAL,
                # 🔒 능력이 아니라 **권한**이다. *"못 해요"* 는 고장으로 읽힌다.
                text="그건 제가 답하지 않습니다. 해당 화면에서 확인하실 수 있어요.",
                refusal_reason=RefusalReason.OUT_OF_SCOPE,
            )
        if intent.intent is QueryIntent.UNCLEAR:
            return QueryAnswer(kind=AnswerKind.UNKNOWN, text=_UNKNOWN_UNCLEAR)
        if intent.intent is QueryIntent.UNKNOWN_STORE:
            # 🔴 *"강남점 마진 알려줘"* 에 12곳 순위를 돌려주던 것을 막는다(실측 2026-08-25).
            #    이것이 바로 UNCLEAR 규칙이 겨냥한 실패 모양이다 — 틀린 답이 아니라
            #    **다른 질문에 대한 맞는 답**이라 점주가 알아채지 못한다.
            return QueryAnswer(kind=AnswerKind.UNKNOWN, text=_UNKNOWN_STORE_NAME)
        if any(not scope.permits(sid) for sid in intent.store_ids):
            return QueryAnswer(
                kind=AnswerKind.REFUSAL,
                # 🔒 매장 id 를 문장에 싣지 않는다 — 존재 여부 자체를 흘리지 않는다.
                text="그 매장은 조회 권한이 없어요.",
                refusal_reason=RefusalReason.FOREIGN_STORE,
            )
        return None

    # ── T1 ───────────────────────────────────────────────────────────────────

    def _store_list(self, stores: ReadResult) -> QueryAnswer:
        if stores.status is ObservationStatus.UNKNOWN:
            return QueryAnswer(kind=AnswerKind.UNKNOWN, text=_UNKNOWN_READ)
        if not stores.rows:
            return QueryAnswer(kind=AnswerKind.UNKNOWN, text=_UNKNOWN_NO_STORE)
        listed = " · ".join(s.name for s in stores.rows)
        return QueryAnswer(
            kind=AnswerKind.ANSWER,
            text=f"관리 중인 매장은 {len(stores.rows)}곳입니다 — {listed}.",
            evidence=Evidence(
                kind=EvidenceKind.ROWS,
                summary=f"매장 {len(stores.rows)}곳",
                links=(EvidenceLink("매장 목록", _STORES_SCREEN),),
            ),
        )

    def _store_margin(
        self,
        scope: QueryScope,
        targets: tuple[str, ...],
        business_date: date,
        names: dict[str, str],
    ) -> QueryAnswer:
        if len(targets) != 1:
            return QueryAnswer(kind=AnswerKind.UNKNOWN, text=_UNKNOWN_PICK_STORE)
        # 🔒 한 매장만 물어도 **전 매장을 읽는다** — "표준"은 다른 매장들에서만 나온다.
        rates = self.reader.margin_rates(scope, scope.store_ids, business_date)
        if rates.status is ObservationStatus.UNKNOWN:
            return QueryAnswer(kind=AnswerKind.UNKNOWN, text=_UNKNOWN_READ)

        target_id = targets[0]
        mine = next((r for r in rates.rows if r.store_id == target_id), None)
        if mine is None:
            return QueryAnswer(
                kind=AnswerKind.ANSWER,
                text=(
                    # 🔴 `%-m` 은 POSIX 확장이라 **Windows 에서 ValueError** 다(실측 2026-08-25).
                    #    서식 지시자를 쓰지 않고 정수로 만든다.
                    f"{names.get(target_id, '해당 매장')}은 "
                    f"{business_date.month}월 {business_date.day}일 "
                    "마진을 계산할 자료가 아직 없어요."
                ),
                evidence=Evidence(
                    kind=EvidenceKind.ROWS,
                    summary="매출·원가 입력 없음",
                    links=(EvidenceLink("마진 분석", _MARGIN_SCREEN),),
                ),
            )

        peers = [r.margin_rate for r in rates.rows if r.store_id != target_id]
        text = f"{mine.name} 공헌이익률은 {_pct(mine.margin_rate)} 입니다."
        if peers:
            standard = median(peers)
            gap = mine.margin_rate - standard
            direction = "낮습니다" if gap < 0 else "높습니다"
            text = (
                f"{mine.name} 공헌이익률이 {_pct(mine.margin_rate)} 로 "
                f"다른 {len(peers)}곳 중앙값 {_pct(standard)} 보다 {_pp(gap)} {direction}."
            )
        return QueryAnswer(
            kind=AnswerKind.ANSWER,
            text=text,
            evidence=self._rate_evidence(rates.rows, business_date, highlight=target_id),
        )

    def _open_cases(self, scope: QueryScope, targets: tuple[str, ...]) -> QueryAnswer:
        cases = self.reader.open_cases(scope, targets)
        if cases.status is ObservationStatus.UNKNOWN:
            return QueryAnswer(kind=AnswerKind.UNKNOWN, text=_UNKNOWN_READ)
        link = EvidenceLink("오늘 할 일", _TODAY_SCREEN)
        if not cases.rows:
            # 🔒 전수 확인된 빈 결과는 **답이다**. 근거는 *"어디를 봤는지"* 다.
            return QueryAnswer(
                kind=AnswerKind.ANSWER,
                text=f"지금 볼 일은 없어요. 매장 {len(targets)}곳을 모두 확인했습니다.",
                evidence=Evidence(
                    kind=EvidenceKind.ROWS,
                    summary=f"매장 {len(targets)}곳 · 미해결 0건",
                    links=(link,),
                ),
            )
        head = cases.rows[0]
        more = f" 외 {len(cases.rows) - 1}건" if len(cases.rows) > 1 else ""
        return QueryAnswer(
            kind=AnswerKind.ANSWER,
            text=f"지금 볼 일이 {len(cases.rows)}건 있어요 — {head.title}{more}.",
            evidence=Evidence(
                kind=EvidenceKind.ROWS,
                summary=f"미해결 {len(cases.rows)}건",
                links=(link,),
            ),
        )

    # ── T2 — 화면이 못 하는 일 ───────────────────────────────────────────────

    def _ranking(
        self,
        scope: QueryScope,
        targets: tuple[str, ...],
        business_date: date,
        names: dict[str, str],
    ) -> QueryAnswer:
        rates = self.reader.margin_rates(scope, scope.store_ids, business_date)
        if rates.status is ObservationStatus.UNKNOWN:
            return QueryAnswer(kind=AnswerKind.UNKNOWN, text=_UNKNOWN_READ)
        if len(rates.rows) < 2:
            # 🔒 비교 대상이 하나면 *"제일 나쁘다"* 는 공허하게 참이다.
            return QueryAnswer(kind=AnswerKind.UNKNOWN, text=_UNKNOWN_TOO_FEW)

        ordered = sorted(rates.rows, key=lambda r: r.margin_rate)
        worst, best = ordered[0], ordered[-1]
        spread = best.margin_rate - worst.margin_rate
        highlight = targets[0] if len(targets) == 1 else worst.store_id
        return QueryAnswer(
            kind=AnswerKind.ANSWER,
            text=(
                f"매장 {len(ordered)}곳 중 {worst.name}이 {_pct(worst.margin_rate)} 로 "
                f"가장 낮고, 가장 높은 {best.name}({_pct(best.margin_rate)})과 "
                f"{_pp(spread)} 차이입니다."
            ),
            evidence=self._rate_evidence(ordered, business_date, highlight=highlight),
        )

    def _cause(
        self,
        scope: QueryScope,
        targets: tuple[str, ...],
        business_date: date,
        names: dict[str, str],
    ) -> QueryAnswer:
        if len(targets) != 1:
            # 매장이 하나뿐이면 `narrow([])` 가 그 하나를 돌려주므로 여기 오지 않는다.
            return QueryAnswer(kind=AnswerKind.UNKNOWN, text=_UNKNOWN_PICK_STORE)
        target_id = targets[0]
        lines = self.reader.menu_costs(scope, target_id, business_date)
        if lines.status is ObservationStatus.UNKNOWN:
            return QueryAnswer(kind=AnswerKind.UNKNOWN, text=_UNKNOWN_READ)
        priced = [line for line in lines.rows if line.sell_price_krw > 0]
        if not priced:
            return QueryAnswer(
                kind=AnswerKind.ANSWER,
                text=f"{names.get(target_id, '해당 매장')}은 원가가 입력된 메뉴가 없어요.",
                evidence=Evidence(
                    kind=EvidenceKind.ROWS,
                    summary="원가 입력 0건",
                    links=(EvidenceLink("마진 분석", _MARGIN_SCREEN),),
                ),
            )
        worst = max(priced, key=lambda line: line.unit_cost_krw / line.sell_price_krw)
        rate = worst.unit_cost_krw / worst.sell_price_krw
        return QueryAnswer(
            kind=AnswerKind.ANSWER,
            text=(
                f"{names.get(target_id, '해당 매장')}에서 원가율이 가장 높은 메뉴는 "
                f"{worst.name}({_pct(rate)})입니다. 판매가 {_won(worst.sell_price_krw)}원에 "
                f"직접원가가 {_won(worst.unit_cost_krw)}원이에요."
            ),
            evidence=self._cost_evidence(priced, target_id, names),
        )

    # ── 근거 조립 ────────────────────────────────────────────────────────────

    def _rate_evidence(
        self, rows: Sequence[StoreMarginRate], business_date: date, *, highlight: str
    ) -> Evidence:
        ordered = list(rows)
        index = next((i for i, r in enumerate(ordered) if r.store_id == highlight), None)
        return Evidence(
            kind=EvidenceKind.COMPUTATION,
            summary=f"매장 {len(ordered)}곳 공헌이익률 비교 · {business_date.isoformat()}",
            method=_MARGIN_FORMULA,
            table=EvidenceTable(
                columns=(
                    EvidenceColumn("매장"),
                    EvidenceColumn("매출", numeric=True),
                    EvidenceColumn("직접원가", numeric=True),
                    EvidenceColumn("공헌이익률", numeric=True),
                ),
                rows=tuple(
                    (r.name, _won(r.revenue_krw), _won(r.direct_cost_krw), _pct(r.margin_rate))
                    for r in ordered
                ),
                highlight_row=index,
            ),
            links=(EvidenceLink("마진 분석", _MARGIN_SCREEN),),
        )

    def _cost_evidence(
        self, lines: Sequence[MenuCostLine], store_id: str, names: dict[str, str]
    ) -> Evidence:
        ordered = sorted(
            lines, key=lambda line: line.unit_cost_krw / line.sell_price_krw, reverse=True
        )
        return Evidence(
            kind=EvidenceKind.COMPUTATION,
            summary=f"{names.get(store_id, '해당 매장')} 메뉴 {len(ordered)}종 원가율",
            method=_COST_FORMULA,
            table=EvidenceTable(
                columns=(
                    EvidenceColumn("메뉴"),
                    EvidenceColumn("판매가", numeric=True),
                    EvidenceColumn("직접원가", numeric=True),
                    EvidenceColumn("원가율", numeric=True),
                    EvidenceColumn("판매량", numeric=True),
                ),
                rows=tuple(
                    (
                        line.name,
                        _won(line.sell_price_krw),
                        _won(line.unit_cost_krw),
                        _pct(line.unit_cost_krw / line.sell_price_krw),
                        _won(line.units_sold),
                    )
                    for line in ordered
                ),
                highlight_row=0,
            ),
            links=(EvidenceLink("마진 분석", _MARGIN_SCREEN),),
        )
