"""The real grant composition installs the admitted source reader and the owner-only writer."""

from src.infrastructure.composition import parts
from src.infrastructure.drivers.grant_application_source import OfficialGrantApplicationSource


def test_source_capture_is_installed_only_with_the_separate_service_connection(monkeypatch):
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://app@localhost/example")
    monkeypatch.setattr(
        parts, "resolve_service_dsn", lambda: "postgresql://owner@localhost/example"
    )
    monkeypatch.setattr(parts, "build_storage_adapter", lambda: None)
    monkeypatch.setattr(parts, "build_local_file_storage", lambda: None)
    service = parts.build_grant_service()
    assert isinstance(service._source_capture, OfficialGrantApplicationSource)
    assert service._source_service_connect.dsn == "postgresql://owner@localhost/example"
    service._source_capture._client.close()
    monkeypatch.setattr(parts, "resolve_service_dsn", lambda: None)
    disabled = parts.build_grant_service()
    assert disabled._source_capture is None and disabled._source_service_connect is None
