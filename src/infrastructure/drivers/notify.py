"""알림 드라이버 — NotifyPort 구현 (PLAN_02 Phase 5).

Phase 1은 모바일웹/대시보드 인앱 전달(channel=web/app/magiclink). 전달 실패는 fallback
queue로 적재(유실 방지, 추후 재시도), opt-out 사용자에겐 보내지 않는다(존중). 카카오 알림톡·
POS는 Phase 2 stub(파트너 절차/채널 확정 후) — 포트 계약만 유지한다.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from src.domain.errors import DriverError
from src.domain.value_objects.driver_data import DeliveryResult

# 실제 전달 구현 — 실패 시 예외를 던지면 fallback queue로 격리된다.
Deliver = Callable[[Any, Any, str], None]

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
    fallback_queue: list[dict[str, Any]] = field(default_factory=list)
    opt_out: set[str] = field(default_factory=set)
    allowed_channels: frozenset[str] = _INAPP_CHANNELS

    def send(self, target: Any, message: Any, channel: str) -> DeliveryResult:
        target_id = _target_id(target)
        # 채널 allowlist fail-closed — 외부 채널(kakao/sms) 직접발송 차단(gateway/outbox 경유).
        if channel not in self.allowed_channels:
            return DeliveryResult(
                status="rejected_channel", channel=channel, target_id=target_id,
                detail=f"인앱 직접발송 불가 채널({channel}) — gateway/outbox 경유 필요",
            )
        if target_id in self.opt_out:
            return DeliveryResult(
                status="skipped_opt_out", channel=channel, target_id=target_id,
                detail="opt-out 사용자",
            )
        try:
            self.deliver(target, message, channel)
        except Exception as exc:  # 전달 실패는 fallback으로 격리(유실 방지)
            # fallback에 원문 message 미저장(PII) — 참조 해시만. detail은 시크릿 마스킹.
            self.fallback_queue.append(
                {
                    "target_id": target_id,
                    "channel": channel,
                    "message_ref": hashlib.sha256(repr(message).encode()).hexdigest()[:16],
                }
            )
            return DeliveryResult(
                status="queued", channel=channel, target_id=target_id, detail=_redact_error(exc)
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


@dataclass
class KakaoNotifyDriver:
    """[Phase 2] 카카오 알림톡 — 승인 템플릿 allowlist + 파라미터 sanitizer. 실 send는 미구현.

    approved_templates에 없는 템플릿은 거부(미승인 발송 차단). 파라미터는 템플릿 변수 주입을
    sanitize한다. api_key는 보관만 하고 절대 로그·예외·페이로드에 노출하지 않는다. 실 send 경로는
    알림톡 템플릿 심사 게이트 후(PLAN_37 §3) — 그 전까지 NotImplementedError(fail-closed).
    """

    approved_templates: frozenset[str]
    api_key: str = ""

    def render(self, template_id: str, params: Mapping[str, str]) -> dict[str, str]:
        """승인 템플릿 + sanitized 파라미터로 발송 페이로드를 구성한다(실 send 전 검증 경계)."""
        if template_id not in self.approved_templates:
            raise DriverError(f"미승인 카카오 템플릿 거부: {template_id!r}")
        return {k: _sanitize_kakao_param(str(v)) for k, v in params.items()}

    def send(self, target: Any, message: Any, channel: str) -> DeliveryResult:
        raise NotImplementedError(
            "Phase 2 — 카카오 알림톡 실 send(템플릿 심사 게이트 후, PLAN_37 §3)"
        )


# ── Phase 2 stub (포트 계약만 유지, 미구현) ──
def kakao_alimtalk_send(*_args: Any, **_kwargs: Any) -> DeliveryResult:
    """[Phase 2] 카카오 알림톡 — 파트너 절차·발신 채널 확정 후. NotifyPort channel='kakao'."""
    raise NotImplementedError("Phase 2 — 카카오 알림톡(파트너 절차/채널 확정 후)")


def pos_fetch(*_args: Any, **_kwargs: Any) -> Any:
    """[Phase 2] POS(토스플레이스) 매출 수집 — 수수료/연동 절차 확정 후."""
    raise NotImplementedError("Phase 2 — POS 연동(수수료/절차 확정 후)")
