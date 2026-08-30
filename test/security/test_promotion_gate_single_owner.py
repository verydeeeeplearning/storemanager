"""승격 판정의 소유자는 PLAN_11 하나다 (PLAN_46 Phase 8.4).

## 무엇을 막는가

Langfuse는 `run_experiment(..., run_evaluators=[...])`를 제공한다. run 단위로 전체
아이템을 집계해 **run 수준 점수**를 낸다 — 그 형태가 정확히 "이 후보를 올려도 되나?"다.
그것을 승격 경로에 꽂는 순간 게이트가 **두 벌**이 되고, 출시를 무엇이 막았는지
말할 수 없게 된다. 도너 이식에서 배운 규칙과 같다: **개념을 복제하지 않는다.**

## 이 레포의 승격 게이트는 이미 촘촘하다

- `propose_promotion` — 순수 도메인 규칙(Wilson 하한 + 레벨별 임계). 판정은 여기서만 난다
- `assert_server_generated_promotion` — `eval_runs`와 `eval_run_evidence`를
  **필드 단위로 대조**한다(`r.passed=e.passed_count`, `r.total=e.case_count`, …)
- `require_passing_experiment` — 통과한 실험 증거가 있어야 한다
- `decide` — maker/checker 분리

## 그런데 `server_generated`는 **주장**이다

`eval_runs.server_generated`는 INSERT 시점에 코드가 넣는 boolean이다.
`0043_eval_trust_boundary.sql`의 트리거는 `BEFORE UPDATE OR DELETE`라
**이미 들어간 행을 불변으로** 만들 뿐, 누가 `true`로 넣는지는 막지 않는다.
CHECK 제약도 `evidence_ref`가 참조 모양인지만 본다.

즉 프로세스 안에 **새 eval 러너가 생기면**(= Phase 8이 하려는 일이 정확히 그것이다)
승격 자격이 있는 증거를 스스로 만들 수 있다. 이것은 Phase 7.3에서 만난 결함과 같은
형태다 — *핸들러는 게이트가 돈 **증거**가 아니라 돌았다는 **주장**을 검사한다.*

DB로 막을 수 없으니(같은 `app` 롤로 들어간다) **경계를 코드로 고정한다.**
증거를 쓰는 모듈이 하나뿐임을 센서가 지킨다. 늘리려면 이 파일을 함께 고쳐야 하고,
그 diff가 곧 리뷰 지점이다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from src.infrastructure.evaluation.langfuse_client import LangfuseExperimentClient
from src.infrastructure.evaluation.langfuse_eval import LangfuseEvalRunner

pytestmark = pytest.mark.security

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"

_EVIDENCE_WRITER = "src/infrastructure/evaluation/runtime_eval.py"
"""서버 궤적 러너. 승격 자격이 있는 증거를 만드는 **유일한** 모듈."""

_PROMOTION_WRITER = "src/infrastructure/api/eval_promotion.py"
"""PLAN_11 control plane. 승격 제안·결정을 남기는 **유일한** 모듈."""


def _sources() -> list[Path]:
    return [p for p in _SRC.rglob("*.py") if "__pycache__" not in p.parts]


def _writers(pattern: str) -> set[str]:
    matcher = re.compile(pattern)
    found: set[str] = set()
    for path in _sources():
        if matcher.search(path.read_text(encoding="utf-8")):
            found.add(path.relative_to(_REPO_ROOT).as_posix())
    return found


class TestEvidenceHasOneWriter:
    def test_only_the_server_trajectory_runner_writes_eval_evidence(self) -> None:
        """🔒 `server_generated=true`를 만들 수 있는 곳이 하나다."""
        writers = _writers(r"INSERT INTO eval_run(s|_evidence)\(")
        assert writers == {_EVIDENCE_WRITER}, (
            f"eval 증거를 쓰는 모듈이 {sorted(writers)}로 늘었습니다.\n"
            "`assert_server_generated_promotion`은 `server_generated` 컬럼의 **주장**을 믿습니다 "
            "— 증거를 쓰는 경로가 둘이 되면 승격 자격을 스스로 만들 수 있습니다.\n"
            "새 러너(예: Langfuse)를 붙이려면 증거 생성은 서버 궤적 러너에 남기고 "
            "점수는 JudgeVerdict로 실으세요 — PLAN_46 Phase 8.4."
        )

    def test_only_the_plan11_control_plane_writes_promotion_records(self) -> None:
        writers = _writers(r"INSERT INTO promotion_(proposals|decisions)\(")
        assert writers == {_PROMOTION_WRITER}, (
            f"승격 기록을 쓰는 모듈이 {sorted(writers)}로 늘었습니다 — "
            "승격 판정의 단일 소유자는 PLAN_11입니다."
        )


class TestTheEvaluationAdapterCannotPromote:
    """🔒 평가 어댑터는 판정을 **낼 수 없다** — 증거만 옮긴다."""

    def test_the_adapter_never_touches_eval_or_promotion_tables(self) -> None:
        adapters = sorted((_SRC / "infrastructure" / "evaluation").glob("langfuse_*.py"))
        # 🔒 양성 대조 — 파일명 규칙이 바뀌면(`eval_langfuse.py` 같은) glob 이 0건이 되고
        #    아래 `offenders == []` 는 어댑터가 무엇을 하든 통과한다.
        assert adapters, (
            "`langfuse_*.py` 어댑터를 하나도 못 찾았다 — 파일명 규칙이 바뀌었을 것이다. "
            "이 검사는 지금 아무것도 지키지 않는다"
        )

        offenders: list[str] = []
        for path in adapters:
            text = path.read_text(encoding="utf-8")
            for table in (
                "eval_runs",
                "eval_run_evidence",
                "promotion_proposals",
                "model_versions",
            ):
                if f"INTO {table}" in text or f"UPDATE {table}" in text:
                    offenders.append(f"{path.name} -> {table}")
        assert offenders == [], (
            "Langfuse 어댑터가 승격 경로의 테이블을 직접 씁니다:\n  "
            + "\n  ".join(offenders)
            + "\n어댑터는 `EvalBacktestRun`·`JudgeVerdict`로만 말합니다."
        )

    def test_the_adapter_returns_no_promotion_proposal(self) -> None:
        """어댑터의 공개 표면에 승격 제안이 없다 — 낼 수 없으면 소유할 수도 없다."""
        surface = {name for name in dir(LangfuseEvalRunner) if not name.startswith("_")}
        assert surface == {"run_backtest", "judge"}, (
            f"Langfuse 어댑터의 공개 표면이 {sorted(surface)}로 바뀌었습니다.\n"
            "증거를 옮기는 것(`run_backtest`·`judge`) 외의 표면이 생기면 "
            "승격 판정이 어댑터로 새어나올 수 있습니다 — PLAN_46 Phase 8.4."
        )


class TestRunLevelVerdictsAreNotDelegated:
    """🔒 Langfuse의 `run_evaluators`는 run 단위 집계 판정이다 — 우리가 쓰지 않는다."""

    def test_run_evaluators_is_not_sent_to_the_sdk(self) -> None:
        sent: dict[str, object] = {}

        class _SDK:
            def run_experiment(self, **kwargs: object) -> object:
                sent.update(kwargs)
                # 보낸 개수만큼 돌려준다 — 0건이면 `_require_every_item_ran`이 먼저 막아
                # 이 테스트가 재려는 것(`run_evaluators` 미전달)에 도달하지 못한다.
                ran = len(kwargs.get("data") or [])
                return type("R", (), {"item_results": [object() for _ in range(ran)]})()

        LangfuseExperimentClient(
            client=_SDK(),
            load_dataset=lambda _ref: [
                {
                    "case_key": "f01-urgent-miss",
                    "input_ref": "sha256:" + "a" * 64,
                    "expected_output_ref": "sha256:" + "b" * 64,
                    "required_events": ("agent.run",),
                }
            ],
            task=lambda **_kw: "out",
        ).run_experiment(dataset_ref="ds", baseline_window="7d", run_id="r-1")

        assert "run_evaluators" not in sent, (
            "`run_evaluators`를 넘기면 Langfuse가 run 수준 합격/불합격을 냅니다 — "
            "그 판정의 소유자는 PLAN_11(`propose_promotion`)입니다."
        )
        assert "composite_evaluator" not in sent

    def test_the_client_has_no_run_evaluator_slot(self) -> None:
        """자리를 만들지 않는다 — 있으면 언젠가 채워진다."""
        fields = set(LangfuseExperimentClient.__dataclass_fields__)
        assert "run_evaluators" not in fields and "composite_evaluator" not in fields
