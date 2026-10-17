"""Decision 그림자 기록을 집계해 보여 준다. 읽기 전용이며 provider를 부르지 않는다.

`STOREOS_DECISION_MODE=shadow`일 때 쌓인 감사 행(`model_gateway.decision.shadow`)을 한 테넌트,
한 기간 범위로 읽어 소비자별 일치율, Decision 판단별 건수, 확률 구간별 건수를 출력한다.
요청 식별자, 행위자, 질문과 근거 원문은 읽지도 출력하지도 않는다.

사용법:

    # 최근 7일 전체
    uv run --frozen --no-sync python -m scripts.ops.decision_shadow_report \\
        --tenant-id <테넌트 UUID> --days 7

    # 날짜 범위를 일 단위로 나눠 사람이 읽는 표로
    uv run --frozen --no-sync python -m scripts.ops.decision_shadow_report \\
        --tenant-id <테넌트 UUID> --since 2026-10-01 --until 2026-10-08 --period day --format text

날짜는 한국 시간이다. `--since 2026-10-01`은 한국 시간 10월 1일 0시이고, 범위는 `[since,
until)`이다. 시간대 표시가 없는 날짜 시각도 한국 시간으로 읽는다. 연결은 `STOREOS_SERVICE_DSN`을
쓴다.

출력을 읽는 법은 `src/domain/services/decision_shadow_report.py` 머리말에 있다. 이 스크립트는 `on`
전환 기준 숫자를 정하지 않는다. 기준은 사용자가 정한다.

종료 코드: 0 집계 성공(행이 0건이어도 0), 2 실패 또는 잘못된 인자.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from src.domain.interfaces.ports.decision_shadow_report import ShadowPeriod  # noqa: E402
from src.domain.services.decision_shadow_report import (  # noqa: E402
    PROBABILITY_BINS,
    ConsumerStat,
    ShadowReport,
    build_shadow_report,
)
from src.infrastructure.persistence.decision_shadow_reader import (  # noqa: E402
    PostgresDecisionShadowReader,
)

_KST = timezone(timedelta(hours=9))
#: `--until`을 주지 않으면 끝이 열린 범위다. Python이 표현할 수 있는 먼 미래로 둔다.
_OPEN_END = datetime(9999, 1, 1, tzinfo=UTC)
_PERIODS: tuple[ShadowPeriod, ...] = ("all", "day", "week", "month")


def _moment(text: str) -> datetime:
    """`YYYY-MM-DD` 또는 ISO 8601 시각. 시간대가 없으면 한국 시간이다."""
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not an ISO date or time: {text!r}") from exc
    return parsed.replace(tzinfo=_KST) if parsed.tzinfo is None else parsed


def _positive_days(text: str) -> int:
    try:
        days = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from exc
    if not 1 <= days <= 3660:
        raise argparse.ArgumentTypeError("days must be between 1 and 3660")
    return days


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--tenant-id", required=True, type=UUID)
    parser.add_argument("--days", type=_positive_days, help="지금부터 거슬러 올라갈 일수")
    parser.add_argument("--since", type=_moment, help="범위 시작(포함)")
    parser.add_argument("--until", type=_moment, help="범위 끝(제외). 생략하면 열린 끝")
    parser.add_argument("--period", choices=_PERIODS, default="all")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    return parser


def _range(args: argparse.Namespace, parser: argparse.ArgumentParser) -> tuple[datetime, datetime]:
    if (args.days is None) == (args.since is None):
        parser.error("give exactly one of --days or --since")
    if args.days is not None:
        if args.until is not None:
            parser.error("--until goes with --since, not --days")
        return datetime.now(UTC) - timedelta(days=args.days), _OPEN_END
    until = args.until if args.until is not None else _OPEN_END
    if until <= args.since:
        parser.error("--until must be later than --since")
    return args.since, until


def _percent(rate: float | None) -> str:
    return "-" if rate is None else f"{rate * 100:.1f}%"


def _consumer_lines(stat: ConsumerStat, indent: str) -> list[str]:
    lines = [
        f"{indent}[{stat.consumer}] total={stat.total} agree={stat.agree} "
        f"disagree={stat.disagree} no_opinion={stat.no_opinion} "
        f"agreement={_percent(stat.agreement_rate)} no_probability={stat.no_probability}"
        + (f" unrecognized={stat.unrecognized}" if stat.unrecognized else "")
    ]
    for d in stat.by_decision:
        lines.append(
            f"{indent}  decision {d.decision}: total={d.total} "
            f"agree={d.agree} disagree={d.disagree}"
        )
    positive = stat.buckets[0].existing_positive is not None
    header = f"{indent}  probability   total  agree  disagree  no_opinion"
    lines.append(header + ("  existing_positive" if positive else ""))
    for b in stat.buckets:
        row = (
            f"{indent}  {b.lower:.1f}-{b.upper:.1f}    "
            f"{b.total:>6} {b.agree:>6} {b.disagree:>9} {b.no_opinion:>11}"
        )
        lines.append(row + (f" {b.existing_positive:>17}" if positive else ""))
    return lines


def _text(report: ShadowReport, since: datetime, until: datetime) -> str:
    end = "open" if until == _OPEN_END else until.isoformat()
    lines = [f"decision shadow report since={since.isoformat()} until={end} period={report.period}"]
    lines.append(f"total={report.total}")
    for stat in report.overall:
        lines.extend(_consumer_lines(stat, ""))
    for period in report.periods:
        lines.append(f"== {period.period_start} ==")
        for stat in period.consumers:
            lines.extend(_consumer_lines(stat, "  "))
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None, *, environ: Mapping[str, str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    since, until = _range(args, parser)
    env = os.environ if environ is None else environ
    dsn = env.get("STOREOS_SERVICE_DSN", "").strip()
    if not dsn:
        print(json.dumps({"error": "STOREOS_SERVICE_DSN_required"}))
        return 2

    def connect() -> psycopg.Connection[Any]:
        return psycopg.connect(dsn, connect_timeout=10)

    try:
        groups = PostgresDecisionShadowReader(connect).groups(
            tenant_id=str(args.tenant_id),
            since=since,
            until=until,
            period=args.period,
            bins=PROBABILITY_BINS,
        )
        report = build_shadow_report(groups, period=args.period)
    except Exception as exc:  # noqa: BLE001 - 연결 문자열과 행 내용을 운영 로그에 싣지 않는다
        print(json.dumps({"error": "shadow_report_failed", "kind": type(exc).__name__}))
        return 2
    if args.format == "text":
        print(_text(report, since, until))
        return 0
    payload = report.as_payload()
    payload.update(
        {
            "since": since.isoformat(),
            "until": None if until == _OPEN_END else until.isoformat(),
            "timezone": "Asia/Seoul",
            "provider_calls": 0,
        }
    )
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
