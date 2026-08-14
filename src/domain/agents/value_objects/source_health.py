"""소스 헬스 정책 — SLO 위반 판정의 순수 규칙.

설계서 Phase 8: 소스별 마지막 성공 시각이 SLO(신선도 임계)를 넘기면 위반이다. 한 번도
성공하지 못한 소스도 위반이다 — "아직 안 돌았다"를 "정상"으로 두면 조용한 실패가 된다.
"""

from __future__ import annotations

from datetime import datetime, timedelta


def slo_violated(last_success: datetime | None, *, now: datetime, slo: timedelta) -> bool:
    """마지막 성공이 SLO를 넘겼거나 아예 없으면 True.

    임계와 정확히 같은 지점은 아직 정상으로 본다 — 위반은 임계를 **넘은** 것이다.
    """
    if last_success is None:
        return True
    return (now - last_success) > slo
