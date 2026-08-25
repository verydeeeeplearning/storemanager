"""화면이 **권하는 질문**을 분류기가 실제로 라우팅하는가 (PLAN_55 Phase 5.C · SPEC v2 §12).

## 🔴 왜 이 센서가 생겼나 (실측 2026-08-25)

`web/lib/assistant-suggestions.ts` 머리말이 이렇게 적고 있었다:

> 🔒 **답할 수 있는 것만 넣는다.** … `assistant-suggestions.test.ts` 가 그것을 고정한다.

**그 파일은 없었다.** 그리고 있었더라도 못 했다 — 제안 목록은 TypeScript 인데 분류기는
**Python** 이라, `.ts` 테스트가 닿을 수 있는 곳이 아니다. 주석이 이름을 댄 보증이
존재하지 않았고, 존재할 수도 없는 모양이었다.

## 🔒 무엇이 조용히 깨지나

칩 문구를 다듬는 것은 **웹 파일 한 줄 편집**이다. 그 한 줄이 분류기의 어휘 밖으로
나가면 화면은 여전히 칩을 그리고, 누르면 *"무엇을 물으시는지 잘 모르겠어요"* 가 온다.
빌드도 타입체크도 웹 유닛도 통과한다 — 두 목록이 **다른 언어에 살기 때문**이다.

점주가 처음 누르는 것이 정확히 이 칩이므로, 여기서의 실패는 첫인상 전체다.

⚠️ 이 센서는 **분류까지만** 잰다. 답 문장과 숫자는 조회 결과에서 나오고 그것은
   `test/unit/application/test_answer_store_query.py` 가 소유한다.
"""

from __future__ import annotations

import re
from pathlib import Path

from src.domain.entities.assistant import QueryScope
from src.domain.interfaces.ports import QueryIntent
from src.infrastructure.assistant.keyword_classifier import KeywordIntentClassifier

ROOT = Path(__file__).resolve().parents[3]
SUGGESTIONS = ROOT / "web" / "lib" / "assistant-suggestions.ts"

#: 분류기가 이 셋 중 하나를 내면 화면은 **답 대신 사과**를 띄운다.
_UNANSWERABLE = frozenset(
    {QueryIntent.UNCLEAR, QueryIntent.OUT_OF_SCOPE, QueryIntent.UNKNOWN_STORE}
)

_CHIP_RE = re.compile(r"\{\s*text:\s*'([^']+)'\s*\}")


def _chips() -> tuple[str, ...]:
    source = SUGGESTIONS.read_text(encoding="utf-8")
    found = tuple(_CHIP_RE.findall(source))
    # 🔒 **열거 도구를 믿지 않는다.** 정규식이 형태를 놓치면 0건이 되고, 0건은 아래
    #    검사를 전부 공허하게 통과시킨다(`grep-shaped-conclusions`). 그래서 **다른
    #    방법으로** 센 개수와 맞춰 본다 — 목록 블록만 잘라 내 그 안의 `text:` 를 센다.
    #
    # ⚠️ 파일 전체에서 `text:` 를 세면 안 된다. 타입 선언(`readonly text: string;`)이
    #    함께 걸려 6 대신 7 이 나온다 — 설명·선언이 대상 안에 산다.
    body = source[source.index("ASSISTANT_SUGGESTIONS") : source.index("export function")]
    assert len(found) == body.count("text:"), (
        f"칩 추출이 형태를 놓쳤다: 정규식 {len(found)}개 vs 블록 {body.count('text:')}개. "
        "따옴표나 객체 모양이 바뀌었으면 _CHIP_RE 를 고쳐라."
    )
    return found


def _classify(question: str) -> QueryIntent:
    scope = QueryScope(tenant_id="t-demo", store_ids=("s-1",))
    # 🔒 매장 목록을 비워 둔다 — 칩 중 매장 이름을 부르는 것이 없기 때문이고,
    #    그 전제는 아래 `test_no_chip_names_a_specific_store` 가 지킨다.
    return KeywordIntentClassifier().classify(question, scope, ()).intent


def test_every_suggested_question_routes_to_a_real_query() -> None:
    """🔴 화면이 권한 질문에 *"모르겠어요"* 가 오면 그것은 제품의 첫인상이다."""

    unanswerable = [chip for chip in _chips() if _classify(chip) in _UNANSWERABLE]
    assert unanswerable == [], (
        f"화면이 권하는데 분류기가 못 알아듣는 질문: {unanswerable}. "
        "칩 문구를 고쳤으면 분류기 어휘도 함께 넓혀라 — 둘은 다른 언어에 산다."
    )


def test_the_chip_list_is_not_empty() -> None:
    """🔒 양성 대조 — 위 검사가 빈 목록을 훑고 있는 것이 아니다."""

    chips = _chips()
    assert len(chips) >= 6
    assert all(chip.strip() for chip in chips)


def test_an_unanswerable_question_really_is_rejected() -> None:
    """🔒 양성 대조 — 분류기가 *무엇이든* 통과시키는 것이 아니다.

    이것이 없으면 `test_every_suggested_question_routes_to_a_real_query` 는
    "분류기가 UNCLEAR 를 내는 법이 없다" 와 구별되지 않는다.
    """

    assert _classify("오늘 날씨 어때요?") is QueryIntent.UNCLEAR
    assert _classify("이번 달 급여 얼마 나가요?") is QueryIntent.OUT_OF_SCOPE


def test_no_chip_names_a_specific_store() -> None:
    """🔒 위 `_classify` 가 매장 목록을 비워 두는 **전제**를 지킨다.

    칩이 *"칠곡점 마진"* 처럼 이름을 부르기 시작하면 빈 목록에서는 `UNKNOWN_STORE` 가
    되어 이 스위트가 빨개진다 — 그때 고칠 곳은 칩이 아니라 이 테스트의 전제다.
    """

    store_like = re.compile(r"[가-힣]{2,}점(?![주포])")
    named = [chip for chip in _chips() if store_like.search(chip)]
    assert named == [], (
        f"칩이 매장 이름을 부른다: {named}. `_classify` 에 실제 매장 목록을 넘겨야 한다."
    )
