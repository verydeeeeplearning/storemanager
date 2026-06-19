"""지원금 공고 수집·정규화·적재 use case (PLAN_04 Phase 2 · SPEC §9.4).

드라이버가 정규화한 `GrantCatalog`(PLAN_02)를 전역 카탈로그(`grants_catalog`, tenant_id=None)에
**idempotent**하게 적재한다. 공고ID(external_id) 기준 중복은 건너뛴다(재수집해도 중복 적재 0).
소스별 trust/injection_policy/confidence/TTL 기본값은 도메인 레지스트리(`grant_source`)가 정한다.

Clean Arch: 드라이버(infra)를 import하지 않는다 — 호출자가 fetch한 `GrantCatalog`를 주입한다.
StateRepository 포트로만 적재하며, 전역 행 쓰기는 플랫폼 service-role 경로다(composition root).
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import uuid4

from src.domain.interfaces.ports import Row, StateRepository, TenantScope
from src.domain.value_objects.driver_data import GrantCatalog
from src.domain.value_objects.grant_source import (
    GRANT_SOURCES,
    resolve_confidence,
    resolve_injection_policy,
)


@dataclass(frozen=True)
class IngestReport:
    """수집 결과 — 신규 적재/중복 스킵 집계 + 적재 행."""

    source: str
    inserted: int
    skipped: int
    rows: tuple[Row, ...]


def ingest_grants(
    *,
    catalogs: Sequence[GrantCatalog],
    source: str,
    repo: StateRepository,
    scope: TenantScope,
    extracted_at: str,
    low_confidence: bool = False,
) -> IngestReport:
    """`GrantCatalog` 목록을 전역 카탈로그에 idempotent 적재. source는 레지스트리 키."""
    spec = GRANT_SOURCES[source]
    confidence = resolve_confidence(spec, low_confidence=low_confidence)
    injection_policy = resolve_injection_policy(spec, low_confidence=low_confidence)

    existing = {
        r.get("external_id") for r in repo.query("grants_catalog", {}, scope)
    }
    inserted: list[Row] = []
    skipped = 0
    for cat in catalogs:
        if cat.external_id in existing:
            skipped += 1  # 공고ID 중복 → idempotent 스킵
            continue
        row: Row = {
            "id": str(uuid4()),
            "tenant_id": None,  # 전역 카탈로그
            "external_id": cat.external_id,
            "title": cat.title,
            "source": source,
            "source_url": cat.source_url,
            "source_type": spec.source_type,
            "trust_level": spec.trust_level,
            "injection_policy": injection_policy,
            "confidence": confidence,
            "ttl_days": spec.ttl_days,
            "extracted_at": extracted_at,
            "biz_type": cat.field or None,
            "apply_start": cat.apply_start,
            "apply_end": cat.apply_end,
            "deadline": cat.apply_end,
        }
        inserted.append(repo.insert("grants_catalog", row, scope))
        existing.add(cat.external_id)
    return IngestReport(
        source=source, inserted=len(inserted), skipped=skipped, rows=tuple(inserted)
    )
