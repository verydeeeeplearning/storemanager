"""OKF git/fs thin adapter — OKFPort 구현 (PLAN_01 Phase 7 · SPEC §6).

테넌트 namespace 격리: `root/tenants/<tenant_id>/*.md` + `root/global/*.md`. search/view는
scope 테넌트 dir + global만 스캔하므로 cross-tenant 검색 결과가 **구조적으로 0건**이다
(PLAN_31 T10-F9). 전역 bundle 자동 주입 금지 — query/type에 매칭된 항목만 반환. propose_patch는
staging만(PendingWriteId 반환), 파일을 직접 commit하지 않는다(write-path는 승인 후).
deep lock-in 금지: 외부는 OKFPort 뒤로만 노출(교체 가능).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from src.domain.interfaces.ports import (
    Diff,
    InjectionPolicy,
    OKFSearchResult,
    PendingWriteId,
    TenantScope,
)
from src.infrastructure.okf.backlinks import extract_links
from src.infrastructure.okf.validate import validate_concept

_SOURCE_TYPES = {
    "official_api",
    "manual",
    "user_note",
    "law_ref",
    "driver_normalized",
    "agent_proposal",
}
_INJECTION_POLICIES: frozenset[str] = frozenset(
    {"allow", "sanitize", "quarantine", "block"}
)
_SnippetLen = 160


@dataclass(frozen=True)
class OKFConceptView:
    """view 반환 — 단일 concept (OKFPort.OKFConcept = Any의 구체 형상)."""

    concept_id: str
    tenant_id: str | None
    scope: str
    type: str
    frontmatter: dict[str, str]
    body: str
    backlinks: tuple[str, ...]


@dataclass
class FsOKFAdapter:
    """파일시스템 백킹 OKF 어댑터. root 아래 tenants/<id>/ 와 global/ 를 namespace로 사용."""

    root: Path
    staged: list[dict[str, Any]] = field(default_factory=list)

    def search(
        self, query: str, type: str | None, tags: list[str] | None, scope: TenantScope
    ) -> list[OKFSearchResult]:
        """scope 테넌트 + global만 스캔. query/type/tags 매칭만 반환(전역 bundle 주입 금지)."""
        results: list[OKFSearchResult] = []
        for concept_id, fm, body, is_global in self._iter_scoped(scope):
            if type is not None and fm.get("type", "") != type:
                continue
            if query and query.lower() not in (fm.get("title", "") + body).lower():
                continue
            if tags and not (set(tags) & _split_tags(fm.get("tags", ""))):
                continue
            results.append(self._to_result(concept_id, fm, body, is_global, scope))
        return results

    def view(self, concept_id: str, scope: TenantScope) -> OKFConceptView | None:
        """scope 테넌트 dir 또는 global에서만 조회 — 타 테넌트 concept은 찾지 못함(격리)."""
        for cid, fm, body, _is_global in self._iter_scoped(scope):
            if cid != concept_id:
                continue
            conformance = validate_concept(self._raw(concept_id, scope))
            return OKFConceptView(
                concept_id=concept_id,
                tenant_id=None if _is_global else scope.tenant_id,
                scope="global" if _is_global else "tenant",
                type=fm.get("type", ""),
                frontmatter=fm,
                body=body,
                backlinks=tuple(conformance.links) or tuple(extract_links(body)),
            )
        return None

    def propose_patch(self, concept_id: str, patch: Diff, rationale: str) -> PendingWriteId:
        """staging만 — PendingWriteId를 반환하고 파일은 변경하지 않는다(commit은 승인 후)."""
        pw_id = str(uuid4())
        self.staged.append(
            {"id": pw_id, "concept_id": concept_id, "patch": dict(patch), "rationale": rationale}
        )
        return pw_id

    # ── 내부 ──
    def _iter_scoped(self, scope: TenantScope) -> list[tuple[str, dict[str, str], str, bool]]:
        out: list[tuple[str, dict[str, str], str, bool]] = []
        out.extend(self._load_dir(self.root / "tenants" / scope.tenant_id, is_global=False))
        out.extend(self._load_dir(self.root / "global", is_global=True))
        return out

    @staticmethod
    def _load_dir(path: Path, *, is_global: bool) -> list[tuple[str, dict[str, str], str, bool]]:
        if not path.is_dir():
            return []
        loaded: list[tuple[str, dict[str, str], str, bool]] = []
        for md in sorted(path.glob("*.md")):
            conformance = validate_concept(md.read_text(encoding="utf-8"))
            loaded.append((md.stem, conformance.frontmatter, conformance.body, is_global))
        return loaded

    def _raw(self, concept_id: str, scope: TenantScope) -> str:
        for base, _is_global in (
            (self.root / "tenants" / scope.tenant_id, False),
            (self.root / "global", True),
        ):
            candidate = base / f"{concept_id}.md"
            if candidate.is_file():
                return candidate.read_text(encoding="utf-8")
        return ""

    def _to_result(
        self, concept_id: str, fm: dict[str, str], body: str, is_global: bool, scope: TenantScope
    ) -> OKFSearchResult:
        raw_source = fm.get("source_type", "")
        source_type = raw_source if raw_source in _SOURCE_TYPES else "manual"
        return OKFSearchResult(
            concept_id=concept_id,
            tenant_id=None if is_global else scope.tenant_id,
            scope="global" if is_global else "tenant",
            title=fm.get("title", concept_id),
            snippet=body[:_SnippetLen],
            citation_ref=f"okf://{'global' if is_global else scope.tenant_id}/{concept_id}",
            source_url=fm.get("source_url") or None,
            source_type=cast(Any, source_type),
            trust_level=cast(Any, fm.get("trust_level", "curated")),
            review_status=cast(Any, fm.get("review_status", "approved")),
            sensitivity=cast(Any, fm.get("sensitivity", "internal")),
            injection_policy=_injection_policy(fm.get("injection_policy")),
            ttl_days=None,
            stale=False,
            score=1.0,
        )


def _split_tags(raw: str) -> set[str]:
    return {t.strip() for t in raw.split(",") if t.strip()}


def _injection_policy(raw: str | None) -> InjectionPolicy:
    if raw in _INJECTION_POLICIES:
        return cast(InjectionPolicy, raw)
    return "quarantine"
