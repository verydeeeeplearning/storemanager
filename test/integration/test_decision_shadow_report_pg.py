"""그림자 기록 집계 - 실제 PG에서 정답과 대조한다 (P71-DSHADOW).

쓰는 쪽은 운영 코드 그대로다. `GatewayRuntimeDecisionPort.record_shadow`가
`RepositoryAuditSink`를 지나
`audit_log`에 행을 남기고, 읽는 쪽(`PostgresDecisionShadowReader`와 운영자 스크립트)이 그 행을 센다.
정답은 시험이 따로 계산한다. 운영 접기 규칙을 다시 쓰지 않고 십진수 단위 구간 계산과 단순
반복문을 쓴다.
"""

from __future__ import annotations

import json
import random
import re
import uuid
from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from src.domain.interfaces.ports import TokenBudget
from src.domain.interfaces.ports.runtime_decision import ShadowObservation
from src.domain.services.decision_shadow_report import PROBABILITY_BINS, build_shadow_report
from src.infrastructure.model.audit_sink import RepositoryAuditSink
from src.infrastructure.model.runtime_decision_port import (
    DecisionCallContext,
    GatewayRuntimeDecisionPort,
)
from src.infrastructure.persistence.decision_shadow_reader import PostgresDecisionShadowReader
from src.infrastructure.persistence.supabase_repo import PostgresStateRepository

from test.builders import make_identity, make_policy
from test.conftest import _ADMIN_DSN

pytestmark = pytest.mark.integration

_BUDGET = TokenBudget(max_input_tokens=1_000, max_output_tokens=0, max_cost_krw=100)
_FAR_PAST = datetime(2000, 1, 1, tzinfo=UTC)
_FAR_FUTURE = datetime(2100, 1, 1, tzinfo=UTC)
#: 출력에 나오면 안 되는 식별자. 쓰기 쪽이 실제로 감사 행에 남기는 값들이다.
_ACTOR = str(uuid.uuid4())
_RUN = str(uuid.uuid4())
_REQUEST_CANARY = "canary-request-9f3a"


def _writer(app_conn_factory: Any, tenant_id: str) -> GatewayRuntimeDecisionPort:
    identity = make_identity(tenant_id=tenant_id, actor_id=_ACTOR, run_id=_RUN)
    context = DecisionCallContext(identity=identity, policy=make_policy(), budget=_BUDGET)
    sink = RepositoryAuditSink(PostgresStateRepository(app_conn_factory))
    # 게이트웨이는 기록 경로에서 쓰이지 않는다.
    return GatewayRuntimeDecisionPort(object(), context, audit_sink=sink)  # type: ignore[arg-type]


def _record(
    writer: GatewayRuntimeDecisionPort,
    consumer: str,
    decision: str,
    existing: str,
    probability: float | None,
    *,
    request_id: str | None = None,
) -> None:
    writer.record_shadow(
        ShadowObservation(
            consumer=consumer,
            request_id=request_id or f"{_REQUEST_CANARY}-{uuid.uuid4().hex[:8]}",
            probability=probability,
            decision=decision,
            existing=existing,
        )
    )


def _shadow_rows(pg_admin: Any, tenant_id: str) -> int:
    row = pg_admin.execute(
        "SELECT count(*) AS n FROM audit_log WHERE tenant_id=%s "
        "AND action='model_gateway.decision.shadow'",
        (tenant_id,),
    ).fetchone()
    return int(row["n"])


def _oracle_agree(consumer: str, decision: str, existing: str) -> str:
    """쓰기 쪽 규칙을 시험에서 다시 적은 정답. 두 쪽이 어긋나면 이 시험이 깨진다."""
    if decision in {"defer", "unavailable"}:
        return "none"
    if consumer == "grounding":
        return str((decision == "accept") == (existing == "grounded")).lower()
    return str(decision == existing).lower()


def _oracle_bin(probability: float | None) -> int | None:
    if probability is None:
        return None
    return min(int(Decimal(str(probability)) * PROBABILITY_BINS), PROBABILITY_BINS - 1)


def _seed_random(writer: GatewayRuntimeDecisionPort) -> list[tuple[str, str, str, float | None]]:
    rng = random.Random(20261011)
    rows: list[tuple[str, str, str, float | None]] = []
    for _ in range(70):
        decision = rng.choice(["accept", "accept", "reject", "defer", "unavailable"])
        existing = rng.choice(["grounded", "ungrounded"])
        probability = (
            None
            if decision == "unavailable"
            else rng.choice([0.0, 0.05, 0.1, 0.29, 0.5, 0.73, 0.9, 0.99, 1.0])
        )
        rows.append(("grounding", decision, existing, probability))
    for _ in range(40):
        decision = rng.choice(["margin", "sales", "staff", "defer", "unavailable"])
        existing = rng.choice(["margin", "sales", "staff"])
        probability = None if decision == "unavailable" else rng.choice([0.2, 0.55, 0.8, 0.95])
        rows.append(("intent", decision, existing, probability))
    for row in rows:
        _record(writer, *row)
    return rows


