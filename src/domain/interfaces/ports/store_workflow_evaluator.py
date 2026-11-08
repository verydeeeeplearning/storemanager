"""Standard checks evaluate a definition on synthetic data without storing anything."""

from __future__ import annotations

from datetime import date
from typing import Any, Protocol


class StoreWorkflowEvaluatorPort(Protocol):
    def evaluate(
        self,
        definition: dict[str, Any],
        *,
        synthetic_inputs: dict[str, Any],
        business_date: date,
    ) -> dict[str, Any]: ...
