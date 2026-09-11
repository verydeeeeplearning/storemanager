"""DEP-03 웹 후보 승격의 실패·취소 원복 계약 센서."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
from pathlib import Path

WORKFLOW = Path(".github/workflows/web-deploy.yml")
ROLLBACK = Path("deploy/gcp/restore-web-snapshot.sh")


def _bash() -> str:
    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    return str(git_bash) if git_bash.is_file() else "bash"


def test_web_rollback_script_has_valid_bash_syntax() -> None:
    result = subprocess.run(
        [_bash(), "-n", ROLLBACK.as_posix()],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_web_snapshot_is_persisted_before_candidate_mutation() -> None:
    source = WORKFLOW.read_text(encoding="utf-8")
    assert "Capture immutable web rollback snapshot" in source
    assert "Persist web rollback snapshot before production mutation" in source
    assert source.index("Persist web rollback snapshot before production mutation") < source.index(
        "Build immutable web image"
    )
    assert "service-before.json" in source
    assert "service-before.yaml" in source
    assert "SHA256SUMS" in source


def test_web_finalizer_runs_after_failed_or_cancelled_candidate_or_promotion() -> None:
    source = WORKFLOW.read_text(encoding="utf-8")
    finalizer = source.split("- name: Restore web production after failure or cancellation", 1)[1]
    assert "always()" in finalizer
    assert "steps.snapshot.outputs.captured == 'true'" in finalizer
    assert "steps.candidate.outcome != 'skipped'" in finalizer
    assert "steps.promote.outcome != 'success'" in finalizer
    assert "restore-web-snapshot.sh" in finalizer


def test_web_restore_preserves_traffic_and_removes_candidate() -> None:
    source = ROLLBACK.read_text(encoding="utf-8")
    assert "sha256sum --check SHA256SUMS" in source
    assert 'gcloud run services replace "$service_yaml"' in source
    assert 'gcloud run services update-traffic "$WEB_SERVICE"' in source
    assert 'gcloud run revisions delete "$CANDIDATE_REVISION"' in source
    assert "rollback_failed=1" in source
    assert "Rollback incomplete" in source
    assert "exit 70" in source


def _write_web_snapshot(snapshot: Path) -> None:
    service = {
        "metadata": {"annotations": {"run.googleapis.com/custom-audiences": "[]"}},
        "status": {
            "traffic": [{"revisionName": "store-os-web-old", "percent": 100}],
        },
    }
    iam = {
        "version": 1,
        "etag": "before-etag",
        "bindings": [{"role": "roles/run.invoker", "members": ["allUsers"]}],
    }
    (snapshot / "service-before.json").write_text(json.dumps(service), encoding="utf-8")
    (snapshot / "service-before.yaml").write_text("kind: Service\n", encoding="utf-8")
    (snapshot / "service-iam-before.json").write_text(json.dumps(iam), encoding="utf-8")
    metadata = {
        "schema_version": 1,
        "project_id": "store-os-test",
        "region": "asia-northeast3",
        "web_service": "store-os-web",
        "candidate_revision": "store-os-web-candidate",
        "service_existed": True,
    }
    (snapshot / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    files = (
        "metadata.json",
        "service-before.json",
        "service-before.yaml",
        "service-iam-before.json",
    )
    manifest = "".join(
        f"{hashlib.sha256((snapshot / name).read_bytes()).hexdigest()}  {name}\n" for name in files
    )
    # GitHub's Linux runner writes LF-only checksum files. Keep the fixture byte-identical
    # on Windows so GNU sha256sum does not treat the CR as part of every filename.
    (snapshot / "SHA256SUMS").write_bytes(manifest.encode("utf-8"))


def _write_fake_gcloud(bin_dir: Path, *, fail_traffic: bool = False) -> Path:
    executable = bin_dir / "gcloud"
    fail = "true" if fail_traffic else "false"
    executable.write_text(
        """#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >> "$FAKE_GCLOUD_LOG"
if [[ "$*" == *"run services describe"* ]]; then
  cat "$FAKE_SERVICE_JSON"
  exit 0
fi
if [[ "$*" == *"run services get-iam-policy"* ]]; then
  cat "$FAKE_IAM_JSON"
  exit 0
fi
if [[ "$*" == *"run services update-traffic"* ]]; then
  if [[ "__FAIL_TRAFFIC__" == "true" ]]; then exit 1; fi
  exit 0
fi
if [[ "$*" == *"run services replace"* || "$*" == *"run services set-iam-policy"* ]]; then
  exit 0
fi
if [[ "$*" == *"run revisions describe"* ]]; then
  if [[ -f "$FAKE_DELETED" ]]; then exit 1; fi
  exit 0
fi
if [[ "$*" == *"run revisions delete"* ]]; then
  touch "$FAKE_DELETED"
  exit 0
