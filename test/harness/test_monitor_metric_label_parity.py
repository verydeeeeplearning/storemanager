"""P71-F044: 지점 비교 화면의 지표 이름 표가 백엔드 지표 계약과 같은 키를 갖는지 대조한다.

`GET /v1/ops/monitor`의 `missing_metrics`는 백엔드 지표 이름(`fulfillment_rate`,
`sales_krw`, `claims`)을 그대로 싣는다. 화면의 `MONITOR_METRIC_LABEL`이 이 이름을 한국어로
옮기므로, 키가 어긋나면 누락된 지표가 영문 이름으로 화면에 새어 나온다.
"""

from __future__ import annotations

from pathlib import Path

from src.domain.entities.store_comparison import METRIC_UNITS
from test.harness.test_contract_enum_label_parity import _label_map

_LIVE_FEATURE_TYPES = Path(__file__).resolve().parents[2] / "web" / "lib" / "live-feature-types.ts"


def test_monitor_metric_labels_cover_exactly_the_backend_metrics() -> None:
    labels = _label_map(_LIVE_FEATURE_TYPES, "MONITOR_METRIC_LABEL")

    assert set(labels) == set(METRIC_UNITS), (
        f"지표 이름 표가 백엔드와 다르다 - 화면 {sorted(labels)} vs 백엔드 {sorted(METRIC_UNITS)}"
    )
    assert all(label.strip() for label in labels.values())
