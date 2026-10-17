"""Exclusive file creation preserves settled output despite a stale existence check."""

from pathlib import Path

import pytest
from src.infrastructure.storage.local_file_storage import LocalFileStorage


def test_a_stale_exists_check_cannot_overwrite_an_existing_result(tmp_path, monkeypatch):
    storage = LocalFileStorage(tmp_path)
    key = "tenant/dossier-drafts/result.json"
    storage.put(key, b"settled result", content_type="application/json")
    monkeypatch.setattr(Path, "exists", lambda _path: False)
    with pytest.raises(FileExistsError):
        storage.put(key, b"replacement", content_type="application/json")
    assert storage.get(key) == b"settled result"
