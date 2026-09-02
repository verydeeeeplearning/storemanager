#!/usr/bin/env python3
"""Phase 0 clobber-safety gate.

Proves that re-running scaffold_playbook.py never rewrites authored handbook
bodies (handbook/parts/**/*.ko.md). create-if-missing means a second scaffold
run must leave every existing body byte-identical. If this fails, authored
Korean prose is at risk of silent loss and the handbook must NOT be authored
in place until the writer is fixed.

Usage:
    python archive/reference/Langchain/playbook/tools/test_handbook_roundtrip.py
Exit 0 = idempotent (safe). Exit 1 = scaffold rewrote a body (unsafe).
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAFFOLD = Path(__file__).resolve().parent / "scaffold_playbook.py"
BODIES = ROOT / "handbook" / "parts"


def body_hashes() -> dict[str, str]:
    return {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(BODIES.rglob("*.ko.md"))
    }


def run_scaffold() -> None:
    subprocess.run([sys.executable, str(SCAFFOLD)], check=True, capture_output=True)


def main() -> int:
    run_scaffold()
    before = body_hashes()
    if not before:
        print("FAIL: no handbook bodies found under handbook/parts/")
        return 1
    run_scaffold()
    after = body_hashes()
    if before != after:
        changed = sorted(key for key in before if before.get(key) != after.get(key))
        missing = sorted(set(before) - set(after))
        print(f"FAIL: scaffold rewrote handbook bodies (create-if-missing broken): changed={changed} missing={missing}")
        return 1
    print(f"OK: {len(after)} handbook bodies byte-stable across scaffold re-run (create-if-missing verified)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