def test_the_report_equals_an_independently_computed_answer(
    seed_tenants: dict[str, str], app_conn_factory: Any
) -> None:
    tenant = seed_tenants["tenant_a"]
    seeded = _seed_random(_writer(app_conn_factory, tenant))

    groups = PostgresDecisionShadowReader(app_conn_factory).groups(
        tenant_id=tenant,
        since=_FAR_PAST,
        until=_FAR_FUTURE,
        period="all",
        bins=PROBABILITY_BINS,
    )
    report = build_shadow_report(groups, period="all")

    by_consumer = {stat.consumer: stat for stat in report.overall}
    for consumer in ("grounding", "intent"):
        rows = [r for r in seeded if r[0] == consumer]
        stat = by_consumer[consumer]
        agreements = Counter(_oracle_agree(*r[:3]) for r in rows)
        assert stat.total == len(rows)
        assert (stat.agree, stat.disagree, stat.no_opinion) == (
            agreements["true"],
            agreements["false"],
            agreements["none"],
        )
        assert stat.unrecognized == 0
        for index in range(PROBABILITY_BINS):
            in_bin = [r for r in rows if _oracle_bin(r[3]) == index]
            bucket = stat.buckets[index]
            assert bucket.total == len(in_bin), (consumer, index)
            assert bucket.agree == sum(_oracle_agree(*r[:3]) == "true" for r in in_bin)
            assert bucket.disagree == sum(_oracle_agree(*r[:3]) == "false" for r in in_bin)
            if consumer == "grounding":
                assert bucket.existing_positive == sum(r[2] == "grounded" for r in in_bin)
        assert stat.no_probability == sum(r[3] is None for r in rows)
        decisions = Counter(r[1] for r in rows)
        assert {d.decision: d.total for d in stat.by_decision} == dict(decisions)


def test_only_the_requested_tenant_is_counted(
    seed_tenants: dict[str, str], app_conn_factory: Any
) -> None:
    tenant_a, tenant_b = seed_tenants["tenant_a"], seed_tenants["tenant_b"]
    for _ in range(3):
        _record(_writer(app_conn_factory, tenant_a), "grounding", "accept", "grounded", 0.9)
    for _ in range(5):
        _record(_writer(app_conn_factory, tenant_b), "grounding", "reject", "ungrounded", 0.1)
    reader = PostgresDecisionShadowReader(app_conn_factory)

    def total(tenant: str) -> int:
        groups = reader.groups(
            tenant_id=tenant,
            since=_FAR_PAST,
            until=_FAR_FUTURE,
            period="all",
            bins=PROBABILITY_BINS,
        )
        return build_shadow_report(groups, period="all").total

    assert total(tenant_a) == 3
    assert total(tenant_b) == 5


def test_other_model_audit_events_are_not_counted_as_shadow_rows(
    seed_tenants: dict[str, str], app_conn_factory: Any, pg_admin: Any
) -> None:
    tenant = seed_tenants["tenant_a"]
    _record(_writer(app_conn_factory, tenant), "grounding", "accept", "grounded", 0.95)
    other_actions = (
        "model_gateway.decision",
        "model_gateway.decision.block",
        "model_gateway.shadow",
    )
    for action in other_actions:
        pg_admin.execute(
            "INSERT INTO audit_log(id,tenant_id,action,target,diff_ref) VALUES (%s,%s,%s,%s,%s)",
            (
                str(uuid.uuid4()),
                tenant,
                action,
                "other-request",
                json.dumps(
                    {
                        "shadow_consumer": "grounding",
                        "shadow_decision": "accept",
                        "shadow_existing": "grounded",
                        "shadow_agree": "true",
                        "shadow_probability": "0.95",
                    }
                ),
            ),
        )

    groups = PostgresDecisionShadowReader(app_conn_factory).groups(
        tenant_id=tenant,
        since=_FAR_PAST,
        until=_FAR_FUTURE,
        period="all",
        bins=PROBABILITY_BINS,
    )

    assert build_shadow_report(groups, period="all").total == 1


