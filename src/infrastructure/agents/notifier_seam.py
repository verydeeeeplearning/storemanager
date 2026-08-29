"""도너 `NotifierPort`를 Store OS 발신 경계에 결속하는 접합부.

PLAN: PLAN_45 Phase 2 / C1 · PLAN_38 9A(sec-notify)

**왜 그대로 못 붙이나.** 도너 계약은 `send(store_id, case_id, candidate) -> None`이다.
Store OS는 발신을 채널로 갈라 다르게 취급한다:

| 채널 | 처분 | 근거 |
|---|---|---|
| `web`·`app`·`magiclink` | **직접 전달** — 서버소유 인앱(R2 sync) | 점주에게 *알리는* 것이다 |
| 그 외(`kakao`·`sms`·…) | **outbox 경유** — 승인·감사·재시도 경계 | 외부 발신은 되돌릴 수 없다 |

`InAppNotifyDriver`가 이미 allowlist로 fail-closed 한다(`rejected_channel`, deliver 미호출).
이 접합부는 그 판정을 **존중하되**, 거부된 채널을 조용히 버리지 않고 **outbox로 흘린다** —
거부가 곧 유실이면 알림이 조용히 사라진다.

**권위 불변식**: 도너가 넘긴 `store_id`는 버린다(`executor_seam`과 동일). 권위는 frozen
`RunContext.identity`에서만 온다.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import RunContext

INAPP_CHANNELS = frozenset({"web", "app", "magiclink"})
OUTBOX_JOB_TYPE = "agent_notify"

_MAX_TITLE_LEN = 200
_MAX_BODY_LEN = 4_000

RenderCandidate = Callable[[Any], tuple[str, str]]
"""도너 `JudgmentCandidate` → (title, body). 도너 타입에 의존하지 않기 위한 주입점."""


def _bounded(value: object, name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidValue(f"notify {name} must be a non-empty string")
    if len(value) > limit:
        raise InvalidValue(f"notify {name} exceeds its bounded input limit")
    return value


def _notify_key(run_id: str, payload_hash: str) -> str:
    """인앱·outbox가 공유하는 중복 판정 키. **한 곳에서만 만든다.**"""
    return f"agent-notify:{run_id}:{payload_hash}"


_JUDGMENT_TITLES = {
    "eligibility": "해당 가능성이 있는 공고",
    "fact": "확인된 사실",
    "impact": "영향이 큰 변화",
    "attention": "지금 확인이 필요한 건",
}
_DEFAULT_TITLE = "매니저 알림"


def render_judgment_candidate(candidate: Any) -> tuple[str, str]:
    """도너 `JudgmentCandidate` → (title, body) (PLAN_46 Phase 2).

    **제목은 서버가 정한다.** 판정 종류에서 고정 문구를 고르고, 모델이 쓴 문장은
    본문에만 넣는다 — 제목까지 모델 산출이면 알림 목록 전체가 모델 출력이 된다.

    🔒 `claim`·`proposed_action`은 **신뢰할 수 없는 텍스트**다. 여기서는 길이만
    제한하고(접합부가 다시 `_bounded`로 검사한다), 렌더 이스케이프는 표시 계층의
    몫으로 남긴다 — 여기서 HTML을 가정하면 채널이 늘 때 틀린다.
    """
    judgment = str(getattr(getattr(candidate, "judgment_type", None), "value", "") or "")
    title = _JUDGMENT_TITLES.get(judgment, _DEFAULT_TITLE)

    lines = [str(getattr(candidate, "claim", "") or "").strip()]
    deadline = getattr(candidate, "deadline", None)
    if deadline is not None:
        lines.append(f"마감: {deadline}")
    action = getattr(candidate, "proposed_action", None)
    if action:
        lines.append(f"제안: {str(action).strip()}")
    body = "\n".join(line for line in lines if line)
    return title, body[:_MAX_BODY_LEN]


@dataclass(frozen=True)
class ChannelBoundNotifier:
    """채널에 따라 인앱 직접전달 또는 outbox 적재로 가르는 발신 접합부."""

    ctx: RunContext
    scope: Any
    outbox: Any
    inapp: Any
    render: RenderCandidate
    channel: str = "app"

    def send(self, store_id: object, case_id: object, candidate: object) -> None:
        """도너 `NotifierPort.send` 시그니처. `store_id`는 받되 **사용하지 않는다**."""
        del store_id  # 권위는 frozen identity에서만 온다.
        self.dispatch(case_id=case_id, candidate=candidate)

    def dispatch(self, *, case_id: object, candidate: object) -> str:
        """발신 처분을 수행하고 무엇을 했는지 돌려준다(`inapp:{status}` 또는 `outbox:{id}`)."""
        title, body = self.render(candidate)
        title = _bounded(title, "title", _MAX_TITLE_LEN)
        body = _bounded(body, "body", _MAX_BODY_LEN)
        case_ref = _bounded(str(case_id or ""), "case_id", _MAX_TITLE_LEN)

        identity = self.ctx.identity
        run_id = str(identity.run_id)
        payload_hash = hashlib.sha256(
            f"{run_id}\0{case_ref}\0{self.channel}\0{title}\0{body}".encode()
        ).hexdigest()

        if self.channel in INAPP_CHANNELS:
            result = self.inapp.send(
                {"id": identity.actor_id},
                # `ref`는 인앱과 outbox가 **같은 중복 판정**을 쓰게 한다(PLAN_46 Phase 2).
                # 두 경로가 각자 키를 만들면 같은 알림이 한쪽에서만 걸러진다.
                #
                # 🔒 `run_id`를 **따로 싣는다** (PLAN_60 P4). `ref` 안에도 들어 있지만
                #    (`agent-notify:{run_id}:{hash}`) 그것을 문자열에서 다시 꺼내면
                #    키 형식이 조인 계약이 된다 — 접두사를 바꾸는 순간 브리핑이 조용히
                #    0행이 되고 증상은 *"알림이 안 뜬다"* 하나뿐이다.
                {
                    "title": title,
                    "text": body,
                    "ref": _notify_key(run_id, payload_hash),
                    "run_id": run_id,
                },
                self.channel,
            )
            status = str(getattr(result, "status", "unknown"))
            if status == "delivered":
                return f"inapp:{status}"
            # 인앱이 거부·실패했다고 알림을 버리지 않는다 — durable 경로로 흘린다.
            return self._enqueue(run_id, case_ref, payload_hash)

        # 외부 채널은 **직접 발신 금지** — 항상 outbox.
        return self._enqueue(run_id, case_ref, payload_hash)

    def _enqueue(self, run_id: str, case_ref: str, payload_hash: str) -> str:
        outbox_id = self.outbox.enqueue(
            idempotency_key=_notify_key(run_id, payload_hash),
            job_type=OUTBOX_JOB_TYPE,
            payload_ref=f"agent-notify:sha256:{payload_hash}",
            scope=self.scope,
            run_id=run_id,
        )
        # enqueue는 중복 시 None을 돌려준다(부작용 0). 그것도 정상 경로다.
        return f"outbox:{outbox_id}" if outbox_id else "outbox:duplicate"
