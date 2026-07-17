"""이행 판정 use case — Vision(L3) + 구조화 출력 (PLAN_03 Phase 3).

Vision은 confidence/photo 유효성을 주고, 이행 status는 도메인 `judge()`가 결정적으로 정한다
(Vision 오판과 룰 분리). 반환은 `ManualCheckEvalResult`(구조화 출력 계약, T3-F5)뿐 —
`finalize_projection`은 이 타입만 소비한다(dict/str → TypeError). 결과는 rendered_result로
persist(T12-F5, 사장 후속질문 재조회)하고 VFS workpaper로 audit/OKF proposal 진입점을 남긴다
(T3-F7). autonomy<L3면 escalated=True로 강등(사람 검토). 포트에만 의존.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, cast

from src.domain.entities.manual import CheckStatus, Manual
from src.domain.entities.manual_check_eval_result import ManualCheckEvalResult
from src.domain.interfaces.ports import (
    RenderedResultStore,
    RuntimeIdentity,
    TenantScope,
    VisionEvaluator,
)
from src.domain.value_objects.enums import AutonomyLevel
from src.domain.value_objects.manual_eval import ItemResult, judge

# VFS workpaper 적재 seam — audit trail → OKF proposal 진입점 (T3-F7).
WorkpaperSink = Callable[[Mapping[str, Any]], None]

# 자동 판정/조치에 필요한 최소 autonomy (L3). 미달 시 사람 검토로 강등.
_MIN_AUTONOMY = AutonomyLevel.L3


def evaluate_manual_check(
    *,
    check_id: str,
    manual: Manual,
    item_results: tuple[ItemResult, ...],
    photo_ref: str,
    identity: RuntimeIdentity,
    vision: VisionEvaluator,
    autonomy_level: AutonomyLevel,
    rendered_store: RenderedResultStore,
    scope: TenantScope,
    workpaper_sink: WorkpaperSink | None = None,
    grader_rounds: int = 1,
    captured_at: str = "",
) -> ManualCheckEvalResult:
    """사진+체크리스트 → ManualCheckEvalResult. rendered_result + workpaper persist."""
    judgment = vision.evaluate(
        identity=identity,
        checklist=[item.description for item in manual.items],
        photo_ref=photo_ref,
    )
    photo_valid = judgment.status != "invalid"
    status: CheckStatus = judge(manual, item_results, photo_valid=photo_valid)
    # autonomy<L3 → 자동 조치 불가, 사람 검토로 강등.
    escalated = autonomy_level < _MIN_AUTONOMY

    result = ManualCheckEvalResult(
        check_id=check_id,
        status=cast(Any, status.value),
        confidence=judgment.confidence,
        checklist_results=item_results,
        grader_rounds=grader_rounds,
        escalated=escalated,
    )
    rendered_store.put(run_id=identity.run_id, scope=scope, result=result)
    if workpaper_sink is not None:
        workpaper_sink(
            {
                "run_id": identity.run_id,
                "tenant_id": identity.tenant_id,
                "store_id": identity.store_id,
                "check_id": check_id,
                "eval_result": result,
                "photo_ref": photo_ref,
                "captured_at": captured_at,
            }
        )
    return result


def finalize_projection(result: ManualCheckEvalResult) -> dict[str, Any]:
    """판정결과를 투사(projection)로 변환. 자유텍스트/dict 금지 — 구조화 계약만 소비(T3-F5)."""
    if not isinstance(result, ManualCheckEvalResult):
        raise TypeError(
            "finalize_projection은 ManualCheckEvalResult만 소비한다 "
            f"(받은 타입: {type(result).__name__})"
        )
    return {
        "check_id": result.check_id,
        "status": result.status,
        "confidence": result.confidence,
        "escalated": result.escalated,
        "grader_rounds": result.grader_rounds,
    }


def state_query(
    store: RenderedResultStore, *, entity: str, run_id: str, scope: TenantScope
) -> Any | None:
    """공유상태 조회 — 사장 후속질문 시 agent가 렌더결과를 재조회 (T12-F5)."""
    if entity != "rendered_result":
        raise ValueError(f"알 수 없는 state_query entity: {entity!r}")
    return store.get(run_id=run_id, scope=scope)
