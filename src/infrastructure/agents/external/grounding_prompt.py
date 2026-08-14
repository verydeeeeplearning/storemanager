"""근거 대조 프롬프트 — 별도 파일로 둔다.

이 파일만 보면 "검토자에게 무엇이 넘어가는가"를 리뷰할 수 있다. 프롬프트에 claim과
원문 발췌 외에 Analyst의 추론이 새어들어가지 않는지가 이 축의 핵심이므로,
프롬프트를 코드 사이에 흩지 않고 여기 모은다(설계서 7.1).

빌더 시그니처가 claim과 quotes만 받는다 — 추론이 들어갈 자리가 구조적으로 없다.
"""

from __future__ import annotations

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

_SYSTEM = """\
당신은 근거 대조자입니다. 분석가의 판단이 원문에 실제로 근거하는지만 봅니다.

규칙:
- 오직 아래 원문 발췌만 근거로 삼습니다. 세상 지식이나 추측을 더하지 마십시오.
- 주장(claim)이 발췌에서 직접 따라오면 GROUNDED, 아니면 UNGROUNDED입니다.
- 발췌가 주장을 부분적으로만 뒷받침하거나 애매하면 UNGROUNDED입니다.
- 분석가가 왜 그렇게 판단했는지는 주어지지 않습니다. 당신은 원문만 봅니다.

답은 반드시 GROUNDED 또는 UNGROUNDED 한 단어로만 하십시오.
"""


def build_grounding_messages(claim: str, quotes: tuple[str, ...]) -> list[BaseMessage]:
    """claim과 원문 발췌만으로 대조 프롬프트를 만든다."""
    quoted = "\n".join(f"- {quote}" for quote in quotes) if quotes else "(발췌 없음)"
    user = f"주장:\n{claim}\n\n원문 발췌:\n{quoted}\n\nGROUNDED 또는 UNGROUNDED?"
    return [SystemMessage(content=_SYSTEM), HumanMessage(content=user)]


def parse_grounding_verdict(text: str) -> bool:
    """모델 답에서 대조 결과를 읽는다.

    판정이 불명확하면 기각으로 기운다 — 재확인 비용이 오판 비용보다 싸다(설계서 7장).
    'UNGROUNDED'가 'GROUNDED'를 부분 문자열로 포함하므로 부정을 먼저 본다.
    """
    upper = text.strip().upper()
    if "UNGROUNDED" in upper:
        return False
    return "GROUNDED" in upper
