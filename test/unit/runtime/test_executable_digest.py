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


# ── 점-디렉터리 (2026-08-31) ──────────────────────────────────────────────────
#
# 🔴 어떤 도구가 `src/application/use_cases/.omc/state/last-tool-error.json` 을 쓰고
#    있었고, 그것이 번들 606개 중 하나로 **해시되고 있었다.** gitignore 대상이라
#    `git status` 에도 리뷰에도 안 보인다.
#
# ⚠️ 그러면 digest 가 **기계마다 달라진다** — 깨끗한 체크아웃은 605, 도구를 돌린 기계는
#    606. 그리고 도구가 그 파일을 갱신할 때마다 런타임 신원이 바뀌어, 증상은
#    *"집행 연결이 열리지 않았습니다"* 로 나온다([[executable-digest-pin-breaks-local]]).
#    재현되지 않는 digest 는 "이 실행체가 무엇인가"에 답하지 못한다.


def test_a_dot_directory_inside_src_does_not_change_the_digest(tmp_path: Path) -> None:
    """🔴 도구 스크래치가 런타임 신원을 흔들면 안 된다."""
    _bundle(tmp_path)
    before = _digest(tmp_path)

    scratch = tmp_path / "src/pkg/.omc/state"
    scratch.mkdir(parents=True)
    (scratch / "last-tool-error.json").write_text('{"e": 1}', encoding="utf-8")

    assert _digest(tmp_path) == before

    # 🥇 같은 도구가 **값을 바꿔 다시 써도** 그대로여야 한다 — 이것이 실제 시나리오다.
    (scratch / "last-tool-error.json").write_text('{"e": 2}', encoding="utf-8")
    assert _digest(tmp_path) == before


def test_real_source_still_changes_the_digest(tmp_path: Path) -> None:
    """🥇 **양성 대조.** 없으면 위 테스트가 *"digest 가 아무것도 안 본다"* 로도 통과한다."""
    _bundle(tmp_path)
    before = _digest(tmp_path)

    (tmp_path / "src/pkg/added.py").write_text("VALUE = 2\n", encoding="utf-8")

    assert _digest(tmp_path) != before


def test_the_live_bundle_has_no_dot_directory_entries() -> None:
    """🔒 실 레포에 대고 잰다 — tmp 번들만 보면 **지금 이 기계의 오염**을 못 본다.

    빨개지면 `src/` 안에 점-디렉터리가 다시 생긴 것이고, 그때는 배제가 아니라
    **왜 거기 쓰는지**를 먼저 물어라.
    """
    from src.infrastructure.runtime.executable_digest import (
        executable_bundle_files,
        repository_root,
    )

    dotted = [rel for rel, _ in executable_bundle_files(repository_root()) if "/." in rel]

    assert not dotted, f"번들에 점-디렉터리 항목이 있다: {dotted}"
