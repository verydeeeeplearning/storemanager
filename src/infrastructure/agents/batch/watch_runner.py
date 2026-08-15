"""변화 감지 배치 러너 (PLAN_46 Phase 6.2a).

도너는 `DetectChangesUseCase`만 들고 왔고 구동체가 없었다. 구동체가 없으면
`record_success`가 한 번도 불리지 않으므로 **모든 소스가 영원히 "한 번도 성공 못 함"**
상태다 — `slo_violated`가 그것을 위반으로 읽으니 헬스 축 전체가 죽은 채였다.

## 실패를 담되 감추지 않는다

한 소스가 터졌다고 나머지 감시를 멈추면 장애가 번진다. 그래서 소스별로 예외를 담는다.
하지만 담는 것과 삼키는 것은 다르다:

- 실패한 소스는 **성공 시각을 남기지 않는다**(유스케이스가 마지막 줄에서만 기록한다).
  그래서 stale이 되고 `check_source_health`가 집어낸다.
- 실패 사유는 `SourceOutcome.error`로 **반환된다**. 호출자가 로그·알림으로 옮긴다.

조용한 저하가 관측 가능한 멈춤이 되는 지점이 여기다.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from src.application.agents.use_cases.detect_changes import DetectChangesUseCase


@dataclass(frozen=True, slots=True)
class SourceOutcome:
    """소스 한 곳의 감지 결과. `error`가 있으면 그 소스는 이번 주기에 성공하지 못했다."""

    source_id: str
    detected: int
    error: str | None


def detect_all(use_case: DetectChangesUseCase, sources: Iterable[Any]) -> tuple[SourceOutcome, ...]:
    """등록된 소스를 순서대로 감지한다. 순서는 입력 순서를 따른다(결정론).

    `Exception`을 통째로 잡는 이유: 배치를 죽이는 원인은 `DriverError`만이 아니다
    (네트워크·JSON·타임아웃). 어떤 예외든 한 소스를 넘어 번지면 안 된다. 대신 사유를
    문자열로 보존해 호출자가 그것을 보고 판단하게 한다.
    """
    outcomes: list[SourceOutcome] = []
    for source in sources:
        source_id = getattr(source, "source_id", "<unknown>")
        try:
            detected = use_case.detect(source)
        except Exception as exc:  # 소스 격리 — 사유는 아래에서 보존한다
            outcomes.append(SourceOutcome(source_id=source_id, detected=0, error=str(exc)))
            continue
        outcomes.append(SourceOutcome(source_id=source_id, detected=len(detected), error=None))
    return tuple(outcomes)
