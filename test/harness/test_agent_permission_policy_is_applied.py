"""에이전트 권한 정책이 실제로 적용되는가, 그리고 자기 작업을 막지 않는가 (2026-09-05, CFG-4).

## 🔴 무엇이 문제였나

`.claude/settings.json` 에는 `allow` 12건만 있고 `deny` 도 `ask` 도 없었다. 그런데 이 레포는
`.claude/skills/infra-ops/references/agent-policy.md` 에 권한 경계를 어떻게 세우는지 적어
두고 있었다. **정책이 참조 문서로만 존재하고 적용되지는 않은 상태**였다.

`allow` 만 있는 설정은 경계가 아니다. `allow` 는 확인을 건너뛸 것을 고르는 목록이고,
거기 없는 명령은 막히는 것이 아니라 **확인을 거쳐 실행된다.** 즉 되돌릴 수 없는 명령
(`terraform destroy`·`gcloud projects delete`·`git push --force`)이 한 번의 승인으로 지나간다.

## 🔒 이 센서가 보는 것

세 가지다.

먼저, **파일이 JSON 으로 읽히는가.** 참조 문서가 못박은 실패 형태가 이것이다.
*"문법 오류가 나면 정책이 적용되지 않은 채로 조용히 넘어간다."* 즉 잘못된 정책은 빨간
정책이 아니라 **없는 정책**이 된다. 다음으로, **되돌릴 수 없는 명령이 `deny` 에 있는가.**
마지막으로, **정책이 이 레포의 일상 명령을 막지 않는가.** 참조 문서 §2 가 가장 중요한
주의로 적은 것이 이 함정이다. `ask` 에 반복 실행이 필요한 명령이 들어가면 그 뒤의 작업이
승인 대기로 조용히 정지한다.

⚠️ 세 번째 규칙의 대상은 `package.json` 의 스크립트다. 그것이 이 레포가 *"이 명령들은
   일상적으로 돈다"* 고 선언한 유일한 자리이기 때문이다.
"""

from __future__ import annotations

import json
import re
from fnmatch import fnmatch
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SETTINGS = _ROOT / ".claude" / "settings.json"
_PACKAGE = _ROOT / "package.json"

# 되돌릴 수 없어서 승인 한 번으로 지나가면 안 되는 명령. 실측 근거가 각각 있다.
_MUST_BE_DENIED = {
    "git reset --hard": "작업 트리를 지운다. 세션 중 작업이 통째로 사라진 적이 있다",
    "git checkout HEAD": "같은 이유다. 되돌릴 대상이 커밋되지 않았으면 복구 경로가 없다",
    "git push --force": "원격 이력을 덮어쓴다. 다른 사람의 커밋이 사라진다",
    "terraform destroy": "참조 문서 §3 이 초기 단계에서도 이 한 줄은 막으라고 적는다",
    "gcloud projects delete": "GCP 프로젝트 ID 는 삭제하면 되돌아오지 않는다",
}


def _settings() -> dict:
    """설정 파일을 JSON 으로 읽는다. 판정을 함수로 뽑아 대조가 같은 것을 부르게 한다."""
    return json.loads(_SETTINGS.read_text(encoding="utf-8"))


def _permission_patterns(kind: str) -> list[str]:
    return list(_settings().get("permissions", {}).get(kind, []))


def _bash_prefix(pattern: str) -> str | None:
    """`Bash(git push:*)` 에서 `git push` 를 뽑는다. Bash 규칙이 아니면 None.

    🔒 접두 판정을 여기 한 곳에 둔다. 아래 규칙과 대조가 **같은 함수**를 부르게 하기
       위해서다. 규칙 안에 문자열 자르기를 인라인으로 두면 대조는 자기가 적은 리터럴만
       시험하게 되고, 정본이 무력화돼도 초록이다.
    """
    match = re.fullmatch(r"Bash\((.+?)(?::\*)?\)", pattern)
    if match is None:
        return None
    return match.group(1).strip()


