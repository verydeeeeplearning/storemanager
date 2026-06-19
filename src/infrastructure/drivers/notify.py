"""알림 드라이버 — NotifyPort 구현 (PLAN_02 Phase 5).

Phase 1은 모바일웹/대시보드 인앱 전달(channel=web/app/magiclink). 전달 실패는 fallback
queue로 적재(유실 방지, 추후 재시도), opt-out 사용자에겐 보내지 않는다(존중). 카카오 알림톡·
POS는 Phase 2 stub(파트너 절차/채널 확정 후) — 포트 계약만 유지한다.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from src.domain.value_objects.driver_data import DeliveryResult

# 실제 전달 구현 — 실패 시 예외를 던지면 fallback queue로 격리된다.
Deliver = Callable[[Any, Any, str], None]


def _target_id(target: Any) -> str:
    if isinstance(target, Mapping):
        return str(target.get("id") or target.get("user_id") or "")
    return str(getattr(target, "id", target))


@dataclass
class InAppNotifyDriver:
    """인앱 NotifyPort 구현. deliver는 주입(테스트/실제 채널 교체)."""

    deliver: Deliver
    fallback_queue: list[dict[str, Any]] = field(default_factory=list)
    opt_out: set[str] = field(default_factory=set)

    def send(self, target: Any, message: Any, channel: str) -> DeliveryResult:
        target_id = _target_id(target)
        if target_id in self.opt_out:
            return DeliveryResult(
                status="skipped_opt_out", channel=channel, target_id=target_id,
                detail="opt-out 사용자",
            )
        try:
            self.deliver(target, message, channel)
        except Exception as exc:  # 전달 실패는 fallback으로 격리(유실 방지)
            self.fallback_queue.append(
                {"target_id": target_id, "message": message, "channel": channel}
            )
            return DeliveryResult(
                status="queued", channel=channel, target_id=target_id, detail=str(exc)
            )
        return DeliveryResult(status="delivered", channel=channel, target_id=target_id)


# ── Phase 2 stub (포트 계약만 유지, 미구현) ──
def kakao_alimtalk_send(*_args: Any, **_kwargs: Any) -> DeliveryResult:
    """[Phase 2] 카카오 알림톡 — 파트너 절차·발신 채널 확정 후. NotifyPort channel='kakao'."""
    raise NotImplementedError("Phase 2 — 카카오 알림톡(파트너 절차/채널 확정 후)")


def pos_fetch(*_args: Any, **_kwargs: Any) -> Any:
    """[Phase 2] POS(토스플레이스) 매출 수집 — 수수료/연동 절차 확정 후."""
    raise NotImplementedError("Phase 2 — POS 연동(수수료/절차 확정 후)")
