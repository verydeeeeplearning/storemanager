"""알림 전달 단계 어휘와 판정 규칙 (P71-F014).

점주가 받는 알림은 아래 여섯 단계로 구별한다. 각 단계는 그 단계를 증명하는 시각이 있을
때만 성립하고, 증거가 없는 단계로 올라가지 않는다.

| 단계 | 의미 | 증명하는 시각 |
|---|---|---|
| prepared | 전달 행이 만들어졌고 아직 어디에도 나가지 않았다 | 없음 |
| app_published | 앱 저장소에 게시되었다. 점주가 보았다는 뜻이 아니다 | published_at |
| provider_accepted | 외부 공급자가 발송 요청을 받았다. 단말에 닿았다는 뜻이 아니다 | accepted_at |
| reached | 수신자 단말이나 앱에 닿았다는 확인이 있다 | reached_at |
| read | 수신자가 열어 보았다 | read_at |
| unknown | 게시나 발송 뒤 결과를 확인하지 못했다 | unknown_since |

`queued` 같은 준비 상태, 발송 수락, 결과 불명은 도달로 세지 않는다. 외부 채널(카카오 등)은
닫혀 있으므로 provider_accepted 를 쓰는 코드는 아직 없고, 어휘와 저장 형식만 먼저 둔다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from src.domain.errors import InvalidValue


class DeliveryStage(StrEnum):
    PREPARED = "prepared"
    APP_PUBLISHED = "app_published"
    PROVIDER_ACCEPTED = "provider_accepted"
    REACHED = "reached"
    READ = "read"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class DeliveryEvidence:
    """전달 행에 기록된 단계별 증거 시각. 값이 없으면 그 단계의 증거가 없다."""

    published_at: datetime | None = None
    accepted_at: datetime | None = None
    reached_at: datetime | None = None
    read_at: datetime | None = None
    unknown_since: datetime | None = None

    def __post_init__(self) -> None:
        for label, value in (
            ("published_at", self.published_at),
            ("accepted_at", self.accepted_at),
            ("reached_at", self.reached_at),
            ("read_at", self.read_at),
            ("unknown_since", self.unknown_since),
        ):
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise InvalidValue(f"{label} must be timezone-aware")


def resolve_delivery_stage(evidence: DeliveryEvidence) -> DeliveryStage:
    """증거 시각에서 가장 높은 단계를 고른다. 단계를 건너뛴 증거는 승격하지 않고 거부한다."""
    sent = evidence.published_at is not None or evidence.accepted_at is not None
    if evidence.reached_at is not None and not sent:
        raise InvalidValue("reached requires app publication or provider acceptance")
    if evidence.read_at is not None and evidence.reached_at is None:
        raise InvalidValue("read requires reached evidence")
    if evidence.unknown_since is not None:
        if not sent:
            raise InvalidValue("unknown requires app publication or provider acceptance")
        if evidence.reached_at is not None:
            raise InvalidValue("unknown cannot coexist with confirmed reach")
        return DeliveryStage.UNKNOWN
    if evidence.read_at is not None:
        return DeliveryStage.READ
    if evidence.reached_at is not None:
        return DeliveryStage.REACHED
    if evidence.accepted_at is not None:
        return DeliveryStage.PROVIDER_ACCEPTED
    if evidence.published_at is not None:
        return DeliveryStage.APP_PUBLISHED
    return DeliveryStage.PREPARED


def counts_as_reached(stage: DeliveryStage) -> bool:
    """도달로 세는 단계. 준비됨, 앱 게시됨, 발송 수락, 결과 불명은 세지 않는다."""
    return stage in {DeliveryStage.REACHED, DeliveryStage.READ}


__all__ = [
    "DeliveryEvidence",
    "DeliveryStage",
    "counts_as_reached",
    "resolve_delivery_stage",
]