def _read_pattern(pattern: str) -> str | None:
    """`Read(./.env.*)` 에서 `./.env.*` 를 뽑는다. Read 규칙이 아니면 None."""
    match = re.fullmatch(r"Read\((.+)\)", pattern)
    return None if match is None else match.group(1).strip()


# 센서와 도구가 **읽어야 하는** 추적 파일. 이름이 시크릿 파일과 닮아서 넓은 규칙에 걸린다.
_MUST_STAY_READABLE = (
    "./.env.example",
    "./web/.env.example",
)


def _routine_commands() -> list[tuple[str, str]]:
    """`package.json` 스크립트가 실제로 실행하는 명령. (스크립트명, 명령).

    `&&` 와 `|` 로 이어진 것을 낱개로 가른다. `pnpm run x` 처럼 다른 스크립트를 부르는
    것은 그 스크립트가 따로 잡히므로 여기서 또 셀 필요가 없다.
    """
    scripts = json.loads(_PACKAGE.read_text(encoding="utf-8")).get("scripts", {})
    found: list[tuple[str, str]] = []
    for name, line in scripts.items():
        for part in re.split(r"&&|\|\||\|", line):
            command = part.strip()
            if command:
                found.append((name, command))
    return found


def test_the_policy_file_is_actually_parsed() -> None:
    """🚨 **정본 RED**: 문법이 깨지면 정책은 빨개지지 않고 **사라진다**.

    참조 문서(`.claude/skills/infra-ops/references/agent-policy.md` §2)가 못박은 실패
    형태다. *"문법 오류가 나면 정책이 적용되지 않은 채로 조용히 넘어간다."* 그 침묵을
    여기서 소리로 바꾼다.
    """
    assert _SETTINGS.exists(), f"{_SETTINGS} 가 없다"
    settings = _settings()  # 문법이 깨지면 여기서 JSONDecodeError 로 죽는다
    assert "permissions" in settings, "`permissions` 키가 없다. 정책이 통째로 비었다"


def test_the_pattern_reader_is_not_blind() -> None:
    """🔒 음성·양성 대조. **정본이 부르는 함수를 그대로 부른다.**

    접두를 못 뽑으면 아래 두 규칙이 전부 공허하게 통과한다.
    """
    assert _bash_prefix("Bash(git push:*)") == "git push", "접두 규칙을 못 읽는다"
    assert _bash_prefix("Bash(terraform destroy:*)") == "terraform destroy", "긴 접두를 못 읽는다"
    assert _bash_prefix("Bash(pytest)") == "pytest", "와일드카드 없는 형태를 못 읽는다"
    assert _bash_prefix("Read(./.env)") is None, "Bash 가 아닌 규칙을 Bash 로 읽는다"

    assert len(_permission_patterns("allow")) >= 10, "allow 목록을 못 읽는다"
    assert len(_routine_commands()) >= 20, (
        f"`package.json` 에서 일상 명령을 {len(_routine_commands())}개만 읽었다"
    )


def test_irreversible_commands_are_denied_not_merely_unlisted() -> None:
    """🚨 **정본 RED**: 되돌릴 수 없는 명령이 `deny` 에 없으면 승인 한 번으로 지나간다.

    🔴 `allow` 에 없다는 것은 막힌다는 뜻이 아니다. 확인을 거쳐 **실행된다**는 뜻이다.
       그 차이가 `terraform destroy` 와 `gcloud projects delete` 에서는 복구 불가로 끝난다.
    """
    denied = {prefix for p in _permission_patterns("deny") if (prefix := _bash_prefix(p))}
    missing = sorted(
        f"{command} ({reason})"
        for command, reason in _MUST_BE_DENIED.items()
        if command not in denied
    )
    assert not missing, (
        f"되돌릴 수 없는 명령이 `deny` 에 없다: {missing}. "
        "`.claude/settings.json` 의 `permissions.deny` 에 `Bash(<명령>:*)` 로 넣어라."
    )


