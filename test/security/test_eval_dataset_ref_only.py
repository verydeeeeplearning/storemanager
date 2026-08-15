"""평가 데이터셋은 **참조만** 밖으로 나간다 (PLAN_46 Phase 8 Quality Gate).

## 왜 이 파일이 security인가

Langfuse에 실험을 돌리려면 `run_experiment(data=...)`에 **실제 아이템**이 실린다
(8.0a 정정 — "참조만 나간다"는 처음 가정이 설치본 실측으로 틀렸다). 그러니
"무엇이 아이템이 될 수 있는가"가 곧 국외이전·PII 노출 표면이다.

이 레포는 이미 그 답을 갖고 있다. `eval_promotion._dataset_item`이
*"Metadata only: eval examples and the redacted snapshot never leave storage"*
라고 못박고, `GoldenTrajectoryCase`는 본문 대신 `input_ref`·`expected_output_ref`
(`sha256:...`)만 든다. 채점은 **서버가 저장소에서 원문을 꺼내** 한다.

그래서 어댑터가 지킬 것은 하나다: **그 형태를 벗어난 아이템을 거절한다.**
자유 텍스트를 담을 **자리 자체를 만들지 않으면** 원문이 실릴 수 없다.

## 느슨한 계약이 거짓말을 만든다

`DatasetLoader`는 `Callable[[str], Sequence[Any]]`였다. `Any`는 "무엇이든"이고,
redaction 약속은 docstring에만 살아 있었다. 이 세션에서 반복해 만난 결함 형태다
(`AlwaysGrounded`·`ConsoleNotifier`·`InMemoryStore`) — **필드가 있으면 언젠가 채워진다.**
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.evaluation.langfuse_dataset import require_ref_only

pytestmark = pytest.mark.security

_VALID = {
    "case_key": "f01-urgent-miss",
    "input_ref": "sha256:" + "a" * 64,
    "expected_output_ref": "sha256:" + "b" * 64,
    "required_events": ("agent.run", "model.turn", "trace.persist"),
}


def _item(**overrides: Any) -> dict[str, Any]:
    return {**_VALID, **overrides}


class TestTheShapeIsPinned:
    def test_a_ref_only_item_passes(self) -> None:
        assert require_ref_only([_item()])[0]["case_key"] == "f01-urgent-miss"

    def test_tuples_become_plain_json_ready_lists(self) -> None:
        """SDK로 나갈 때 직렬화 가능해야 한다 — tuple은 조용히 실패할 수 있다."""
        assert require_ref_only([_item()])[0]["required_events"] == [
            "agent.run",
            "model.turn",
            "trace.persist",
        ]

    def test_an_empty_dataset_is_refused(self) -> None:
        """빈 데이터셋으로 돌린 실험이 '통과'로 읽히면 게이트가 무의미해진다."""
        with pytest.raises(InvalidValue, match="no items"):
            require_ref_only([])


class TestThereIsNoPlaceToPutContent:
    """🔒 핵심 방어 — 자유 텍스트를 담을 **자리가 없다**."""

    def test_an_unknown_key_is_refused(self) -> None:
        with pytest.raises(InvalidValue, match="unexpected"):
            require_ref_only([_item(notes="사장님이 어제 전화로 알려준 매출")])

    def test_a_missing_key_is_refused(self) -> None:
        """반쪽 아이템을 통과시키면 채점이 무엇을 비교했는지 알 수 없다."""
        broken = _item()
        del broken["expected_output_ref"]
        with pytest.raises(InvalidValue, match="missing"):
            require_ref_only([broken])

    def test_a_non_mapping_item_is_refused(self) -> None:
        with pytest.raises(InvalidValue, match="mapping"):
            require_ref_only(["사장님 전화번호 010-1234-5678"])


class TestRefsMustActuallyBeRefs:
    """🔒 참조 필드에 원문을 밀어넣는 경로를 막는다."""

    @pytest.mark.parametrize("field", ["input_ref", "expected_output_ref"])
    def test_free_text_in_a_ref_field_is_refused(self, field: str) -> None:
        with pytest.raises(InvalidValue, match="opaque reference"):
            require_ref_only([_item(**{field: "어제 매출은 1,240,000원이었습니다"})])

    @pytest.mark.parametrize("field", ["input_ref", "expected_output_ref"])
    def test_a_ref_without_a_scheme_is_refused(self, field: str) -> None:
        # ':'가 없으면 참조가 아니라 그냥 문자열이다.
        with pytest.raises(InvalidValue, match="opaque reference"):
            require_ref_only([_item(**{field: "abcdef0123456789"})])

    @pytest.mark.parametrize("field", ["input_ref", "expected_output_ref"])
    def test_whitespace_in_a_ref_is_refused(self, field: str) -> None:
        with pytest.raises(InvalidValue, match="opaque reference"):
            require_ref_only([_item(**{field: "sha256:aaa bbb"})])


class TestTheGateIsWiredNotJustPresent:
    """🔒 검증기가 **어댑터 입구에 실제로 서 있는지** 본다.

    이 세션에서 반복해 만난 실패는 "코드가 없다"가 아니라 "있는데 안 불린다"였다
    (`착지 ≠ 활성화`). 검증기를 직접 부르는 테스트만 있으면 배선이 빠져도 초록이다.
    """

    def test_the_client_refuses_an_item_the_loader_handed_it(self) -> None:
        from src.infrastructure.evaluation.langfuse_client import LangfuseExperimentClient

        class _SDK:
            def __init__(self) -> None:
                self.called = False

            def run_experiment(self, **_kw: Any) -> Any:
                self.called = True
                return type("R", (), {"item_results": []})()

        sdk = _SDK()
        client = LangfuseExperimentClient(
            client=sdk,
            load_dataset=lambda _ref: [{"input": "어제 매출은 1,240,000원이었습니다"}],
            task=lambda **_kw: "out",
        )
        with pytest.raises(InvalidValue):
            client.run_experiment(dataset_ref="ds", baseline_window="7d", run_id="r-1")
        assert not sdk.called, "거절했어야 할 아이템이 이미 SDK로 나갔습니다"


class TestIdentifiersStaySlugs:
    def test_a_sentence_as_case_key_is_refused(self) -> None:
        """case_key는 식별자다. 문장이 들어오면 그건 내용이다."""
        with pytest.raises(InvalidValue, match="case_key"):
            require_ref_only([_item(case_key="3월 첫째주 김민수 사장님 매출 누락 건")])

    def test_an_overlong_case_key_is_refused(self) -> None:
        with pytest.raises(InvalidValue, match="case_key"):
            require_ref_only([_item(case_key="a" * 65)])

    def test_an_unknown_span_name_is_refused(self) -> None:
        """required_events는 관측 어휘(REQUIRED_SPAN_NAMES)다 — 자유 문자열이 아니다."""
        with pytest.raises(InvalidValue, match="span"):
            require_ref_only([_item(required_events=("사장님_확인",))])

    def test_an_empty_required_events_is_refused(self) -> None:
        """요구 이벤트가 없으면 어떤 궤적이든 '완주'로 읽힌다."""
        with pytest.raises(InvalidValue, match="required_events"):
            require_ref_only([_item(required_events=())])
