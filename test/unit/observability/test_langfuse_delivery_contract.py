"""PLAN_66 OBS-03/04 synthetic self-host Langfuse delivery contract.

All HTTP calls here use ``httpx.MockTransport``.  The suite proves the probe's
state machine and redacted evidence without a Langfuse instance, project key,
GCP, or an LLM credential.
"""

from __future__ import annotations

import base64
import json
from typing import Any

import httpx
import pytest
from src.infrastructure.observability.langfuse_delivery import (
    DeliveryState,
    HttpxDeliveryTransport,
    LangfuseDeliveryProbe,
)

pytestmark = pytest.mark.integration


def _probe(  # type: ignore[no-untyped-def]
    handler,
    *,
    clock=None,
    sleeper=None,
    index_wait_s: float = 1.0,
    query_endpoint: str = "http://localhost:3001/api/public/traces",
):
    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    return LangfuseDeliveryProbe(
        otlp_endpoint="http://localhost:3001/api/public/otel/v1/traces",
        query_endpoint=query_endpoint,
        public_key="pk-fake",
        secret_key="sk-fake",
        validation_env={"APP_ENV": "test"},
        transport=HttpxDeliveryTransport(client),
        index_wait_s=index_wait_s,
        poll_interval_s=0.5,
        sleep=sleeper or (lambda _seconds: None),
        clock=clock or (lambda: 0.0),
    )


def _complete_query(trace_id: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "data": [
            {
                "id": trace_id,
                "name": "storeos.obs.synthetic.v1",
                "metadata": metadata,
                "observations": [{"name": "storeos.obs.synthetic.required"}],
            }
        ]
    }


def _requested_trace_id(request: httpx.Request) -> str:
    return request.url.params.get("traceId") or request.url.path.rsplit("/", 1)[-1]


def _metadata_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "resourceAttributes": {
            item["key"]: item["value"]["stringValue"]
            for item in payload["resourceSpans"][0]["resource"]["attributes"]
        }
    }


@pytest.mark.parametrize("corruption", ["absent", "wrong_tenant", "wrong_smoke"])
def test_query_requires_stored_synthetic_context_not_just_names(corruption: str) -> None:
    metadata: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            metadata.update(_metadata_from_payload(json.loads(request.content)))
            return httpx.Response(200)
        if corruption == "absent":
            metadata.clear()
        elif corruption == "wrong_tenant":
            metadata["resourceAttributes"]["storeos.tenant_ref_hash"] = "sha256:" + "a" * 64
        else:
            metadata["resourceAttributes"]["storeos.smoke_ref"] = "other-smoke"
        return httpx.Response(200, json=_complete_query(_requested_trace_id(request), metadata))

    evidence = _probe(handler, index_wait_s=0).run(tenant_ref="synthetic")
    assert evidence.received and not evidence.success
    assert evidence.failure_code == "trace_context_mismatch"


def test_v3_trace_detail_is_queried_by_exact_id_after_indexing_404() -> None:
    """Actual 3.225.2 list rows have observation IDs; only detail has names."""
    trace_id = ""
    metadata: dict[str, Any] = {}
    queries: list[str] = []
    now = [0.0]

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal trace_id
        if request.method == "POST":
            metadata.update(_metadata_from_payload(json.loads(request.content)))
            trace_id = json.loads(request.content)["resourceSpans"][0]["scopeSpans"][0]["spans"][0][
                "traceId"
            ]
            return httpx.Response(200)
        queries.append(request.url.path)
        if request.url.path == "/api/public/traces":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": trace_id,
                            "name": "storeos.obs.synthetic.v1",
                            "observations": ["root-observation", "child-observation"],
                        }
                    ]
                },
            )
        assert request.url.path == f"/api/public/traces/{trace_id}"
        assert not request.url.query
        if len(queries) == 1:
            return httpx.Response(404, json={"message": "Trace not found"})
        return httpx.Response(200, json=_complete_query(trace_id, metadata)["data"][0])

    def sleep(seconds: float) -> None:
        now[0] += seconds

    evidence = _probe(handler, clock=lambda: now[0], sleeper=sleep).run(tenant_ref="synthetic")
    assert evidence.success
    assert evidence.query_attempts == 2
    assert queries == [f"/api/public/traces/{trace_id}"] * 2


def test_v3_trace_detail_404_is_bounded_index_lag() -> None:
    now = [0.0]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200 if request.method == "POST" else 404, json={})

    def sleep(seconds: float) -> None:
        now[0] += seconds

    evidence = _probe(handler, clock=lambda: now[0], sleeper=sleep).run(tenant_ref="synthetic")
    assert evidence.accepted and not evidence.received and not evidence.success
    assert evidence.failure_code == "index_lag"
    assert evidence.query_http_status == 404
    assert evidence.query_attempts == 3


