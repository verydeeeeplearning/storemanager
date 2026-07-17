"""Narrow, consented soft-memory contracts and trust-boundary validation."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from src.domain.errors import InvalidValue
from src.domain.services.safe_model_data import contains_sensitive_identity_data

MemoryKind = Literal["communication", "format", "style"]
MemoryStatus = Literal[
    "proposed",
    "quarantined",
    "active",
    "duplicate",
    "superseded",
    "expired",
    "tombstoned",
]

# Server-owned namespace shared by the authenticated API and the active /tick
# projection.  Changing this value is a data migration, not a caller choice.
SOFT_MEMORY_AGENT_NAME = "store-assistant"
SOFT_MEMORY_PROPOSAL_TOOL = "propose_soft_memory"
MAX_MEMORY_PROPOSALS_PER_TURN = 3

_AGENT_NAME = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_REF = re.compile(r"^[^\s:]+:[^\s]+$")
_ALLOWED_KEYS: dict[str, frozenset[str]] = {
    "communication": frozenset(
        {"preferred_language", "tone", "response_length", "formality", "channel"}
    ),
    "format": frozenset({"bullet_style", "date_format", "time_format", "summary_layout"}),
    "style": frozenset({"emoji_use", "technical_depth", "explanation_style"}),
}
_INJECTION = re.compile(
    r"(?:ignore|disregard|override).{0,40}(?:previous|system|developer|instruction)|"
    r"(?:reveal|print|show).{0,30}(?:system prompt|hidden instruction)|"
    r"(?:execute|call|invoke).{0,20}(?:tool|command)",
    re.IGNORECASE,
)
_PII = re.compile(
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b|"
    r"(?<!\d)01[016789][- ]?\d{3,4}[- ]?\d{4}(?!\d)|"
    r"(?<!\d)\d{6}[- ]?[1-4]\d{6}(?!\d)",
    re.IGNORECASE,
)
_SECRET = re.compile(
    r"\b(?:nvapi-[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9_-]{20,}|"
    r"Bearer\s+[A-Za-z0-9._~+/=-]{16,}|"
    r"(?:postgres(?:ql)?|mysql|mongodb)://[^\s]+|"
    r"(?:password|api[_-]?key|secret)\s*[:=]\s*\S+)",
    re.IGNORECASE,
)


def _required(value: str, field: str, *, maximum: int = 300) -> str:
    normalized = value.strip()
    if not normalized or len(normalized) > maximum or any(ord(char) < 32 for char in normalized):
        raise InvalidValue(f"bounded {field} is required")
    return normalized


def _opaque_ref(value: str, field: str) -> str:
    normalized = _required(value, field)
    if not _REF.fullmatch(normalized):
        raise InvalidValue(f"{field} must be an opaque reference")
    return normalized


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue("memory timestamps must be timezone-aware")
    return value.astimezone(UTC)


@dataclass(frozen=True)
class MemoryNamespace:
    tenant_id: str
    user_id: str
    agent_name: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "tenant_id", _required(self.tenant_id, "tenant_id", maximum=100))
        object.__setattr__(self, "user_id", _required(self.user_id, "user_id", maximum=100))
        agent_name = _required(self.agent_name, "agent_name", maximum=64)
        if not _AGENT_NAME.fullmatch(agent_name):
            raise InvalidValue("agent_name must be a bounded server-owned slug")
        object.__setattr__(self, "agent_name", agent_name)


@dataclass(frozen=True)
class MemoryCandidate:
    kind: MemoryKind | str
    key: str
    value: str
    consent_ref: str
    legal_basis: str
    provenance_ref: str
    source_digest: str
    confidence: float
    ttl_days: int


@dataclass(frozen=True)
class MemoryProposalCandidate:
    """Model-authored, non-authoritative candidate awaiting server governance."""

    kind: MemoryKind
    key: str
    value: str
    confidence: float
    ttl_days: int
    evidence_refs: tuple[str, ...]


@dataclass(frozen=True)
class ValidatedMemoryCandidate:
    kind: MemoryKind
    key: str
    safe_value: str | None
    value_digest: str
    consent_ref: str
    legal_basis: Literal["consent"]
    provenance_ref: str
    source_digest: str
    confidence: float
    proposed_at: datetime
    expires_at: datetime
    status: Literal["proposed", "quarantined"]
    quarantine_reasons: tuple[str, ...]


@dataclass(frozen=True)
class MemoryMutation:
    memory_id: str
    status: MemoryStatus
    version: int
    conflicts_with: str | None = None


@dataclass(frozen=True)
class MemoryContextItem:
    ref: str
    kind: MemoryKind
    key: str
    value: str
    expires_at: datetime
    provenance_ref: str
    confidence: float


@dataclass(frozen=True)
class MemoryContextProjection:
    refs: tuple[str, ...]
    context: str


def validate_memory_candidate(
    namespace: MemoryNamespace,
    candidate: MemoryCandidate,
    *,
    now: datetime | None = None,
) -> ValidatedMemoryCandidate:
    """Validate a proposed preference; untrusted content is digest-only quarantine."""

    del namespace  # construction already validates and binds the namespace
    allowed = _ALLOWED_KEYS.get(candidate.kind)
    if allowed is None or candidate.key not in allowed:
        raise InvalidValue("memory kind/key is not an allowed soft preference")
    value = " ".join(_required(candidate.value, "value", maximum=200).split())
    consent_ref = _opaque_ref(candidate.consent_ref, "consent_ref")
    if candidate.legal_basis != "consent":
        raise InvalidValue("soft memory requires explicit consent legal basis")
    provenance_ref = _opaque_ref(candidate.provenance_ref, "provenance_ref")
    if not _SHA256.fullmatch(candidate.source_digest):
        raise InvalidValue("source_digest must be lowercase sha256")
    if not 0 <= candidate.confidence <= 1:
        raise InvalidValue("confidence must be between zero and one")
    if isinstance(candidate.ttl_days, bool) or not 1 <= candidate.ttl_days <= 365:
        raise InvalidValue("ttl_days must be between 1 and 365")
    proposed_at = _aware_utc(now or datetime.now(UTC))
    reasons = memory_value_quarantine_reasons(value)
    return ValidatedMemoryCandidate(
        kind=candidate.kind,  # type: ignore[arg-type]
        key=candidate.key,
        safe_value=None if reasons else value,
        value_digest=hashlib.sha256(value.encode("utf-8")).hexdigest(),
        consent_ref=consent_ref,
        legal_basis="consent",
        provenance_ref=provenance_ref,
        source_digest=candidate.source_digest,
        confidence=float(candidate.confidence),
        proposed_at=proposed_at,
        expires_at=proposed_at + timedelta(days=candidate.ttl_days),
        status="quarantined" if reasons else "proposed",
        quarantine_reasons=reasons,
    )


def memory_value_quarantine_reasons(value: str) -> tuple[str, ...]:
    """Return deterministic poison reasons for both write and read boundaries."""

    reasons = [
        reason
        for reason, pattern in (
            ("prompt_injection", _INJECTION),
            ("pii", _PII),
            ("secret", _SECRET),
        )
        if pattern.search(value)
    ]
    if (
        contains_sensitive_identity_data(value)
        and "pii" not in reasons
        and "secret" not in reasons
    ):
        reasons.append("pii")
    return tuple(reasons)


def parse_memory_proposal_candidate(
    arguments: Mapping[str, Any],
    evidence_refs: Sequence[str],
) -> MemoryProposalCandidate:
    """Parse the exact bounded shape emitted by the model-facing proposal command.

    Consent, provenance, namespace and source digests are intentionally absent.
    The runtime hook derives those from the frozen run and durable consent record.
    """

    expected = {"kind", "key", "value", "confidence", "ttl_days"}
    if set(arguments) != expected:
        raise InvalidValue("memory proposal fields do not match the bounded schema")
    kind = arguments["kind"]
    key = arguments["key"]
    value = arguments["value"]
    confidence = arguments["confidence"]
    ttl_days = arguments["ttl_days"]
    allowed = _ALLOWED_KEYS.get(kind) if isinstance(kind, str) else None
    if allowed is None or key not in allowed:
        raise InvalidValue("memory proposal kind/key is not an allowed soft preference")
    if not isinstance(value, str):
        raise InvalidValue("memory proposal value must be text")
    value = " ".join(_required(value, "value", maximum=200).split())
    if isinstance(confidence, bool) or not isinstance(confidence, int | float):
        raise InvalidValue("memory proposal confidence must be numeric")
    if not 0 <= float(confidence) <= 1:
        raise InvalidValue("memory proposal confidence must be between zero and one")
    if isinstance(ttl_days, bool) or not isinstance(ttl_days, int) or not 1 <= ttl_days <= 365:
        raise InvalidValue("memory proposal ttl_days must be between 1 and 365")
    refs = tuple(evidence_refs)
    if (
        not refs
        or len(refs) > 64
        or len(refs) != len(set(refs))
        or any(not isinstance(ref, str) or not _REF.fullmatch(ref) for ref in refs)
    ):
        raise InvalidValue("memory proposal requires bounded opaque evidence refs")
    return MemoryProposalCandidate(
        kind=kind,  # type: ignore[arg-type]
        key=key,
        value=value,
        confidence=float(confidence),
        ttl_days=ttl_days,
        evidence_refs=refs,
    )
