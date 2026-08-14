"""출처 등급 정책 — 순수 코어.

설계서 §5: 1차 정부·법령 원문 / 2차 공공기관 안내 / 3차 언론 / 배제 블로그·커뮤니티·
AI 요약. 3차 이하만 나오면 `미확인`을 반환한다. 여기서는 URL→등급 분류와 "낮은
등급만 있는가" 판정의 순수 규칙만 검증한다.

보수적으로 판단한다 — 모르는 출처는 신뢰(1차)가 아니라 배제로 떨어뜨린다.
"""

from src.domain.agents.value_objects.source_tier import (
    SourceTier,
    classify_source,
    only_low_tier,
)


class TestClassifyPrimary:
    def test_law_go_kr_is_primary(self) -> None:
        assert classify_source("https://www.law.go.kr/법령/식품위생법") is SourceTier.PRIMARY

    def test_go_kr_government_is_primary(self) -> None:
        assert classify_source("https://mfds.go.kr/notice/123") is SourceTier.PRIMARY


class TestClassifySecondary:
    def test_public_institution_or_kr_is_secondary(self) -> None:
        assert classify_source("https://sbiz.or.kr/guide") is SourceTier.SECONDARY

    def test_public_portal_is_secondary(self) -> None:
        assert classify_source("https://www.gov.kr/portal/main") is SourceTier.SECONDARY


class TestClassifyTertiary:
    def test_news_domain_is_tertiary(self) -> None:
        assert classify_source("https://www.hani.co.kr/arti/economy/123.html") is (
            SourceTier.TERTIARY
        )

    def test_press_com_is_tertiary(self) -> None:
        assert classify_source("https://news.example.com/article") is SourceTier.TERTIARY


class TestClassifyExcluded:
    def test_blog_is_excluded(self) -> None:
        assert classify_source("https://blog.naver.com/someone/123") is SourceTier.EXCLUDED

    def test_community_is_excluded(self) -> None:
        assert classify_source("https://cafe.daum.net/board/xyz") is SourceTier.EXCLUDED

    def test_unknown_source_is_excluded_not_trusted(self) -> None:
        # 모르는 출처는 신뢰가 아니라 배제로 떨어뜨린다(보수적).
        assert classify_source("https://random-site.xyz/page") is SourceTier.EXCLUDED

    def test_malformed_url_is_excluded(self) -> None:
        assert classify_source("not a url") is SourceTier.EXCLUDED


class TestOnlyLowTier:
    def test_empty_is_low_tier(self) -> None:
        # 출처가 없으면 근거가 없는 것 — 미확인으로 본다.
        assert only_low_tier([]) is True

    def test_all_tertiary_is_low_tier(self) -> None:
        assert only_low_tier([SourceTier.TERTIARY, SourceTier.EXCLUDED]) is True

    def test_one_primary_lifts_above_low_tier(self) -> None:
        assert only_low_tier([SourceTier.EXCLUDED, SourceTier.PRIMARY]) is False

    def test_one_secondary_lifts_above_low_tier(self) -> None:
        assert only_low_tier([SourceTier.TERTIARY, SourceTier.SECONDARY]) is False
