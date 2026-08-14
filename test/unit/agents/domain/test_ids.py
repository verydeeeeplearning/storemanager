"""StoreId / CaseId 불변식.

이 값들은 StoreBackend의 namespace 튜플에 그대로 들어간다.
경로 구분자나 공백이 통과하면 매장 격리가 깨지므로 생성 시점에 막는다.
"""

import pytest
from src.domain.agents.errors import InvalidIdentifierError
from src.domain.agents.value_objects.ids import CaseId, StoreId


class TestStoreId:
    def test_accepts_plain_identifier(self) -> None:
        assert StoreId("store-001").value == "store-001"

    def test_is_frozen(self) -> None:
        store_id = StoreId("store-001")
        with pytest.raises(AttributeError):
            store_id.value = "store-002"  # type: ignore[misc]

    def test_equality_is_by_value(self) -> None:
        assert StoreId("store-001") == StoreId("store-001")
        assert StoreId("store-001") != StoreId("store-002")

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "   ",
            "store/001",
            "store\\001",
            "../other-store",
            "store 001",
            "store\n001",
        ],
        ids=[
            "empty",
            "whitespace-only",
            "forward-slash",
            "backslash",
            "parent-traversal",
            "inner-space",
            "newline",
        ],
    )
    def test_rejects_values_that_could_escape_the_namespace(self, raw: str) -> None:
        with pytest.raises(InvalidIdentifierError):
            StoreId(raw)

    def test_rejects_non_string(self) -> None:
        with pytest.raises(InvalidIdentifierError):
            StoreId(123)  # type: ignore[arg-type]

    def test_rejects_overlong_value(self) -> None:
        with pytest.raises(InvalidIdentifierError):
            StoreId("s" * 129)

    def test_accepts_value_at_the_length_limit(self) -> None:
        assert StoreId("s" * 128).value == "s" * 128

    def test_str_returns_bare_value_for_namespace_tuples(self) -> None:
        assert str(StoreId("store-001")) == "store-001"


class TestCaseId:
    def test_accepts_plain_identifier(self) -> None:
        assert CaseId("case-2026-0001").value == "case-2026-0001"

    def test_rejects_path_separator(self) -> None:
        with pytest.raises(InvalidIdentifierError):
            CaseId("case/0001")

    def test_str_returns_bare_value_so_it_can_be_used_as_thread_id(self) -> None:
        # 설계서 8.1: thread_id = case_id
        assert str(CaseId("case-2026-0001")) == "case-2026-0001"
