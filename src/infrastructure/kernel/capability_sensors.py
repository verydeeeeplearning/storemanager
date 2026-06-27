"""Capability sensor 레지스트리 — capability별 sense 어댑터 (PLAN_38 F-D-4).

`/tick` 기본 driver가 ctx.capability로 sensor를 선택하도록 capability→SensorPort 매핑을 제공한다.
각 sensor는 외부 상태를 관측해 Observation(tool 의도 신호 포함)으로 환원한다 — 이 신호가 decide의
모델콜·정책 게이트(STAGE_AND_INTERRUPT vs EXECUTE_SYNC)·budget을 구동한다.

Phase 1 sensor는 capability의 **대표 액션 의도**를 결정적으로 낸다(보조금 매칭 제안·매뉴얼 점검 등).
실 repo/driver-backed 관측(라이브 보조금 카탈로그·근태 행 조회)은 후속이다 — 카드 risk note대로
degraded 모드의 e2e는 "게이트·budget이 실제 호출됨"을 단언한다(토큰 실측 아님). 미매핑 capability는
resolve가 None을 반환해 호출자(service)가 기본 no-op sensor로 fallback한다.

시크릿/외부 의존은 composition root에서만 — 본 모듈 import는 infrastructure 한정.
"""

from __future__ import annotations

from collections.abc import Mapping

from src.domain.interfaces.ports import Observation, RuntimeIdentity, SensorPort, TenantScope


class _StaticSensor:
    """결정적 capability sensor — 고정 Observation을 낸다(Phase 1 대표 액션 의도)."""

    def __init__(self, capability: str, summary_ref: str, signals: Mapping[str, str]) -> None:
        self._observation = Observation(
            capability=capability, summary_ref=summary_ref, signals=dict(signals)
        )

    def observe(self, identity: RuntimeIdentity, scope: TenantScope) -> Observation:
        return self._observation


# capability → 대표 액션 의도. category가 정책 게이트 kind를 결정한다(propose=승인 게이트,
# read/notify(R1)=즉시 sync). tier는 승인/리스크 등급. data_class는 capability 기본 분류로 파생.
_SENSOR_SPECS: dict[str, dict[str, str]] = {
    # MON-03 보조금 모니터링 — 매칭 초안 제안(사장 승인 후 발송): propose/R2.
    "mon03": {"tool_name": "draft_grant_match", "category": "propose", "tier": "R2"},
    # EXE-01 매뉴얼 — 제출 사진 점검(읽기 판정): read(EXECUTE_SYNC).
    "exe01": {"tool_name": "check_manual_submission", "category": "read", "tier": "R1"},
    # PEO-01 스케줄 — 근무표 초안 제안(승인 후 확정): propose/R2.
    "peo01": {"tool_name": "propose_schedule", "category": "propose", "tier": "R2"},
    # PEO-02 출퇴근 — 근태 인앱 알림(즉시): notify/R1(EXECUTE_SYNC).
    "peo02": {"tool_name": "notify_attendance", "category": "notify", "tier": "R1"},
}


class CapabilitySensorRegistry:
    """capability→SensorPort 매핑. resolve(capability)=sensor 또는 None(미매핑→호출자 fallback)."""

    def __init__(self, sensors: Mapping[str, SensorPort] | None = None) -> None:
        if sensors is not None:
            self._sensors: dict[str, SensorPort] = dict(sensors)
            return
        self._sensors = {
            cap: _StaticSensor(cap, f"sensor:{cap}", spec)
            for cap, spec in _SENSOR_SPECS.items()
        }

    def resolve(self, capability: str) -> SensorPort | None:
        return self._sensors.get(capability)
