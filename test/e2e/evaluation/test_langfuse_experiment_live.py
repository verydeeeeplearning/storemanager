"""실 Langfuse 인스턴스로 어댑터 전 체인을 관통시킨다 — PLAN_46 Phase 8.3.

    docker compose -f deploy/local/langfuse/compose.yaml up -d
    STORE_OS_LIVE_TESTS=1 uv run pytest test/e2e/evaluation -q

## 왜 이 파일이 필요한가

8.1·8.2·8.3의 unit·security 테스트는 전부 **가짜 SDK**를 상대한다. 그 상태로는
"어댑터가 계약대로 부른다"까지만 증명되고, **실 서버가 그 호출을 받아주는지**는
증명되지 않는다. 이 세션 내내 지켜온 구분이다 — 착지 ≠ 활성화.

그리고 실제로 fake가 가린 것이 있었다(2026-08-15 실측):

1. `run_experiment` 시그니처가 가정과 달랐다 → 래퍼에서 흡수
2. `LocalExperimentItem`의 키가 `input`/`expected_output`/`metadata`로 **고정**이라
   우리 ref-only 형태를 그대로 넣으면 SDK가 **예외 없이 건너뛴다**:
   `Item 0 failed: Experiment Item is missing input. Skipping item.` → `item_results: 0`

2번이 특히 위험하다. 실험이 "성공"으로 끝나고 점수가 0건이면 상류에서
**"실패가 없다"로 읽힌다.** 그래서 매핑(`to_experiment_items`)과
개수 대조(`_require_every_item_ran`)를 둘 다 넣었고, 여기서 실물로 확인한다.

## 무엇을 확인하지 않는가

모델 품질은 보지 않는다. task는 결정론이다 — 여기서 재는 것은 **전송과 계약**이지
판정의 정확도가 아니다(그건 PLAN_11 승격 게이트가 소유한다).
"""

from __future__ import annotations

import os
from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.evaluation.langfuse_client import LangfuseExperimentClient
from src.infrastructure.evaluation.langfuse_eval import LangfuseEvalRunner

_HOST = os.environ.get("LANGFUSE_HOST", "http://localhost:3001")

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not os.environ.get("LANGFUSE_PUBLIC_KEY") or not os.environ.get("LANGFUSE_SECRET_KEY"),
        reason="LANGFUSE_PUBLIC_KEY/SECRET_KEY가 없습니다 (compose 기동 후 .env 참조)",
    ),
]

_EXPECTED = "sha256:" + "b" * 64


def _item(case_key: str = "f01-urgent-miss") -> dict[str, Any]:
    return {
        "case_key": case_key,
        "input_ref": "sha256:" + "a" * 64,
        "expected_output_ref": _EXPECTED,
        "required_events": ("agent.run", "model.turn"),
    }


def _task(*, item: Any, **_kw: Any) -> str:
    """결정론 task — 기대 참조를 그대로 돌려준다. 모델을 부르지 않는다."""
    return _EXPECTED


def _ref_match(*, output: Any, expected_output: Any = None, **_kw: Any) -> dict[str, Any]:
    return {
        "name": "ref_match",
        "value": output == expected_output,
        "comment": "출력 참조가 기대 참조와 일치",
    }


def _sdk() -> Any:
    from langfuse import Langfuse

    client = Langfuse(host=_HOST)
    if not client.auth_check():
        pytest.skip(f"Langfuse 인증 실패 — {_HOST} 기동 여부 확인")
    return client


def _client(items: list[dict[str, Any]]) -> LangfuseExperimentClient:
    return LangfuseExperimentClient(
        client=_sdk(),
        load_dataset=lambda _ref: items,
        task=_task,
        evaluators=[_ref_match],
    )


class TestTheWholeChainReachesTheServer:
    def test_an_experiment_actually_runs_and_scores_come_back(self) -> None:
        """🔒 8.3 — 우리 ref-only 아이템이 실 서버에서 **실제로 실행**된다."""
        scores = _client([_item()]).run_experiment(
            dataset_ref="storeos-eval-live", baseline_window="7d", run_id="live-1"
        )
        assert scores, "점수가 0건입니다 — 아이템이 조용히 건너뛰어졌을 수 있습니다"
        assert scores[0]["category"] == "ref_match"
        assert scores[0]["verdict"] == "go"

    def test_every_item_runs_not_just_the_first(self) -> None:
        items = [_item("f01-urgent-miss"), _item("f02-false-completion")]
        scores = _client(items).run_experiment(
            dataset_ref="storeos-eval-live", baseline_window="7d", run_id="live-2"
        )
        assert len(scores) == len(items)


class TestSilentSkipIsRefused:
    """🚨 실 서버가 형태 불일치 아이템을 **예외 없이** 건너뛴다 — 그것을 통과로 읽지 않는다."""

    def test_a_malformed_item_is_refused_before_it_reaches_the_server(self) -> None:
        # 우리 검증이 먼저 잡는다(자유 텍스트 자리 없음).
        with pytest.raises(InvalidValue):
            _client([{"input": "사장님 전화번호 010-1234-5678"}]).run_experiment(
                dataset_ref="storeos-eval-live", baseline_window="7d", run_id="live-3"
            )

    def test_a_skipped_item_surfaces_as_a_failure_not_an_empty_pass(self) -> None:
        """검증을 우회해 SDK에 직접 넣으면 서버가 건너뛴다 — 그때 개수 대조가 잡는다."""
        client = _sdk()
        result = client.run_experiment(
            name="storeos-eval-live",
            run_name="live-4",
            data=[{"case_key": "no-input-field"}],  # `input`이 없다
            task=_task,
            evaluators=[_ref_match],
        )
        ran = len(getattr(result, "item_results", []) or [])
        assert ran == 0, "서버 동작이 바뀌었습니다 — 개수 대조 방어의 전제를 다시 보세요"


class TestTheAdapterPortStillSpeaksTheContract:
    def test_run_backtest_returns_an_eval_backtest_run_against_the_real_server(self) -> None:
        """포트 계약(`EvalBacktestRun`)이 실 서버 경유에서도 그대로다."""
        runner = LangfuseEvalRunner(client=_client([_item()]), evaluator_version="ev-live-1")
        run = runner.run_backtest(
            dataset_ref="storeos-eval-live", baseline_window="7d", run_id="live-5"
        )
        assert (run.run_id, run.baseline_window, run.evaluator_version) == (
            "live-5",
            "7d",
            "ev-live-1",
        )
