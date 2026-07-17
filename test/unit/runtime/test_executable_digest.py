from __future__ import annotations

import os
from pathlib import Path

import pytest
from src.infrastructure.runtime.executable_digest import (
    ExecutableDigestError,
    compute_executable_digest,
    executable_bundle_files,
)


def _bundle(root: Path) -> None:
    (root / "src/pkg").mkdir(parents=True)
    (root / "src/pkg/runtime.py").write_text("VALUE = 1\n", encoding="utf-8")
    (root / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
    (root / "uv.lock").write_text("version = 1\n", encoding="utf-8")


def _digest(root: Path) -> str:
    return compute_executable_digest(
        root,
        trees=("src",),
        files=("pyproject.toml", "uv.lock"),
        optional_files=(),
    )


def test_digest_is_canonical_deterministic_and_binds_paths_bytes_and_lock(tmp_path: Path) -> None:
    _bundle(tmp_path)
    first = _digest(tmp_path)
    assert first.startswith("sha256:") and len(first) == 71
    assert _digest(tmp_path) == first

    (tmp_path / "uv.lock").write_text("version = 2\n", encoding="utf-8")
    lock_changed = _digest(tmp_path)
    assert lock_changed != first

    (tmp_path / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    (tmp_path / "src/pkg/runtime.py").rename(tmp_path / "src/pkg/renamed.py")
    assert _digest(tmp_path) != first


def test_allowlist_rejects_escape_and_duplicate_normalized_paths(tmp_path: Path) -> None:
    _bundle(tmp_path)
    with pytest.raises(ExecutableDigestError, match="escapes"):
        executable_bundle_files(tmp_path, trees=("../src",), files=(), optional_files=())
    with pytest.raises(ExecutableDigestError, match="duplicate"):
        executable_bundle_files(
            tmp_path,
            trees=("src",),
            files=("src/pkg/runtime.py",),
            optional_files=(),
        )


def test_allowlist_rejects_symlinked_source_entries(tmp_path: Path) -> None:
    _bundle(tmp_path)
    link = tmp_path / "src/pkg/link.py"
    try:
        os.symlink(tmp_path / "src/pkg/runtime.py", link)
    except OSError:
        pytest.skip("symlink creation is unavailable on this Windows host")
    with pytest.raises(ExecutableDigestError, match="symlink"):
        _digest(tmp_path)
