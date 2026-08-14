"""쿼리 마스킹 정책 — 순수 코어.

외부(Tavily)로 나가는 검색어에 매장 식별정보가 있으면 차단한다. 이 정책은
프롬프트가 아니라 코드로 강제된다(설계서 §5). 여기서는 순수 함수만 검증하고,
런타임 결선(미들웨어)은 통합 테스트에서 확인한다.

보수적으로 판단한다 — 애매하면 통과가 아니라 차단이다. 식별정보가 한 번이라도
새면 되돌릴 수 없기 때문이다.
"""

from src.domain.agents.value_objects.masking import query_reveals_identity, redact_identity


class TestBusinessNumberIsAlwaysBlocked:
    def test_dashed_business_number_is_blocked(self) -> None:
        assert query_reveals_identity("사업자 123-45-67890 영업시간", sensitive_terms=()) == (
            "business_number"
        )

    def test_bare_business_number_is_blocked(self) -> None:
        assert query_reveals_identity("1234567890 게시 의무", sensitive_terms=()) == (
            "business_number"
        )

    def test_business_number_needs_no_store_terms(self) -> None:
        # 사업자번호는 매장별 용어 목록 없이도 패턴만으로 막힌다.
        assert query_reveals_identity("123-45-67890", sensitive_terms=()) is not None


class TestStoreIdentifiersAreBlocked:
    def test_store_name_substring_is_blocked(self) -> None:
        assert (
            query_reveals_identity("행복카페 영업시간 게시 의무", sensitive_terms=("행복카페",))
            == "store_identifier"
        )

    def test_detailed_address_token_is_blocked(self) -> None:
        assert (
            query_reveals_identity(
                "서울시 강남구 테헤란로 123 카페 규정",
                sensitive_terms=("서울시 강남구 테헤란로 123",),
            )
            == "store_identifier"
        )

    def test_latin_term_matches_case_insensitively(self) -> None:
        assert (
            query_reveals_identity("HappyCafe opening hours", sensitive_terms=("happycafe",))
            == "store_identifier"
        )

    def test_blank_terms_are_ignored(self) -> None:
        # 빈/공백 용어가 모든 질의를 차단하면 안 된다.
        assert query_reveals_identity("영업시간 게시 의무", sensitive_terms=("", "   ")) is None


class TestRedactIdentity:
    def test_business_number_is_masked(self) -> None:
        assert "123-45-67890" not in redact_identity("사업자 123-45-67890 입니다")

    def test_bare_business_number_is_masked(self) -> None:
        assert "1234567890" not in redact_identity("번호 1234567890")

    def test_clean_text_is_unchanged(self) -> None:
        assert redact_identity("영업시간 게시 안내") == "영업시간 게시 안내"


class TestGenericQueriesPass:
    def test_clean_query_is_allowed(self) -> None:
        assert (
            query_reveals_identity(
                "소상공인 영업시간 게시 의무 법령", sensitive_terms=("행복카페",)
            )
            is None
        )

    def test_no_terms_and_clean_query_is_allowed(self) -> None:
        assert query_reveals_identity("휴게음식점 위생 기준", sensitive_terms=()) is None
