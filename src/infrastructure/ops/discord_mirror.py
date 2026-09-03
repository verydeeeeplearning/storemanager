"""Discord 알림 미러 (PLAN_62 Phase 5 · `.infra` D-001).

## 🔒 미러는 원장이 아니다

`.infra/spec.md` 가 `mirror: chat` 옆에 *"미러는 알림 전용, 원장 아님"* 이라고 적어 둔 것이
이 모듈의 전체 계약이다. 여기서 상태를 읽거나 쓰지 않는다. 승인 표면도 아니다.

⚠️ 채팅 미러가 승인 표면이 되는 것은 자연스러운 미끄러짐이다. 사람이 거기서 보고 거기서
답하고 싶어지기 때문이다. 그래서 이 어댑터에는 **읽는 메서드가 없다.**

## 🔒 본문을 옮기지 않는다

미러에 실리는 것은 한 줄짜리 표제와 원장 링크뿐이다. 결함 상세를 채팅에 옮기면
`pii_policy: redacted_only` 의 경계가 채널 하나만큼 넓어진다.
"""

from __future__ import annotations

import httpx

from src.domain.ops.ports import LedgerEntry


class DiscordDefectMirror:
    """웹훅으로 표제 한 줄과 원장 링크를 보낸다."""

    def __init__(
        self,
        *,
        webhook_url: str,
        client: httpx.Client | None = None,
        timeout_s: float = 5.0,
    ) -> None:
        if not webhook_url.startswith("https://"):
            raise ValueError("discord webhook must be https")
        self._webhook_url = webhook_url
        self._client = client or httpx.Client(timeout=timeout_s)

    def announce(self, entry: LedgerEntry, *, headline: str) -> None:
        """표제를 보낸다.

        🔒 예외를 삼키지 않는다. 삼킬지는 호출자(use case)가 정한다. 거기서만 "미러 실패가
        원장 기록을 되돌리지 않는다" 는 규칙이 성립하고, 여기서 함께 삼키면 그 규칙이 두
        곳에 흩어진다.
        """
        link = entry.url or f"원장 #{entry.ref}"
        self._client.post(
            self._webhook_url,
            json={"content": f"{headline}\n{link}"},
        ).raise_for_status()
