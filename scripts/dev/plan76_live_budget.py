"""Bounded transport for synthetic PLAN76 live qualification, not an Agent loop.

The product's PG model-budget ledger remains authoritative. This separate local
attempt journal limits the whole qualification batch, including failed requests
and process restarts, without replaying an uncertain provider request.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx

CURRENT_LIVE_SOURCE: ContextVar[str | None] = ContextVar("plan76_live_source", default=None)


@dataclass(frozen=True, init=False)
class QualificationLimits:
    model: str = "deepseek-flash"
    max_requests: int = 8
    max_body_bytes: int = 65_536
    max_output_tokens: int = 2_048
    protocol_token_allowance: int = 4_096
    input_usd_per_million: str = "0.30"
    output_usd_per_million: str = "1.20"

    def cost_plan(self) -> dict[str, Any]:
        input_upper = self.max_body_bytes + self.protocol_token_allowance
        amount = (
            self.max_requests
            * (
                input_upper * Decimal(self.input_usd_per_million)
                + self.max_output_tokens * Decimal(self.output_usd_per_million)
            )
            / 1_000_000
        )
        return {
            **asdict(self),
            "price_checked_on": "2026-11-04",
            "price_source": "https://api-docs.deepseek.com/quick_start/pricing/",
            "estimated_upper_usd": str(amount),
            "requested_approval_usd": "0.20",
            "boundary": "Peak/cache-miss estimate; FX and tax excluded. No provider retries.",
        }


class QualificationTransport(httpx.BaseTransport):
    def __init__(
        self,
        inner: httpx.BaseTransport,
        journal: Path,
        *,
        approval_ref: str,
        limits: QualificationLimits | None = None,
    ):
        if not approval_ref.strip():
            raise ValueError("a user spend approval reference is required")
        self.inner, self.journal = inner, journal
        self.limits = limits or QualificationLimits()
        self.approval_ref = approval_ref
        journal.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS attempts (id TEXT PRIMARY KEY, approval_ref TEXT "
                "NOT NULL, state TEXT NOT NULL, http_status INTEGER, source_ref TEXT, "
                "provider_model TEXT, usage_json TEXT, started_at TEXT, finished_at TEXT)"
            )

    @contextmanager
    def _connect(self):
        with closing(sqlite3.connect(self.journal, timeout=10, isolation_level=None)) as conn:
            with conn:
                yield conn

    def _reserve(self) -> str:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute(
                "SELECT 1 FROM attempts WHERE state IN ('sending','uncertain') LIMIT 1"
            ).fetchone():
                raise RuntimeError("provider outcome is uncertain; inspect the original request")
            count = conn.execute("SELECT count(*) FROM attempts").fetchone()[0]
            if count >= self.limits.max_requests:
                raise RuntimeError("qualification request budget exhausted")
            attempt = str(uuid4())
            conn.execute(
                "INSERT INTO attempts(id,approval_ref,state,source_ref,started_at) "
                "VALUES (?,?,?,?,?)",
                (
                    attempt,
                    self.approval_ref,
                    "sending",
                    CURRENT_LIVE_SOURCE.get(),
                    datetime.now(UTC).isoformat(),
                ),
            )
            conn.commit()
            return attempt

    def _finish(
        self, attempt: str, state: str, status: int | None = None, response: Any = None
    ) -> None:
        model, usage = None, {}
        if isinstance(response, dict):
            model = response.get("model")
            if not isinstance(model, str) or len(model) > 200:
                model = None
            raw = response.get("usage", {})
            if isinstance(raw, dict):
                usage = {
                    name: raw[name]
                    for name in (
                        "prompt_tokens",
                        "completion_tokens",
                        "total_tokens",
                        "prompt_cache_hit_tokens",
                        "prompt_cache_miss_tokens",
                    )
                    if type(raw.get(name)) is int and raw[name] >= 0
                }
        with self._connect() as conn:
            conn.execute(
                "UPDATE attempts SET state=?,http_status=?,provider_model=?,usage_json=?,"
                "finished_at=? WHERE id=?",
                (state, status, model, json.dumps(usage), datetime.now(UTC).isoformat(), attempt),
            )

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        limits = self.limits
        if (
            request.method != "POST"
            or request.url.scheme != "https"
            or request.url.host != "api.deepseek.com"
            or request.url.path not in {"/chat/completions", "/v1/chat/completions"}
            or len(request.content) > limits.max_body_bytes
        ):
            raise ValueError("request is outside the reviewed qualification transport")
        body = json.loads(request.content)
        if (
            body.get("model") != limits.model
            or type(body.get("max_tokens")) is not int
            or not 1 <= body["max_tokens"] <= limits.max_output_tokens
            or body.get("thinking") != {"type": "disabled"}
            or body.get("stream", False)
        ):
            raise ValueError("model request differs from its bounded cost plan")
        attempt = self._reserve()
        try:
            response = self.inner.handle_request(request)
            response.read()
        except Exception:
            self._finish(attempt, "uncertain")
            raise
        try:
            metadata = response.json()
        except ValueError:
            metadata = None
        self._finish(attempt, "received", response.status_code, metadata)
        return response

    def close(self) -> None:
        self.inner.close()


def build_live_provider(
    journal: Path,
    *,
    api_key: str,
    approval_ref: str,
    transport: httpx.BaseTransport | None = None,
) -> Any:
    from langchain_deepseek import ChatDeepSeek
    from pydantic import SecretStr
    from src.infrastructure.model.deepseek_provider import make_deepseek_provider

    limits = QualificationLimits()
    bounded = QualificationTransport(
        transport or httpx.HTTPTransport(retries=0),
        journal,
        approval_ref=approval_ref,
        limits=limits,
    )
    client = ChatDeepSeek(
        model=limits.model,
        api_key=SecretStr(api_key),
        max_retries=0,
        max_tokens=limits.max_output_tokens,
        extra_body={"thinking": {"type": "disabled"}},
        timeout=90,
        http_client=httpx.Client(transport=bounded, trust_env=False, follow_redirects=False),
    )
    return make_deepseek_provider(
        api_key=api_key,
        model=limits.model,
        max_completion_tokens=limits.max_output_tokens,
        client=client,
    )
