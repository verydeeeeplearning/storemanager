"""검색 결과 값 객체 — 외부 탐색이 돌려주는 근거 후보 하나.

출처 등급 판정(`source_tier`)과 근거 앵커(evidence)의 재료다. url은 등급의 근거이자
사장님이 직접 확인할 수 있는 링크이므로 반드시 있어야 한다.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SearchHit:
    """외부 검색이 돌려준 결과 하나. url은 출처 등급·확인 링크의 근거."""

    url: str
    title: str
    content: str
