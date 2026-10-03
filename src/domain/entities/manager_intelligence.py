"""Bounded interpretation/planning data. Candidates confer no work or effect authority."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
from typing import Any, Literal, get_args

from src.domain.entities.manager_intent import ManagerIntentKind
from src.domain.entities.manager_next_action import ManagerActionBasis, NextActionKind
from src.domain.entities.manager_responsibility import ManagerWorkScope, _aware, _integer, _uuid
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.errors import InvalidValue

ManagerWorkload = Literal["staffing", "margin", "grants", "unsupported"]
ManagerReasonCode = Literal[
    "need_evidence",
    "missing_input",
    "await_event",
    "review_needed",
    "evidence_complete",
    "unsupported",
    "conflict",
    "human_decision",
    "recheck_due",
]
ManagerConfidenceBasis = Literal["observed", "partial", "missing"]
ManagerMissingInput = Literal[
    "input:cost_coverage",
    "input:sales_coverage",
    "input:staff_response",
    "input:date",
    "input:target",
    "input:grant_source",
    "input:human_decision",
]
ManagerWaitCondition = Literal["new_evidence", "human_reply"]


@dataclass(frozen=True, slots=True)
class ManagerTargetOption:
    token: str
    reference: str
    label: str = ""

    def __post_init__(self) -> None:
        if not re.fullmatch(r"target:[0-9]{1,2}", self.token):
            raise InvalidValue("target needs a bounded server token")
        kind, _, identity = self.reference.partition(":")
        if kind not in {"store", "menu", "staff", "case"}:
            raise InvalidValue("manager target kind is unavailable")
        _uuid(identity, "target reference")
        if not isinstance(self.label, str) or (
            self.label
            and (len(self.label.encode()) > 200 or normalize_summary_body(self.label) != self.label)
        ):
            raise InvalidValue("target label must be a bounded sanitized business name")


@dataclass(frozen=True, slots=True)
class ManagerToolOption:
    name: str
    kind: Literal["read", "compute"]

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", self.name) or self.kind not in {
            "read",
            "compute",
        }:
            raise InvalidValue("planning requires an explicit pure tool option")


def _refs(values: tuple[str, ...]) -> None:
    if not isinstance(values, tuple) or len(values) > 100 or len(set(values)) != len(values):
        raise InvalidValue("planning references must be bounded and unique")
    if any(not re.fullmatch(r"[a-z][a-z0-9_.-]*:[A-Za-z0-9_.:/-]{1,200}", v) for v in values):
        raise InvalidValue("planning references must be opaque identifiers")


@dataclass(frozen=True, slots=True)
class ManagerIntelligenceInput:
    scope: ManagerWorkScope
    conversation_id: str
    message_id: str
    owner_actor_id: str
    claim_generation: int
    text: str
    targets: tuple[ManagerTargetOption, ...]
    basis: tuple[ManagerActionBasis, ...]
    facts: tuple[tuple[str, str], ...]
    tools: tuple[ManagerToolOption, ...]
    expected_result_refs: tuple[str, ...]
    now: datetime
    expires_at: datetime
    pii_categories: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if any(
            not isinstance(getattr(self, name), tuple)
            for name in (
                "targets",
                "basis",
                "facts",
                "tools",
                "expected_result_refs",
                "pii_categories",
            )
        ):
            raise InvalidValue("intelligence input requires immutable tuples")
        if any(not isinstance(pair, tuple) or len(pair) != 2 for pair in self.facts):
            raise InvalidValue("model facts require immutable reference/text pairs")
        for field in ("conversation_id", "message_id", "owner_actor_id"):
            _uuid(getattr(self, field), field)
        if not isinstance(self.scope, ManagerWorkScope):
            raise InvalidValue("intelligence input requires a verified scope")
        _integer(self.claim_generation, "claim generation")
        _aware(self.now, "input time")
        _aware(self.expires_at, "input expiry")
        if self.claim_generation < 1 or self.expires_at <= self.now:
            raise InvalidValue("intelligence input requires a live generation and retention")
        if (
            not isinstance(self.text, str)
            or not self.text.strip()
            or len(self.text.encode()) > 16384
        ):
            raise InvalidValue("message model input exceeds bounded size")
        if len(self.targets) > 100 or any(
            not isinstance(t, ManagerTargetOption) for t in self.targets
        ):
            raise InvalidValue("intelligence targets must be bounded typed options")
        if len({t.token for t in self.targets}) != len(self.targets):
            raise InvalidValue("target tokens must be unique")
        if not 0 < len(self.basis) <= 100 or any(
            not isinstance(b, ManagerActionBasis) for b in self.basis
        ):
            raise InvalidValue("intelligence requires a bounded actual source basis")
        _refs(tuple(b.evidence_ref for b in self.basis))
        if len(self.facts) > 100 or any(
            ref not in {b.evidence_ref for b in self.basis} or normalize_summary_body(text) != text
            for ref, text in self.facts
        ):
            raise InvalidValue("model facts must bind normalized source evidence")
        _refs(tuple(ref for ref, _ in self.facts))
        if len(self.tools) > 20 or any(not isinstance(t, ManagerToolOption) for t in self.tools):
            raise InvalidValue("planning tools must be explicit typed options")
        if len({t.name for t in self.tools}) != len(self.tools):
            raise InvalidValue("planning tool options must be unique")
        _refs(self.expected_result_refs)
        if not self.expected_result_refs:
            raise InvalidValue("planning requires a canonical expected result")
        _refs(tuple(f"pii:{p}" for p in self.pii_categories))
        if len(self.model_payload().encode()) > 32768:
            raise InvalidValue("intelligence model context exceeds bounded size")

    def model_payload(self) -> str:
        """Only task data/options; owner and private storage refs never enter the prompt."""
        return json.dumps(
            {
                "request": self.text,
                "target_options": [{"option_ref": t.token, "label": t.label} for t in self.targets],
                "facts": [{"ref": r, "text": t} for r, t in self.facts],
                "tools": [{"tool": t.name, "kind": t.kind} for t in self.tools],
                "expected_results": self.expected_result_refs,
                "as_of": self.now.isoformat(),
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

    @property
    def digest(self) -> str:
        """Bind all input/provenance, including undisclosed canonical target mappings."""
        return sha256(
            json.dumps(
                {
                    "payload": self.model_payload(),
                    "scope": [self.scope.tenant_id, self.scope.store_id],
                    "owner": self.owner_actor_id,
                    "source": [self.conversation_id, self.message_id, self.claim_generation],
                    "targets": [(t.token, t.reference) for t in self.targets],
                    "basis": [
                        (
                            b.evidence_ref,
                            b.version,
                            b.observed_at.isoformat(),
                            b.stale_after.isoformat(),
                        )
                        for b in self.basis
                    ],
                    "expires": self.expires_at.isoformat(),
                    "pii": self.pii_categories,
                },
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode()
        ).hexdigest()


@dataclass(frozen=True, slots=True)
class ManagerInterpretationItem:
    kind: ManagerIntentKind
    workload: ManagerWorkload
    work_summary: str
    target_refs: tuple[str, ...]
    ambiguity_codes: tuple[str, ...]
    due_at: datetime | None
    business_date: date | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ManagerIntentKind) or self.workload not in get_args(
            ManagerWorkload
        ):
            raise InvalidValue("interpretation requires typed kind and workload")
        if normalize_summary_body(self.work_summary) != self.work_summary:
            raise InvalidValue("interpretation summary must be normalized")
        _refs(self.target_refs)
        for ref in self.target_refs:
            ManagerTargetOption("target:0", ref)
        if (
            not isinstance(self.ambiguity_codes, tuple)
            or len(self.ambiguity_codes) > 20
            or any(
                not re.fullmatch(r"[a-z][a-z0-9_.]{0,63}", code) for code in self.ambiguity_codes
            )
        ):
            raise InvalidValue("interpretation ambiguity must use bounded codes")
        if len(set(self.ambiguity_codes)) != len(self.ambiguity_codes):
            raise InvalidValue("interpretation ambiguity codes must be unique")
        if self.due_at is not None:
            _aware(self.due_at, "interpretation due")
        if self.business_date is not None and type(self.business_date) is not date:
            raise InvalidValue("business date must be a canonical calendar date, not a deadline")


@dataclass(frozen=True, slots=True)
class ManagerNextActionCandidate:
    action_kind: NextActionKind
    basis_refs: tuple[str, ...]
    tool_name: str | None
    arguments: dict[str, Any]
    expected_result_ref: str
    reason_code: ManagerReasonCode
    confidence_basis: ManagerConfidenceBasis
    missing_inputs: tuple[ManagerMissingInput, ...]
    wait_condition: ManagerWaitCondition | None
    next_check_at: datetime | None

    def __post_init__(self) -> None:
        if not isinstance(self.action_kind, NextActionKind):
            raise InvalidValue("planning candidate requires a typed action")
        _refs(self.basis_refs)
        _refs((self.expected_result_ref,))
        _refs(self.missing_inputs)
        if (
            not self.basis_refs
            or self.reason_code not in get_args(ManagerReasonCode)
            or self.confidence_basis not in get_args(ManagerConfidenceBasis)
        ):
            raise InvalidValue("planning candidate requires bounded reason and basis")
        if any(m not in get_args(ManagerMissingInput) for m in self.missing_inputs):
            raise InvalidValue("planning missing input is unavailable")
        if not isinstance(self.arguments, dict):
            raise InvalidValue("planning arguments must be structured")
        try:
            encoded = json.dumps(
                self.arguments, sort_keys=True, separators=(",", ":"), allow_nan=False
            )
        except (TypeError, ValueError, RecursionError):
            raise InvalidValue("planning arguments must be bounded finite JSON") from None
        if len(encoded.encode()) > 16384:
            raise InvalidValue("planning arguments exceed bounded size")
        if self.action_kind in {NextActionKind.READ, NextActionKind.COMPUTE}:
            if not isinstance(self.tool_name, str) or not re.fullmatch(
                r"[a-z][a-z0-9_]{0,63}", self.tool_name
            ):
                raise InvalidValue("tool candidate requires a bounded tool name")
        elif self.tool_name is not None or self.arguments:
            raise InvalidValue("non-tool candidate cannot carry tool effects")
        if self.action_kind is NextActionKind.REQUEST_MISSING_INPUT and not self.missing_inputs:
            raise InvalidValue("missing-input candidate requires missing inputs")
        if (self.action_kind is NextActionKind.WAIT) != (self.wait_condition is not None) or (
            self.wait_condition is not None
            and self.wait_condition not in get_args(ManagerWaitCondition)
        ):
            raise InvalidValue("wait candidate requires an explicit bounded condition")
        if self.action_kind is NextActionKind.RECHECK:
            if self.next_check_at is None:
                raise InvalidValue("recheck candidate requires a time")
            _aware(self.next_check_at, "recheck candidate")
        elif self.next_check_at is not None:
            raise InvalidValue("only recheck may carry a next-check candidate")
