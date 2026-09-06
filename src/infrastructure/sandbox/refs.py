"""샌드박스 참조 형식 — 클라이언트와 제어 서비스가 **같은 함수**로 판정한다.

## 🔴 왜 모듈을 따로 두는가

이 규칙은 원격 샌드박스 계약의 양쪽에서 쓰인다. 클라이언트
(`src/infrastructure/sandbox/remote.py`)는 받은 참조를 **거절**하는 쪽이고, 제어 서비스
(`src/infrastructure/api/sandbox_control.py`)는 참조를 **만드는** 쪽이다. 두 쪽이 규칙을
각자 적으면 한쪽만 고쳐지는 순간 서버가 만든 참조를 클라이언트가 거절한다. 그 어긋남은
배포 시점에 아무 신호도 내지 않고, 첫 실제 실행에서 `sandbox_stream_ref_invalid` 로
나타난다([[control-must-call-the-real-predicate]]).

🔒 그래서 판정은 여기 한 벌만 둔다. 형식을 넓히거나 좁히려면 이 파일을 고치고, 그러면
양쪽이 함께 움직인다.
"""

from __future__ import annotations

import re

#: 테넌트·실행·작업공간 식별자의 공통 형식. 경로 조각으로 그대로 들어가므로 구분자와
#: 제어문자를 허용하지 않는다.
OPAQUE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$")

#: 철거 증거 참조의 접두사. 클라이언트가 이 접두사로 시작하지 않는 값을 거절한다.
TEARDOWN_REF_PREFIX = "teardown:sandbox:"

#: 산출물 참조가 오브젝트 저장소 키로 바뀔 때 떨어져 나가는 접두사.
#: 🔒 만드는 쪽과 되돌리는 쪽이 **같은 상수**를 쓴다. 문자열을 따로 적으면 한쪽만
#:    고쳐졌을 때 저장한 자리와 가리키는 자리가 갈린다.
SANDBOX_REF_PREFIX = "artifact:sandbox:"

#: 참조 하나의 최대 길이. 저장소 키 길이 상한과 로그 폭주를 함께 막는다.
MAX_REF_LENGTH = 2048

_FORBIDDEN_CHARS = ("\\", "?", "#", "%")


def artifact_ref_is_valid(value: str, tenant_id: str, run_id: str) -> bool:
    """참조가 **이 테넌트·이 실행**의 산출물을 가리키는지 판정한다.

    🔒 접두사에 `tenant_id` 와 `run_id` 가 들어 있는 것이 이 판정의 핵심이다. 형식만
       맞추고 소유자를 보지 않으면, 다른 테넌트의 산출물을 가리키는 참조가 통과한다.
    """
    prefixes = (
        f"artifact:mcp:{tenant_id}/agent-runs/{run_id}/",
        f"artifact:sandbox:{tenant_id}/agent-runs/{run_id}/",
        f"artifact://{tenant_id}/{run_id}/",
    )
    if (
        len(value) > MAX_REF_LENGTH
        or any(char in value for char in _FORBIDDEN_CHARS)
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        return False
    prefix = next((item for item in prefixes if value.startswith(item)), None)
    if prefix is None:
        return False
    tail = value.removeprefix(prefix)
    return bool(tail) and all(part not in {"", ".", ".."} for part in tail.split("/"))


def sandbox_artifact_ref(tenant_id: str, run_id: str, name: str) -> str:
    """제어 서비스가 산출물 참조를 **만들 때** 쓰는 유일한 조립기.

    ⚠️ 조립을 호출자마다 하면 접두사가 갈라진다. 만드는 쪽도 한 함수를 지나게 한다.
    """
    return f"{SANDBOX_REF_PREFIX}{tenant_id}/agent-runs/{run_id}/{name}"


def storage_key_for(ref: str) -> str:
    """참조에서 오브젝트 저장소 키를 얻는다.

    🔒 **참조와 키는 접두사 하나 차이여야 한다.** 둘을 따로 조립하면 저장한 자리와 가리키는
       자리가 갈리고, 그 어긋남은 저장 시점에 아무 신호도 내지 않는다. 나중에 그 참조를
       따라간 쪽이 `LookupError` 를 받고, 원인이 조립이라는 것은 어디에도 보이지 않는다.

    ⚠️ 키의 첫 조각은 테넌트여야 한다(`_normalize_storage_key` 가 요구한다). 참조 형식이
       이미 그것을 보장하므로 여기서 다시 검사하지 않는다.
    """
    if not ref.startswith(SANDBOX_REF_PREFIX):
        raise ValueError("sandbox_ref_prefix_invalid")
    return ref.removeprefix(SANDBOX_REF_PREFIX)
