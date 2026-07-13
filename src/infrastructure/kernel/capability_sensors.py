"""Tenant-scoped factual sensors for the active capability runtime.

Sensors report facts only.  Tool choice and authority belong to the model's
typed decision and the server ToolSpec registry respectively.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Literal

from src.domain.interfaces.ports import (
    ContextFact,
    Observation,
    RuntimeIdentity,
    SensorPort,
    StateRepository,
    TenantScope,
)

_LIMIT = 20
_FORBIDDEN_SIGNALS = frozenset({"tool_name", "category", "tier", "risk", "action"})


def _store_filter(identity: RuntimeIdentity) -> dict[str, str]:
    return {"store_id": identity.store_id} if identity.store_id else {}


def _trust(
    value: Any, *, blocked: bool = False
) -> Literal["trusted", "reviewed", "untrusted", "blocked"]:
    if blocked:
        return "blocked"
    if str(value or "") in {"official", "curated", "trusted"}:
        return "trusted"
    return "reviewed"


def _sorted(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(rows, key=lambda row: str(row.get("id") or row.get("external_id") or ""))[
        :_LIMIT
    ]


def _grant_facts(rows: list[dict[str, Any]]) -> tuple[ContextFact, ...]:
    facts: list[ContextFact] = []
    for row in _sorted(rows):
        ref = str(row.get("external_id") or row.get("id") or "unknown")
        policy = str(row.get("injection_policy") or "quarantine")
        facts.append(
            ContextFact(
                fact_ref=f"grant:{ref}",
                text=(
                    f"지원사업 공고={str(row.get('title') or '')[:300]}; "
                    f"접수마감={row.get('apply_end') or '미상'}; "
                    f"confidence={row.get('confidence') or 0}"
                ),
                citation_ref=str(row.get("source_url") or f"grant:{ref}"),
                data_class="public",
                trust_level=_trust(
                    row.get("trust_level"), blocked=policy in {"block", "quarantine"}
                ),
            )
        )
    return tuple(facts)


def _manual_facts(rows: list[dict[str, Any]]) -> tuple[ContextFact, ...]:
    return tuple(
        ContextFact(
            fact_ref=f"manual-check:{row.get('id')}",
            text=(
                f"매뉴얼={row.get('manual_id') or '미상'}; "
                f"상태={row.get('status') or '미상'}; 촬영시각={row.get('captured_at') or '미상'}"
            ),
            citation_ref=f"state:manual_checks:{row.get('id')}",
            data_class="internal",
            trust_level="reviewed",
        )
        for row in _sorted(rows)
    )


def _shift_facts(rows: list[dict[str, Any]]) -> tuple[ContextFact, ...]:
    return tuple(
        ContextFact(
            fact_ref=f"shift:{row.get('id')}",
            text=(
                f"근무계획 상태={row.get('status') or '미상'}; "
                f"시작={row.get('start_at') or '미상'}; 종료={row.get('end_at') or '미상'}"
            ),
            citation_ref=f"state:shifts:{row.get('id')}",
            data_class="internal",
            trust_level="reviewed",
        )
        for row in _sorted(rows)
    )


def _attendance_facts(rows: list[dict[str, Any]]) -> tuple[ContextFact, ...]:
    return tuple(
        ContextFact(
            fact_ref=f"attendance:{row.get('id')}",
            text=(
                f"근무일={row.get('work_date') or '미상'}; 상태={row.get('status') or '미상'}; "
                f"지각분={row.get('late_minutes') or 0}; 조퇴분={row.get('early_minutes') or 0}; "
                f"근무시간={row.get('worked_hours') or 0}"
            ),
            citation_ref=f"state:attendance_records:{row.get('id')}",
            data_class="internal",
            trust_level="reviewed",
        )
        for row in _sorted(rows)
    )


def _labor_facts(rows: list[dict[str, Any]]) -> tuple[ContextFact, ...]:
    """Project payroll calculation rows without exposing employee identifiers."""

    return tuple(
        ContextFact(
            fact_ref=f"labor-calc:{row.get('id')}",
            text=(
                f"calculation_id={row.get('id')}; "
                f"allowances_recorded={bool(row.get('allowances'))}; "
                f"insurance_recorded={bool(row.get('insurance'))}"
            ),
            citation_ref=f"state:labor_calcs:{row.get('id')}",
            # Only opaque calculation identity and presence flags leave the sensor.
            # Raw wage/allowance/insurance amounts remain in tenant-scoped storage.
            data_class="internal",
            trust_level="reviewed",
            contains_pii=False,
        )
        for row in _sorted(rows)
    )


FactProjector = Callable[[list[dict[str, Any]]], tuple[ContextFact, ...]]
_SPECS: Mapping[
    str,
    tuple[str, Callable[[RuntimeIdentity], dict[str, str]], FactProjector],
] = {
    "mon03": ("grants_catalog", lambda _identity: {}, _grant_facts),
    "exe01": ("manual_checks", _store_filter, _manual_facts),
    "peo01": ("shifts", _store_filter, _shift_facts),
    "peo02": ("attendance_records", _store_filter, _attendance_facts),
    "lab01": ("labor_calcs", _store_filter, _labor_facts),
}


class _RepositorySensor:
    def __init__(self, capability: str, repo: StateRepository | None) -> None:
        self._capability = capability
        self._repo = repo

    def observe(self, identity: RuntimeIdentity, scope: TenantScope) -> Observation:
        if identity.tenant_id != getattr(scope, "tenant_id", None):
            raise PermissionError("sensor identity tenant must match scope")
        table, filters, project = _SPECS[self._capability]
        rows = self._repo.query(table, filters(identity), scope) if self._repo else []
        signals = {"source": f"state:{table}", "row_count": str(len(rows))}
        assert not _FORBIDDEN_SIGNALS.intersection(signals)
        return Observation(
            capability=self._capability,
            summary_ref=f"sensor:{self._capability}:{identity.run_id}",
            signals=signals,
            facts=project(rows),
        )


class CapabilitySensorRegistry:
    """Resolve factual sensors; inject ``StateRepository`` in production composition."""

    def __init__(
        self,
        repo: StateRepository | None = None,
        sensors: Mapping[str, SensorPort] | None = None,
    ) -> None:
        self._sensors: dict[str, SensorPort] = (
            dict(sensors)
            if sensors is not None
            else {cap: _RepositorySensor(cap, repo) for cap in _SPECS}
        )

    def resolve(self, capability: str) -> SensorPort | None:
        return self._sensors.get(capability)
