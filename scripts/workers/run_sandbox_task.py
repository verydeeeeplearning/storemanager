"""샌드박스 러너 — Cloud Run Job 안에서 신뢰할 수 없는 명령을 돌린다 (PLAN_65 Phase 4).

## 🔴 이 프로세스는 신뢰 경계의 **안쪽**에 있다

여기서 도는 자식 프로세스는 에이전트가 고른 명령이며, 그것이 무엇을 할지 우리는 모른다.
따라서 이 파일이 적는 값은 **주장이지 판정이 아니다.** 제어 서비스가 그 주장을 받아
자기 상한으로 다시 재고, 바이트를 자기 버킷으로 옮긴 뒤에야 참조가 원장에 적힌다
(`CloudRunJobSandboxExecutor._collect`).

🔒 그래서 러너가 적는 상한은 **예의**이지 강제가 아니다. 러너 안에서 건 상한은 러너를
   장악한 코드가 지우면 그만이다. 강제는 경계 바깥에서만 성립한다.

## 🔴 자식에게 우리 환경을 물려주지 않는다

부모 환경에는 출력 버킷 이름과 접두사가 들어 있다. 자식이 그것을 읽으면 자기 판정을
직접 덮어쓸 수 있고, 그러면 실패한 실행이 성공으로 보고된다. 그래서 자식은
`PATH`·`HOME`·`TMPDIR` 만 받는다.

⚠️ **메타데이터 서버까지 막지는 못했다.** Cloud Run 태스크 안에서는 `169.254.169.254` 가
   그대로 도달 가능하므로, 자식이 이 Job 의 서비스 계정 토큰을 얻을 수 있다. 그래서 이
   Job 의 서비스 계정에는 **샌드박스 출력 버킷 쓰기 말고 아무 권한도 주지 않는다**
   (`infra/terraform/envs/prod/main.tf` 의 `sandbox_runner`). 그 버킷에는 이 실행이 만든
   것 외에는 아무것도 없다.

## 🔒 매니페스트를 **마지막에** 적는다

제어 서비스는 매니페스트가 없으면 판정 없음으로 읽고 거절한다. 그래서 산출물을 모두
올린 뒤에 매니페스트를 적는다. 순서를 뒤집으면 중간에 죽은 실행이 매니페스트만 남기고,
그 실행은 성공과 구별되지 않는다.
"""

from __future__ import annotations

import json
import os
import subprocess  # noqa: S404 - 이 파일의 존재 이유가 자식 프로세스 실행이다.
import sys
import tempfile
from pathlib import Path

# 🔴 **`python /app/scripts/workers/run_sandbox_task.py` 로 실행된다.** 그때 `sys.path[0]`
#    은 이 파일이 있는 디렉터리이지 레포 루트가 아니므로, 이 줄이 없으면 아래 import 가
#    `ModuleNotFoundError` 로 죽는다. 그 실패는 매니페스트를 남기지 못하므로 제어 서비스
#    쪽에서는 *"판정 없음"* 으로만 보인다 - 원인이 경로라는 것은 어디에도 나오지 않는다.
#    형제 스크립트들과 같은 관례다(`test/harness/test_scripts_are_runnable.py`).
_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.infrastructure.app_env import env_float, env_int  # noqa: E402

#: 산출물 개수 상한. 제어 서비스의 `MAX_ARTIFACTS` 와 같은 값이어야 한다 — 러너가 더
#: 많이 올려도 제어 서비스가 매니페스트를 거절하므로 그 실행은 통째로 버려진다.
MAX_ARTIFACTS = 256

#: 시한을 넘겨 끊긴 실행의 종료 코드. 셸 관례(128 + SIGKILL)를 따른다.
TIMEOUT_EXIT_CODE = 137


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"sandbox runner requires {name}")
    return value


def _bounded(data: bytes, limit: int) -> bytes:
    if len(data) <= limit:
        return data
    notice = f"\n[truncated at {limit} bytes by the sandbox runner]\n".encode()
    return data[: max(0, limit - len(notice))] + notice


def _child_env(workdir: str) -> dict[str, str]:
    """자식이 받을 환경.

    🔴 부모 환경을 물려주지 않는다. 출력 버킷과 접두사가 거기 있고, 자식이 그것을 알면
       자기 판정을 덮어쓸 수 있다.
    """
    return {
        "PATH": os.environ.get("PATH", ""),
        "HOME": workdir,
        "TMPDIR": workdir,
    }


