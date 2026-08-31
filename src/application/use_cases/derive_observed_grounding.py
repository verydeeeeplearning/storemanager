"""쓰면서 기준이 자란다 — 관측을 `OBSERVED` 근거로 만든다 (PLAN_61 Phase 6.3/6.10).

🔴 **M1 의 두 번째 원천이다.** 6.9 가 심은 `DEFAULT` 는 *우리가* 깐 것이고 여기서 자라는
`OBSERVED` 는 *이 매장이* 실제로 한 것이다. 둘 다 M1 이라 아무것도 못 막지만(Q5) 말이
다르다 — *"임시 기준"* 과 *"평소와 다른데 맞나요"*.

## ⚠️ 0건과 *"입력이 없었다"* 를 가른다

정기 Job 이다. `DerivationReport` 가 **표본이 있었던 항목 수**를 함께 낸다 — 안 그러면
*"근거 0건"* 이 *"아직 아무도 점검을 안 했다"* 와 같은 로그가 된다
([[zero-firings-looks-like-idle]]).

## 🔒 재계산은 `UPDATE` 가 아니다

`work_item_groundings` 는 append-only 다(`0101` 의 `REVOKE UPDATE, DELETE`). 그래서 갱신은
**새 행**이고, 같은 값이면 **안 쓴다**. 그 수렴은 `ON CONFLICT` 가 아니라 **값에서 파생한
`grounding_id`** 가 만든다 — 어댑터가 소유한다.

⚠️ 그래서 범위가 A→B→A 로 돌아오면 세 번째는 새 행을 남기지 않는다. 이력이 *"돌아왔다"*
를 못 말하는 대신 매일 도는 Job 이 표를 못 자라게 한다 — 후자가 더 중요하다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from src.domain.services.observed_range import (
    MINIMUM_SAMPLES,
    ObservedMetric,
    derive_observed,
)

if TYPE_CHECKING:
    from src.domain.interfaces.ports import GroundingWriterPort, ObservationSeriesPort

#: 관측 창. 🔒 일간 항목이면 한 달이 *"평소"* 를 말할 만한 최소한이고, 더 길면 계절이
#: 섞여 *"평소"* 가 아무것도 아니게 된다.
DEFAULT_WINDOW_DAYS = 30


@dataclass(frozen=True)
class DerivationReport:
    """한 매장 한 번의 파생 결과.

    🔴 **셋을 갈라서 낸다.** 하나로 합치면 *"근거를 안 만들었다"* 의 이유가 사라진다:
    점검을 아예 안 했나 · 표본이 모자라나 · 이미 같은 값이 있나 — 셋의 대응이 다르다.
    """

    items_with_samples: int
    """표본이 하나라도 있었던 항목 수. 0이면 **점검 자체가 안 돌고 있다.**"""
    groundings_written: tuple[str, ...]
    """새 근거가 생긴 `item_id`."""
    below_floor: int
    """표본은 있으나 하한에 못 미친 항목 수 — *"아직 모른다"* 이지 실패가 아니다."""

    def as_dict(self) -> dict[str, object]:
        return {
            "items_with_samples": self.items_with_samples,
            "groundings_written": list(self.groundings_written),
            "below_floor": self.below_floor,
        }


def derive_observed_groundings(
    *,
    tenant_id: str,
    store_id: str,
    series: ObservationSeriesPort,
    writer: GroundingWriterPort,
    now: datetime,
    window_days: int = DEFAULT_WINDOW_DAYS,
    minimum_samples: int = MINIMUM_SAMPLES,
) -> tuple[str, ...]:
    """새 `OBSERVED` 근거가 생긴 `item_id` 를 돌려준다. 상세는 `derive_with_report`."""
    return derive_with_report(
        tenant_id=tenant_id,
        store_id=store_id,
        series=series,
        writer=writer,
        now=now,
        window_days=window_days,
        minimum_samples=minimum_samples,
    ).groundings_written


def derive_with_report(
    *,
    tenant_id: str,
    store_id: str,
    series: ObservationSeriesPort,
    writer: GroundingWriterPort,
    now: datetime,
    window_days: int = DEFAULT_WINDOW_DAYS,
    minimum_samples: int = MINIMUM_SAMPLES,
) -> DerivationReport:
    """관측을 읽어 `OBSERVED` 근거를 수렴시킨다."""
    samples_by_item = series.minutes_from_due(
        tenant_id=tenant_id, store_id=store_id, window_days=window_days, now=now
    )

    written: list[str] = []
    below = 0
    for ref, samples in sorted(samples_by_item.items(), key=lambda pair: pair[0].item_id):
        grounding = derive_observed(
            samples,
            metric=ObservedMetric.MINUTES_FROM_DUE,
            window_days=window_days,
            minimum_samples=minimum_samples,
        )
        if grounding is None:
            below += 1
            continue
        if writer.record_observed(tenant_id=tenant_id, ref=ref, grounding=grounding):
            written.append(ref.item_id)
    return DerivationReport(
        items_with_samples=len(samples_by_item),
        groundings_written=tuple(written),
        below_floor=below,
    )
