"""Langfuse eval 어댑터 — 기존 포트 뒤에 들어간다 (PLAN_46 Phase 8.1).

**새 평가 개념을 만들지 않는다.** `eval_automation.py`에 계약이 이미 있다 —
`EvalBacktestRun`·`JudgeVerdict`·`HoldoutDatasetRef`. 승격 게이트 소유자는 PLAN_11이다.
Langfuse 개념을 그대로 들이면 승격 게이트가 두 벌이 되고, 어느 쪽이 출시를 막는지
모르게 된다. 도너 이식에서 배운 것과 같은 규칙이다.

## 8.0a 판정 — 보존은 **우리 쪽에서** 통제한다

Langfuse의 retention 정책은 **EE 기능**이다(MIT 코어 아님). 그것에 기대면 라이선스가
필요해진다. 대신 **무엇을 보낼지**를 우리가 정한다 — 어댑터가 내보내는 payload는
스키마가 고정돼 있고 원문을 싣지 않는다. Langfuse는 짧은 창의 참조만 본다.

그래서 이 테스트의 핵심은 "무엇이 나가지 **않는가**"다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.evaluation.langfuse_eval import LangfuseEvalRunner


class _Client:
    """Langfuse 클라이언트 자리. 실제로 나간 payload를 그대로 붙잡는다."""

    def __init__(self, scores: list[dict[str, Any]] | None = None) -> None:
        self.experiments: list[dict[str, Any]] = []
        self._scores = scores or [
            {"category": "grounding", "verdict": "go", "reason": "근거 일치"},
        ]

    def run_experiment(self, **payload: Any) -> list[dict[str, Any]]:
        self.experiments.append(payload)
        return self._scores


def _runner(client: Any) -> LangfuseEvalRunner:
    return LangfuseEvalRunner(client=client, evaluator_version="ev-1")


class TestMapsOntoExistingContracts:
    def test_returns_an_eval_backtest_run(self) -> None:
        run = _runner(_Client()).run_backtest(
            dataset_ref="ds-2026-08", baseline_window="7d", run_id="r-1"
        )
        assert (run.run_id, run.baseline_window, run.evaluator_version) == ("r-1", "7d", "ev-1")

    def test_scores_become_judge_verdicts(self) -> None:
        client = _Client(
            [
                {"category": "grounding", "verdict": "go", "reason": "일치"},
                {"category": "eligibility", "verdict": "no_go", "reason": "약한 기준"},
            ]
        )
        verdicts = _runner(client).judge(
            dataset_ref="ds", run_id="r-1", trace_id="t-1", baseline_window="7d"
        )
        assert [(v.category, v.verdict) for v in verdicts] == [
            ("grounding", "go"),
            ("eligibility", "no_go"),
        ]

    def test_verdicts_carry_the_evaluator_version_for_reproducibility(self) -> None:
        verdicts = _runner(_Client()).judge(
            dataset_ref="ds", run_id="r-1", trace_id="t-1", baseline_window="7d"
        )
        assert verdicts[0].evaluator_version == "ev-1"

    def test_verdicts_are_bound_to_the_run_and_trace(self) -> None:
        """`JudgeVerdict`가 run_id·trace_id를 NOT NULL로 요구한다 — sink join의 근거다."""
        verdicts = _runner(_Client()).judge(
            dataset_ref="ds", run_id="r-9", trace_id="t-9", baseline_window="7d"
        )
        assert (verdicts[0].run_id, verdicts[0].trace_id) == ("r-9", "t-9")


class TestOnlyReferencesLeaveTheBoundary:
    """🔒 8.0a — 보존을 Langfuse에 맡기지 않으려면 **원문을 보내지 않아야** 한다."""

    def test_payload_carries_only_declared_keys(self) -> None:
        client = _Client()
        _runner(client).run_backtest(dataset_ref="ds", baseline_window="7d", run_id="r-1")
        assert set(client.experiments[0]) == {"dataset_ref", "baseline_window", "run_id"}

    def test_free_text_is_refused(self) -> None:
        """자유 텍스트를 실을 자리가 아예 없다 — 있으면 언젠가 원문이 들어간다."""
        with pytest.raises(TypeError):
            _runner(_Client()).run_backtest(  # type: ignore[call-arg]
                dataset_ref="ds", baseline_window="7d", run_id="r-1", notes="사장님 전화번호"
            )


class TestFailClosed:
    def test_missing_client_is_refused_at_construction(self) -> None:
        """클라이언트 없이 조립되면 eval이 **조용히 안 돌아간다** — 그 상태를 막는다."""
        with pytest.raises(InvalidValue, match="client"):
            LangfuseEvalRunner(client=None, evaluator_version="ev-1")

    def test_blank_evaluator_version_is_refused(self) -> None:
        # 버전이 없으면 어떤 평가자가 낸 판정인지 재현할 수 없다.
        with pytest.raises(InvalidValue, match="evaluator"):
            LangfuseEvalRunner(client=_Client(), evaluator_version="  ")

    def test_unknown_verdict_value_is_refused(self) -> None:
        """`go`/`no_go` 밖의 값을 조용히 통과시키면 게이트 판정이 흐려진다."""
        client = _Client([{"category": "c", "verdict": "maybe", "reason": "r"}])
        with pytest.raises(InvalidValue, match="verdict"):
            _runner(client).judge(dataset_ref="ds", run_id="r", trace_id="t", baseline_window="7d")

    def test_missing_category_is_refused(self) -> None:
        client = _Client([{"verdict": "go", "reason": "r"}])
        with pytest.raises(InvalidValue, match="category"):
            _runner(client).judge(dataset_ref="ds", run_id="r", trace_id="t", baseline_window="7d")