def _run(argv: list[str], workdir: str, timeout_s: float) -> tuple[int, bytes, bytes]:
    try:
        completed = subprocess.run(  # noqa: S603 - 이 파일의 존재 이유다.
            argv,
            cwd=workdir,
            capture_output=True,
            timeout=timeout_s,
            shell=False,
            check=False,
            env=_child_env(workdir),
        )
    except subprocess.TimeoutExpired as expired:
        # 🔒 시한 초과도 **결과**다. 예외로 끝내면 매니페스트가 없고, 제어 서비스는 그것을
        #    *"판정 없음"* 으로 읽어 실행 전체를 실패로 만든다. 시한 초과는 실패가 아니라
        #    상한이 걸린 결과이며, 그 차이는 원장에 남아야 한다.
        return TIMEOUT_EXIT_CODE, expired.stdout or b"", expired.stderr or b""
    except FileNotFoundError:
        return 127, b"", b"sandbox_command_not_found\n"
    return completed.returncode, completed.stdout, completed.stderr


def _artifacts(workdir: Path, budget: int) -> list[tuple[str, bytes]]:
    """작업공간에 남은 파일을 이름과 바이트로 모은다.

    ⚠️ 개수와 크기를 함께 제한한다. 개수만 제한하면 큰 파일 하나가, 크기만 제한하면 작은
       파일 수천 개가 상한을 지나간다.
    """
    collected: list[tuple[str, bytes]] = []
    for path in sorted(workdir.rglob("*")):
        if not path.is_file() or len(collected) >= MAX_ARTIFACTS:
            continue
        data = path.read_bytes()
        if len(data) > budget:
            continue
        budget -= len(data)
        collected.append((path.relative_to(workdir).as_posix(), data))
    return collected


def _storage(bucket: str):  # noqa: ANN202 - 어댑터 타입은 조립 쪽이 소유한다.
    from src.infrastructure.storage.gcs_storage import GcsStorageAdapter

    return GcsStorageAdapter(bucket=bucket, project_id=os.environ.get("GOOGLE_CLOUD_PROJECT"))


def main(argv: list[str]) -> int:
    if not argv:
        raise SystemExit("sandbox runner requires a command")

    prefix = _required("SANDBOX_OUTPUT_PREFIX")
    storage = _storage(_required("SANDBOX_OUTPUT_BUCKET"))
    # 🔒 `env_int` 를 쓴다. `os.environ.get(K, default)` 의 default 는 키가 **없을 때만**
    #    쓰이므로, `K=` 처럼 비어 있으면 `int("")` 가 터진다. 러너에서 그것은 판정을 남기지
    #    못하는 실패이며, 제어 서비스는 그것을 *"매니페스트 없음"* 으로만 본다.
    max_output = env_int("SANDBOX_MAX_OUTPUT_BYTES", 1_048_576)
    max_artifact = env_int("SANDBOX_MAX_ARTIFACT_BYTES", 8_388_608)
    timeout_s = env_float("SANDBOX_TASK_TIMEOUT_SECONDS", 900.0)

    with tempfile.TemporaryDirectory() as workdir:
        exit_code, stdout, stderr = _run(argv, workdir, timeout_s)
        collected = _artifacts(Path(workdir), max_artifact)

    storage.put(f"{prefix}/stdout", _bounded(stdout, max_output), content_type="text/plain")
    storage.put(f"{prefix}/stderr", _bounded(stderr, max_output), content_type="text/plain")
    for name, data in collected:
        storage.put(f"{prefix}/artifacts/{name}", data, content_type="application/octet-stream")

    # 🔒 **마지막이다.** 매니페스트가 있다는 것은 위의 업로드가 전부 끝났다는 뜻이어야 한다.
    manifest = json.dumps(
        {"exit_code": exit_code, "artifacts": [name for name, _ in collected]}
    ).encode("utf-8")
    storage.put(f"{prefix}/manifest.json", manifest, content_type="application/json")

    # 🔒 러너 자신은 **항상 0 으로 끝난다.** 자식의 종료 코드는 매니페스트가 나른다. 러너가
    #    자식의 코드로 끝나면 Cloud Run 이 그것을 태스크 실패로 읽고 재시도하는데, 재시도는
    #    같은 요청을 **두 번 실행**한다.
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
