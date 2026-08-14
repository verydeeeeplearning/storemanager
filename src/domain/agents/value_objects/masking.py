"""쿼리 마스킹 정책 — 매장 식별정보의 외부 유출을 막는 순수 규칙.

설계서 §5: 마스킹은 프롬프트가 아니라 코드로 강제한다. 검색어에 사업자번호·상호·
상세주소가 섞이면 외부(Tavily)로 나가기 전에 차단한다.

이 모듈은 순수하다 — 무엇이 민감한지(매장별 상호·주소)는 호출자가 넘긴다. 규칙만
여기 있고, 그 규칙에 넣을 값(프로필)은 바깥 계층이 결선한다.

판단은 **보수적**이다. 애매하면 통과가 아니라 차단이다 — 식별정보가 한 번 새면
되돌릴 수 없다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

# 사업자등록번호: 3-2-5 열 자리(하이픈은 선택). 매장별 용어 없이 패턴만으로 막는다.
# 전화번호 등 다른 열 자리도 함께 걸리지만, 그것도 식별정보이므로 막는 편이 안전하다.
_BUSINESS_NUMBER = re.compile(r"\d{3}-?\d{2}-?\d{5}")

REASON_BUSINESS_NUMBER = "business_number"
REASON_STORE_IDENTIFIER = "store_identifier"


def query_reveals_identity(query: str, *, sensitive_terms: Iterable[str]) -> str | None:
    """검색어가 매장 식별정보를 드러내면 그 사유를, 아니면 None.

    사유는 두 가지다 — 사업자번호 패턴(`business_number`)이거나, 매장별 민감
    용어(상호·상세주소) 포함(`store_identifier`).
    """
    if _BUSINESS_NUMBER.search(query):
        return REASON_BUSINESS_NUMBER

    lowered = query.casefold()
    for term in sensitive_terms:
        normalized = term.strip().casefold()
        if normalized and normalized in lowered:
            return REASON_STORE_IDENTIFIER
    return None


REDACTION = "███"


def redact_identity(text: str) -> str:
    """텍스트에서 사업자번호 패턴을 가린다.

    출력 경계의 방어선이다 — 마스킹이 검색어 유입을 막는다면, 이건 모델 산출물에
    식별정보가 섞여 나가는 것을 막는다(심층 방어). 매장별 상호·주소는 문맥이라
    여기서 일괄로 가리지 않는다(오탐이 응답을 훼손하므로). 패턴이 확실한
    사업자번호만 가린다.
    """
    return _BUSINESS_NUMBER.sub(REDACTION, text)
