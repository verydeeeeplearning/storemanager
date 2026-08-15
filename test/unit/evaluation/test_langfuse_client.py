"""실 Langfuse SDK 래퍼 (PLAN_46 Phase 8.1).

시그니처는 설치본 실측으로 고정했다(langfuse 4.14.4):
`run_experiment(*, name, run_name, description, data, task, evaluators, ...)`.

여기서 지키는 것 셋:
1. `description`·`metadata`를 **넘기지 않는다** — 자유 텍스트 자리를 열지 않는다(8.0a)
2. 빈 데이터셋으로 돌린 실험이 "통과"로 읽히지 않는다
3. 모르는 평가값은 **통과가 아니다** — 애매한 평가가 게이트를 열면 안 된다
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.evaluation.langfuse_client import LangfuseExperimentClient


class _Evaluation:
    def __init__(self, name: str, value: Any, comment: str = "") -> None:
        self.name = name
        self.value = value
        self.comment = comment


class _ItemResult:
    def __init__(self, evaluations: list[_Evaluation]) -> None:
        self.evaluations = evaluations


class _ExperimentResult:
    def __init__(self, item_results: list[_ItemResult]) -> None:
        self.item_results = item_results


class _SDK:
    def __init__(self, result: Any = None) -> None:
        self.calls: list[dict[str, Any]] = []
        # 기본값이 **1건 실행**인 이유: 실 서버는 보낸 아이템마다 결과를 돌려준다.
        # 빈 결과를 기본으로 두면 `_require_every_item_ran`이 늘 걸리고, 그 방어가
        # 실제로 무엇을 잡는지 흐려진다(0건은 '조용히 건너뜀'의 신호다 — 2026-08-15 실측).
        self._result = result or _ExperimentResult([_ItemResult([])])

    def run_experiment(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return self._result


_REF_ITEM = {
    "case_key": "f01-urgent-miss",
    "input_ref": "sha256:" + "a" * 64,
    "expected_output_ref": "sha256:" + "b" * 64,
    "required_events": ("agent.run", "model.turn"),
}
"""참조만 든 아이템. 형태 강제는 `require_ref_only`가 하고, 그 자체 검증은
`test/security/test_eval_dataset_ref_only.py`가 소유한다."""


def _client(sdk: _SDK, *, items: list[Any] | None = None) -> LangfuseExperimentClient:
    return LangfuseExperimentClient(
        client=sdk,
        load_dataset=lambda _ref: items if items is not None else [dict(_REF_ITEM)],
        task=lambda **_kw: "out",
    )


class TestFreeTextSlotsStayClosed:
    def test_description_and_metadata_are_not_sent(self) -> None:
        sdk = _SDK()
        _client(sdk).run_experiment(dataset_ref="ds", baseline_window="7d", run_id="r-1")
        sent = sdk.calls[0]
        assert "description" not in sent
        assert "metadata" not in sent

    def test_only_the_expected_keys_are_sent(self) -> None:
        sdk = _SDK()
        _client(sdk).run_experiment(dataset_ref="ds", baseline_window="7d", run_id="r-1")
        assert set(sdk.calls[0]) == {"name", "run_name", "data", "task", "evaluators"}


class TestEmptyDatasetIsRefused:
    def test_empty_dataset_raises(self) -> None:
        """🚨 빈 데이터셋으로 돌린 실험은 '통과'가 아니다."""
        with pytest.raises(InvalidValue, match="no items"):
            _client(_SDK(), items=[]).run_experiment(
                dataset_ref="ds", baseline_window="7d", run_id="r-1"
            )


class TestSilentlySkippedItemsAreRefused:
    """🚨 실 서버는 형태가 어긋난 아이템을 **예외 없이** 건너뛴다 (2026-08-15 실측).

        Item 0 failed: Experiment Item is missing input. Skipping item.
        item_results: 0

    실험이 "성공"으로 끝나고 점수가 0건이면 상류에서 **"실패가 없다"로 읽힌다.**
    보낸 개수와 돌아온 개수를 대조해 그 상태를 실패로 만든다.
    """

    def test_zero_results_for_one_item_is_refused(self) -> None:
        sdk = _SDK(_ExperimentResult([]))
        with pytest.raises(InvalidValue, match="1건을 보냈는데 0건"):
            _client(sdk).run_experiment(dataset_ref="ds", baseline_window="7d", run_id="r-1")

    def test_a_partial_run_is_refused(self) -> None:
        """일부만 돌아도 안 된다 — 건너뛴 케이스가 '통과'로 세어지면 커버리지가 거짓이 된다."""
        sdk = _SDK(_ExperimentResult([_ItemResult([])]))
        with pytest.raises(InvalidValue, match="2건을 보냈는데 1건"):
            _client(
                sdk, items=[dict(_REF_ITEM), {**_REF_ITEM, "case_key": "f02-x"}]
            ).run_experiment(dataset_ref="ds", baseline_window="7d", run_id="r-1")


class TestTheSdkGetsTheShapeItRequires:
    """SDK의 `LocalExperimentItem`은 키가 `input`/`expected_output`/`metadata`로 고정이다."""

    def test_refs_are_mapped_onto_the_sdk_item_shape(self) -> None:
        sdk = _SDK()
        _client(sdk).run_experiment(dataset_ref="ds", baseline_window="7d", run_id="r-1")
        item = sdk.calls[0]["data"][0]
        assert set(item) == {"input", "expected_output", "metadata"}
        assert item["input"] == _REF_ITEM["input_ref"]
        assert item["expected_output"] == _REF_ITEM["expected_output_ref"]

    def test_metadata_carries_only_the_slug_and_the_vocabulary(self) -> None:
        """🔒 item metadata는 자유 딕셔너리다 — 무엇이 들어가는지 고정한다."""
        sdk = _SDK()
        _client(sdk).run_experiment(dataset_ref="ds", baseline_window="7d", run_id="r-1")
        metadata = sdk.calls[0]["data"][0]["metadata"]
        assert set(metadata) == {"case_key", "required_events"}
        assert metadata["case_key"] == "f01-urgent-miss"


class TestScoreNormalization:
    def _run(self, evaluations: list[_Evaluation]) -> list[dict[str, Any]]:
        sdk = _SDK(_ExperimentResult([_ItemResult(evaluations)]))
        return _client(sdk).run_experiment(dataset_ref="ds", baseline_window="7d", run_id="r-1")

    def test_true_becomes_go(self) -> None:
        assert self._run([_Evaluation("grounding", True, "일치")])[0]["verdict"] == "go"

    def test_false_becomes_no_go(self) -> None:
        assert self._run([_Evaluation("grounding", False)])[0]["verdict"] == "no_go"

    def test_positive_number_becomes_go(self) -> None:
        assert self._run([_Evaluation("score", 0.9)])[0]["verdict"] == "go"

    def test_zero_becomes_no_go(self) -> None:
        assert self._run([_Evaluation("score", 0)])[0]["verdict"] == "no_go"

    def test_comment_becomes_the_reason(self) -> None:
        assert self._run([_Evaluation("g", True, "근거 일치")])[0]["reason"] == "근거 일치"

    def test_category_comes_from_the_evaluation_name(self) -> None:
        assert self._run([_Evaluation("eligibility", True)])[0]["category"] == "eligibility"


class TestUnknownValuesDoNotPass:
    """🔒 모르는 값은 통과가 아니다 — 애매한 평가가 게이트를 열면 안 된다."""

    @pytest.mark.parametrize("value", [None, object(), "maybe", "", []])
    def test_unknown_value_is_no_go(self, value: Any) -> None:
        sdk = _SDK(_ExperimentResult([_ItemResult([_Evaluation("c", value)])]))
        scores = _client(sdk).run_experiment(dataset_ref="ds", baseline_window="7d", run_id="r-1")
        assert scores[0]["verdict"] == "no_go"


class TestFailClosedAssembly:
    def test_missing_client_is_refused(self) -> None:
        with pytest.raises(InvalidValue, match="client"):
            LangfuseExperimentClient(client=None, load_dataset=lambda _r: [1], task=lambda: None)

    def test_missing_loader_is_refused(self) -> None:
        with pytest.raises(InvalidValue, match="dataset loader"):
            LangfuseExperimentClient(client=_SDK(), load_dataset=None, task=lambda: None)  # type: ignore[arg-type]

    def test_missing_task_is_refused(self) -> None:
        with pytest.raises(InvalidValue, match="task"):
            LangfuseExperimentClient(client=_SDK(), load_dataset=lambda _r: [1], task=None)
