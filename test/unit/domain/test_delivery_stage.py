"""전달 단계 어휘와 판정 규칙 (P71-F014).

점주 알림은 준비됨, 앱 게시됨, 발송 수락, 도달, 열람, 결과 불명으로 구별한다. 각 단계는
그 단계를 증명하는 시각이 있을 때만 성립하고, 증거가 없는 단계로 올라가지 않는다.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from src.domain.errors import InvalidValue
from src.domain.value_objects.delivery_stage import (
    DeliveryEvidence,
    DeliveryStage,
    counts_as_reached,
    resolve_delivery_stage,
)

T = datetime(2026, 10, 12, 3, 0, tzinfo=UTC)


def test_the_vocabulary_has_exactly_the_six_user_visible_stages() -> None:
    assert {stage.value for stage in DeliveryStage} == {
        "prepared",
        "app_published",
        "provider_accepted",
        "reached",
        "read",
        "unknown",
    }


def test_a_row_without_any_evidence_is_only_prepared() -> None:
    """`queued` 같은 준비 상태는 어떤 시각도 갖지 않으므로 준비됨에 머문다."""
    assert resolve_delivery_stage(DeliveryEvidence()) is DeliveryStage.PREPARED


@pytest.mark.parametrize(
    ("evidence", "expected"),
    [
        (DeliveryEvidence(published_at=T), DeliveryStage.APP_PUBLISHED),
        (DeliveryEvidence(accepted_at=T), DeliveryStage.PROVIDER_ACCEPTED),
        (DeliveryEvidence(published_at=T, reached_at=T), DeliveryStage.REACHED),
        (DeliveryEvidence(accepted_at=T, reached_at=T), DeliveryStage.REACHED),
        (DeliveryEvidence(published_at=T, reached_at=T, read_at=T), DeliveryStage.READ),
        (DeliveryEvidence(accepted_at=T, unknown_since=T), DeliveryStage.UNKNOWN),
        (DeliveryEvidence(published_at=T, unknown_since=T), DeliveryStage.UNKNOWN),
    ],
)
def test_each_stage_follows_the_strongest_evidence(
    evidence: DeliveryEvidence, expected: DeliveryStage
) -> None:
    assert resolve_delivery_stage(evidence) is expected


def test_only_reached_and_read_count_as_reached() -> None:
    reached = {stage for stage in DeliveryStage if counts_as_reached(stage)}
    assert reached == {DeliveryStage.REACHED, DeliveryStage.READ}


def test_unknown_and_accepted_are_never_counted_as_reached() -> None:
    """결과 불명과 발송 수락은 확인된 도달이 아니다."""
    for evidence in (
        DeliveryEvidence(accepted_at=T),
        DeliveryEvidence(accepted_at=T, unknown_since=T),
        DeliveryEvidence(published_at=T),
        DeliveryEvidence(),
    ):
        assert not counts_as_reached(resolve_delivery_stage(evidence))


@pytest.mark.parametrize(
    "evidence",
    [
        DeliveryEvidence(reached_at=T),  # 게시나 수락 없이 도달
        DeliveryEvidence(published_at=T, read_at=T),  # 도달 없이 열람
        DeliveryEvidence(unknown_since=T),  # 보낸 적 없는데 결과 불명
        DeliveryEvidence(published_at=T, reached_at=T, unknown_since=T),  # 도달과 불명이 동시
    ],
)
def test_evidence_that_skips_a_stage_is_rejected_instead_of_promoted(
    evidence: DeliveryEvidence,
) -> None:
    with pytest.raises(InvalidValue):
        resolve_delivery_stage(evidence)


def test_evidence_times_must_be_timezone_aware() -> None:
    with pytest.raises(InvalidValue):
        DeliveryEvidence(published_at=datetime(2026, 10, 12, 3, 0))  # noqa: DTZ001
