"""Self-host Langfuse OTLP delivery probe (PLAN_66 OBS-03/04).

The application exporter can only prove that a span was queued for export.  A
candidate release needs a bounded, synthetic probe that distinguishes three
different facts:

* ``accepted``: the OTLP endpoint accepted the HTTP request;
* ``received``: the Langfuse query API can see the synthetic trace; and
* ``query_verified``: the trace has the expected name, required span, and
  stored synthetic tenant hash/smoke reference.

The probe deliberately uses an injected HTTP client so unit tests never need a
Langfuse instance or credentials.  Its evidence is a redacted, allow-listed
record; secrets, raw tenant references, and OTLP payloads never enter the
record or exception messages.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol
from urllib.parse import urlencode, urlsplit, urlunsplit

import httpx

from src.infrastructure.observability.trace_destination import validated_otlp_endpoint

_TRACE_NAME = "storeos.obs.synthetic.v1"
_SPAN_NAME = "storeos.obs.synthetic.required"
_EVIDENCE_SCHEMA = 1
_MAX_QUERY_ITEMS = 100
_QueryItem = tuple[str | None, str | None, tuple[str, ...], Mapping[str, Any] | None]


class DeliveryState(StrEnum):
    """The only states a rollout may report for a synthetic trace."""

    NOT_ATTEMPTED = "not_attempted"
    ACCEPTED = "accepted"
    RECEIVED = "received"
    QUERY_VERIFIED = "query_verified"
    FAILED = "failed"


class DeliveryTransport(Protocol):
    """Small HTTP boundary, replaceable by an in-memory fake in tests."""

    def post_json(
        self, url: str, *, headers: Mapping[str, str], payload: Mapping[str, Any], timeout_s: float
    ) -> TransportResponse: ...

    def get_json(
        self, url: str, *, headers: Mapping[str, str], timeout_s: float
    ) -> TransportResponse: ...


@dataclass(frozen=True)
class TransportResponse:
    """Redacted response boundary; only status and decoded JSON cross the adapter."""

    status_code: int
    body: Mapping[str, Any] | None = None


class HttpxDeliveryTransport:
    """Production HTTP boundary used by the standalone smoke script."""

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(follow_redirects=False)

    def post_json(
        self, url: str, *, headers: Mapping[str, str], payload: Mapping[str, Any], timeout_s: float
    ) -> TransportResponse:
        try:
            response = self._client.post(
                url, headers=dict(headers), json=payload, timeout=timeout_s
            )
        except Exception as exc:  # noqa: BLE001 - caller receives a safe failure code
            raise DeliveryTransportError(type(exc).__name__) from exc
        return _response(response)

    def get_json(
        self, url: str, *, headers: Mapping[str, str], timeout_s: float
    ) -> TransportResponse:
        try:
            response = self._client.get(url, headers=dict(headers), timeout=timeout_s)
        except Exception as exc:  # noqa: BLE001 - caller receives a safe failure code
            raise DeliveryTransportError(type(exc).__name__) from exc
        return _response(response)


class DeliveryTransportError(RuntimeError):
    """A transport failure with the exception type only, never its message/body."""


def _response(response: httpx.Response) -> TransportResponse:
    try:
        value = response.json()
    except (ValueError, json.JSONDecodeError):
        value = None
    body = value if isinstance(value, Mapping) else None
    return TransportResponse(status_code=response.status_code, body=body)


@dataclass(frozen=True)
class SyntheticTrace:
    """A trace containing no tenant or customer data."""

    trace_id: str
    span_id: str
    required_span_id: str
    start_time_unix_nano: int
    trace_name: str = _TRACE_NAME
    required_span_name: str = _SPAN_NAME
    tenant_ref_hash: str = ""
    smoke_ref: str = ""

    @classmethod
    def create(
        cls,
        tenant_ref: str,
        *,
        trace_name: str = _TRACE_NAME,
        required_span_name: str = _SPAN_NAME,
    ) -> SyntheticTrace:
        cleaned = tenant_ref.strip()
        if not cleaned:
            raise ValueError("tenant_ref is required")
        trace_id = uuid.uuid4().hex
        span_id = uuid.uuid4().hex[:16]
        required_span_id = uuid.uuid4().hex[:16]
        start_time_unix_nano = time.time_ns()
        smoke_ref = uuid.uuid4().hex
        return cls(
            trace_id=trace_id,
            span_id=span_id,
            required_span_id=required_span_id,
            start_time_unix_nano=start_time_unix_nano,
            trace_name=_safe_name(trace_name, "trace_name"),
            required_span_name=_safe_name(required_span_name, "required_span_name"),
            tenant_ref_hash=_sha256_ref(cleaned),
            smoke_ref=smoke_ref,
        )

    @property
    def trace_ref(self) -> str:
        """A non-secret correlation key that can be printed in evidence."""

        return f"trace:{self.trace_id}"

    def payload(self) -> dict[str, Any]:
        """Build the OTLP/HTTP JSON payload for a synthetic span."""

        now = str(self.start_time_unix_nano)
        return {
            "resourceSpans": [
                {
                    "resource": {
                        "attributes": [
                            {"key": "service.name", "value": {"stringValue": "store-os-smoke"}},
                            {
                                "key": "storeos.smoke_ref",
                                "value": {"stringValue": self.smoke_ref},
                            },
                            {
                                "key": "storeos.tenant_ref_hash",
                                "value": {"stringValue": self.tenant_ref_hash},
                            },
                        ]
                    },
                    "scopeSpans": [
                        {
                            "scope": {"name": "store-os-observability-smoke", "version": "1"},
                            "spans": [
                                {
                                    "traceId": self.trace_id,
                                    "spanId": self.span_id,
                                    "name": self.trace_name,
                                    "kind": internal_span_kind(),
                                    "startTimeUnixNano": now,
                                    "endTimeUnixNano": now,
                                    "attributes": [
                                        {
                                            "key": "storeos.trace_name",
                                            "value": {"stringValue": self.trace_name},
                                        },
                                        {
                                            "key": "storeos.smoke_ref",
                                            "value": {"stringValue": self.smoke_ref},
                                        },
                                    ],
                                },
                                {
                                    "traceId": self.trace_id,
                                    "spanId": self.required_span_id,
                                    "parentSpanId": self.span_id,
                                    "name": self.required_span_name,
                                    "kind": internal_span_kind(),
                                    "startTimeUnixNano": now,
                                    "endTimeUnixNano": now,
                                    "attributes": [
                                        {
                                            "key": "storeos.smoke_ref",
                                            "value": {"stringValue": self.smoke_ref},
                                        }
                                    ],
                                },
                            ],
                        }
                    ],
                }
            ]
        }


def internal_span_kind() -> int:
    """OTLP SpanKind.INTERNAL without importing a second telemetry abstraction."""

    return 1


@dataclass(frozen=True)
class DeliveryEvidence:
    """Result of one bounded probe, with an allow-listed redacted projection."""

    state: DeliveryState
    trace: SyntheticTrace
    accepted: bool = False
    received: bool = False
    query_verified: bool = False
    failure_code: str | None = None
    ingest_http_status: int | None = None
    query_http_status: int | None = None
    query_attempts: int = 0
    observed_trace_names: tuple[str, ...] = ()
    observed_span_names: tuple[str, ...] = ()
    elapsed_ms: int | None = None

    @property
    def success(self) -> bool:
        """Only a fully queried trace is a success."""

        return self.state is DeliveryState.QUERY_VERIFIED and self.query_verified

    def redacted(self, *, endpoint: str) -> dict[str, Any]:
        """Serialize a stable evidence schema without secrets or raw tenant data."""

        host = (urlsplit(endpoint).hostname or "").lower()
        return {
            "schema_version": _EVIDENCE_SCHEMA,
            "kind": "langfuse_delivery_evidence",
            "state": self.state.value,
            "success": self.success,
            "accepted": self.accepted,
            "received": self.received,
            "query_verified": self.query_verified,
            "failure_code": self.failure_code,
            "endpoint_host": host,
            "trace_ref": _sha256_ref(self.trace.trace_ref),
            "tenant_ref_hash": self.trace.tenant_ref_hash,
            "trace_name": self.trace.trace_name,
            "required_span_name": self.trace.required_span_name,
            "observed_trace_names": list(self.observed_trace_names),
            "observed_span_names": list(self.observed_span_names),
            "ingest_http_status": self.ingest_http_status,
            "query_http_status": self.query_http_status,
            "query_attempts": self.query_attempts,
            "elapsed_ms": self.elapsed_ms,
        }


@dataclass(frozen=True)
class LangfuseDeliveryProbe:
    """Bounded synthetic OTLP probe for a self-host Langfuse project."""

    otlp_endpoint: str
    query_endpoint: str
    public_key: str
    secret_key: str
    transport: DeliveryTransport = field(default_factory=HttpxDeliveryTransport)
    validation_env: Mapping[str, str] | None = None
    timeout_s: float = 5.0
    index_wait_s: float = 15.0
    poll_interval_s: float = 1.0
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic

    def __post_init__(self) -> None:
        if not self.public_key.strip() or not self.secret_key.strip():
            raise ValueError("Langfuse project keys are required")
        if not all(
            math.isfinite(value)
            for value in (self.timeout_s, self.index_wait_s, self.poll_interval_s)
        ):
            raise ValueError("probe timeouts must be finite")
        if self.timeout_s <= 0 or self.index_wait_s < 0 or self.poll_interval_s < 0:
            raise ValueError("probe timeouts must be non-negative and timeout_s must be positive")
        # ``None`` means the process environment.  Production smoke must
        # retain the HTTPS/self-host allowlist guard; tests pass an explicit
        # non-production environment only for their localhost fake.
        validated_otlp_endpoint(self.otlp_endpoint, env=self.validation_env)
        parsed = urlsplit(self.query_endpoint)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("query_endpoint must be an http(s) URL with a host")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("query_endpoint must not carry credentials, query or fragment")
        try:
            otlp = urlsplit(self.otlp_endpoint)
            same_origin = (
                parsed.scheme == otlp.scheme
                and parsed.hostname == otlp.hostname
                and parsed.port == otlp.port
            )
        except ValueError as exc:
            raise ValueError("query_endpoint has an invalid port") from exc
        if not same_origin:
            raise ValueError("query_endpoint origin must match the OTLP endpoint")

    @property
    def _headers(self) -> dict[str, str]:
        token = base64.b64encode(
            f"{self.public_key.strip()}:{self.secret_key.strip()}".encode()
        ).decode("ascii")
        return {"Authorization": f"Basic {token}", "Content-Type": "application/json"}

    def run(self, *, tenant_ref: str) -> DeliveryEvidence:
        started = self.clock()
        trace = SyntheticTrace.create(tenant_ref)
        try:
            ingest = self.transport.post_json(
                self.otlp_endpoint,
                headers=self._headers,
                payload=trace.payload(),
                timeout_s=self.timeout_s,
            )
        except DeliveryTransportError:
            return self._failure(trace, "ingest_transport_error", started)

        if not 200 <= ingest.status_code < 300:
            return self._failure(
                trace,
                "ingest_auth_rejected" if ingest.status_code in {401, 403} else "ingest_rejected",
                started,
                accepted=False,
                ingest_http_status=ingest.status_code,
            )

        deadline = self.clock() + self.index_wait_s
        attempts = 0
        observed_trace_names: tuple[str, ...] = ()
        observed_span_names: tuple[str, ...] = ()
        while True:
            attempts += 1
            try:
                response = self.transport.get_json(
                    _query_url(self.query_endpoint, trace),
                    headers=self._headers,
                    timeout_s=self.timeout_s,
                )
            except DeliveryTransportError:
                return self._failure(
                    trace,
                    "query_transport_error",
                    started,
                    accepted=True,
                    ingest_http_status=ingest.status_code,
                    query_attempts=attempts,
                )

            trace_not_indexed = response.status_code == 404 and urlsplit(
                self.query_endpoint
            ).path.rstrip("/").endswith("/api/public/traces")
            if not 200 <= response.status_code < 300 and not trace_not_indexed:
                return self._failure(
                    trace,
                    "query_auth_rejected" if response.status_code in {401, 403} else "query_failed",
                    started,
                    accepted=True,
                    ingest_http_status=ingest.status_code,
                    query_http_status=response.status_code,
                    query_attempts=attempts,
                )

            query_body = None if trace_not_indexed else response.body
            found, names, spans = _matching_query(query_body, trace)
            observed_trace_names = names
            observed_span_names = spans
            if found:
                return DeliveryEvidence(
                    state=DeliveryState.QUERY_VERIFIED,
                    trace=trace,
                    accepted=True,
                    received=True,
                    query_verified=True,
                    ingest_http_status=ingest.status_code,
                    query_http_status=response.status_code,
                    query_attempts=attempts,
                    observed_trace_names=names,
                    observed_span_names=spans,
                    elapsed_ms=_elapsed_ms(started, self.clock()),
                )

            # The trace may be visible while its required observation is not yet
            # indexed.  Once the trace exists, report RECEIVED only in the
            # intermediate observation; the final bounded result remains failure.
            if _trace_present(query_body, trace.trace_id):
                intermediate_state = DeliveryState.RECEIVED
                failure_code = (
                    "trace_context_mismatch"
                    if trace.trace_name in names and trace.required_span_name in spans
                    else "required_span_missing"
                )
            else:
                intermediate_state = DeliveryState.ACCEPTED
                failure_code = "index_lag"

            if self.clock() >= deadline:
                return DeliveryEvidence(
                    state=DeliveryState.FAILED,
                    trace=trace,
                    accepted=True,
                    received=intermediate_state is DeliveryState.RECEIVED,
                    query_verified=False,
                    failure_code=failure_code,
                    ingest_http_status=ingest.status_code,
                    query_http_status=response.status_code,
                    query_attempts=attempts,
                    observed_trace_names=observed_trace_names,
                    observed_span_names=observed_span_names,
                    elapsed_ms=_elapsed_ms(started, self.clock()),
                )
            if self.poll_interval_s:
                self.sleep(min(self.poll_interval_s, max(0.0, deadline - self.clock())))

    def _failure(
        self,
        trace: SyntheticTrace,
        failure_code: str,
        started: float,
        *,
        accepted: bool = False,
        ingest_http_status: int | None = None,
        query_http_status: int | None = None,
        query_attempts: int = 0,
    ) -> DeliveryEvidence:
        return DeliveryEvidence(
            state=DeliveryState.FAILED,
            trace=trace,
            accepted=accepted,
            failure_code=failure_code,
            ingest_http_status=ingest_http_status,
            query_http_status=query_http_status,
            query_attempts=query_attempts,
            elapsed_ms=_elapsed_ms(started, self.clock()),
        )


def _safe_name(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 128 or any(ord(char) < 0x20 for char in cleaned):
        raise ValueError(f"{field_name} is invalid")
    return cleaned


def _sha256_ref(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def _query_url(endpoint: str, trace: SyntheticTrace) -> str:
    parsed = urlsplit(endpoint)
    if parsed.path.rstrip("/").endswith("/api/public/traces"):
        # v3 trace lists contain observation IDs, not observation objects.
        # Exact trace detail includes the names and avoids list pagination.
        path = f"{parsed.path.rstrip('/')}/{trace.trace_id}"
        return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))
    query: dict[str, str] = {"traceId": trace.trace_id, "limit": str(_MAX_QUERY_ITEMS)}
    if "/api/public/v2/observations" in parsed.path:
        # Langfuse v4's observations API requires an explicit field set and
        # bounded time window. v3 uses the exact trace detail endpoint above.
        query["fields"] = "core,basic,trace_context,metadata"
        query["fromStartTime"] = _iso_from_unix_nano(trace.start_time_unix_nano)
        query["toStartTime"] = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), ""))


def _iso_from_unix_nano(value: int) -> str:
    seconds, nanos = divmod(value, 1_000_000_000)
    moment = datetime.fromtimestamp(seconds, UTC).replace(microsecond=nanos // 1_000)
    return moment.isoformat().replace("+00:00", "Z")


def _elapsed_ms(started: float, ended: float) -> int:
    return max(0, int(round((ended - started) * 1000)))


def _trace_present(body: Mapping[str, Any] | None, trace_id: str) -> bool:
    return any(item_id == trace_id for item_id, _name, _spans, _metadata in _query_items(body))


def _matching_query(
    body: Mapping[str, Any] | None, trace: SyntheticTrace
) -> tuple[bool, tuple[str, ...], tuple[str, ...]]:
    names: list[str] = []
    spans: list[str] = []
    verified_names: set[str] = set()
    verified_spans: set[str] = set()
    for item_id, name, item_spans, metadata in _query_items(body):
        if item_id != trace.trace_id:
            continue
        if name:
            names.append(name)
        spans.extend(item_spans)
        if _trace_context_matches(metadata, trace):
            if name:
                verified_names.add(name)
            verified_spans.update(item_spans)
    # v3 returns one trace object with nested observations; v4's observations
    # API returns one row per observation.  Aggregate by trace ID so both
    # shapes still require the same exact trace name + required span pair.
    verified = trace.trace_name in verified_names and trace.required_span_name in verified_spans
    return verified, tuple(dict.fromkeys(names)), tuple(dict.fromkeys(spans))


def _trace_context_matches(metadata: Mapping[str, Any] | None, trace: SyntheticTrace) -> bool:
    if not isinstance(metadata, Mapping):
        return False
    attributes = metadata.get("resourceAttributes")
    return (
        isinstance(attributes, Mapping)
        and attributes.get("storeos.tenant_ref_hash") == trace.tenant_ref_hash
        and attributes.get("storeos.smoke_ref") == trace.smoke_ref
    )


def _query_items(
    body: Mapping[str, Any] | None,
) -> Sequence[_QueryItem]:
    if not isinstance(body, Mapping):
        return ()
    raw_items = [body] if "id" in body else body.get("data")
    if isinstance(raw_items, Mapping):
        raw_items = raw_items.get("data")
    if not isinstance(raw_items, Sequence) or isinstance(raw_items, (str, bytes, bytearray)):
        return ()

    items: list[_QueryItem] = []
    for raw in raw_items[:_MAX_QUERY_ITEMS]:
        if not isinstance(raw, Mapping):
            continue
        # In flat observations, ``id`` identifies the observation, not its trace.
        item_id = _string(raw.get("traceId")) or _string(raw.get("id"))
        name = _string(raw.get("name")) or _string(raw.get("traceName"))
        raw_observations = raw.get("observations") or raw.get("spans") or ()
        span_names: list[str] = []
        if isinstance(raw_observations, Sequence) and not isinstance(
            raw_observations, (str, bytes, bytearray)
        ):
            for observation in raw_observations[:_MAX_QUERY_ITEMS]:
                if isinstance(observation, Mapping):
                    span_name = _string(observation.get("name"))
                    if span_name:
                        span_names.append(span_name)
        # Langfuse v4 Observations API returns flat rows with ``traceName``
        # and the observation's ``name``.  Preserve the trace-level name while
        # adding the flat observation name to the same aggregate.
        if not raw_observations:
            trace_name = _string(raw.get("traceName"))
            observation_name = _string(raw.get("name"))
            name = trace_name or name
            if observation_name:
                span_names.append(observation_name)
        metadata = raw.get("metadata")
        items.append(
            (
                item_id,
                name,
                tuple(dict.fromkeys(span_names)),
                metadata if isinstance(metadata, Mapping) else None,
            )
        )
    return tuple(items)


def _string(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


__all__ = [
    "DeliveryEvidence",
    "DeliveryState",
    "DeliveryTransport",
    "DeliveryTransportError",
    "HttpxDeliveryTransport",
    "LangfuseDeliveryProbe",
    "SyntheticTrace",
    "TransportResponse",
]
