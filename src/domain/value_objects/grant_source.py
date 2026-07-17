"""지원금 소스 레지스트리 + 신선도 규칙 — 순수 도메인 (PLAN_04 Phase 2 · PLAN_31 T5-F4·T11-F5).

소스별 trust/injection_policy/confidence/TTL 기본값(SPEC §9.4 source registry)과, 신선도(TTL)
및 draft 차단(degraded-mode) 판정을 결정적으로 제공한다. 외부 무의존(stdlib datetime만).

T5-F4: crawl 비정형 소스는 injection_policy='sanitize' 기본, 신뢰 미달이면 'quarantine'으로
강등한다('block'은 수집 자체 차단이므로 MON-03 미사용 — draft 차단으로 처리). PLAN_28 §7 어휘 정본.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

SourceRole = Literal["primary", "secondary", "supplemental"]
Cadence = Literal["daily", "monthly"]

# draft 생성 가능 최소 confidence — 미만이면 degraded-mode 추천만(초안 차단).
DRAFT_CONFIDENCE_THRESHOLD = 0.6
# 저신뢰 강등 시 confidence 배수.
_LOW_CONFIDENCE_FACTOR = 0.5


@dataclass(frozen=True)
class GrantSourceSpec:
    """소스 1종의 수집/추출 정책 기본값."""

    source: str
    role: SourceRole
    cadence: Cadence
    source_type: str
    trust_level: str
    injection_policy: str
    base_confidence: float
    ttl_days: int


# SPEC §9.4 source registry + PLAN_31 T5-F4 매핑.
GRANT_SOURCES: dict[str, GrantSourceSpec] = {
    "bizinfo": GrantSourceSpec(
        source="bizinfo",
        role="primary",
        cadence="daily",
        source_type="official_api",
        trust_level="official",
        injection_policy="allow",
        base_confidence=0.95,
        ttl_days=2,
    ),
    "kstartup": GrantSourceSpec(
        source="kstartup",
        role="secondary",
        cadence="daily",
        source_type="driver_normalized",
        trust_level="curated",
        injection_policy="allow",
        base_confidence=0.85,
        ttl_days=2,
    ),
    "local_crawl": GrantSourceSpec(
        source="local_crawl",
        role="supplemental",
        cadence="monthly",
        source_type="driver_normalized",
        trust_level="curated",
        injection_policy="sanitize",
        base_confidence=0.5,
        ttl_days=40,
    ),
}


def resolve_confidence(spec: GrantSourceSpec, *, low_confidence: bool = False) -> float:
    """소스 기본 confidence. 추출 신뢰 미달(crawl 등)이면 강등."""
    return spec.base_confidence * (_LOW_CONFIDENCE_FACTOR if low_confidence else 1.0)


def resolve_injection_policy(spec: GrantSourceSpec, *, low_confidence: bool = False) -> str:
    """injection_policy. 저신뢰 sanitize 소스는 quarantine으로 강등(T5-F4)."""
    if low_confidence and spec.injection_policy == "sanitize":
        return "quarantine"
    return spec.injection_policy


def is_stale(extracted_at: date, *, today: date, ttl_days: int) -> bool:
    """TTL(일) 초과 여부 — 초과면 stale(신선도 만료)."""
    return (today - extracted_at).days > ttl_days


def can_generate_draft(
    *, confidence: float, stale: bool, threshold: float = DRAFT_CONFIDENCE_THRESHOLD
) -> bool:
    """draft 생성 가능 판정 — TTL 초과(stale) 또는 confidence 미달이면 차단(SPEC §9.4)."""
    return (not stale) and confidence >= threshold