def test_the_range_is_half_open_and_periods_follow_the_korean_calendar_day(
    seed_tenants: dict[str, str], app_conn_factory: Any, pg_admin: Any
) -> None:
    tenant = seed_tenants["tenant_a"]
    writer = _writer(app_conn_factory, tenant)
    stamps = {
        # KST 2026-10-05 23:59:59 / 10-06 00:00:00 / 10-06 12:00:00 / 10-07 00:00:00
        "a": datetime(2026, 10, 5, 14, 59, 59, tzinfo=UTC),
        "b": datetime(2026, 10, 5, 15, 0, 0, tzinfo=UTC),
        "c": datetime(2026, 10, 6, 3, 0, 0, tzinfo=UTC),
        "d": datetime(2026, 10, 6, 15, 0, 0, tzinfo=UTC),
    }
    for key in stamps:
        _record(writer, "grounding", "accept", "grounded", 0.9, request_id=f"range-{key}")
    for key, stamp in stamps.items():
        pg_admin.execute(
            "UPDATE audit_log SET ts=%s WHERE tenant_id=%s AND target=%s",
            (stamp, tenant, f"range-{key}"),
        )
    reader = PostgresDecisionShadowReader(app_conn_factory)

    groups = reader.groups(
        tenant_id=tenant,
        since=stamps["b"],
        until=stamps["d"],
        period="day",
        bins=PROBABILITY_BINS,
    )
    report = build_shadow_report(groups, period="day")

    assert report.total == 2, "시작 시각은 포함하고 끝 시각은 제외한다"
    assert [(p.period_start, p.consumers[0].total) for p in report.periods] == [
        (date(2026, 10, 6), 2)
    ]

    wide = build_shadow_report(
        reader.groups(
            tenant_id=tenant,
            since=stamps["a"],
            until=_FAR_FUTURE,
            period="day",
            bins=PROBABILITY_BINS,
        ),
        period="day",
    )
    assert [(p.period_start, p.consumers[0].total) for p in wide.periods] == [
        (date(2026, 10, 5), 1),
        (date(2026, 10, 6), 2),
        (date(2026, 10, 7), 1),
    ]


def test_week_and_month_periods_start_on_monday_and_on_the_first(
    seed_tenants: dict[str, str], app_conn_factory: Any, pg_admin: Any
) -> None:
    tenant = seed_tenants["tenant_a"]
    writer = _writer(app_conn_factory, tenant)
    # KST 기준 2026-10-04(일), 10-05(월), 10-31(토), 11-01(일)
    stamps = {
        "w1": datetime(2026, 10, 4, 3, 0, tzinfo=UTC),
        "w2": datetime(2026, 10, 5, 3, 0, tzinfo=UTC),
        "w3": datetime(2026, 10, 31, 3, 0, tzinfo=UTC),
        "w4": datetime(2026, 11, 1, 3, 0, tzinfo=UTC),
    }
    for key, stamp in stamps.items():
        _record(writer, "intent", "margin", "margin", 0.8, request_id=f"cal-{key}")
        pg_admin.execute(
            "UPDATE audit_log SET ts=%s WHERE tenant_id=%s AND target=%s",
            (stamp, tenant, f"cal-{key}"),
        )
    reader = PostgresDecisionShadowReader(app_conn_factory)

    def starts(period: str) -> list[tuple[date | None, int]]:
        groups = reader.groups(
            tenant_id=tenant,
            since=_FAR_PAST,
            until=_FAR_FUTURE,
            period=period,  # type: ignore[arg-type]
            bins=PROBABILITY_BINS,
        )
        report = build_shadow_report(groups, period=period)  # type: ignore[arg-type]
        return [(p.period_start, p.consumers[0].total) for p in report.periods]

    assert starts("week") == [
        (date(2026, 9, 28), 1),
        (date(2026, 10, 5), 1),
        (date(2026, 10, 26), 2),
    ]
    assert starts("month") == [(date(2026, 10, 1), 3), (date(2026, 11, 1), 1)]


def test_a_probability_that_cannot_be_read_is_counted_apart_instead_of_failing_the_report(
    seed_tenants: dict[str, str], app_conn_factory: Any, pg_admin: Any
) -> None:
    tenant = seed_tenants["tenant_a"]
    base = {
        "shadow_consumer": "grounding",
        "shadow_decision": "accept",
        "shadow_existing": "grounded",
        "shadow_agree": "true",
    }
    for probability in ("abc", "1.5", "-0.2", "1e-05", "1.0", "0.0", ""):
        pg_admin.execute(
            "INSERT INTO audit_log(id,tenant_id,action,target,diff_ref) VALUES (%s,%s,%s,%s,%s)",
            (
                str(uuid.uuid4()),
                tenant,
                "model_gateway.decision.shadow",
                "edge",
                json.dumps({**base, "shadow_probability": probability}),
            ),
        )

    groups = PostgresDecisionShadowReader(app_conn_factory).groups(
        tenant_id=tenant,
        since=_FAR_PAST,
        until=_FAR_FUTURE,
        period="all",
        bins=PROBABILITY_BINS,
    )
    (stat,) = build_shadow_report(groups, period="all").overall

    assert stat.total == 7
    assert stat.no_probability == 4, "abc, 1.5, -0.2, 빈 문자열은 구간에 넣지 않는다"
    assert stat.buckets[0].total == 2, "1e-05 와 0.0"
    assert stat.buckets[9].total == 1, "1.0 은 마지막 구간에 든다"


