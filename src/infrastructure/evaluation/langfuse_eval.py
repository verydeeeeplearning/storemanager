"""Langfuse eval 어댑터 — `eval_automation` 포트 **뒤**에 들어간다 (PLAN_46 Phase 8.1).

## 무엇을 새로 만들지 않는가

평가 계약은 `src/domain/interfaces/ports/eval_automation.py`에 **이미 있다** —
`EvalBacktestRun`·`JudgeVerdict`·`HoldoutDatasetRef`·`PromotionProposal`. 승격 게이트
소유자는 PLAN_11이다. Langfuse 개념(dataset run / score / run_evaluator)을 그대로 들이면
평가·승격이 두 벌이 되고, 출시를 막는 게이트가 어느 쪽인지 모르게 된다.

AGENTS.md가 이 규칙을 못박는다 — "평가는 Langfuse, **단** 기존 포트 뒤의 어댑터로
들어간다. 평가·승격 개념을 복제하지 않는다." 도너 이식에서 배운 것과 같다:
**계약을 넓히거나 어댑터를 꽂되, 개념을 복제하지 않는다.**

| Langfuse 개념 | 대응하는 기존 계약 |
|---|---|
| `run_experiment(...)` | `EvalBacktestRun` |
| dataset item | `HoldoutDatasetRef` |
| score / evaluator | `JudgeVerdict` |
| 집계 게이트 | `PromotionProposal` · PLAN_11 |

## 8.0a 판정 — 보존은 우리 쪽에서 통제한다

Langfuse의 **retention 정책은 EE 기능**이다(MIT 코어 아님). Langfuse 안의 데이터에
보존 기간을 강제하려면 `LANGFUSE_EE_LICENSE_KEY`가 필요하다. 그 의존을 만들지 않는다.

대신 **무엇을 보낼지**를 우리가 정한다. 아래 `run_experiment` 호출은 키워드가 고정돼
있고 자유 텍스트 자리가 없다 — 참조(`*_ref`)와 창(window)만 나간다. 자유 텍스트 필드를
하나라도 열어두면 언젠가 원문이 실린다. 그래서 열지 않는다.

배포는 **self-host**다(8.0 H-9). Langfuse Cloud를 쓰게 되면 그때 국외이전 검토
(동의서·DPA)가 필요하다 — self-host인 한 그 논점은 닫혀 있다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import EvalBacktestRun, JudgeVerdict

_VERDICTS = frozenset({"go", "no_go"})


@dataclass
class LangfuseEvalRunner:
    """self-hosted Langfuse 위에서 백테스트를 돌리고 판정을 기존 계약으로 옮긴다."""

    client: Any
    evaluator_version: str

    def __post_init__(self) -> None:
        if self.client is None:
            raise InvalidValue(
                "Langfuse eval runner requires a client — "
                "없으면 eval이 조용히 돌지 않고 게이트가 통과한 것처럼 보인다"
            )
        if not isinstance(self.evaluator_version, str) or not self.evaluator_version.strip():
            raise InvalidValue(
                "Langfuse eval runner requires an evaluator version — "
                "어떤 평가자가 낸 판정인지 모르면 재현할 수 없다"
            )

    def run_backtest(
        self, *, dataset_ref: str, baseline_window: str, run_id: str
    ) -> EvalBacktestRun:
        """배포 전 백테스트 1회. 반환은 기존 `EvalBacktestRun` 계약이다."""
        self._experiment(dataset_ref=dataset_ref, baseline_window=baseline_window, run_id=run_id)
        return EvalBacktestRun(
            run_id=run_id,
            baseline_window=baseline_window,
            evaluator_version=self.evaluator_version,
        )

    def judge(
        self, *, dataset_ref: str, run_id: str, trace_id: str, baseline_window: str
    ) -> tuple[JudgeVerdict, ...]:
        """카테고리별 go/no_go 판정. rubric 점수가 아니라 **카테고리당 bool + 사유**다."""
        scores = self._experiment(
            dataset_ref=dataset_ref, baseline_window=baseline_window, run_id=run_id
        )
        return tuple(self._verdict(score, run_id=run_id, trace_id=trace_id) for score in scores)

    def _experiment(
        self, *, dataset_ref: str, baseline_window: str, run_id: str
    ) -> Sequence[Mapping[str, Any]]:
        """🔒 나가는 payload는 여기 세 키가 전부다. 자유 텍스트 자리를 만들지 않는다."""
        return self.client.run_experiment(
            dataset_ref=dataset_ref, baseline_window=baseline_window, run_id=run_id
        )

    def _verdict(self, score: Mapping[str, Any], *, run_id: str, trace_id: str) -> JudgeVerdict:
        category = str(score.get("category", "")).strip()
        if not category:
            raise InvalidValue(
                "judge score has no category — 카테고리당 1 judge라 이것이 feedback key다"
            )
        verdict = str(score.get("verdict", "")).strip()
        if verdict not in _VERDICTS:
            raise InvalidValue(
                f"unknown judge verdict {verdict!r} (expected go/no_go) — "
                "모르는 값을 조용히 통과시키면 게이트 판정이 흐려진다"
            )
        return JudgeVerdict(
            verdict=verdict,  # type: ignore[arg-type]
            category=category,
            reason=str(score.get("reason", "")),
            evaluator_version=self.evaluator_version,
            run_id=run_id,
            trace_id=trace_id,
        )
