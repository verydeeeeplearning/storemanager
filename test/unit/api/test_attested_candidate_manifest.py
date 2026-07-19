"""attested candidate manifest 판독 (진단 #21 위생 항목).

두 개의 서로 다른 규칙(공백 불가 / 중복 불가)이 하나의 조건과 하나의 메시지로 합쳐져
있었다. 그 결과 공백 traceId가 '중복'으로 오진됐다 — 첫 후보에서 발생하면 아직 본 것이
없으므로 중복일 수 **없는데도** 그렇게 보고했다. 운영자가 실제 원인을 놓치게 만드는
진단 오류다(사용자에게는 고정 422로 뭉개져 도달하지 않는다).
"""

from __future__ import annotations

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.api.eval_promotion import PostgresEvalPromotionService

TENANT = "11111111-1111-4111-8111-111111111111"


def _candidates(manifest: object) -> tuple[object, ...]:
    return PostgresEvalPromotionService._attested_candidates(
        manifest, tenant_id=TENANT, capability="mon03"
    )


def _entry(trace_id: str) -> dict[str, str]:
    return {
        "trace_id": trace_id,
        "inputs_ref": "inputs:1",
        "expected_ref": "expected:1",
    }


class TestDiagnosticsNameTheActualRule:
    def test_a_blank_trace_id_is_not_reported_as_a_duplicate(self) -> None:
        """회귀 고정: 첫 후보의 공백 traceId를 '중복'이라 말하던 오진."""
        with pytest.raises(InvalidValue) as exc:
            _candidates([_entry("   ")])
        assert "blank" in str(exc.value)
        assert "unique" not in str(exc.value)

    def test_a_real_duplicate_is_still_reported_as_a_duplicate(self) -> None:
        with pytest.raises(InvalidValue) as exc:
            _candidates([_entry("trace:1"), _entry("trace:1")])
        assert "unique" in str(exc.value)

    def test_an_empty_trace_id_is_blank_not_duplicate(self) -> None:
        with pytest.raises(InvalidValue) as exc:
            _candidates([_entry("")])
        assert "blank" in str(exc.value)


class TestManifestShape:
    def test_a_valid_manifest_yields_one_candidate_per_entry(self) -> None:
        assert len(_candidates([_entry("trace:1"), _entry("trace:2")])) == 2

    def test_an_empty_manifest_is_rejected(self) -> None:
        with pytest.raises(InvalidValue):
            _candidates([])

    def test_an_unexpected_key_set_is_rejected(self) -> None:
        """키 집합이 정확히 일치해야 한다 — 몰래 실린 필드를 조용히 무시하지 않는다."""
        with pytest.raises(InvalidValue):
            _candidates([{**_entry("trace:1"), "extra": "x"}])

    def test_a_missing_key_is_rejected(self) -> None:
        with pytest.raises(InvalidValue):
            _candidates([{"trace_id": "trace:1", "inputs_ref": "inputs:1"}])
