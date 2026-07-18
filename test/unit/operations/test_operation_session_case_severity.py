"""운영 예외 → 케이스 심각도 판정 — 진단 #21 추출분.

누락된 점검 항목들의 `severity_on_miss` 중 **가장 무거운 것**이 케이스 심각도를 정한다.
api 어댑터 안의 중첩 삼항식일 땐 이 승급 규칙을 직접 검증할 수 없었다.
(전체 투영 경로는 기존 test_operation_session_pg.py·plan40 e2e가 커버한다.)
"""

from __future__ import annotations

import pytest
from src.domain.services.operation_session_case_projection import (
    operation_exception_case_severity,
)
from src.domain.value_objects.manager import CaseSeverity


class TestSeverityEscalation:
    def test_no_exception_is_informational(self) -> None:
        assert operation_exception_case_severity(set()) is CaseSeverity.INFO

    def test_critical_miss_makes_the_case_critical(self) -> None:
        assert operation_exception_case_severity({"critical"}) is CaseSeverity.CRITICAL

    def test_warning_miss_makes_the_case_urgent(self) -> None:
        assert operation_exception_case_severity({"warning"}) is CaseSeverity.URGENT

    def test_critical_outranks_warning(self) -> None:
        """가장 무거운 누락이 케이스 등급을 정한다 — 섞여 있어도 낮춰 잡지 않는다."""
        assert operation_exception_case_severity({"warning", "critical"}) is CaseSeverity.CRITICAL

    @pytest.mark.parametrize("severities", [{"info"}, {"info", "note"}, {"unknown"}])
    def test_unrecognized_or_low_severities_stay_informational(self, severities: set[str]) -> None:
        assert operation_exception_case_severity(severities) is CaseSeverity.INFO

    def test_accepts_any_collection_not_just_sets(self) -> None:
        """호출부가 set[Literal[...]]을 넘기므로 공변 입력을 받아야 한다."""
        assert operation_exception_case_severity(["critical"]) is CaseSeverity.CRITICAL
        assert operation_exception_case_severity(("warning",)) is CaseSeverity.URGENT