fi
exit 1
""".replace("__FAIL_TRAFFIC__", fail),
        encoding="utf-8",
    )
    executable.chmod(executable.stat().st_mode | stat.S_IXUSR)
    return executable


def _write_fake_jq(bin_dir: Path, python_executable: str) -> Path:
    """A bounded jq shim for the restore command's known snapshot queries.

    The workstation does not ship jq, while the GitHub runner does. The shim only
    implements the fields and traffic/policy outputs used by this test fixture; it
    is intentionally not a general jq replacement.
    """
    script = bin_dir / "jq.py"
    script.write_text(
        """import json
import pathlib
import sys

args = sys.argv[1:]
positional = []
i = 0
while i < len(args):
    if args[i] == "--arg":
        i += 3
        continue
    if args[i].startswith("-"):
        i += 1
        continue
    positional.append(args[i])
    i += 1
query = positional[0] if positional else ""
paths = positional[1:]
docs = []
for raw_path in paths:
    try:
        docs.append(json.loads(pathlib.Path(raw_path).read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError):
        pass
doc = docs[0] if docs else {}
if query.strip() in {".project_id", ".region", ".web_service", ".candidate_revision"}:
    print(doc[query.strip()[1:]])
elif "service_existed" in query:
    print(str(bool(doc.get("service_existed", True))).lower())
elif ".status.traffic" in query and "join" in query:
    if ".tag" in query:
        print("")
    else:
        print("store-os-web-old=100")
elif ". [0] as" in query or ".[0] as" in query:
    if "etag" in query and docs:
        print(json.dumps({**docs[0], "etag": docs[-1].get("etag", "current-etag")}))
elif query.startswith("."):
    # Validation and equality predicates are true for this controlled fixture.
    pass
else:
    print(json.dumps({}))
""",
        encoding="utf-8",
    )
    executable = bin_dir / "jq"
    executable.write_text(
        '#!/usr/bin/env bash\nexec "$FAKE_PYTHON" "$FAKE_JQ_SCRIPT" "$@"\n',
        encoding="utf-8",
    )
    executable.chmod(executable.stat().st_mode | stat.S_IXUSR)
    return script


def _run_fake_restore(
    tmp_path: Path, *, fail_traffic: bool = False
) -> tuple[subprocess.CompletedProcess[str], str]:
    snapshot = tmp_path / ("snapshot-fail" if fail_traffic else "snapshot-ok")
    snapshot.mkdir()
    _write_web_snapshot(snapshot)
    fake_bin = tmp_path / ("bin-fail" if fail_traffic else "bin-ok")
    fake_bin.mkdir()
    _write_fake_gcloud(fake_bin, fail_traffic=fail_traffic)
    fake_jq = _write_fake_jq(fake_bin, os.fspath(Path(os.sys.executable)))
    log = tmp_path / ("gcloud-fail.log" if fail_traffic else "gcloud-ok.log")
    deleted = tmp_path / ("deleted-fail" if fail_traffic else "deleted-ok")
    iam = snapshot / "service-iam-before.json"
    service = snapshot / "service-before.json"
    env = {
        **os.environ,
        "PATH": f"{fake_bin}{os.pathsep}/usr/bin{os.pathsep}{os.environ.get('PATH', '')}",
        "SNAPSHOT_DIR": str(snapshot),
        "FAKE_GCLOUD_LOG": str(log),
        "FAKE_DELETED": str(deleted),
        "FAKE_SERVICE_JSON": str(service),
        "FAKE_IAM_JSON": str(iam),
        "FAKE_PYTHON": os.fspath(Path(os.sys.executable)),
        "FAKE_JQ_SCRIPT": str(fake_jq),
        "GITHUB_STEP_SUMMARY": str(
            tmp_path / ("summary-fail.md" if fail_traffic else "summary-ok.md")
        ),
    }
    result = subprocess.run(
        [_bash(), ROLLBACK.as_posix()],
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    return result, log.read_text(encoding="utf-8") if log.exists() else result.stderr


def test_web_restore_executes_traffic_restore_before_candidate_cleanup(tmp_path: Path) -> None:
    """fake gcloud로 실제 restore 명령 순서를 통과시킨다."""
    result, log = _run_fake_restore(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "run services replace" in log
    assert "run services update-traffic store-os-web" in log
    assert "--to-revisions store-os-web-old=100" in log
    assert "run services set-iam-policy store-os-web" in log
    assert "run revisions delete store-os-web-candidate" in log
    assert log.index("run services update-traffic") < log.index("run revisions delete")


def test_web_restore_surfaces_traffic_restore_failure(tmp_path: Path) -> None:
    result, log = _run_fake_restore(tmp_path, fail_traffic=True)
    assert result.returncode == 70
    assert "run services update-traffic store-os-web" in log
