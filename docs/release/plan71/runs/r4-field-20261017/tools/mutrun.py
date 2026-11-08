"""Generic mutation runner for R4 units.

Usage: python tmp/r4-field-mutations/mutrun.py <spec.json>

Spec: {"out": "docs/.../x-mutations.json", "tests": ["test/..."], "pytest_extra": [],
       "mutations": [{"name": "...", "file": "src/...", "old": "...", "new": "..."}]}
Each mutation replaces exactly one occurrence, runs the real PG tests, restores the exact
original bytes, and checks the hashes. Never overwrites an earlier proof file.
"""

import hashlib
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

root = Path(__file__).resolve().parents[2]
os.chdir(root)
spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf8"))
os.environ.update(
    PYTHONUTF8="1",
    UV_NO_SYNC="1",
    STOREOS_REQUIRE_PG="1",
    STOREOS_TEST_ADMIN_DSN="postgresql://postgres:postgres@127.0.0.1:55570/storeos",
    STOREOS_TEST_APP_DSN="postgresql://app:app@127.0.0.1:55570/storeos",
    STOREOS_TEST_SANDBOX_CONTROL_DSN="postgresql://sandbox_control:sandbox_control@127.0.0.1:55570/storeos",
)
out = root / spec["out"]
out.parent.mkdir(parents=True, exist_ok=True)
assert not out.exists(), "never overwrite earlier proof"
TESTS = spec["tests"]
files = sorted(
    {m["file"] for m in spec["mutations"]}
    | set(spec.get("guard", []))
    | set(t for t in TESTS if t.endswith(".py"))
)
originals = {p: (root / p).read_bytes() for p in files}
before = {p: hashlib.sha256(b).hexdigest() for p, b in originals.items()}
tag_dir = root / "tmp" / ("mut-" + out.stem)
tag_dir.mkdir(parents=True, exist_ok=True)


def mutate(path, old, new):
    raw = originals[path].decode("utf8")
    crlf = "\r\n" in raw
    text = raw.replace("\r\n", "\n")
    assert text.count(old) == 1, (path, old[:70], text.count(old))
    text = text.replace(old, new)
    return (text.replace("\n", "\r\n") if crlf else text).encode("utf8")


def run(tag):
    xml = tag_dir / f"{tag}.xml"
    assert not xml.exists(), xml
    with (tag_dir / f"{tag}.log").open("w", encoding="utf8") as log:
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                *TESTS,
                *spec.get("pytest_extra", []),
                "--junitxml=" + str(xml),
                "-p",
                "no:cacheprovider",
                "-q",
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=1500,
            check=False,
        )
    doc = ET.parse(xml)
    failed = [tc.get("name") for tc in doc.iter("testcase") if tc.find("failure") is not None]
    errors = [tc.get("name") for tc in doc.iter("testcase") if tc.find("error") is not None]
    tests = sum(int(s.get("tests", 0)) for s in doc.iter("testsuite"))
    skipped = sum(int(s.get("skipped", 0)) for s in doc.iter("testsuite"))
    return proc.returncode, failed, errors, tests, skipped


report, baseline = [], None
try:
    code, failed, errors, tests, skipped = run("baseline")
    baseline = {
        "exit": code,
        "tests": tests,
        "skipped": skipped,
        "failed": failed,
        "errors": errors,
    }
    print(json.dumps(baseline, ensure_ascii=False), flush=True)
    assert code == 0 and not failed and not errors and skipped == 0, "baseline must be green"
    for m in spec["mutations"]:
        (root / m["file"]).write_bytes(mutate(m["file"], m["old"], m["new"]))
        code, failed, errors, tests, skipped = run(m["name"])
        (root / m["file"]).write_bytes(originals[m["file"]])
        assert {p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in files} == before
        killed = code != 0 and bool(failed) and not errors
        report.append(
            {
                "mutation": m["name"],
                "file": m["file"],
                "detected": killed,
                "tests": tests,
                "failed_tests": failed[:5],
                "setup_errors": errors[:3],
            }
        )
        print(json.dumps(report[-1], ensure_ascii=False), flush=True)
finally:
    for p, b in originals.items():
        (root / p).write_bytes(b)
    ok = {p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in files} == before
    out.write_text(
        json.dumps(
            {
                "baseline": baseline,
                "mutations": report,
                "all_files_restored": ok,
                "source_sha256": before,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf8",
    )
    assert ok
