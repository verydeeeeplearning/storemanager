"""Run the bounded self-host Langfuse synthetic trace probe (PLAN_66 OBS-03/04).

This command is intentionally separate from provider or application smoke.  A
successful HTTP POST proves only endpoint acceptance; the command exits zero
only after the trace query returns the expected trace, required span, and
stored synthetic tenant hash/smoke reference.

Required environment variables are project-local, not Langfuse Cloud inputs:

* ``OTEL_EXPORTER_OTLP_ENDPOINT`` — our self-host ``/api/public/otel/v1/traces``;
* ``LANGFUSE_PUBLIC_KEY`` and ``LANGFUSE_SECRET_KEY`` — the project's own OSS key pair;
* ``LANGFUSE_SMOKE_TENANT_REF`` — a synthetic reference, never a customer identifier.

The printed JSON is the redacted evidence schema.  It never prints keys,
request payloads, or raw tenant references.
"""

from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))

from src.infrastructure.observability.langfuse_delivery import (  # noqa: E402
    HttpxDeliveryTransport,
    LangfuseDeliveryProbe,
)


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"{name} is required")
    return value


def _float_env(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} is invalid") from exc
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be finite and non-negative")
    return value


def _query_endpoint(otlp_endpoint: str) -> str:
    parsed = urlsplit(otlp_endpoint)
    if not parsed.hostname:
        raise ValueError("OTEL_EXPORTER_OTLP_ENDPOINT has no host")
    # Langfuse's public trace API is on the same self-host origin.  The probe
    # itself checks same-origin again before sending any request.
    return urlunsplit((parsed.scheme, parsed.netloc, "/api/public/traces", "", ""))


def _configured_query_endpoint(otlp_endpoint: str) -> str:
    """Use a version-specific read route; the probe enforces same-origin."""

    return os.environ.get("LANGFUSE_QUERY_ENDPOINT", "").strip() or _query_endpoint(otlp_endpoint)


def _failure_evidence(code: str) -> dict[str, object]:
    return {
        "schema_version": 1,
        "kind": "langfuse_delivery_evidence",
        "state": "failed",
        "success": False,
        "accepted": False,
        "received": False,
        "query_verified": False,
        "failure_code": code,
    }


def main() -> int:
    client: httpx.Client | None = None
    try:
        otlp_endpoint = _required("OTEL_EXPORTER_OTLP_ENDPOINT")
        public_key = _required("LANGFUSE_PUBLIC_KEY")
        secret_key = _required("LANGFUSE_SECRET_KEY")
        tenant_ref = _required("LANGFUSE_SMOKE_TENANT_REF")
        client = httpx.Client(follow_redirects=False)
        probe = LangfuseDeliveryProbe(
            otlp_endpoint=otlp_endpoint,
            query_endpoint=_configured_query_endpoint(otlp_endpoint),
            public_key=public_key,
            secret_key=secret_key,
            transport=HttpxDeliveryTransport(client),
            timeout_s=_float_env("LANGFUSE_SMOKE_TIMEOUT_S", 5.0),
            index_wait_s=_float_env("LANGFUSE_SMOKE_INDEX_WAIT_S", 15.0),
            poll_interval_s=_float_env("LANGFUSE_SMOKE_POLL_INTERVAL_S", 1.0),
        )
        evidence = probe.run(tenant_ref=tenant_ref)
        print(
            json.dumps(
                evidence.redacted(endpoint=otlp_endpoint), ensure_ascii=False, sort_keys=True
            )
        )
        return 0 if evidence.success else 1
    except (ValueError, RuntimeError):
        # Keep configuration and destination details out of logs.  The stable
        # code is enough for the release artifact to route the failure.
        print(json.dumps(_failure_evidence("configuration_error"), sort_keys=True))
        return 1
    finally:
        if client is not None:
            client.close()


if __name__ == "__main__":  # pragma: no cover - entrypoint
    raise SystemExit(main())