def test_the_policy_does_not_block_this_repository_s_own_routine_commands() -> None:
    """🚨 **정본 RED**: `deny`·`ask` 가 일상 명령을 잡으면 그 뒤 작업이 조용히 멈춘다.

    🔴 참조 문서 §2 가 *"가장 중요한 주의"* 로 적은 함정이다. 세션이 규칙을 캐시하므로
       정책 파일을 되돌린 뒤에도 승인 대기가 풀리지 않을 수 있고, 그 사이 모든 후속
       작업이 정지한다. 실패가 아니라 **정지**라서 원인이 보이지 않는다.

    대상은 `package.json` 스크립트다. 이 레포가 *"이 명령들은 일상적으로 돈다"* 고
    선언한 유일한 자리이기 때문이다.
    """
    guarded = [
        (kind, prefix)
        for kind in ("deny", "ask")
        for pattern in _permission_patterns(kind)
        if (prefix := _bash_prefix(pattern))
    ]

    collisions = sorted(
        f"{kind}:{prefix!r} 가 `pnpm run {script}` 의 {command!r} 를 잡는다"
        for kind, prefix in guarded
        for script, command in _routine_commands()
        if command.startswith(prefix)
    )
    assert not collisions, (
        f"정책이 이 레포의 일상 명령을 막는다: {collisions}. "
        "그 규칙을 좁히거나 빼라. `ask` 에 걸리면 실패가 아니라 **정지**라서 안 보인다."
    )


def test_the_deny_list_does_not_swallow_files_the_sensors_must_read() -> None:
    """🚨 **정본 RED**: 시크릿을 막는 규칙이 템플릿까지 막으면 안 된다.

    🔴 실측 2026-09-05. 이 파일을 쓰면서 `Read(./.env.*)` 를 걸었더니 `.env.example` 이
       함께 막혔다. 그 파일은 시크릿이 아니라 **운영자가 복사하는 템플릿**이고,
       `test_env_key_parity.py` 가 정본으로 읽는 자리다. 즉 넓은 한 줄이 센서의 입력을
       끊었다. 증상은 *"권한이 없다"* 로 나오지만 원인은 시크릿 보호가 아니라 **패턴이
       너무 넓다**는 것이다.

    ⚠️ 패턴 문법에 부정이 없으므로 해법은 하나다. 와일드카드 대신 **실제 시크릿 파일
       이름**을 적는다.
    """
    denied = [p for pattern in _permission_patterns("deny") if (p := _read_pattern(pattern))]

    swallowed = sorted(
        f"{pattern!r} 가 {path!r} 를 막는다"
        for pattern in denied
        for path in _MUST_STAY_READABLE
        if fnmatch(path, pattern)
    )
    assert not swallowed, (
        f"deny 규칙이 센서가 읽어야 하는 파일을 막는다: {swallowed}. "
        "패턴 문법에 부정이 없으므로 와일드카드 대신 실제 시크릿 파일 이름을 적어라."
    )


def test_the_read_pattern_reader_is_not_blind() -> None:
    """🔒 음성·양성 대조. **정본이 부르는 함수를 그대로 부른다.**"""
    assert _read_pattern("Read(./.env)") == "./.env", "Read 규칙을 못 읽는다"
    assert _read_pattern("Read(./.env.bak.*)") == "./.env.bak.*", "와일드카드를 못 읽는다"
    assert _read_pattern("Bash(git push:*)") is None, "Bash 규칙을 Read 로 읽는다"

    # 🔒 매칭 자체가 죽어 있지 않은지 본다. 늘 False 면 위 규칙이 공허하게 통과한다.
    assert fnmatch("./.env.example", "./.env.*"), "넓은 패턴이 템플릿을 잡는 것을 못 본다"
    assert not fnmatch("./.env.example", "./.env.bak.*"), "좁힌 패턴이 템플릿을 잡는다고 본다"
