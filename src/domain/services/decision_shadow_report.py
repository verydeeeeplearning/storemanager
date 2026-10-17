"""그림자 기록 묶음을 일치율과 확률 구간별 건수로 접는 순수 규칙 (P71-DSHADOW).

이 모듈은 숫자를 정하지 않습니다. `on` 전환 기준, 수락과 거절 임계값, 허용 오차는 사용자가 정합니다.
여기서는 기록된 값을 세어 보여 주기만 합니다.

## 무엇을 세는가

| 값 | 뜻 |
|---|---|
| `agree` / `disagree` | Decision이 의견을 냈고 기존 판단과 같다 / 다르다 |
| `no_opinion` | Decision이 `defer`나 `unavailable`이라 비교하지 않았다 |
| `agreement_rate` | `agree / (agree + disagree)`. 의견이 없으면 `None` |
| `by_decision` | Decision이 고른 판단별 건수. 근거 대조의 `accept` 불일치가 통과 방향 오판 후보다 |
| `buckets` | 확률을 10개 구간으로 나눈 건수. 보정 확인에 쓴다 |

## 보정 확인에 쓰는 법

근거 대조는 확률이 '근거 있음일 확률'이므로 구간마다 `existing_positive / total`(기존 경로가
'근거 있음'으로 판단한 비율)이 구간의 확률 범위 안에 드는지 봅니다. 질문 분류는 확률이 '고른
의도의 확률'이므로 구간의 `agree / (agree + disagree)`가 구간의 확률 범위 안에 드는지 봅니다.
두 경우 모두 기준은 기존 경로가 낸 판단이지 사람 라벨이 아닙니다. 사람 라벨과의 비교는
`domain/services/decision_routing.py`의 조정 계획을 따릅니다.

## 한계

질문 분류에서 임계값 미만이면 고른 의도 값이 기록되지 않고 `defer`만 남습니다. 그 행은
`no_opinion`이며 확률 구간의 `total`에는 들어가지만 `agree`와 `disagree`에는 들어가지 않습니다.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Final

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.decision_shadow_report import ShadowGroup, ShadowPeriod

__all__ = [
    "PROBABILITY_BINS",
    "SHADOW_AUDIT_ACTION",
    "BucketStat",
    "ConsumerStat",
    "DecisionStat",
    "PeriodReport",
    "ShadowReport",
    "build_shadow_report",
]

#: 감사 행 `action`. 쓰는 쪽(`RepositoryAuditSink`)이 `model_gateway.` 뒤에 이벤트 이름을 붙인다.
SHADOW_AUDIT_ACTION: Final = "model_gateway.decision.shadow"
PROBABILITY_BINS: Final = 10

#: 기존 판단이 '긍정'인 값. 이 소비자만 구간별 긍정 건수를 센다.
_POSITIVE_EXISTING: Final = {"grounding": "grounded"}
_AGREE: Final = "true"
_DISAGREE: Final = "false"
_NO_OPINION: Final = "none"


@dataclass(frozen=True, slots=True)
class BucketStat:
    index: int
    lower: float
    upper: float
    upper_inclusive: bool
    total: int
    agree: int
    disagree: int
    no_opinion: int
    existing_positive: int | None
    """기존 판단이 '긍정'인 건수. 긍정 값이 정의되지 않은 소비자는 `None`."""


@dataclass(frozen=True, slots=True)
class DecisionStat:
    decision: str
    total: int
    agree: int
    disagree: int


@dataclass(frozen=True, slots=True)
class ConsumerStat:
    consumer: str
    total: int
    agree: int
    disagree: int
    no_opinion: int
    unrecognized: int
    """`agree` 값이 `true`, `false`, `none`이 아닌 건수. 기록 계약이 어긋났다는 신호다."""
    no_probability: int
    by_decision: tuple[DecisionStat, ...]
    buckets: tuple[BucketStat, ...]

    @property
    def agreement_rate(self) -> float | None:
        opined = self.agree + self.disagree
        return None if opined == 0 else self.agree / opined


@dataclass(frozen=True, slots=True)
class PeriodReport:
    period_start: date | None
    consumers: tuple[ConsumerStat, ...]


@dataclass(frozen=True, slots=True)
class ShadowReport:
    period: ShadowPeriod
    overall: tuple[ConsumerStat, ...]
    periods: tuple[PeriodReport, ...]

    @property
    def total(self) -> int:
        return sum(stat.total for stat in self.overall)

    def as_payload(self) -> dict[str, Any]:
        """JSON으로 내보낼 값. 건수와 비율만 있고 요청, 행위자, 테넌트 식별자는 없다."""
        return {
            "period": self.period,
            "total": self.total,
            "consumers": {stat.consumer: _consumer_payload(stat) for stat in self.overall},
            "periods": [
                {
                    "period_start": None if p.period_start is None else p.period_start.isoformat(),
                    "consumers": {stat.consumer: _consumer_payload(stat) for stat in p.consumers},
                }
                for p in self.periods
            ],
        }


def build_shadow_report(
    groups: Sequence[ShadowGroup], *, period: ShadowPeriod, bins: int = PROBABILITY_BINS
) -> ShadowReport:
    """묶음을 소비자별 통계로 접는다. 기간을 나누면 기간별 통계도 함께 낸다."""
    for group in groups:
        if group.bin is not None and not 0 <= group.bin < bins:
            raise InvalidValue(f"shadow probability bin {group.bin} is outside 0..{bins - 1}")
    periods: tuple[PeriodReport, ...] = ()
    if period != "all":
        starts = sorted({g.period_start for g in groups if g.period_start is not None})
        periods = tuple(
            PeriodReport(start, _fold([g for g in groups if g.period_start == start], bins))
            for start in starts
        )
    return ShadowReport(period=period, overall=_fold(groups, bins), periods=periods)


def _fold(groups: Sequence[ShadowGroup], bins: int) -> tuple[ConsumerStat, ...]:
    by_consumer: dict[str, list[ShadowGroup]] = defaultdict(list)
    for group in groups:
        by_consumer[group.consumer].append(group)
    return tuple(_consumer(name, by_consumer[name], bins) for name in sorted(by_consumer))


def _consumer(name: str, groups: Sequence[ShadowGroup], bins: int) -> ConsumerStat:
    positive = _POSITIVE_EXISTING.get(name)
    totals = {"agree": 0, "disagree": 0, "no_opinion": 0, "unrecognized": 0}
    no_probability = 0
    decisions: dict[str, dict[str, int]] = defaultdict(
        lambda: {"total": 0, "agree": 0, "disagree": 0}
    )
    cells = [
        {"total": 0, "agree": 0, "disagree": 0, "no_opinion": 0, "positive": 0} for _ in range(bins)
    ]
    for group in groups:
        kind = _kind(group.agree)
        totals[kind] += group.count
        decision = decisions[group.decision]
        decision["total"] += group.count
        if kind in {"agree", "disagree"}:
            decision[kind] += group.count
        if group.bin is None:
            no_probability += group.count
            continue
        cell = cells[group.bin]
        cell["total"] += group.count
        if kind in {"agree", "disagree", "no_opinion"}:
            cell[kind] += group.count
        if positive is not None and group.existing == positive:
            cell["positive"] += group.count
    return ConsumerStat(
        consumer=name,
        total=sum(g.count for g in groups),
        agree=totals["agree"],
        disagree=totals["disagree"],
        no_opinion=totals["no_opinion"],
        unrecognized=totals["unrecognized"],
        no_probability=no_probability,
        by_decision=tuple(
            DecisionStat(d, row["total"], row["agree"], row["disagree"])
            for d, row in sorted(decisions.items())
        ),
        buckets=tuple(_bucket(i, cell, bins, positive is not None) for i, cell in enumerate(cells)),
    )


def _kind(agree: str) -> str:
    if agree == _AGREE:
        return "agree"
    if agree == _DISAGREE:
        return "disagree"
    if agree == _NO_OPINION:
        return "no_opinion"
    return "unrecognized"


def _bucket(index: int, cell: dict[str, int], bins: int, counts_positive: bool) -> BucketStat:
    return BucketStat(
        index=index,
        lower=index / bins,
        upper=(index + 1) / bins,
        upper_inclusive=index == bins - 1,
        total=cell["total"],
        agree=cell["agree"],
        disagree=cell["disagree"],
        no_opinion=cell["no_opinion"],
        existing_positive=cell["positive"] if counts_positive else None,
    )


def _consumer_payload(stat: ConsumerStat) -> dict[str, Any]:
    return {
        "total": stat.total,
        "agree": stat.agree,
        "disagree": stat.disagree,
        "no_opinion": stat.no_opinion,
        "unrecognized": stat.unrecognized,
        "no_probability": stat.no_probability,
        "agreement_rate": stat.agreement_rate,
        "by_decision": [
            {"decision": d.decision, "total": d.total, "agree": d.agree, "disagree": d.disagree}
            for d in stat.by_decision
        ],
        "buckets": [
            {
                "range": [b.lower, b.upper],
                "upper_inclusive": b.upper_inclusive,
                "total": b.total,
                "agree": b.agree,
                "disagree": b.disagree,
                "no_opinion": b.no_opinion,
                "existing_positive": b.existing_positive,
            }
            for b in stat.buckets
        ],
    }
