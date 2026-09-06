"""샌드박스 러너 (PLAN_65 Phase 4).

## 🔴 러너는 신뢰 경계의 **안쪽**이다 — 그래서 여기서 재는 것은 강제가 아니다

이 파일이 재는 규칙은 러너가 **정직하게 동작할 때** 어떤 모양인가이다. 러너를 장악한
코드는 이 규칙을 전부 무시할 수 있고, 그때 판정은 제어 서비스가 자기 상한으로 다시
재면서 선다(`test/unit/sandbox/test_cloud_run_executor.py`). 즉 두 파일이 같은 상한을
두 번 재는 것이 중복이 아니라 **경계의 양쪽**이다.

## 🔒 여기서 실제로 중요한 두 가지

첫째, 러너가 **항상 0 으로 끝나는가**. 자식의 종료 코드로 끝나면 Cloud Run 이 그것을
태스크 실패로 읽고 재시도하는데, 재시도는 같은 요청을 두 번 실행한다.

둘째, 매니페스트를 **마지막에** 적는가. 순서를 뒤집으면 중간에 죽은 실행이 매니페스트만
남기고, 그 실행은 성공과 구별되지 않는다.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

_SCRIPT = Path("scripts/workers/run_sandbox_task.py")
_PREFIX = "tenant-alpha/agent-runs/run-alpha/sandbox/sandbox-request-1"


def _load() -> Any:
    """스크립트를 모듈로 읽는다 — `scripts/` 는 패키지가 아니다."""
    spec = importlib.util.spec_from_file_location("_sandbox_runner", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _RecordingStorage:
    """올린 순서를 기억하는 저장소 대역."""

    def __init__(self) -> None:
        self.blobs: dict[str, bytes] = {}
        self.order: list[str] = []

    def put(self, key: str, data: bytes, *, content_type: str) -> str:
        del content_type
        self.blobs[key] = data
        self.order.append(key)
        return key

    def get(self, key: str) -> bytes:
        try:
            return self.blobs[key]
        except KeyError as missing:
            raise LookupError(key) from missing


@pytest.fixture
def runner(monkeypatch: pytest.MonkeyPatch) -> Any:
    module = _load()
    monkeypatch.setenv("SANDBOX_OUTPUT_BUCKET", "storeos-sandbox-outputs")
    monkeypatch.setenv("SANDBOX_OUTPUT_PREFIX", _PREFIX)
    monkeypatch.setenv("SANDBOX_MAX_OUTPUT_BYTES", "32768")
    monkeypatch.setenv("SANDBOX_MAX_ARTIFACT_BYTES", "1048576")
    monkeypatch.setenv("SANDBOX_TASK_TIMEOUT_SECONDS", "30")
    return module


@pytest.fixture
def storage(runner: Any, monkeypatch: pytest.MonkeyPatch) -> _RecordingStorage:
    recorder = _RecordingStorage()
    monkeypatch.setattr(runner, "_storage", lambda bucket: recorder)
    return recorder


def _manifest(storage: _RecordingStorage) -> dict[str, Any]:
    return json.loads(storage.blobs[f"{_PREFIX}/manifest.json"])


# ---------------------------------------------------------------------------
# 판정을 남기는가
# ---------------------------------------------------------------------------


def test_a_successful_run_writes_output_and_a_manifest(
    runner: Any, storage: _RecordingStorage
) -> None:
    """🔒 양성 대조. 이것이 없으면 아래 규칙들이 *"아무것도 못 한다"* 와 구별되지 않는다."""
    assert runner.main([sys.executable, "-c", "print('hello sandbox')"]) == 0

    assert b"hello sandbox" in storage.blobs[f"{_PREFIX}/stdout"]
    assert _manifest(storage) == {"exit_code": 0, "artifacts": []}


def test_the_manifest_is_written_last(runner: Any, storage: _RecordingStorage) -> None:
    """🚨 **정본 규칙**: 매니페스트가 있다는 것은 업로드가 전부 끝났다는 뜻이어야 한다.

    🔴 순서를 뒤집으면 중간에 죽은 실행이 매니페스트만 남긴다. 제어 서비스는 매니페스트를
       판정으로 읽으므로, 그 실행은 산출물 없는 성공으로 보고된다.
    """
    script = "open('result.json', 'w').write('{}')"
    runner.main([sys.executable, "-c", script])

    assert storage.order[-1] == f"{_PREFIX}/manifest.json", storage.order


def test_the_runner_exits_zero_even_when_the_child_fails(
    runner: Any, storage: _RecordingStorage
) -> None:
    """🚨 **정본 규칙**: 자식의 실패는 러너의 실패가 아니다.

    🔴 러너가 자식의 종료 코드로 끝나면 Cloud Run 이 태스크 실패로 읽고 재시도한다. 재시도는
       같은 요청을 **두 번 실행**하며, 원장은 그것을 한 번으로 본다.
    """
    assert runner.main([sys.executable, "-c", "raise SystemExit(3)"]) == 0
    assert _manifest(storage)["exit_code"] == 3


def test_a_timeout_is_recorded_rather_than_raised(
    runner: Any, storage: _RecordingStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """🔒 예외로 끝나면 매니페스트가 없고, 그것은 *"판정 없음"* 으로 읽혀 실행 전체가 실패한다."""
    monkeypatch.setenv("SANDBOX_TASK_TIMEOUT_SECONDS", "0.7")
    assert runner.main([sys.executable, "-c", "import time; time.sleep(30)"]) == 0
    assert _manifest(storage)["exit_code"] == runner.TIMEOUT_EXIT_CODE


def test_a_missing_command_still_leaves_a_verdict(runner: Any, storage: _RecordingStorage) -> None:
    """⚠️ 없는 명령도 **판정이 있는 실패**다. 매니페스트를 안 남기면 원인을 말할 수 없다."""
    assert runner.main(["this-command-does-not-exist-storeos"]) == 0
    manifest = _manifest(storage)
    assert manifest["exit_code"] == 127
    assert b"sandbox_command_not_found" in storage.blobs[f"{_PREFIX}/stderr"]


def test_running_without_a_command_is_refused(runner: Any) -> None:
    with pytest.raises(SystemExit, match="requires a command"):
        runner.main([])


# ---------------------------------------------------------------------------
# 자식에게 무엇을 물려주는가
# ---------------------------------------------------------------------------


@pytest.mark.security
def test_the_child_does_not_inherit_where_its_verdict_is_written(
    runner: Any, storage: _RecordingStorage
) -> None:
    """🚨 **정본 규칙**: 자식은 자기 판정이 어디에 적히는지 알면 안 된다.

    🔴 자식이 `SANDBOX_OUTPUT_BUCKET`·`SANDBOX_OUTPUT_PREFIX` 를 읽으면 매니페스트를 직접
       덮어쓸 수 있다. 그러면 실패한 실행이 성공으로 보고되고, 그 거짓은 원장에 남아
       이후 모든 복구 조회가 같은 값을 되돌려준다.
    """
    script = "import json, os; print(json.dumps(sorted(os.environ)))"
    runner.main([sys.executable, "-c", script])

    seen = set(json.loads(storage.blobs[f"{_PREFIX}/stdout"]))
    leaked = {name for name in seen if name.startswith("SANDBOX_")}
    assert not leaked, f"자식이 샌드박스 환경을 물려받았다: {sorted(leaked)}"


@pytest.mark.security
def test_the_argv_is_not_handed_to_a_shell(runner: Any, storage: _RecordingStorage) -> None:
    """🚨 셸을 거치면 argv 목록이 하나의 명령줄로 합쳐지고 메타문자가 해석된다."""
    runner.main(
        [sys.executable, "-c", "import sys; print(sys.argv[1])", "a && echo pwned"],
    )
    stored = storage.blobs[f"{_PREFIX}/stdout"]
    assert b"a && echo pwned" in stored, "셸이 메타문자를 해석했다"


# ---------------------------------------------------------------------------
# 산출물
# ---------------------------------------------------------------------------


def test_workspace_files_become_named_artifacts(runner: Any, storage: _RecordingStorage) -> None:
    """🔒 매니페스트는 **이름만** 싣는다. 참조를 실으면 자식이 남의 자리를 가리킬 수 있다."""
    script = "open('result.json', 'w').write('{\"ok\": true}')"
    runner.main([sys.executable, "-c", script])

    assert _manifest(storage)["artifacts"] == ["result.json"]
    assert storage.blobs[f"{_PREFIX}/artifacts/result.json"] == b'{"ok": true}'


def test_an_artifact_above_the_budget_is_left_behind(
    runner: Any, storage: _RecordingStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SANDBOX_MAX_ARTIFACT_BYTES", "1024")
    runner.main([sys.executable, "-c", "open('big.bin', 'wb').write(b'x' * 4096)"])
    assert _manifest(storage)["artifacts"] == []


def test_output_above_the_limit_is_truncated_and_says_so(
    runner: Any, storage: _RecordingStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """⚠️ 이 상한은 **예의**다. 강제는 제어 서비스가 경계 바깥에서 다시 건다."""
    monkeypatch.setenv("SANDBOX_MAX_OUTPUT_BYTES", "512")
    runner.main([sys.executable, "-c", "print('x' * 5000)"])

    stored = storage.blobs[f"{_PREFIX}/stdout"]
    assert len(stored) <= 512
    assert b"truncated" in stored
