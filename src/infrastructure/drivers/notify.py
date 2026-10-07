"""알림 드라이버 — NotifyPort 구현 (PLAN_02 Phase 5).

Phase 1은 모바일웹/대시보드 인앱 전달(channel=web/app/magiclink). 전달 실패는 fallback
queue로 적재(유실 방지, 추후 재시도), opt-out 사용자에겐 보내지 않는다(존중). 카카오 알림톡·
POS는 Phase 2 stub(파트너 절차/채널 확정 후) — 포트 계약만 유지한다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from src.domain.errors import DriverError
from src.domain.services.notification_channel_policy import (
    KAKAO_CHANNEL,
    require_channel_allowed,
)
from src.domain.value_objects.driver_data import DeliveryResult

# 실제 전달 구현 — 실패 시 예외를 던지면 fallback queue로 격리된다.
Deliver = Callable[[Any, Any, str], None]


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

    def deliver(target: Any, message: Any, channel: str) -> None:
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
            return  # 이미 적재됨 — 재전달하지 않는다(부작용 0).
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
            repo.insert("notification_deliveries", row, scope)
        except Exception:
            # UNIQUE(tenant_id, idempotency_key) 경합. 상대가 넣었으면 성공으로 본다.
            if not repo.query("notification_deliveries", {"idempotency_key": key}, scope):
                raise

    return deliver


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
            self.deliver(target, message, channel)
        except Exception as exc:  # durable retry ref 없이는 성공/queued로 위장하지 않는다.
            return DeliveryResult(
                status="failed", channel=channel, target_id=target_id, detail=_redact_error(exc)
            )
        return DeliveryResult(status="delivered", channel=channel, target_id=target_id)


# ── 카카오 알림톡 — 승인 템플릿 allowlist + 파라미터 sanitizer (PLAN_38 9A sec-notify) ──

# 알림톡 템플릿 변수 주입 문자 — `#{var}`(카카오 변수 문법)·개행 탈출 차단.
_KAKAO_INJECTION_TOKENS = ("#{", "}", "\n", "\r")


def _sanitize_kakao_param(value: str) -> str:
    """알림톡 템플릿 파라미터 주입 차단 — `#{`·`}`·개행 포함 시 거부(템플릿 변수 탈출 방지)."""
    if any(token in value for token in _KAKAO_INJECTION_TOKENS):
        raise DriverError("카카오 템플릿 파라미터 주입 문자 거부(#{·}·개행)")
    return value


def _message_topic(message: Any) -> str:
    """발신 메시지가 스스로 밝힌 알림 종류.

    🔒 **기본값을 두지 않는다.** 주제를 안 실은 메시지는 "아무 주제나"가 아니라 미상이고,
    미상은 `notification_channel_policy`에서 인앱 전용으로 떨어진다. 기본값을 주면 그 값이
    파일럿 범위를 우회하는 통로가 된다.
    """
    if isinstance(message, Mapping):
        return str(message.get("topic") or "")
    return str(getattr(message, "topic", "") or "")


@dataclass
class KakaoNotifyDriver:
    """[Phase 2] 카카오 알림톡 — 채널 정책 + 승인 템플릿 allowlist + 파라미터 sanitizer.

    approved_templates에 없는 템플릿은 거부(미승인 발송 차단). 파라미터는 템플릿 변수 주입을
    sanitize한다. api_key는 보관만 하고 절대 로그·예외·페이로드에 노출하지 않는다. 실 send 경로는
    알림톡 템플릿 심사 게이트 후(PLAN_37 §3) — 그 전까지 NotImplementedError(fail-closed).

    🔒 **알림 종류 게이트는 그 미구현보다 *앞*에 있다**(감사 §5, 2026-08-18). 뒤에 두면 지금은
    똑같이 안 나가지만 심사가 끝나 아래 본문이 채워지는 날 게이트가 사라진 것과 같다 —
    사람 대기 뒤에 코드 대기가 숨는 형태다. 정책 자체는 도메인이 소유한다
    (`src/domain/services/notification_channel_policy.py`).
    """

    approved_templates: frozenset[str]
    api_key: str = ""

    def render(self, template_id: str, params: Mapping[str, str]) -> dict[str, str]:
        """승인 템플릿 + sanitized 파라미터로 발송 페이로드를 구성한다(실 send 전 검증 경계)."""
        if template_id not in self.approved_templates:
            raise DriverError(f"미승인 카카오 템플릿 거부: {template_id!r}")
        return {k: _sanitize_kakao_param(str(v)) for k, v in params.items()}

    def send(self, target: Any, message: Any, channel: str) -> DeliveryResult:
        # 🔒 정책이 먼저다. 카카오가 아닌 채널은 이 드라이버가 판단하지 않는다 —
        #    인앱 정책은 `InAppNotifyDriver`의 allowlist가 소유하고, 같은 판단을 두 곳에
        #    두면 한쪽만 고쳤을 때 어긋난다.
        if channel == KAKAO_CHANNEL:
            require_channel_allowed(_message_topic(message), channel)
        raise NotImplementedError(
            "Phase 2 — 카카오 알림톡 실 send(템플릿 심사 게이트 후, PLAN_37 §3)"
        )


# ── Phase 2 stub (포트 계약만 유지, 미구현) ──
def kakao_alimtalk_send(*_args: Any, **_kwargs: Any) -> DeliveryResult:
    """[Phase 2] 카카오 알림톡 — 파트너 절차·발신 채널 확정 후. NotifyPort channel='kakao'."""
    raise NotImplementedError("Phase 2 — 카카오 알림톡(파트너 절차/채널 확정 후)")


# POS(토스플레이스·CODEF) 매출 응답 정규화는 src/infrastructure/drivers/pos_sales.py의 매퍼가 맡는다
# (`map_tossplace_sales`·`map_codef_card_sales`, SalesSnapshot 계약, §5.3). 아웃바운드 드라이버는
# PLAN_70 Phase 2(B7f)에서 지웠다.
