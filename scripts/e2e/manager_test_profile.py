"""Exact isolated manager E2E profile, independent of pytest's e2e package."""

from __future__ import annotations

from urllib.parse import urlsplit

import psycopg
from scripts.dev.manager_demo_gateway import refuse_in_production


def guard(dsn: str) -> None:
    refuse_in_production()
    parts = urlsplit(dsn)
    if (
        parts.scheme not in {"postgres", "postgresql"}
        or parts.hostname != "127.0.0.1"
        or parts.path not in {"/storeos_dev_plan68_e2e", "/storeos_dev_plan70_e2e"}
        or parts.query
        or parts.fragment
    ):
        raise SystemExit("U05 fixtures require the named loopback E2E database")


def connect(dsn: str, *, row_factory=None):
    guard(dsn)
    return psycopg.connect(
        dsn,
        hostaddr="127.0.0.1",
        dbname=urlsplit(dsn).path.lstrip("/"),
        options="",
        connect_timeout=5,
        row_factory=row_factory,
    )
