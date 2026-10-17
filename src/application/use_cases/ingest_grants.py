"""지원금 공고 수집·정규화·적재 use case (PLAN_04 Phase 2 · SPEC §9.4).

드라이버가 정규화한 `GrantCatalog`(PLAN_02)를 전역 카탈로그(`grants_catalog`, tenant_id=None)에
**idempotent**하게 적재한다. 공고ID(external_id) 기준으로 내용이 같은 재수집은 아무것도 바꾸지
않는다(재수집해도 중복 적재 0). 내용이 달라진 재수집(마감일 연장 같은 공고 개정)은 건너뛰지 않고
개정한다. `GrantCatalogRevisionPort` 가 같은 행을 제자리에서 바꾸고 옛 내용을 이력에 남기므로,
읽는 쪽은 행 id 하나로 늘 현재 내용을 보고 공고 버전(`_version`)이 바뀐다(P71-F030 후보 2).
소스별 trust/injection_policy/confidence/TTL 기본값은 도메인 레지스트리(`grant_source`)가 정한다.

Clean Arch: 드라이버(infra)를 import하지 않는다 — 호출자가 fetch한 `GrantCatalog`를 주입한다.
StateRepository 포트로만 적재하며, 전역 행 쓰기는 플랫폼 service-role 경로다(composition root).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import uuid4

from src.domain.interfaces.ports import Row, StateRepository, TenantScope
from src.domain.interfaces.ports.grant_catalog_revision import GrantCatalogRevisionPort
from src.domain.services.grant_revision import catalog_row_values, changed_content_fields
from src.domain.value_objects.driver_data import GrantCatalog
from src.domain.value_objects.grant_source import (
    GRANT_SOURCES,
    resolve_confidence,
    resolve_injection_policy,
)


@dataclass(frozen=True)
class IngestReport:
    """수집 결과 - 신규 적재, 개정, 건너뜀 집계와 해당 행.

    `skipped` 는 내용이 같아서 아무것도 하지 않은 건수에, 출처가 달라 덮어쓰지 않은 건수와 개정을
    적용하지 못한 건수(`revision_unapplied`, `revision_conflicts`)를 더한 값이다. 개정을 적용하지
    못한 공고는 건너뛴 채 조용히 지나가지 않도록 따로 센다.
    """

    source: str
    inserted: int
    skipped: int
    rows: tuple[Row, ...]
    revised: int = 0
    revised_rows: tuple[Row, ...] = ()
    revision_unapplied: int = 0
    """내용이 달라졌지만 개정 포트가 없어서 반영하지 못한 공고 수."""
    revision_conflicts: int = 0
    """내용이 달라졌지만 다른 실행이 먼저 개정해서 반영하지 못한 공고 수."""


_IDENTITY_KEYS = frozenset({"id", "tenant_id", "external_id", "source"})
"""개정으로 바뀌지 않는 열. 공고를 식별하는 값과 출처다."""


def ingest_grants(
    *,
    catalogs: Sequence[GrantCatalog],
    source: str,
    repo: StateRepository,
    scope: TenantScope,
    extracted_at: str,
    low_confidence: bool = False,
    revisions: GrantCatalogRevisionPort | None = None,
) -> IngestReport:
    """`GrantCatalog` 목록을 전역 카탈로그에 idempotent 적재. source는 레지스트리 키.

    이미 있는 `external_id` 는 저장한 행과 내용을 비교한다. 같으면 건드리지 않고, 다르면
    `revisions` 로 개정한다. 한 번의 수집 안에서 같은 `external_id` 가 두 번 나오면
    먼저 나온 것만 쓴다.
    """
    spec = GRANT_SOURCES[source]
    confidence = resolve_confidence(spec, low_confidence=low_confidence)
    injection_policy = resolve_injection_policy(spec, low_confidence=low_confidence)

    existing = {r.get("external_id"): r for r in repo.query("grants_catalog", {}, scope)}
    inserted: list[Row] = []
    revised: list[Row] = []
    skipped = 0
    unapplied = 0
    conflicts = 0
    seen: set[str] = set()
    for cat in catalogs:
        if cat.external_id in seen:
            skipped += 1  # 한 번의 수집 안에서 같은 공고가 두 번 나왔다
            continue
        seen.add(cat.external_id)
        content = catalog_row_values(cat)
        row: Row = {
            "id": str(uuid4()),
            "tenant_id": None,  # 전역 카탈로그
            "external_id": cat.external_id,
            "source": source,
            "source_url": cat.source_url,
            "source_type": spec.source_type,
            "trust_level": spec.trust_level,
            "injection_policy": injection_policy,
            "confidence": confidence,
            "ttl_days": spec.ttl_days,
            "extracted_at": extracted_at,
            "deadline": cat.apply_end,
            **content,
        }
        current = existing.get(cat.external_id)
        if current is None:
            inserted.append(repo.insert("grants_catalog", row, scope))
            continue
        changed = changed_content_fields(current, content)
        # 다른 원천이 같은 external_id 를 주면 다른 공고일 수 있고, 테넌트 소유 행은
        # 전역 수집의 몫이 아니다. 둘 다 예전처럼 건드리지 않는다.
        if not changed or current.get("source") != source or current.get("tenant_id") is not None:
            skipped += 1
            continue
        if revisions is None:
            unapplied += 1
            skipped += 1
            continue
        updated = revisions.apply_revision(
            catalog_id=str(current["id"]),
            expected_revision=int(current.get("revision") or 1),
            changes={key: value for key, value in row.items() if key not in _IDENTITY_KEYS},
            changed_fields=changed,
            revised_at=extracted_at,
        )
        if updated is None:
            conflicts += 1
            skipped += 1
            continue
        revised.append(updated)
    return IngestReport(
        source=source,
        inserted=len(inserted),
        skipped=skipped,
        rows=tuple(inserted),
        revised=len(revised),
        revised_rows=tuple(revised),
        revision_unapplied=unapplied,
        revision_conflicts=conflicts,
    )
