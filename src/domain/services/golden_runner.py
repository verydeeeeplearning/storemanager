"""golden셋 지표 러너 — 다형태 baseline 집계 (PLAN_32A P0·L5 · PLAN_32B §3).

agnostic 검증의 토대: 형태가 다른 문서(법령조문·별표표·공고·서식·스캔·held-out)에 동일 지표를
돌려 **형태별 baseline**을 산출한다(이후 변경의 회귀 게이트 기준). 영구 held-out 형태는 baseline
집계에서 분리(overfitting 방어, L5). 순수: 외부 의존 0(ingest_metrics 재사용).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from statistics import fmean
from typing import Any

from src.domain.services.ingest_metrics import (
    content_block_count,
    modal_searchable_rate,
    noise_ratio,
)


@dataclass(frozen=True)
class GoldenDoc:
    """golden 코퍼스의 1형태 문서 — parse된 content_list + 형태명 + held-out 여부."""

    form: str
    content_list: Sequence[dict[str, Any]]
    held_out: bool = False


@dataclass(frozen=True)
class GoldenReport:
    """형태별 지표 + held-out 분리 + baseline(비-held-out) 집계."""

    per_form: dict[str, dict[str, float]]
    held_out_forms: tuple[str, ...]
    baseline: dict[str, float] = field(default_factory=dict)


def _metrics(content_list: Sequence[dict[str, Any]]) -> dict[str, float]:
    return {
        "noise_ratio": noise_ratio(content_list),
        "modal_searchable_rate": modal_searchable_rate(content_list),
        "content_block_count": float(content_block_count(content_list)),
    }


def run_golden_metrics(docs: Sequence[GoldenDoc]) -> GoldenReport:
    """형태별 결정론 지표 산출 + 비-held-out 평균 baseline. held-out은 분리 추적."""
    per_form = {d.form: _metrics(d.content_list) for d in docs}
    held = tuple(d.form for d in docs if d.held_out)
    in_baseline = [d.form for d in docs if not d.held_out]
    baseline: dict[str, float] = {}
    if in_baseline:
        for metric in ("noise_ratio", "modal_searchable_rate", "content_block_count"):
            baseline[metric] = fmean(per_form[f][metric] for f in in_baseline)
    return GoldenReport(per_form=per_form, held_out_forms=held, baseline=baseline)
