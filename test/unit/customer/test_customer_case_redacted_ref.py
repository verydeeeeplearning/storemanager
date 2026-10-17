"""F08 인입이 **정제 참조**만 받는다 — PLAN_50 Phase 4 (2026-08-17).

## 🔴 무엇이 있었나

`redactedBodyRef` 는 이름이 *"정제된 본문 참조"* 인데 **아무것도 강제하지 않았다**:

| | 형식 강제 | 근거 |
|---|---|---|
| 사고(F09) `redactedSummaryRef` | ✅ `^redacted:...` | `incidents.py:99-101` |
| 문의(F08) `redactedBodyRef` | 🔴 **없음** | `customer_cases.py:102` (`min_length` 뿐) |
| 문의(F08) `rawQuarantineRef` | ✅ `^quarantine:...` | 같은 파일 |

**같은 파일의 다른 필드는 패턴을 거는데 이 필드만 없었다.** 도메인(`_required()` =
비어있지 않음)도 DB(`0055:58` `btrim(...) <> ''`)도 같아서, **고객이 보낸 원문이 그대로
실려도 아무것도 막지 않았다** — PII 검사 자체가 이 경로에 걸리지 않는다.

`redacted:` 는 *"텍스트를 쓰지 마라"* 가 아니라 **"정제한 요약을 어딘가 두고 그 주소를
달라"** 는 뜻이고, 그 저장소는 Phase 1 이 만들었다(`POST /v1/redacted-summaries`).
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError
from src.domain.entities.customer_case import CustomerInteraction, InteractionDirection
from src.domain.errors import InvalidValue
from src.infrastructure.api.customer_cases import ManualIntakeBody, ReopenBody

NOW = datetime(2026, 8, 17, 12, 0, tzinfo=UTC)
STORE = "33333333-3333-4333-8333-333333333333"


def _interaction(body_ref: str) -> CustomerInteraction:
    return CustomerInteraction(
        interaction_ref="interaction:1",
        direction=InteractionDirection.INBOUND,
        channel="signed-web",
        occurred_at=NOW,
        redacted_body_ref=body_ref,
        source_ref="inquiry:1",
    )


class TestTheDomainRefusesRawText:
    @pytest.mark.parametrize(
        "raw",
        [
            "어제 시킨 파스타에서 머리카락이 나왔어요. 010-1234-5678 로 연락 주세요.",
            "환불 요청합니다",
            "quarantine:raw-1",  # 격리 참조는 정제 참조가 아니다
            "body:1",
        ],
    )
    def test_a_body_that_is_not_a_redacted_reference_is_rejected(self, raw: str) -> None:
        """🔒 이 검사가 없으면 원문이 그대로 저장되고, **PII 검사가 아예 걸리지 않는다**."""
        with pytest.raises(InvalidValue, match="redacted reference"):
            _interaction(raw)

    def test_a_redacted_reference_passes(self) -> None:
        """🔒 **회귀 대조.** 과잉 차단이면 기존 인입이 통째로 막힌다."""
        assert _interaction("redacted:summary-1").redacted_body_ref == "redacted:summary-1"

    def test_an_empty_body_is_still_rejected_by_the_older_check(self) -> None:
        """기존 `_required` 검사를 새 검사가 가리지 않는다 — 둘 다 살아 있어야 한다."""
        with pytest.raises(InvalidValue):
            _interaction("")


class TestTheApiRefusesRawText:
    @staticmethod
    def _intake(body_ref: str) -> ManualIntakeBody:
        return ManualIntakeBody(
            storeId=STORE,
            caseType="inquiry",
            sourceRef="inquiry:1",
            channelRef="signed-web",
            redactedBodyRef=body_ref,
            occurredAt=NOW,
            slaDueAt=NOW,
        )

    def test_manual_intake_rejects_a_raw_body(self) -> None:
        with pytest.raises(ValidationError):
            self._intake("머리카락이 나왔어요")

    def test_manual_intake_accepts_a_redacted_reference(self) -> None:
        assert self._intake("redacted:summary-1").redacted_body_ref == "redacted:summary-1"

    def test_reopen_rejects_a_raw_body_too(self) -> None:
        """🔒 재오픈도 **인입**이다 — 최초 접수만 막으면 같은 구멍이 여기 남는다."""
        with pytest.raises(ValidationError):
            ReopenBody(
                expectedVersion=1,
                channel="signed-web",
                redactedBodyRef="아직도 답이 없어서 다시 씁니다",
                sourceRef="inquiry:1",
                occurredAt=NOW,
            )

    def test_reopen_accepts_a_redacted_reference(self) -> None:
        body = ReopenBody(
            expectedVersion=1,
            channel="signed-web",
            redactedBodyRef="redacted:summary-2",
            sourceRef="inquiry:1",
            occurredAt=NOW,
        )
        assert body.redacted_body_ref == "redacted:summary-2"

    def test_reopen_signal_cannot_be_chosen_by_the_request(self) -> None:
        """🔒 신호는 서버가 확인한 고객 상호작용에서 유도한다. 본문 필드로 열어 두면 안 된다."""
        with pytest.raises(ValidationError):
            ReopenBody(
                expectedVersion=1,
                channel="signed-web",
                redactedBodyRef="redacted:summary-2",
                sourceRef="inquiry:1",
                occurredAt=NOW,
                reopenSignalRef="signal:1",
            )

    @pytest.mark.parametrize("bad", ["redacted:", "redacted:has space", "redacted:한글"])
    def test_the_pattern_matches_the_incident_one(self, bad: str) -> None:
        """🔒 사고(F09)와 **같은 정규식**이다. 다르면 같은 저장소를 가리키는 두 참조가
        서로 다른 모양을 갖게 되고, 조회 쪽이 한쪽만 풀 수 있게 된다.
        """
        with pytest.raises(ValidationError):
            self._intake(bad)