def test_probe_separates_acceptance_from_indexed_query_and_redacts_evidence() -> None:
    calls: list[str] = []
    request_payload: dict[str, Any] = {}
    authorization: list[str] = []
    posted_trace_id: list[str] = []
    now = [0.0]

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.method)
        if request.method == "POST":
            request_payload.update(json.loads(request.content))
            authorization.append(request.headers["Authorization"])
            posted_trace_id.append(
                request_payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["traceId"]
            )
            return httpx.Response(202, json={"accepted": True})
        trace_id = _requested_trace_id(request)
        assert trace_id == posted_trace_id[0]
        if len([method for method in calls if method == "GET"]) == 1:
            return httpx.Response(200, json={"data": []})
        return httpx.Response(
            200, json=_complete_query(trace_id, _metadata_from_payload(request_payload))
        )

    def sleep(seconds: float) -> None:
        now[0] += seconds

    evidence = _probe(handler, clock=lambda: now[0], sleeper=sleep).run(
        tenant_ref="tenant-internal-raw-value"
    )

    assert evidence.state is DeliveryState.QUERY_VERIFIED
    assert evidence.accepted is True
    assert evidence.received is True
    assert evidence.query_verified is True
    assert evidence.success is True
    assert evidence.query_attempts == 2
    assert calls == ["POST", "GET", "GET"]

    encoded = request_payload["resourceSpans"][0]["resource"]["attributes"]
    spans = request_payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
    serialized = json.dumps(request_payload, ensure_ascii=False)
    assert "tenant-internal-raw-value" not in serialized
    assert any(item["key"] == "storeos.tenant_ref_hash" for item in encoded)
    assert [span["name"] for span in spans] == [
        "storeos.obs.synthetic.v1",
        "storeos.obs.synthetic.required",
    ]
    assert spans[1]["parentSpanId"] == spans[0]["spanId"]

    redacted = evidence.redacted(endpoint="http://localhost:3001/api/public/otel/v1/traces")
    assert redacted["schema_version"] == 1
    assert redacted["kind"] == "langfuse_delivery_evidence"
    assert redacted["success"] is True
    assert "pk-fake" not in json.dumps(redacted)
    assert "sk-fake" not in json.dumps(redacted)
    assert "tenant-internal-raw-value" not in json.dumps(redacted)
    assert len(redacted) == 19

    auth = base64.b64encode(b"pk-fake:sk-fake").decode("ascii")
    # The derived project-key authentication is sent exactly once from the
    # configured key pair; callers cannot accidentally use a stale header.
    assert authorization == [f"Basic {auth}"]


def test_wrong_project_key_is_a_failed_ingest_and_never_a_success() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.method)
        return httpx.Response(401, json={"message": "invalid key"})

    evidence = _probe(handler).run(tenant_ref="tenant-a")

    assert evidence.state is DeliveryState.FAILED
    assert evidence.success is False
    assert evidence.accepted is False
    assert evidence.received is False
    assert evidence.failure_code == "ingest_auth_rejected"
    assert calls == ["POST"]


def test_http_acceptance_with_index_lag_is_not_reported_as_success() -> None:
    now = [0.0]
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if request.method == "POST":
            return httpx.Response(202)
        return httpx.Response(200, json={"data": []})

    def sleep(seconds: float) -> None:
        now[0] += seconds

    evidence = _probe(handler, clock=lambda: now[0], sleeper=sleep, index_wait_s=1.0).run(
        tenant_ref="tenant-a"
    )

    assert evidence.state is DeliveryState.FAILED
    assert evidence.accepted is True
    assert evidence.received is False
    assert evidence.query_verified is False
    assert evidence.failure_code == "index_lag"
    assert evidence.query_attempts == 3
    assert calls == 4


def test_storage_query_failure_is_a_failure_after_ingest_acceptance() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(204)
        return httpx.Response(503, json={"error": "storage unavailable"})

    evidence = _probe(handler).run(tenant_ref="tenant-a")

    assert evidence.state is DeliveryState.FAILED
    assert evidence.accepted is True
    assert evidence.received is False
    assert evidence.failure_code == "query_failed"
    assert evidence.query_http_status == 503


