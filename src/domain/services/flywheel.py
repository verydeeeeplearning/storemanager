"""실패→golden dataset 환류 불변식 — 순수 도메인 (PLAN_33 P4 · 갭 ③ improver).

'traces are not automatically datasets': trace는 sme_approved·redaction_applied·
assertion_eval_passed 3단계를 모두 통과해야만 golden dataset으로 승격된다(코드 강제).
승급 *임계·시점*(candidate→promoted 결정)은 PLAN_11(golden flywheel) 소유 —
여기는 *구조적 불변식*만 강제한다.
"""

from __future__ import annotations

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import FeedbackFlywheelEntry


def is_promotable(entry: FeedbackFlywheelEntry) -> bool:
    """3단계 게이트(SME 승인·redaction·assertion eval)를 모두 통과해야 golden dataset 편입 가능."""
    return entry.sme_approved and entry.redaction_applied and entry.assertion_eval_passed


def assert_promotion_consistency(entry: FeedbackFlywheelEntry) -> None:
    """promotion_status='promoted'인데 3단계 미충족이면 `InvalidValue`.

    traces are not automatically datasets — 명시적 3단계 승격 없이 promoted 될 수 없다.
    """
    if entry.promotion_status == "promoted" and not is_promotable(entry):
        raise InvalidValue(
            f"{entry.source_run_id}: 3단계 게이트 미통과 trace는 dataset 편입 불가 "
            "(traces are not automatically datasets)"
        )
