"""소스 레지스트리 + 신선도/draft 차단 규칙 (PLAN_04 Phase 2 · PLAN_31 T5-F4·T1-F8).

GREEN: 소스별 trust/injection_policy/confidence/TTL 기본값, 저신뢰 강등(quarantine),
TTL 초과 stale 판정, degraded-mode draft 차단(SPEC §9.4).
"""

from datetime import date

from src.domain.value_objects.grant_source import (
    GRANT_SOURCES,
    can_generate_draft,
    is_stale,
    resolve_confidence,
    resolve_injection_policy,
)


def test_source_registry_defaults():
    biz = GRANT_SOURCES["bizinfo"]
    assert (biz.role, biz.cadence, biz.source_type, biz.trust_level) == (
        "primary",
        "daily",
        "official_api",
        "official",
    )
    assert GRANT_SOURCES["local_crawl"].cadence == "monthly"
    assert GRANT_SOURCES["local_crawl"].injection_policy == "sanitize"


def test_low_confidence_downgrade():
    crawl = GRANT_SOURCES["local_crawl"]
    assert resolve_injection_policy(crawl, low_confidence=True) == "quarantine"
    assert resolve_injection_policy(crawl, low_confidence=False) == "sanitize"
    assert resolve_confidence(crawl, low_confidence=True) == crawl.base_confidence * 0.5
    # official_api(allow)는 강등 대상 아님.
    assert resolve_injection_policy(GRANT_SOURCES["bizinfo"], low_confidence=True) == "allow"


def test_is_stale_ttl():
    today = date(2026, 6, 19)
    assert is_stale(date(2026, 6, 19), today=today, ttl_days=2) is False
    assert is_stale(date(2026, 6, 17), today=today, ttl_days=2) is False  # 정확히 TTL
    assert is_stale(date(2026, 6, 16), today=today, ttl_days=2) is True  # TTL 초과


def test_can_generate_draft_degraded_mode():
    # 신선 + 충분 confidence → 허용.
    assert can_generate_draft(confidence=0.9, stale=False) is True
    # stale → 차단(degraded-mode 추천만).
    assert can_generate_draft(confidence=0.9, stale=True) is False
    # confidence 미달 → 차단.
    assert can_generate_draft(confidence=0.4, stale=False) is False
