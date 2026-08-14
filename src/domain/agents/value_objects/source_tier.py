"""출처 등급 정책 — URL을 신뢰 등급으로 가르는 순수 규칙.

설계서 §5: 1차 정부·법령 원문 / 2차 공공기관 안내 / 3차 언론 / 배제 블로그·커뮤니티·
AI 요약. 3차 이하만 나오면 `미확인`이다.

판단은 **보수적**이다 — 모르는 출처는 신뢰(1차)가 아니라 배제로 떨어뜨린다. 근거의
등급을 과대평가하면 약한 출처가 판정을 통과시켜 알림의 신뢰가 무너진다.
"""

from __future__ import annotations

from collections.abc import Iterable
from enum import Enum
from urllib.parse import urlparse


class SourceTier(Enum):
    """출처 신뢰 등급. 값이 클수록 신뢰가 낮다."""

    PRIMARY = "primary"  # 정부·법령 원문
    SECONDARY = "secondary"  # 공공기관 안내
    TERTIARY = "tertiary"  # 언론
    EXCLUDED = "excluded"  # 블로그·커뮤니티·AI 요약·미상


# 배제 우선 — 블로그·커뮤니티는 host가 .go.kr여도 아니지만, 실무상 별도 도메인이라
# 먼저 걸러도 안전하다. 명시 배제 호스트/서브도메인.
_EXCLUDED_MARKERS = ("blog.", "cafe.", "tistory.", "brunch.", "medium.", "youtube.", "namu.")

# 언론(3차). 대표 도메인 + 일반 뉴스 서브도메인.
_TERTIARY_MARKERS = (".co.kr", "news.", "yna.co.kr", "chosun.com", "hani.co.kr")

# 공공기관(2차). 정부 포털·공공기관.
_SECONDARY_HOSTS = ("gov.kr", "or.kr")

# 정부·법령(1차).
_PRIMARY_HOSTS = ("go.kr", "law.go.kr", "assembly.go.kr")


def classify_source(url: str) -> SourceTier:
    """URL 하나를 출처 등급으로 가른다. 판별 불가·미상은 배제."""
    host = urlparse(url).hostname
    if not host:
        return SourceTier.EXCLUDED
    host = host.lower()

    if any(marker in host for marker in _EXCLUDED_MARKERS):
        return SourceTier.EXCLUDED
    # 1차·2차를 언론보다 먼저 본다 — go.kr/or.kr은 .co.kr 언론 규칙과 겹치지 않는다.
    if any(host == h or host.endswith("." + h) for h in _PRIMARY_HOSTS):
        return SourceTier.PRIMARY
    if any(host == h or host.endswith("." + h) for h in _SECONDARY_HOSTS):
        return SourceTier.SECONDARY
    if any(marker in host for marker in _TERTIARY_MARKERS):
        return SourceTier.TERTIARY
    return SourceTier.EXCLUDED


def only_low_tier(tiers: Iterable[SourceTier]) -> bool:
    """3차 이하(언론·배제)만 있으면 True. 1차·2차가 하나라도 있으면 False.

    빈 목록도 True다 — 출처가 없으면 근거가 없는 것이고, 그것은 미확인이다.
    """
    return all(tier in (SourceTier.TERTIARY, SourceTier.EXCLUDED) for tier in tiers)
