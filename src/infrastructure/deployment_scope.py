"""Explicit, time-bounded Cloud component trial; full production stays the default."""

from __future__ import annotations

import os
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Literal

DeploymentScope = Literal["full", "nonlabor-cloud-trial"]
TRIAL_SCOPE: Literal["nonlabor-cloud-trial"] = "nonlabor-cloud-trial"
_FORBIDDEN_FLAGS = (
    "F03_SCHEDULE_CYCLES",
    "F03_VACANCY_COORDINATION",
    "F04_ATTENDANCE_CORRECTIONS",
    "F04_PAYROLL_CLOSE_READ",
    "AGENT_MANAGER_CONVERSATION",
    "AGENT_REMOTE_STORE",
    "AGENT_REMOTE_EXECUTION",
    "AGENT_REMOTE_PORTS",
    "AGENT_REMOTE_DISPATCH",
    "MANAGER_AGENT_ENABLED",
)


def trial_deadline(env: Mapping[str, str]) -> datetime:
    try:
        deadline = datetime.fromisoformat(env.get("STOREOS_TRIAL_EXPIRES_AT", ""))
        remaining = deadline - datetime.now(UTC)
    except (TypeError, ValueError):
        raise RuntimeError("nonlabor Cloud trial requires an aware deadline") from None
    if not timedelta() < remaining <= timedelta(hours=2):
        raise RuntimeError("nonlabor Cloud trial deadline must be within two hours")
    return deadline


def deployment_scope(env: Mapping[str, str] | None = None) -> DeploymentScope:
    values = os.environ if env is None else env
    scope = values.get("STOREOS_DEPLOYMENT_SCOPE", "full")
    if scope == "full":
        return "full"
    if scope != TRIAL_SCOPE:
        raise RuntimeError("unknown STOREOS_DEPLOYMENT_SCOPE")
    trial_deadline(values)
    if any(
        values.get(flag, "").strip().lower() not in {"", "0", "false", "off"}
        for flag in _FORBIDDEN_FLAGS
    ):
        raise RuntimeError("nonlabor Cloud trial forbids labor and Agent business execution")
    return TRIAL_SCOPE
