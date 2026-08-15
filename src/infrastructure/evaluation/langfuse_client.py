"""실 Langfuse SDK를 어댑터의 좁은 계약으로 좁히는 래퍼 (PLAN_46 Phase 8.1).

## 실측이 가정을 뒤집었다 (2026-08-15, langfuse 4.14.4 설치본)

`LangfuseEvalRunner`는 `run_experiment(dataset_ref=, baseline_window=, run_id=)`를
가정했다. 실제 시그니처는 다르다:

    run_experiment(*, name, run_name=None, description=None, data, task,
                   evaluators=[], composite_evaluator=None, run_evaluators=[],
                   max_concurrency=50, metadata=None, _dataset_version=None)

두 가지가 8.0a 판정을 바꾼다:

1. **`data`가 실제 아이템을 싣는다.** 실험을 돌리려면 데이터가 있어야 하므로
   "참조만 나간다"는 성립하지 않는다. 통제 지점은 **아이템이 만들어질 때**의
   redaction이지, 전송 시점의 필드 개수가 아니다.
2. `description`·`metadata`가 자유 텍스트 자리다. **열지 않는다** — 이 래퍼는
   그 둘을 아예 전달하지 않는다.

## 그래서 8.0a는 어떻게 되나

EE retention을 안 쓴다는 결론은 유지된다. 다만 근거가 바뀐다:
- ~~"참조만 나가니 보존할 것이 없다"~~ → 틀렸다
- **"아이템은 redaction을 통과한 것만 데이터셋에 들어간다"** — `FeedbackFlywheelEntry`가
  이미 그 3단계 게이트(`sme_approved`·`redaction_applied`·`assertion_eval_passed`)를
  계약으로 갖고 있다. 보존 통제는 그 입구에 있고, 여기는 그것을 우회하지 않는다.

`task`·`evaluators`는 조립 시점에 주입한다 — 무엇을 평가할지는 capability의 결정이지
전송 계층의 결정이 아니다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from src.domain.errors import InvalidValue
from src.infrastructure.evaluation.langfuse_dataset import to_experiment_items

DatasetLoader = Callable[[str], Sequence[Any]]
"""`dataset_ref` -> 실험에 넣을 아이템.

계약은 "redaction 통과분만"이지만 그 약속을 **말로 두지 않는다** —
`require_ref_only`가 어댑터 입구에서 형태를 강제한다(`langfuse_dataset.py`).
"""


@dataclass
class LangfuseExperimentClient:
    """`LangfuseEvalRunner`가 기대하는 `run_experiment(dataset_ref=, baseline_window=, run_id=)`를
    실 SDK 호출로 옮긴다.

    🔒 `description`·`metadata`를 **전달하지 않는다.** 자유 텍스트 자리를 열어두면
    언젠가 원문이 실린다(8.0a). 필요해지면 그때 스키마를 정해 열되, 기본은 닫힘이다.
    """

    client: Any
    """`langfuse.Langfuse` 인스턴스."""
    load_dataset: DatasetLoader
    """`dataset_ref`로 아이템을 가져온다. redaction 통과분만 돌려주는 것이 이 함수의 계약이다."""
    task: Any
    """실험이 실행할 대상(`TaskFunction`). capability의 결정이라 주입받는다."""
    evaluators: list[Any] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.client is None:
            raise InvalidValue("langfuse client is required")
        if not callable(self.load_dataset):
            raise InvalidValue("dataset loader is required — 아이템 없이 실험이 성립하지 않는다")
        if not callable(self.task):
            raise InvalidValue("experiment task is required")

    def run_experiment(
        self, *, dataset_ref: str, baseline_window: str, run_id: str
    ) -> list[dict[str, Any]]:
        """좁은 계약 → 실 SDK. 반환은 어댑터가 아는 score dict 목록으로 정규화한다.

        🔒 `to_experiment_items`가 **항상** 앞에 선다 — 참조-only 검증(`require_ref_only`)을
        거친 뒤 SDK가 요구하는 `input`/`expected_output`/`metadata` 형태로 옮긴다.
        로더 계약("redaction 통과분만")을 docstring으로만 두면 지켜지지 않는다.
        """
        data = list(to_experiment_items(list(self.load_dataset(dataset_ref))))
        result = self.client.run_experiment(
            name=dataset_ref,
            run_name=f"{run_id}:{baseline_window}",
            data=data,
            task=self.task,
            evaluators=list(self.evaluators),
            # description·metadata는 의도적으로 넘기지 않는다(8.0a).
        )
        _require_every_item_ran(result, sent=len(data), dataset_ref=dataset_ref)
        return _normalize_scores(result)


def _require_every_item_ran(result: Any, *, sent: int, dataset_ref: str) -> None:
    """🚨 보낸 개수와 돌아온 개수가 같아야 한다 (2026-08-15 실 인스턴스 실측).

    SDK는 형태가 어긋난 아이템을 **예외 없이** 건너뛴다:

        Item 0 failed: Experiment Item is missing input. Skipping item.

    그러면 `item_results`가 비고, 점수 0건은 상류에서 **"실패가 없다"로 읽힌다.**
    빈 결과와 '위반 없음'을 구별하지 못하면 게이트가 무의미해진다 — 이 레포에서
    반복해 적용한 규칙이다(`check_source_health`도 같은 이유로 빈 목록을 거절한다).
    """
    ran = len(getattr(result, "item_results", []) or [])
    if ran != sent:
        raise InvalidValue(
            f"dataset {dataset_ref!r}: {sent}건을 보냈는데 {ran}건만 실행됐습니다 — "
            "Langfuse가 형태가 맞지 않는 아이템을 조용히 건너뛴 것입니다. "
            "빈 결과를 '실패 없음'으로 읽으면 승격 게이트가 무의미해집니다."
        )


def _normalize_scores(result: Any) -> list[dict[str, Any]]:
    """`ExperimentResult` → `{category, verdict, reason}` 목록.

    Langfuse `Evaluation`은 `(name, value, comment, ...)`이다. `value`가 bool/숫자라
    go/no_go로 옮긴다 — 어댑터는 카테고리당 bool + 사유만 안다(`JudgeVerdict`).
    """
    scores: list[dict[str, Any]] = []
    for item in getattr(result, "item_results", []) or []:
        for evaluation in getattr(item, "evaluations", []) or []:
            name = getattr(evaluation, "name", "")
            value = getattr(evaluation, "value", None)
            scores.append(
                {
                    "category": name,
                    "verdict": "go" if _is_pass(value) else "no_go",
                    "reason": str(getattr(evaluation, "comment", "") or ""),
                }
            )
    return scores


def _is_pass(value: Any) -> bool:
    """통과 판정. **모르는 값은 통과가 아니다** — 애매한 평가가 게이트를 열면 안 된다."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value > 0
    if isinstance(value, str):
        return value.strip().casefold() in {"go", "pass", "true"}
    return False
