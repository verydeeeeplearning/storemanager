"""Bounded, tenant-isolated runtime-canary reconciliation for `/tick`."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

_log = logging.getLogger(__name__)


def reconcile_runtime_canaries(
    tenant_ids: Sequence[str],
    reconciler: Any,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Reconcile each tenant independently and return explicit outcomes/errors."""

    outcomes: list[dict[str, Any]] = []
    errors: list[str] = []
    for tenant_id in tenant_ids:
        try:
            results = reconciler.reconcile_tenant(tenant_id)
        except Exception as exc:  # noqa: BLE001 -- one tenant must not starve the rest
            _log.warning(
                "runtime canary reconciliation failed for tenant %s: %s",
                tenant_id,
                type(exc).__name__,
            )
            errors.append(tenant_id)
            continue
        for result in results:
            value = asdict(result)
            if value.get("tenant_id") != tenant_id:
                raise RuntimeError("canary reconciler returned a cross-tenant result")
            outcomes.append(value)
    return outcomes, errors
