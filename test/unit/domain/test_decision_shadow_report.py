"""그림자 기록 집계의 순수 규칙 (P71-DSHADOW).

읽기 포트가 돌려주는 묶음별 건수를 소비자별 일치율, 판단별 건수, 확률 구간별 건수로 접는다. 이
시험은 DB 없이 접는 규칙만 확인한다. 묶음을 만드는 SQL이 정답과 같은지는 PG 시험이 따로
확인한다.
"""

from __future__ import annotations

from datetime import date

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.decision_shadow_report import ShadowGroup
from src.domain.services.decision_shadow_report import (
    PROBABILITY_BINS,
    build_shadow_report,
)


def _group(
    consumer: str = "grounding",
    *,
    decision: str = "accept",
    existing: str = "grounded",
    agree: str = "true",
    bin: int | None = 9,  # noqa: A002 - 필드 이름과 같게 쓴다
    count: int = 1,
    period_start: date | None = None,
) -> ShadowGroup:
    return ShadowGroup(
        consumer=consumer,
        period_start=period_start,
        decision=decision,
        existing=existing,
        agree=agree,
        bin=bin,
        count=count,
    )


def _grounding_groups() -> list[ShadowGroup]:
    return [
        _group(decision="accept", existing="grounded", agree="true", bin=9, count=8),
        _group(decision="accept", existing="ungrounded", agree="false", bin=9, count=2),
        _group(decision="reject", existing="ungrounded", agree="true", bin=0, count=5),
        _group(decision="defer", existing="grounded", agree="none", bin=5, count=3),
        _group(decision="unavailable", existing="ungrounded", agree="none", bin=None, count=1),
    ]


def test_the_agreement_rate_counts_only_rows_where_decision_gave_an_opinion() -> None:
    report = build_shadow_report(_grounding_groups(), period="all")

    (stat,) = report.overall
    assert stat.consumer == "grounding"
    assert stat.total == 19
    assert (stat.agree, stat.disagree, stat.no_opinion) == (13, 2, 4)
    assert stat.agreement_rate == pytest.approx(13 / 15)
    assert stat.unrecognized == 0


def test_a_consumer_with_no_opinion_has_no_agreement_rate() -> None:
    groups = [_group(decision="defer", agree="none", bin=4, count=6)]

    (stat,) = build_shadow_report(groups, period="all").overall

    assert stat.total == 6
    assert stat.agreement_rate is None, "의견이 없는 것을 0%나 100%로 읽게 하면 안 된다"


def test_decisions_are_counted_separately_so_a_false_accept_is_visible() -> None:
    (stat,) = build_shadow_report(_grounding_groups(), period="all").overall

    by_decision = {row.decision: row for row in stat.by_decision}
    assert (by_decision["accept"].total, by_decision["accept"].disagree) == (10, 2)
    assert (by_decision["reject"].total, by_decision["reject"].disagree) == (5, 0)
    assert (by_decision["defer"].total, by_decision["defer"].disagree) == (3, 0)
    assert [row.decision for row in stat.by_decision] == sorted(by_decision)


def test_the_probability_buckets_hold_the_calibration_inputs() -> None:
    (stat,) = build_shadow_report(_grounding_groups(), period="all").overall

    assert len(stat.buckets) == PROBABILITY_BINS
    top, middle, bottom = stat.buckets[9], stat.buckets[5], stat.buckets[0]
    assert (top.total, top.agree, top.disagree, top.no_opinion) == (10, 8, 2, 0)
    assert top.existing_positive == 8, "근거 대조는 기존 판단이 '근거 있음'인 건수를 구간마다 센다"
    assert (middle.total, middle.no_opinion, middle.existing_positive) == (3, 3, 3)
    assert (bottom.total, bottom.agree, bottom.existing_positive) == (5, 5, 0)
    assert stat.no_probability == 1
    assert sum(bucket.total for bucket in stat.buckets) + stat.no_probability == stat.total


def test_bucket_bounds_cover_zero_to_one_with_the_top_bound_included() -> None:
    (stat,) = build_shadow_report(_grounding_groups(), period="all").overall

    assert stat.buckets[0].lower == 0.0
    assert stat.buckets[0].upper == pytest.approx(0.1)
    assert stat.buckets[9].lower == pytest.approx(0.9)
    assert stat.buckets[9].upper == 1.0
    assert not stat.buckets[0].upper_inclusive
    assert stat.buckets[9].upper_inclusive


def test_a_consumer_without_a_positive_label_does_not_report_existing_positive() -> None:
    groups = [_group("intent", decision="margin", existing="margin", agree="true", bin=8)]

    (stat,) = build_shadow_report(groups, period="all").overall

    assert stat.buckets[8].total == 1
    assert stat.buckets[8].existing_positive is None


def test_consumers_are_reported_in_a_stable_order() -> None:
    groups = [_group("intent", decision="a", existing="a", bin=3), *_grounding_groups()]

    report = build_shadow_report(groups, period="all")

    assert [stat.consumer for stat in report.overall] == ["grounding", "intent"]


def test_periods_are_listed_in_date_order_and_overall_is_their_sum() -> None:
    day1, day2 = date(2026, 10, 5), date(2026, 10, 6)
    groups = [
        _group(period_start=day2, agree="false", count=4),
        _group(period_start=day1, agree="true", count=3),
        _group(period_start=day1, agree="false", count=1),
    ]

    report = build_shadow_report(groups, period="day")

    assert [p.period_start for p in report.periods] == [day1, day2]
    by_day = {p.period_start: p.consumers[0] for p in report.periods}
    assert (by_day[day1].total, by_day[day1].agree, by_day[day1].disagree) == (4, 3, 1)
    assert (by_day[day2].total, by_day[day2].agree, by_day[day2].disagree) == (4, 0, 4)
    (overall,) = report.overall
    assert (overall.total, overall.agree, overall.disagree) == (8, 3, 5)


def test_a_report_for_the_whole_range_has_no_period_rows() -> None:
    report = build_shadow_report(_grounding_groups(), period="all")

    assert report.periods == ()


def test_an_empty_range_reports_nothing_instead_of_a_perfect_score() -> None:
    report = build_shadow_report([], period="all")

    assert report.overall == ()
    assert report.total == 0


def test_an_unknown_agreement_value_is_surfaced_not_folded_into_a_known_one() -> None:
    groups = [_group(agree="true", count=2), _group(agree="maybe", count=3)]

    (stat,) = build_shadow_report(groups, period="all").overall

    assert stat.unrecognized == 3
    assert stat.total == 5
    assert (stat.agree, stat.disagree, stat.no_opinion) == (2, 0, 0)


def test_a_bucket_index_outside_the_range_is_a_reader_bug_and_stops_the_report() -> None:
    with pytest.raises(InvalidValue):
        build_shadow_report([_group(bin=PROBABILITY_BINS)], period="all")
    with pytest.raises(InvalidValue):
        build_shadow_report([_group(bin=-1)], period="all")


def test_a_negative_count_is_rejected() -> None:
    with pytest.raises(InvalidValue):
        _group(count=-1)


def test_the_payload_carries_counts_and_rates_but_no_request_or_actor_fields() -> None:
    report = build_shadow_report(_grounding_groups(), period="all")

    payload = report.as_payload()

    text = repr(payload)
    for forbidden in ("request", "actor", "tenant", "run_id", "query", "question"):
        assert forbidden not in text
    consumer = payload["consumers"]["grounding"]
    assert consumer["total"] == 19
    assert consumer["agreement_rate"] == pytest.approx(13 / 15)
    assert len(consumer["buckets"]) == PROBABILITY_BINS
