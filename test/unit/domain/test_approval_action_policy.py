"""승인 액션 노출 정책 — 진단 #21(#15·#35) 추출분.

핵심 계약은 하나다: **노출은 강제보다 느슨할 수 없다.** 노출이 느슨하면 만료 청소기가
종결 중인 승인에 버튼이 뜬다. 아래 TestParsingMatchesEnforcement가 그 등가성을 고정한다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.interfaces.ports.runtime_control import (
    MAX_HITL_APPROVAL_TIMEOUT_MS,
    MIN_HITL_APPROVAL_TIMEOUT_MS,
)
from src.domain.services.approval_action_policy import (
    ACTIVE_SNAPSHOT_SCHEMA_VERSION,
    ApprovalMint,
    approval_contract_for,
    approval_expires_at,
    mint_approval_action,
    parse_frozen_timeout_ms,
)
from src.domain.value_objects.approval import ApprovalContract

CREATED = datetime(2026, 7, 14, tzinfo=UTC)
PREVIEW_HASH = "a" * 64


def _mint(**overrides: object) -> ApprovalMint | None:
    kwargs: dict[str, object] = {
        "snapshot_schema_version": ACTIVE_SNAPSHOT_SCHEMA_VERSION,
        "timeout_raw": "60000",
        "approval_created_at": CREATED,
        "preview_hash": PREVIEW_HASH,
        "feature_id": "F06",
        "now": None,
    }
    kwargs.update(overrides)
    return mint_approval_action(**kwargs)  # type: ignore[arg-type]


class TestParsingMatchesEnforcement:
    """강제 측(run_state_store·run_context)의 `str(int(raw)) == raw` 왕복과 등가여야 한다."""

    def test_plain_decimal_is_accepted(self) -> None:
        assert parse_frozen_timeout_ms("60000") == 60_000

    @pytest.mark.parametrize(
        ("raw", "why"),
        [
            ("0060000", "선행 0 — isdecimal()은 통과시켰다"),
            ("٦٠٠٠٠٠", "비ASCII 십진 숫자 — isdecimal()은 통과시켰다"),
            (" 60000", "공백"),
            ("+60000", "부호"),
            ("60000.0", "소수점"),
            ("", "빈 문자열"),
        ],
    )
    def test_non_canonical_spellings_are_rejected(self, raw: str, why: str) -> None:
        assert parse_frozen_timeout_ms(raw) is None, why

    @pytest.mark.parametrize("raw", [None, 60_000, b"60000", ["60000"]])
    def test_non_string_input_is_rejected(self, raw: object) -> None:
        """정책 스냅샷은 문자열 매핑이다 — int가 들어오면 계약 위반이지 관용 대상이 아니다."""
        assert parse_frozen_timeout_ms(raw) is None

    def test_bounds_are_inclusive_at_both_ends(self) -> None:
        assert parse_frozen_timeout_ms(str(MIN_HITL_APPROVAL_TIMEOUT_MS)) is not None
        assert parse_frozen_timeout_ms(str(MAX_HITL_APPROVAL_TIMEOUT_MS)) is not None

    @pytest.mark.parametrize(
        "value", [MIN_HITL_APPROVAL_TIMEOUT_MS - 1, MAX_HITL_APPROVAL_TIMEOUT_MS + 1]
    )
    def test_out_of_bounds_is_rejected(self, value: int) -> None:
        assert parse_frozen_timeout_ms(str(value)) is None


class TestExpiry:
    def test_active_snapshot_expires_one_timeout_after_creation(self) -> None:
        expires = approval_expires_at(
            snapshot_schema_version=ACTIVE_SNAPSHOT_SCHEMA_VERSION,
            timeout_raw="60000",
            approval_created_at=CREATED,
        )
        assert expires == CREATED + timedelta(minutes=1)

    # 🔒 활성 버전을 **리터럴로 적지 않는다.** 예전에는 `[1, 2, 4, None, "3"]` 였는데
    #    활성이 4 로 오르자 이 목록이 활성 버전을 legacy 로 단언하게 됐다 — 테스트가
    #    스스로 뒤집힌 것이다. 아래/위 한 칸과 타입 오류만 legacy 로 본다.
    @pytest.mark.parametrize(
        "version",
        [
            1,
            2,
            ACTIVE_SNAPSHOT_SCHEMA_VERSION - 1,
            ACTIVE_SNAPSHOT_SCHEMA_VERSION + 1,
            None,
            str(ACTIVE_SNAPSHOT_SCHEMA_VERSION),
        ],
    )
    def test_only_the_active_schema_can_mint_an_expiry(self, version: object) -> None:
        """legacy 스냅샷은 frozen delegation 참조가 없어 새 승인을 만들 수 없다."""
        assert (
            approval_expires_at(
                snapshot_schema_version=version,
                timeout_raw="60000",
                approval_created_at=CREATED,
            )
            is None
        )

    def test_invalid_timeout_yields_no_expiry(self) -> None:
        assert (
            approval_expires_at(
                snapshot_schema_version=3, timeout_raw="0060000", approval_created_at=CREATED
            )
            is None
        )


class TestContractGrade:
    def test_f07_requires_the_two_person_contract(self) -> None:
        assert approval_contract_for("F07") is ApprovalContract.A2

    @pytest.mark.parametrize("feature_id", ["F01", "F06", "F10", "", None])
    def test_everything_else_is_a1(self, feature_id: object) -> None:
        assert approval_contract_for(feature_id) is ApprovalContract.A1


class TestMintGate:
    def test_valid_facts_mint_an_action(self) -> None:
        mint = _mint()
        assert mint is not None
        assert mint.contract is ApprovalContract.A1
        assert mint.preview_hash == PREVIEW_HASH
        assert mint.expires_at == CREATED + timedelta(minutes=1)

    def test_expired_approval_never_mints_an_action(self) -> None:
        assert _mint(now=CREATED + timedelta(minutes=1)) is None

    def test_expiry_boundary_is_exclusive(self) -> None:
        """정확히 만료 시각이면 이미 만료다 — 청소기의 `<=`와 같은 경계를 쓴다."""
        assert _mint(now=CREATED + timedelta(seconds=59)) is not None
        assert _mint(now=CREATED + timedelta(seconds=60)) is None

    @pytest.mark.parametrize(
        "preview_hash",
        ["", "A" * 64, "a" * 63, "a" * 65, "sha256:" + "a" * 64, None, 1],
    )
    def test_a_non_canonical_preview_hash_blocks_the_action(self, preview_hash: object) -> None:
        """승인이 본 내용에 결속되지 않으면 승인 후 페이로드가 바뀔 수 있다."""
        assert _mint(preview_hash=preview_hash) is None

    def test_legacy_snapshot_blocks_the_action(self) -> None:
        assert _mint(snapshot_schema_version=2) is None

    def test_loose_timeout_spelling_blocks_the_action(self) -> None:
        """회귀 고정: 이 값은 만료 청소기가 '만료'로 종결하는 값이다.

        노출 측이 `.isdecimal()`이던 시절엔 여기서 버튼이 떴다.
        """
        assert _mint(timeout_raw="0060000") is None