# -- 운영자 스크립트 -----------------------------------------------------------


def _run_script(args: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    from scripts.ops import decision_shadow_report

    code = decision_shadow_report.main(args, environ={"STOREOS_SERVICE_DSN": _ADMIN_DSN})
    return code, capsys.readouterr().out


def test_the_operator_script_prints_the_report_without_identifiers(
    seed_tenants: dict[str, str],
    app_conn_factory: Any,
    pg_admin: Any,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tenant, other = seed_tenants["tenant_a"], seed_tenants["tenant_b"]
    _seed_random(_writer(app_conn_factory, tenant))
    for _ in range(4):
        _record(_writer(app_conn_factory, other), "grounding", "accept", "grounded", 0.9)
    before = _shadow_rows(pg_admin, tenant)

    code, out = _run_script(["--tenant-id", tenant, "--days", "30"], capsys)

    assert code == 0
    payload = json.loads(out)
    assert payload["provider_calls"] == 0
    assert payload["period"] == "all"
    assert payload["total"] == before, "다른 테넌트의 행은 서비스 권한 연결에서도 세지 않는다"
    assert set(payload["consumers"]) == {"grounding", "intent"}
    for forbidden in (_ACTOR, _RUN, _REQUEST_CANARY, tenant, other):
        assert forbidden not in out
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-", out), "UUID 모양 값이 없다"
    assert _shadow_rows(pg_admin, tenant) == before, "읽기 전용이다"


def test_the_operator_script_groups_by_period_and_prints_text(
    seed_tenants: dict[str, str],
    app_conn_factory: Any,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tenant = seed_tenants["tenant_a"]
    writer = _writer(app_conn_factory, tenant)
    _record(writer, "grounding", "accept", "ungrounded", 0.93)
    _record(writer, "grounding", "accept", "grounded", 0.97)

    code, out = _run_script(
        ["--tenant-id", tenant, "--days", "1", "--period", "day", "--format", "json"], capsys
    )
    assert code == 0
    payload = json.loads(out)
    assert len(payload["periods"]) == 1
    assert payload["periods"][0]["consumers"]["grounding"]["total"] == 2

    code, text = _run_script(
        ["--tenant-id", tenant, "--days", "1", "--format", "text"],
        capsys,
    )
    assert code == 0
    assert "grounding" in text
    assert "0.9-1.0" in text, "구간 표기가 나온다"
    assert "50.0%" in text, "일치율 1/2"


def test_the_operator_script_reports_an_empty_range_as_zero_rows(
    seed_tenants: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _run_script(["--tenant-id", seed_tenants["tenant_a"], "--days", "7"], capsys)

    assert code == 0
    payload = json.loads(out)
    assert payload["total"] == 0
    assert payload["consumers"] == {}


def test_the_operator_script_refuses_to_run_without_a_service_connection(
    seed_tenants: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts.ops import decision_shadow_report

    args = ["--tenant-id", seed_tenants["tenant_a"], "--days", "1"]
    code = decision_shadow_report.main(args, environ={})

    assert code == 2
    assert json.loads(capsys.readouterr().out) == {"error": "STOREOS_SERVICE_DSN_required"}


@pytest.mark.parametrize(
    "args",
    [
        ["--days", "1"],  # 테넌트 없음
        ["--tenant-id", "not-a-uuid", "--days", "1"],
        ["--tenant-id", str(uuid.uuid4())],  # 기간 없음
        ["--tenant-id", str(uuid.uuid4()), "--days", "0"],
        ["--tenant-id", str(uuid.uuid4()), "--days", "1", "--since", "2026-10-01"],
        ["--tenant-id", str(uuid.uuid4()), "--since", "2026-10-02", "--until", "2026-10-01"],
        ["--tenant-id", str(uuid.uuid4()), "--days", "1", "--period", "hour"],
    ],
)
def test_the_operator_script_rejects_unclear_ranges_and_tenants(args: list[str]) -> None:
    from scripts.ops import decision_shadow_report

    with pytest.raises(SystemExit) as exc:
        decision_shadow_report.main(args, environ={"STOREOS_SERVICE_DSN": _ADMIN_DSN})

    assert exc.value.code == 2
