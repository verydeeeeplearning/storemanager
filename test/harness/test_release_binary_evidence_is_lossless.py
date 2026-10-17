"""Git's release-wide LF rule must not alter binary or exact-byte witnesses."""

import hashlib
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("path", "content"),
    [
        ("docs/release/plan71/proof.png", b"\x89PNG\r\n\x1a\n\x00proof\r\n"),
        ("docs/release/plan71/proof.zip", b"PK\x03\x04\x00proof\r\n"),
        (
            "docs/release/plan71/runs/r3b-r5-20261016/split-20261017/proof.log",
            b"exact runtime witness\r\nsecond line\r\n",
        ),
    ],
)
def test_git_preserves_the_original_release_witness_bytes(path, content):
    expected = hashlib.sha1(b"blob " + str(len(content)).encode() + b"\0" + content).hexdigest()
    actual = (
        subprocess.check_output(
            ["git", "hash-object", f"--path={path}", "--stdin"], input=content, cwd=ROOT
        )
        .decode()
        .strip()
    )
    assert actual == expected, f"Git changed original evidence bytes for {path}"
