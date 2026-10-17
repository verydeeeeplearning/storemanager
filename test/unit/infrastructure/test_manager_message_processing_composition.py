"""Processing storage composition does not imply a running model/intent consumer.

옛 처리 저장소 빌더(`build_manager_message_processing_repository`)는 PLAN70 8.4에서 지웠다.
native 조립이 쓰는 유지보수 연결(`manager_maintenance_connector`)의 설정 검사와 좁은 역할 선택만
같은 계약으로 남겨 확인한다.
"""

from contextlib import contextmanager

import pytest
from src.infrastructure.composition import parts


def test_the_maintenance_connector_requires_a_separate_maintenance_dsn(monkeypatch):
    monkeypatch.delenv("MANAGER_MESSAGE_MAINTENANCE_DSN", raising=False)
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened-app")
    with pytest.raises(RuntimeError, match="maintenance"):
        parts.manager_maintenance_connector()


def test_the_maintenance_connector_selects_the_narrow_maintenance_role(monkeypatch):
    class Connection:
        def __init__(self):
            self.statements = []
            self.committed = False

        def execute(self, sql):
            self.statements.append(sql)

        @contextmanager
        def transaction(self):
            yield self
            self.committed = True

    connections = []

    def connect(dsn):
        @contextmanager
        def factory():
            conn = Connection()
            connections.append((dsn, conn))
            yield conn

        return factory

    monkeypatch.setenv("MANAGER_MESSAGE_MAINTENANCE_DSN", "postgresql://unopened-maintenance")
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened-app")
    monkeypatch.setattr(parts.config, "_conn_factory", connect)
    connector = parts.manager_maintenance_connector()
    assert connections == []
    with connector():
        assert connections[0][1].committed is False
    dsn, conn = connections[0]
    assert dsn == "postgresql://unopened-maintenance"
    assert conn.statements == ["SET LOCAL ROLE manager_message_maintenance"]
    assert conn.committed is True
