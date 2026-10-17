"""수요 예측의 자료 품질과 예측 정확도를 같은 값으로 말하지 않는다 (PLAN71 R3-B, RM-08).

## 무엇을 고정하나

- 예측이 알려 주는 값은 자료 품질(`data_quality`), 근거 표본 수(`sample_count`),
  품질 근거(`quality_basis`), 실제값과 비교한 오차(`forecast_error`)다.
  예측 성공 확률로 읽히는 `confidence`는 없다.
- 실제값과 비교하기 전에는 오차를 모른다. 모르는 값을 숫자로 채우지 않고 `None`으로 둔다.
- 사용자 입력 대체 경로의 품질 0.5는 측정한 값이 아니라 정한 가정이다. 그렇게 표시한다.
- 응답 본문(`payload`)은 새 의미의 판(版)임을 밝힌다. 이전 기록은 당시 의미를 그대로 보존한다.
"""

from dataclasses import fields

from src.application.use_cases.phase2_growth import run_demand_forecast
from src.domain.entities.phase2_growth import DemandForecast, DemandSample
from src.infrastructure.api.internal_operations import _forecast_item

TENANT = "tenant-a"


def pos_samples(quality: float):
    return (
        DemandSample(TENANT, "12:00", units=30, quality_score=quality, source="pos"),
        DemandSample(TENANT, "13:00", units=10, quality_score=quality, source="pos"),
    )


def test_a_forecast_has_no_field_that_reads_as_a_success_probability():
    assert "confidence" not in {field.name for field in fields(DemandForecast)}


def test_pos_forecast_reports_the_source_quality_and_how_many_samples_it_used():
    forecast = run_demand_forecast(TENANT, pos_samples(0.9), ())

    assert forecast.data_quality == 0.9
    assert forecast.sample_count == 2
    assert forecast.quality_basis == "pos_sample_mean"


def test_the_user_input_fallback_marks_its_quality_as_an_assumption():
    low_pos = (DemandSample(TENANT, "12:00", 99, 0.3, "pos"),)
    user = (DemandSample(TENANT, "12:00", 12, 1.0, "user_input"),)

    forecast = run_demand_forecast(TENANT, low_pos, user)

    assert forecast.source == "user_input" and forecast.degraded
    assert forecast.data_quality == 0.5
    assert forecast.quality_basis == "assumed_for_user_input"
    assert forecast.sample_count == 1


def test_a_disabled_forecast_keeps_the_measured_quality_that_failed_the_threshold():
    low_pos = (DemandSample(TENANT, "12:00", 99, 0.3, "pos"),)

    forecast = run_demand_forecast(TENANT, low_pos, ())

    assert not forecast.active
    assert forecast.data_quality == 0.3
    assert forecast.quality_basis == "pos_sample_mean"
    assert forecast.sample_count == 0


def test_the_error_against_actuals_is_unknown_until_it_is_measured():
    assert run_demand_forecast(TENANT, pos_samples(0.9), ()).forecast_error is None


def test_the_stored_payload_names_the_new_meaning_and_drops_confidence():
    payload = _forecast_item(run_demand_forecast(TENANT, pos_samples(0.9), ()))

    assert payload["payload_version"] == 3
    assert payload["data_quality"] == 0.9
    assert payload["sample_count"] == 2
    assert payload["quality_basis"] == "pos_sample_mean"
    assert payload["forecast_error"] is None
    assert "confidence" not in payload