def test_trace_seen_without_required_span_is_received_but_not_verified() -> None:
    now = [0.0]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200)
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": _requested_trace_id(request),
                        "name": "storeos.obs.synthetic.v1",
                        "observations": [{"name": "storeos.obs.other"}],
                    }
                ]
            },
        )

    def sleep(seconds: float) -> None:
        now[0] += seconds

    evidence = _probe(handler, clock=lambda: now[0], sleeper=sleep).run(tenant_ref="tenant-a")

    assert evidence.state is DeliveryState.FAILED
    assert evidence.accepted is True
    assert evidence.received is True
    assert evidence.query_verified is False
    assert evidence.failure_code == "required_span_missing"


def test_flat_observation_rows_are_aggregated_for_the_v4_query_contract() -> None:
    query_params: dict[str, str] = {}
    metadata: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            metadata.update(_metadata_from_payload(json.loads(request.content)))
            return httpx.Response(202)
        query_params.update(dict(request.url.params))
        trace_id = request.url.params["traceId"]
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "root-observation-id",
                        "metadata": metadata,
                        "traceId": trace_id,
                        "traceName": "storeos.obs.synthetic.v1",
                        "name": "storeos.obs.synthetic.v1",
                    },
                    {
                        "id": "child-observation-id",
                        "metadata": metadata,
                        "traceId": trace_id,
                        "traceName": "storeos.obs.synthetic.v1",
                        "name": "storeos.obs.synthetic.required",
                    },
                ]
            },
        )

    evidence = _probe(
        handler,
        index_wait_s=0,
        query_endpoint="http://localhost:3001/api/public/v2/observations",
    ).run(tenant_ref="tenant-a")
    assert evidence.success is True
    assert evidence.state is DeliveryState.QUERY_VERIFIED
    assert query_params["fields"] == "core,basic,trace_context,metadata"
    assert query_params["fromStartTime"] <= query_params["toStartTime"]


def test_transport_failure_does_not_copy_exception_or_secret_into_evidence() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("URL contained sk-fake", request=_request)

    evidence = _probe(handler).run(tenant_ref="tenant-a")
    serialized = json.dumps(evidence.redacted(endpoint="http://localhost:3001"))

    assert evidence.state is DeliveryState.FAILED
    assert evidence.failure_code == "ingest_transport_error"
    assert "sk-fake" not in serialized
    assert "URL contained" not in serialized


def test_invalid_query_endpoint_is_rejected_before_any_request() -> None:
    with pytest.raises(ValueError, match="credentials"):
        LangfuseDeliveryProbe(
            otlp_endpoint="http://localhost:3001/api/public/otel/v1/traces",
            query_endpoint="http://pk:sk@localhost:3001/api/public/traces",
            public_key="pk-fake",
            secret_key="sk-fake",
            validation_env={"APP_ENV": "test"},
        )
    with pytest.raises(ValueError, match="origin"):
        LangfuseDeliveryProbe(
            otlp_endpoint="http://localhost:3001/api/public/otel/v1/traces",
            query_endpoint="http://other-self-host:3001/api/public/traces",
            public_key="pk-fake",
            secret_key="sk-fake",
            validation_env={"APP_ENV": "test"},
        )


@pytest.mark.parametrize("field", ["timeout_s", "index_wait_s", "poll_interval_s"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_nonfinite_timeouts_cannot_disable_the_query_deadline(field: str, value: float) -> None:
    with pytest.raises(ValueError):
        LangfuseDeliveryProbe(
            otlp_endpoint="http://localhost:3001/api/public/otel/v1/traces",
            query_endpoint="http://localhost:3001/api/public/traces",
            public_key="pk-fake",
            secret_key="sk-fake",
            validation_env={"APP_ENV": "test"},
            **{field: value},
        )


def test_production_probe_keeps_https_and_sink_allowlist_guards() -> None:
    with pytest.raises(RuntimeError, match="STOREOS_TRACE_SINK_HOSTS"):
        LangfuseDeliveryProbe(
            otlp_endpoint="https://langfuse.internal.example/api/public/otel/v1/traces",
            query_endpoint="https://langfuse.internal.example/api/public/traces",
            public_key="pk-fake",
            secret_key="sk-fake",
            validation_env={"APP_ENV": "prod"},
        )


def test_default_validation_reads_the_process_environment(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.delenv("STOREOS_TRACE_SINK_HOSTS", raising=False)
    with pytest.raises(RuntimeError, match="STOREOS_TRACE_SINK_HOSTS"):
        LangfuseDeliveryProbe(
            otlp_endpoint="https://langfuse.internal.example/api/public/otel/v1/traces",
            query_endpoint="https://langfuse.internal.example/api/public/traces",
            public_key="pk-fake",
            secret_key="sk-fake",
        )
