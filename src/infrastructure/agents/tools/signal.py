"""알림 툴.

이 툴은 **게이트 뒤에 있다.** `ReviewGate`가 통과시키지 않으면 실행되지 않으므로,
여기에는 검토 로직이 없다 — 있으면 두 곳에서 판정하게 되고 둘이 어긋난다.

발송과 배송 기록은 `EmitSignalUseCase`가 한다. 툴은 게이트가 주입한 매장·케이스를
꺼내 유스케이스에 넘기고, 그 배송 결과를 모델에 돌려줄 뿐이다.

`store_id`는 `TenantScopeMiddleware`가, `case_id`는 `ReviewGate`가 주입한다.
모델이 채워도 덮어써진다.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool

from src.application.agents.use_cases.emit_signal import EmitSignalUseCase
from src.domain.agents.value_objects.enums import DeliveryStatus
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.domain.value_objects.delivery_stage import counts_as_reached
from src.infrastructure.agents.mappers import parse_candidate_args

EMIT_SIGNAL_TOOL = "emit_signal"

_DESCRIPTION = """\
검토를 거쳐 사장님에게 알림을 보냅니다.

호출하면 검토 게이트가 먼저 돕니다. 근거가 없거나, 이 매장에 해당하지 않거나,
이미 열린 케이스와 같거나, 아직 알릴 때가 아니면 알림은 나가지 않고 그 사유가
돌아옵니다. 사유를 받으면 우회하려 하지 말고 그대로 받아들이십시오 —
모든 처분은 원장에 남습니다.

evidence는 앵커 3종(source_uri/anchor/quote)을 모두 갖춰야 합니다.
근거가 없으면 빈 배열로 두십시오. 지어낸 근거는 검토에서 걸립니다.

store_id와 case_id는 시스템이 채웁니다. 값을 지어내지 마십시오.
queued·app_published는 수신자 도달이 아닙니다. suppressed이면 detail과 retry_at을 읽고
같은 알림을 즉시 반복하지 마십시오. pending_outcome은 기존 발송의 결과 확인이 필요합니다.
"""


def signal_description() -> str:
    return _DESCRIPTION


def signal_handler(emit: EmitSignalUseCase) -> Callable[..., dict[str, Any]]:
    """알림 툴의 핸들러 코어(순수 함수).

    in-process `StructuredTool`이 이 코어를 쓴다. 한때는 MCP 서버 사양
    (`handlers.build_signal_spec`)도 같은 코어를 공유했으나 MCP 인바운드 서버는
    2026-10-07 PLAN_70 B7a 에서 지웠다. 발송·게이트-우회 검사 로직은 계속 이 코어
    한 곳에만 둔다(조회 툴의 `retrieval_handler`와 같은 원리).
    """

    def emit_signal(
        judgment_type: str,
        criterion_source: str,
        claim: str,
        evidence: list[dict[str, str]],
        impact_score: float,
        deadline: str | None = None,
        proposed_action: str | None = None,
        case_id: str | None = None,
        store_id: str = "",
    ) -> dict[str, Any]:
        args = {
            "judgment_type": judgment_type,
            "criterion_source": criterion_source,
            "claim": claim,
            "evidence": evidence,
            "impact_score": impact_score,
            "deadline": deadline,
            "proposed_action": proposed_action,
            "case_id": case_id,
        }
        candidate = parse_candidate_args(args)
        # 게이트가 통과시켰다는 것은 두 값이 이미 주입됐다는 뜻이다.
        scoped_store = StoreId(store_id)
        if not case_id:
            msg = "case_id 없이 알림이 실행됐습니다. ReviewGate를 거치지 않은 호출입니다."
            raise RuntimeError(msg)
        scoped_case = CaseId(case_id)

        record = emit.execute(scoped_store, scoped_case, candidate)
        if (
            record.status is DeliveryStatus.DELIVERED
            and record.delivery_stage is not None
            and counts_as_reached(record.delivery_stage)
        ):
            return {
                "status": "emitted",
                "case_id": scoped_case.value,
                "delivery_stage": record.delivery_stage.value,
            }
        if record.status is not DeliveryStatus.FAILED:
            return {
                "status": "delivery_unknown"
                if record.status is DeliveryStatus.UNKNOWN
                else record.status.value,
                "case_id": scoped_case.value,
                "delivery_stage": record.delivery_stage.value
                if record.delivery_stage is not None
                else None,
                "detail": record.detail,
                "retry_at": record.retry_at.isoformat() if record.retry_at is not None else None,
            }
        # 발송 실패도 조용히 넘기지 않는다 — 원장에 남았고, 모델에도 알린다.
        return {"status": "delivery_failed", "case_id": scoped_case.value, "detail": record.detail}

    return emit_signal


def build_emit_signal_tool(emit: EmitSignalUseCase) -> BaseTool:
    """알림 툴. `ReviewGate`와 짝을 이루고 `EmitSignalUseCase`에 위임한다."""
    return StructuredTool.from_function(
        func=signal_handler(emit),
        name=EMIT_SIGNAL_TOOL,
        description=signal_description(),
    )
