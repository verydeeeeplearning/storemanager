"""Explicit dev storage also supports knowledge uploads; cloud selection is preserved."""

from src.infrastructure.composition import runtime


def test_knowledge_upload_can_use_explicit_local_storage(monkeypatch):
    storage = object()
    monkeypatch.setattr(
        runtime.config, "state_db_dsn", lambda: "postgresql://app:app@localhost/test"
    )
    monkeypatch.setattr(runtime.parts, "build_storage_adapter", lambda: None)
    monkeypatch.setattr(runtime.parts, "build_local_file_storage", lambda: storage)
    monkeypatch.setattr(runtime.parts, "build_knowledge_ingestion", lambda **_: object())
    service = runtime.build_knowledge_upload_service()
    assert service is not None and service._storage is storage


def test_existing_cloud_storage_is_preferred(monkeypatch):
    storage = object()
    monkeypatch.setattr(
        runtime.config, "state_db_dsn", lambda: "postgresql://app:app@localhost/test"
    )
    monkeypatch.setattr(runtime.parts, "build_storage_adapter", lambda: storage)
    monkeypatch.setattr(runtime.parts, "build_knowledge_ingestion", lambda **_: object())

    def unexpected():
        raise AssertionError("local storage must not replace a configured cloud adapter")

    monkeypatch.setattr(runtime.parts, "build_local_file_storage", unexpected)
    assert runtime.build_knowledge_upload_service()._storage is storage
