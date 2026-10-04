"""PLAN68 K08-A: 접수된 업무를 새 사실로 다시 판단할 때 모델에 주는 입력과 행동 서명.

재판단에는 자체 메시지가 없다. 따라서 입력은 업무, 업무 version, 재판단을 예약한 원장 약속에
묶인다. 또한 직전 행동을 함께 주어, 사실이 바뀌었을 때 모델이 다른 행동을 고를 수 있게 한다.
사실(facts)은 업무의 실제 판단 근거(basis)에만 묶인다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256

from src.domain.entities.manager_intelligence import ManagerToolOption, _refs
from src.domain.entities.manager_next_action import ManagerActionBasis, NextActionKind
from src.domain.entities.manager_responsibility import ManagerWorkScope, _aware, _integer, _uuid
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.errors import InvalidValue
from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES


@dataclass(frozen=True, slots=True)
class ActionSignature:
    """반복 판정에 쓰는 행동의 모양. 설명 문구가 달라도 행동이 같으면 같은 서명이다."""

    action_kind: NextActionKind
    tool_name: str | None
    wait_condition: str | None
    missing_inputs: tuple[str, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.action_kind, NextActionKind):
            raise InvalidValue("action_kind must use NextActionKind")
        if not isinstance(self.missing_inputs, tuple):
            raise InvalidValue("missing_inputs must be a tuple")

    def model_view(self) -> dict[str, object]:
        return {
            "action_kind": self.action_kind.value,
            "tool_name": self.tool_name,
            "wait_condition": self.wait_condition,
            "missing_inputs": list(self.missing_inputs),
        }


@dataclass(frozen=True, slots=True)
class ManagerReassessmentInput:
    scope: ManagerWorkScope
    case_id: str
    case_version: int
    commitment_id: str
    owner_actor_id: str
    feature_id: str
    summary: str
    previous_action: ActionSignature | None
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
            for name in ("basis", "facts", "tools", "expected_result_refs", "pii_categories")
        ):
            raise InvalidValue("reassessment input requires immutable tuples")
        if not isinstance(self.scope, ManagerWorkScope):
            raise InvalidValue("reassessment input requires a verified scope")
        for field in ("case_id", "commitment_id", "owner_actor_id"):
            _uuid(getattr(self, field), field)
        _integer(self.case_version, "case version")
        _aware(self.now, "input time")
        _aware(self.expires_at, "input expiry")
        if self.expires_at <= self.now:
            raise InvalidValue("reassessment input requires a live retention")
        if self.feature_id not in MANAGER_WORKLOAD_ROUTES:
            raise InvalidValue("reassessment requires a supported workload")
        if (
            not isinstance(self.summary, str)
            or not self.summary.strip()
            or len(self.summary.encode()) > 2000
            or normalize_summary_body(self.summary) != self.summary
        ):
            raise InvalidValue("reassessment summary must be a bounded normalized text")
        if self.previous_action is not None and not isinstance(
            self.previous_action, ActionSignature
        ):
            raise InvalidValue("previous action must be a typed signature")
        if not 0 < len(self.basis) <= 100 or any(
            not isinstance(b, ManagerActionBasis) for b in self.basis
        ):
            raise InvalidValue("reassessment requires a bounded actual source basis")
        refs = tuple(b.evidence_ref for b in self.basis)
        _refs(refs)
        if f"manager-case:{self.case_id}" not in refs:
            raise InvalidValue("reassessment basis must include its case")
        if len(self.facts) > 100 or any(
            not isinstance(pair, tuple)
            or len(pair) != 2
            or pair[0] not in refs
            or normalize_summary_body(pair[1]) != pair[1]
            for pair in self.facts
        ):
            raise InvalidValue("model facts must bind normalized case evidence")
        if len(self.tools) > 20 or any(not isinstance(t, ManagerToolOption) for t in self.tools):
            raise InvalidValue("reassessment tools must be explicit typed options")
        if len({t.name for t in self.tools}) != len(self.tools):
            raise InvalidValue("reassessment tool options must be unique")
        _refs(self.expected_result_refs)
        if not self.expected_result_refs:
            raise InvalidValue("reassessment requires a canonical expected result")
        _refs(tuple(f"pii:{p}" for p in self.pii_categories))
        if len(self.model_payload().encode()) > 32768:
            raise InvalidValue("reassessment model context exceeds bounded size")

    def model_payload(self) -> str:
        """작업 자료와 선택지만 담는다. 소유자, 업무, 약속 식별자는 프롬프트에 넣지 않는다."""
        return json.dumps(
            {
                "request": self.summary,
                "previous_action": self.previous_action.model_view()
                if self.previous_action
                else None,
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
        """입력 전체와 출처(업무, version, 약속, 근거)를 묶는다."""
        return sha256(
            json.dumps(
                {
                    "payload": self.model_payload(),
                    "scope": [self.scope.tenant_id, self.scope.store_id],
                    "owner": self.owner_actor_id,
                    "source": [self.case_id, self.case_version, self.commitment_id],
                    "feature": self.feature_id,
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
