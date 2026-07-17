"""매칭 + 신청서 초안(L1) use case (PLAN_04 Phase 3 · SPEC §9.4).

테넌트 프로필로 적격 공고를 매칭하고, **신선·충분신뢰** 공고에 한해 신청서 초안(L1)을 생성·적재한다.
초안은 `grant_applications`(테넌트 소유)에 status='draft'로만 들어간다 — 자율성은 **L1 고정**
(강등/에스컬레이션 없음)이며, 제출·자격확정 경로는 코드에 부재(T3, SPEC §9.4 MUST).

degraded-mode: 적격이나 stale(TTL 초과) 또는 confidence 미달이면 초안을 만들지 않고 '추천만'
반환한다(`grant_draft is blocked`). Clean Arch: 포트/도메인에만 의존(드라이버 미import).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import uuid4

from src.domain.entities.grant import ApplicationStatus, Grant, TenantProfile
from src.domain.interfaces.ports import Row, StateRepository, TenantScope
from src.domain.services.grant_match import days_to_deadline, is_eligible
from src.domain.value_objects.enums import AutonomyLevel
from src.domain.value_objects.grant_source import can_generate_draft

# 초안 본문 렌더 seam(LLM/템플릿) — 제출이 아니라 '초안 dict'만 만든다.
DraftRenderer = Callable[[Grant, TenantProfile], Mapping[str, Any]]

# MON-03 자율성은 L1 고정(추천·초안까지) — 강등/승급 없음.
FIXED_AUTONOMY = AutonomyLevel.L1


@dataclass(frozen=True)
class GrantCandidate:
    """매칭 후보 — 공고 + 신선도(stale) 사실(카탈로그 메타에서 계산)."""

    grant: Grant
    stale: bool = False


@dataclass(frozen=True)
class DraftOutcome:
    """매칭 결과 — 초안 적재 행 + degraded(추천만) 공고."""

    drafted: tuple[Row, ...]
    degraded: tuple[Grant, ...]


def match_and_draft(
    *,
    profile: TenantProfile,
    candidates: Sequence[GrantCandidate],
    store_id: str,
    repo: StateRepository,
    scope: TenantScope,
    today: date,
    render_draft: DraftRenderer,
) -> DraftOutcome:
    """적격·미마감 공고에 초안(L1) 생성·적재. 신선도/신뢰 미달은 degraded로 분류."""
    drafted: list[Row] = []
    degraded: list[Grant] = []
    for cand in candidates:
        grant = cand.grant
        if not is_eligible(profile, grant):
            continue
        days = days_to_deadline(grant.apply_end, today=today)
        if days is not None and days < 0:  # 마감 경과 → 제외
            continue
        if not can_generate_draft(confidence=grant.confidence, stale=cand.stale):
            degraded.append(grant)  # 초안 차단 — 추천만(SPEC §9.4)
            continue
        draft = {
            **render_draft(grant, profile),
            "grant_external_id": grant.external_id,
            "title": grant.title,
            "confidence": grant.confidence,  # 비정형 추출 추적(진단 §C-2)
            "autonomy_level": FIXED_AUTONOMY.value,
            "source_url": grant.source_url,
        }
        row: Row = {
            "id": str(uuid4()),
            "tenant_id": profile.tenant_id,
            "store_id": store_id,
            "grant_id": None,  # 카탈로그 uuid는 composition root에서 결합(현재 external_id로 추적)
            "draft": draft,
            "status": ApplicationStatus.DRAFT.value,  # 'draft'만 — 제출 상태 부재(T3)
        }
        drafted.append(repo.insert("grant_applications", row, scope))
    return DraftOutcome(drafted=tuple(drafted), degraded=tuple(degraded))
