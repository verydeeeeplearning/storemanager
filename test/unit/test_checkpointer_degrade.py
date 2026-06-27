"""감사 F-B 회귀: checkpointer degrade는 fail-loud(로그) + 운영 fail-fast.

- dsn 미설정(개발/CI) → InMemorySaver(조용히).
- dsn 설정 + 조립 실패 + 비운영 → InMemorySaver로 degrade하되 **경고 로그**로 표면화(무로그 금지).
- dsn 설정 + 조립 실패 + 운영(require_durable) → **예외 전파(fail-fast)** 로 거짓 GREEN 차단.
"""

import logging

import psycopg
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer


def test_no_dsn_returns_inmemory_quietly(caplog):
    with caplog.at_level(logging.WARNING):
        saver = build_graph_checkpointer(None)
    assert isinstance(saver, InMemorySaver)
    assert caplog.records == []  # 개발 경로는 조용히


def test_connect_failure_non_strict_logs_and_degrades(monkeypatch, caplog):
    def boom(*a, **k):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr("psycopg.connect", boom)
    with caplog.at_level(logging.WARNING):
        saver = build_graph_checkpointer("postgresql://x/y", require_durable=False)
    assert isinstance(saver, InMemorySaver)
    # silent degrade 금지 — 반드시 경고가 남아야 한다.
    assert any("degrade" in r.message or "실패" in r.message for r in caplog.records)


def test_connect_failure_strict_fails_fast(monkeypatch):
    def boom(*a, **k):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr("psycopg.connect", boom)
    # 운영(require_durable=True): durable 보장 불가 시 조용히 InMemory로 떨어지지 않고 전파.
    with pytest.raises(psycopg.OperationalError):
        build_graph_checkpointer("postgresql://x/y", require_durable=True)


def test_app_env_prod_requires_durable_by_default(monkeypatch):
    def boom(*a, **k):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.delenv("STOREOS_REQUIRE_DURABLE", raising=False)
    monkeypatch.setattr("psycopg.connect", boom)

    with pytest.raises(psycopg.OperationalError):
        build_graph_checkpointer("postgresql://x/y")
