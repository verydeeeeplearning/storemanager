"""알림 드라이버 — NotifyPort 구현 (PLAN_02 Phase 5).

Phase 1은 모바일웹/대시보드 인앱 전달(channel=web/app/magiclink). 전달 실패는 fallback
queue로 적재(유실 방지, 추후 재시도), opt-out 사용자에겐 보내지 않는다(존중). 카카오 알림톡·
POS는 Phase 2 stub(파트너 절차/채널 확정 후) — 포트 계약만 유지한다.

PLAN_70 Phase 2(B7i): 이 모듈에 있던 카카오 알림톡 드라이버(`KakaoNotifyDriver`, 템플릿 렌더와
파라미터 sanitizer)는 호출처가 없고 실 send 가 `NotImplementedError` 라 지웠다. 카카오 채널을
닫아 둔 채널 정책은 도메인(`notification_channel_policy.py`)이 계속 소유한다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from src.domain.errors import DriverError
from src.domain.value_objects.delivery_stage import DeliveryEvidence
from src.domain.value_objects.driver_data import DeliveryResult

# 실제 전달 구현 — 실패 시 예외를 던지면 fallback queue로 격리된다.
Deliver = Callable[[Any, Any, str], DeliveryResult | None]


def build_state_notification_deliver(
    repo: Any, scope: Any, *, template_id: str = "agent_signal"
) -> Deliver:
    """인앱 전달을 `notification_deliveries` 행으로 착지시키는 `Deliver` (PLAN_46 Phase 2).

    **왜 필요했나.** `InAppNotifyDriver`는 `deliver`를 주입받는 껍데기인데, `src/`에
    **생성 지점이 0**이었다(실측 2026-08-15). 즉 인앱 발신 경로가 production에 아예
    없었고, 도너 `ConsoleNotifier().print()`가 그 부재를 가리고 있었다.

    멱등 키는 호출자가 `message["ref"]`로 준다 — 같은 판정을 두 번 내도 점주는 한 번
    받아야 하고, 그 동일성 판단은 발신 접합부(`notifier_seam`)가 이미 하고 있다.
    여기서 다시 정의하면 두 경로(인앱·outbox)의 중복 판정이 어긋난다.

    🔒 실패를 성공으로 위장하지 않는다 — 예외를 올리면 `InAppNotifyDriver`가
    `status="failed"`로 바꾸고, 접합부가 durable(outbox) 경로로 흘린다.
    """

    def deliver(target: Any, message: Any, channel: str) -> DeliveryResult:
        if not isinstance(message, Mapping):
            raise DriverError("인앱 메시지는 매핑이어야 합니다")
        key = str(message.get("ref") or "").strip()
        if not key:
            raise DriverError("인앱 전달에는 멱등 참조(message['ref'])가 필요합니다")
        target_ref = _target_id(target)
        if not target_ref:
            raise DriverError("인앱 전달 대상을 식별할 수 없습니다")

        existing = repo.query("notification_deliveries", {"idempotency_key": key}, scope)
        if existing:
            return _delivery_receipt(existing[0], channel=channel, target_id=target_ref)
        row = {
            "id": str(uuid5(NAMESPACE_URL, f"storeos:agent-notify:{scope.tenant_id}:{key}")),
            "tenant_id": scope.tenant_id,
            "channel": channel,
            "template_id": template_id,
            "target_ref": target_ref,
            "idempotency_key": key,
            # 인앱은 이 행이 곧 전달이다. 외부 채널은 여기 오지 않는다 —
            # `InAppNotifyDriver`의 allowlist가 먼저 `rejected_channel`로 막는다.
            "status": "delivered",
        }
        # 🔴 **여기까지가 여태 있던 전부였고, 읽는 쪽이 없었다** (진단 A9 · PLAN_60 P4).
        #    종전 주석은 *"대시보드가 읽는다"* 라고 적혀 있었지만 `web/` reader 는 0건이었다 —
        #    확인하러 온 사람을 그 문장이 되돌려 보낸다.
        #
        # 🔒 아래 셋이 **함께** 있어야 브리핑이 이 행을 run 카드에 얹는다. 하나만 빠지면
        #    행은 정상으로 보이고 화면만 조용히 종전 문구로 돌아간다 — 그래서 DB CHECK
        #    (`notification_deliveries_run_message_paired`)가 짝을 강제한다.
        run_id = str(message.get("run_id") or "").strip()
        title = str(message.get("title") or "").strip()
        text = str(message.get("text") or "").strip()
        if run_id:
            if not title or not text:
                raise DriverError("run 에 결속된 인앱 알림은 제목과 본문이 필요합니다")
            row["run_id"] = run_id
            row["title"] = title
            row["body"] = text
        try:
            stored = repo.insert("notification_deliveries", row, scope)
        except Exception:
            # UNIQUE(tenant_id, idempotency_key) 경합. 상대가 넣었으면 성공으로 본다.
            raced = repo.query("notification_deliveries", {"idempotency_key": key}, scope)
            if not raced:
                raise
            stored = raced[0]
        return _delivery_receipt(stored, channel=channel, target_id=target_ref)

    return deliver


def _delivery_receipt(row: Mapping[str, Any], *, channel: str, target_id: str) -> DeliveryResult:
    """DB가 기록한 시각을 전달하며, 앱 게시를 도달·열람으로 추정하지 않습니다."""
    if row.get("channel") != channel or str(row.get("target_ref")) != target_id:
        raise DriverError("stored notification differs from its channel or recipient")
    return DeliveryResult(
        status="delivered",
        channel=channel,
        target_id=target_id,
        receipt_ref=str(row["id"]),
        evidence=DeliveryEvidence(
            **{
                name: row.get(name)
                for name in (
                    "published_at",
                    "accepted_at",
                    "reached_at",
                    "read_at",
                    "unknown_since",
                )
            }
        ),
    )


# 인앱 드라이버 직접 전달 허용 채널 — kakao/sms 등 외부 채널은 직접발송 금지(gateway/outbox 경유).
_INAPP_CHANNELS = frozenset({"web", "app", "magiclink"})

# 에러 문자열 시크릿 마스킹 — bearer 토큰·URL userinfo·JWT(eyJ…)·긴 base64/base64url/hex 시크릿.
# best-effort defense-in-depth(1차 방어는 시크릿을 payload/예외에 안 넣기 — Kakao api_key 미노출).
_SECRET_PATTERNS = (
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]+"),
    re.compile(r"://[^/@\s]+:[^/@\s]+@"),
    re.compile(r"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)?"),  # JWT
    re.compile(r"[A-Za-z0-9+/_\-]{32,}={0,2}"),  # base64 / base64url 긴 토큰
)


def _target_id(target: Any) -> str:
    if isinstance(target, Mapping):
        return str(target.get("id") or target.get("user_id") or "")
    return str(getattr(target, "id", target))


def _redact_error(exc: Exception) -> str:
    """예외 문자열에서 시크릿/토큰을 마스킹한다(결과 detail·로그 노출 방지). 길이 cap 200."""
    text = str(exc)
    for pat in _SECRET_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    return text[:200]


@dataclass
class InAppNotifyDriver:
    """인앱 NotifyPort 구현. deliver는 주입(테스트/실제 채널 교체)."""

    deliver: Deliver
    opt_out: set[str] = field(default_factory=set)
    allowed_channels: frozenset[str] = _INAPP_CHANNELS

    def send(self, target: Any, message: Any, channel: str) -> DeliveryResult:
        target_id = _target_id(target)
        # 채널 allowlist fail-closed — 외부 채널(kakao/sms) 직접발송 차단(gateway/outbox 경유).
        if channel not in self.allowed_channels:
            return DeliveryResult(
                status="rejected_channel",
                channel=channel,
                target_id=target_id,
                detail=f"인앱 직접발송 불가 채널({channel}) — gateway/outbox 경유 필요",
            )
        if target_id in self.opt_out:
            return DeliveryResult(
                status="skipped_opt_out",
                channel=channel,
                target_id=target_id,
                detail="opt-out 사용자",
            )
        try:
            receipt = self.deliver(target, message, channel)
        except Exception as exc:  # durable retry ref 없이는 성공/queued로 위장하지 않는다.
            return DeliveryResult(
                status="failed", channel=channel, target_id=target_id, detail=_redact_error(exc)
            )
        if isinstance(receipt, DeliveryResult):
            if receipt.channel != channel or receipt.target_id != target_id:
                return DeliveryResult(
                    status="unknown",
                    channel=channel,
                    target_id=target_id,
                    detail="delivery_receipt_scope_mismatch",
                )
            return receipt
        return DeliveryResult(status="delivered", channel=channel, target_id=target_id)


# ── Phase 2 stub (포트 계약만 유지, 미구현) ──
def kakao_alimtalk_send(*_args: Any, **_kwargs: Any) -> DeliveryResult:
    """[Phase 2] 카카오 알림톡 — 파트너 절차·발신 채널 확정 후. NotifyPort channel='kakao'."""
    raise NotImplementedError("Phase 2 — 카카오 알림톡(파트너 절차/채널 확정 후)")


# POS(토스플레이스·CODEF) 매출 응답 정규화는 src/infrastructure/drivers/pos_sales.py의 매퍼가 맡는다
# (`map_tossplace_sales`·`map_codef_card_sales`, SalesSnapshot 계약, §5.3). 아웃바운드 드라이버는
# PLAN_70 Phase 2(B7f)에서 지웠다.
