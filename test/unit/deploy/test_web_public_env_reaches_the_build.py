"""웹이 읽는 `NEXT_PUBLIC_*` 가 운영 이미지 빌드까지 닿는가 (PLAN_70 D-38).

## 🔴 무엇이 조용히 틀리는가

`NEXT_PUBLIC_*` 는 **빌드 시점에 번들에 박힌다.** 런타임 환경 변수로는 고칠 수 없다. 그래서
웹 코드가 읽는 키가 배포 경로(Dockerfile `ARG`, 워크플로 `--build-arg`)에 없으면 빌드는 성공하고,
이미지는 뜨고, 헬스체크도 초록인데 **그 키가 늘 빈 값**이다.

실측(2026-10-08): `NEXT_PUBLIC_OAUTH_PROVIDERS` 가 그랬다. 이 키가 비면 로그인 화면은 OAuth 버튼을
하나도 그리지 않고, 매직링크는 기존 사용자 전용이라 **신규 점주의 가입 경로가 0개**다. 기존 센서
`test/harness/test_web_env_key_parity.py` 는 '웹이 읽는 키 ⊆ `web/.env.example`' 만 보므로 이
공백을 잡지 못했다.

## 🔒 무엇을 통과로 보는가

웹이 읽는 키마다 다섯 곳에 모두 있어야 한다. 한 곳이라도 빠지면 빈 값이 조용히 번들에 박힌다.

1. `deploy/web/Dockerfile` 의 `ARG`
2. `deploy/web/Dockerfile` 의 빈 값 중단(`RUN test -n "$KEY"`)
3. `web-deploy.yml` 의 `env:` (`KEY: ${{ vars.KEY }}`)
4. `web-deploy.yml` 검증 단계의 필수 이름 목록
5. `web-deploy.yml` 의 `docker build --build-arg "KEY=${KEY}"`

예외는 `NOT_BAKED_ON_PURPOSE` 에 **이유와 함께** 등재한다. 등재된 키가 배포 경로에 들어오면 이
시험이 실패한다. 부재가 곧 올바른 동작인 키가 실수로 들어오는 것이 더 위험하기 때문이다.

## ⚠️ 이 파일이 증명하지 않는 것

GitHub `production` 환경에 변수 값이 실제로 등록됐는지, 값이 콘솔 설정과 맞는지는 재지 않는다.
배포 경로에 **이름이 배선돼 있는가** 만 본다.
"""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Iterable
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
_WEB = _ROOT / "web"
_DOCKERFILE = _ROOT / "deploy" / "web" / "Dockerfile"
_WORKFLOW = _ROOT / ".github" / "workflows" / "web-deploy.yml"

_READ = re.compile(r"process\.env\.(NEXT_PUBLIC_[A-Za-z0-9_]+)")
_SKIP_DIRS = frozenset({"node_modules", ".next", "dist", "coverage"})

#: 🔒 웹이 읽지만 운영 빌드에 **일부러** 넣지 않는 키와 그 이유.
NOT_BAKED_ON_PURPOSE: dict[str, str] = {
    "NEXT_PUBLIC_MOCK_BILLING": (
        "모의 결제 버튼을 개발 환경에서만 보이게 하는 스위치다(`web/components/BillingPanel.tsx`). "
        "값이 없는 것이 올바른 운영 동작이며, 운영 번들에 `1` 이 박히면 실결제 화면에 모의 결제가 "
        "열린다."
    ),
}

_SURFACES = (
    "Dockerfile ARG",
    "Dockerfile 빈 값 중단(test -n)",
    "워크플로 env",
    "워크플로 필수 이름 목록",
    "워크플로 --build-arg",
)


def _web_sources() -> list[Path]:
    found: list[Path] = []
    for path in _WEB.rglob("*.ts*"):
        if any(part in _SKIP_DIRS for part in path.parts):
            continue
        if path.name.endswith((".test.ts", ".test.tsx", ".d.ts")):
            continue
        found.append(path)
    return found


def _public_keys_in(texts: Iterable[str]) -> set[str]:
    keys: set[str] = set()
    for text in texts:
        keys |= set(_READ.findall(text))
    return keys


def _public_keys_the_web_reads() -> set[str]:
    return _public_keys_in(
        path.read_text(encoding="utf-8", errors="replace") for path in _web_sources()
    )


def _without_comments(text: str, marker: str = "#") -> str:
    """주석 줄을 걷어낸다. 설명은 대상 안에 살아서, 걷지 않으면 주석이 배선처럼 읽힌다."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith(marker))


def _dockerfile_instructions(text: str) -> list[str]:
    """주석을 걷고 `\\` 이어쓰기를 한 줄로 합친 명령 목록."""
    return [
        " ".join(chunk.split())
        for chunk in re.sub(r"\\\r?\n", " ", _without_comments(text)).splitlines()
        if chunk.strip()
    ]


def _required_names(workflow_without_comments: str) -> set[str]:
    """검증 단계의 `for name in … do` 필수 이름 목록."""
    names: set[str] = set()
    for block in re.findall(
        r"for name in(.*?)\n\s*do\b", workflow_without_comments, flags=re.DOTALL
    ):
        names |= set(re.findall(r"[A-Z][A-Z0-9_]+", block))
    return names


def missing_surfaces(key: str, dockerfile: str, workflow: str) -> list[str]:
    """`key` 가 빠진 배선 지점 이름. 비어 있으면 다섯 곳에 모두 있다."""
    instructions = _dockerfile_instructions(dockerfile)
    arg_names = {
        match.group(1)
        for line in instructions
        if (match := re.match(r"ARG\s+([A-Za-z_][A-Za-z0-9_]*)", line))
    }
    guarded = any(
        line.startswith("RUN ") and re.search(rf'test -n "\${{?{key}}}?"', line)
        for line in instructions
    )

    live = _without_comments(workflow)
    in_env = re.search(
        rf"^\s*{key}:\s*\$\{{\{{\s*vars\.{key}\s*\}}\}}\s*$", live, flags=re.MULTILINE
    )
    required = _required_names(live)
    passed = re.search(rf'--build-arg\s+"{key}=\$\{{{key}\}}"', live)

    present = (
        key in arg_names,
        guarded,
        bool(in_env),
        key in required,
        bool(passed),
    )
    return [name for name, ok in zip(_SURFACES, present, strict=True) if not ok]


def _real_texts() -> tuple[str, str]:
    return (
        _DOCKERFILE.read_text(encoding="utf-8"),
        _WORKFLOW.read_text(encoding="utf-8"),
    )


def test_the_probe_reads_the_real_inventory() -> None:
    """열거가 비면 아래 규칙이 **공허하게** 통과한다."""
    keys = _public_keys_the_web_reads()
    assert {
        "NEXT_PUBLIC_SUPABASE_URL",
        "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY",
        "NEXT_PUBLIC_TOSS_CLIENT_KEY",
    } <= keys, f"웹이 읽는 NEXT_PUBLIC 키를 알려진 것조차 못 찾았다: {sorted(keys)}"
    assert len(_web_sources()) >= 20, "웹 소스를 거의 찾지 못했다 - 스캔 경로가 어긋났다"


def test_every_public_env_the_web_reads_reaches_the_production_build() -> None:
    """🔴 웹이 읽는 `NEXT_PUBLIC_*` 는 다섯 배선 지점에 모두 있어야 한다 (예외는 등재)."""
    dockerfile, workflow = _real_texts()
    gaps = {
        key: missing
        for key in sorted(_public_keys_the_web_reads() - set(NOT_BAKED_ON_PURPOSE))
        if (missing := missing_surfaces(key, dockerfile, workflow))
    }
    assert gaps == {}, (
        "웹이 읽는데 운영 빌드까지 닿지 않는 NEXT_PUBLIC 키가 있다. "
        "빌드는 성공하고 이미지는 뜨지만 그 키는 늘 빈 값이다:\n"
        + "\n".join(f"  {key}: 빠진 곳 = {', '.join(missing)}" for key, missing in gaps.items())
        + "\n\n배선 지점: "
        + " / ".join(_SURFACES)
        + "\n부재가 올바른 동작인 키라면 NOT_BAKED_ON_PURPOSE 에 이유와 함께 등재한다."
    )


def test_the_unbaked_register_is_honest() -> None:
    """🔒 등재는 사실이어야 한다 - 이유가 있고, 키가 아직 읽히고, 배포 경로에 **없어야** 한다.

    부재가 곧 올바른 동작인 키(모의 결제 스위치)가 `ARG` 나 `--build-arg` 로 들어오면 운영 번들에
    박힌다. 등재가 낡았거나 우회로 쓰이는지 여기서 잡는다.
    """
    dockerfile, workflow = _real_texts()
    read = _public_keys_the_web_reads()
    assert NOT_BAKED_ON_PURPOSE, "등재가 비었다 - 파서가 빗나갔거나 등재를 정리해야 한다"
    for key, reason in NOT_BAKED_ON_PURPOSE.items():
        assert len(reason.strip()) >= 20, f"{key}: 이유가 비었거나 너무 짧다"
        assert key in read, f"{key}: 웹이 더 이상 읽지 않는다 - 등재를 지워라"
        assert missing_surfaces(key, dockerfile, workflow) == list(_SURFACES), (
            f"{key} 는 운영 빌드에 넣지 않기로 등재됐는데 배포 경로에 들어와 있다"
        )


def test_the_probe_can_actually_fail() -> None:
    """🔒 대조군. 가짜 키로 탐침이 **잡기도 하고 통과시키기도 하는지** 본다.

    탐침이 늘 빈 결과를 내면 위 규칙은 아무것도 지키지 못한다. 반대로 늘 전부를 잡으면 영구히
    빨간 게이트가 된다.
    """
    fake = "NEXT_PUBLIC_FAKE_PROBE"
    dockerfile, workflow = _real_texts()

    # 1. 가짜 키는 다섯 곳 모두에서 빠진다. 진짜 키는 모두 있다(양성 대조).
    assert missing_surfaces(fake, dockerfile, workflow) == list(_SURFACES)
    assert missing_surfaces("NEXT_PUBLIC_SUPABASE_URL", dockerfile, workflow) == []

    # 2. 가짜 키를 한 곳씩만 넣으면 나머지 네 곳이 정확히 지적된다.
    wired_dockerfile = f'ARG {fake}\nRUN test -n "${fake}" || exit 1\n'
    wired_workflow = (
        f"      {fake}: ${{{{ vars.{fake} }}}}\n"
        "          for name in \\\n"
        f"            STOREOS_API_URL {fake}\n"
        "          do\n"
        f'            --build-arg "{fake}=${{{fake}}}" \\\n'
    )
    assert missing_surfaces(fake, wired_dockerfile, wired_workflow) == []
    assert missing_surfaces(fake, f"ARG {fake}\n", "") == [
        "Dockerfile 빈 값 중단(test -n)",
        "워크플로 env",
        "워크플로 필수 이름 목록",
        "워크플로 --build-arg",
    ]

    # 3. 주석에 적힌 이름은 배선이 아니다.
    commented = f"# ARG {fake}\n"
    assert "Dockerfile ARG" in missing_surfaces(fake, commented, "")

    # 4. 소스 스캐너도 가짜 키를 찾는다.
    assert _public_keys_in([f"const x = process.env.{fake};"]) == {fake}


@pytest.mark.parametrize("surface", range(len(_SURFACES)), ids=_SURFACES)
def test_removing_one_wiring_point_from_a_real_key_is_caught(surface: int) -> None:
    """변이 대조 - 진짜 키의 배선 한 곳을 지우면 정확히 그 지점이 지적된다."""
    key = "NEXT_PUBLIC_TOSS_CLIENT_KEY"
    dockerfile, workflow = _real_texts()
    assert missing_surfaces(key, dockerfile, workflow) == []

    mutated_dockerfile, mutated_workflow = dockerfile, workflow
    if surface == 0:
        mutated_dockerfile = re.sub(rf"^ARG {key}\s*$", "", dockerfile, flags=re.MULTILINE)
    elif surface == 1:
        mutated_dockerfile = dockerfile.replace(f'test -n "${key}"', "true")
    elif surface == 2:
        mutated_workflow = re.sub(
            rf"^\s*{key}: \$\{{\{{ vars\.{key} \}}\}}\s*$", "", workflow, flags=re.MULTILINE
        )
    elif surface == 3:
        mutated_workflow = re.sub(
            rf"(for name in.*?\n)(.*?){key}", r"\1\2", workflow, count=1, flags=re.DOTALL
        )
    else:
        mutated_workflow = re.sub(rf'--build-arg "{key}=[^"]*"', "", workflow)

    assert (mutated_dockerfile, mutated_workflow) != (dockerfile, workflow), (
        "변이가 적용되지 않았다"
    )
    assert missing_surfaces(key, mutated_dockerfile, mutated_workflow) == [_SURFACES[surface]]


# ── 검증 단계의 값 모양 검사 (bash 를 실제로 돌린다) ─────────────────────────────────────


def _bash() -> str:
    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    return str(git_bash) if git_bash.is_file() else "bash"


def _validate_step_script(workflow: str) -> str:
    """`Validate immutable production configuration` 단계의 `run: |` 본문."""
    lines = workflow.splitlines()
    start = next(
        index
        for index, line in enumerate(lines)
        if "name: Validate immutable production configuration" in line
    )
    run = next(index for index in range(start, len(lines)) if lines[index].strip() == "run: |")
    indent = len(lines[run]) - len(lines[run].lstrip())
    body: list[str] = []
    for line in lines[run + 1 :]:
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        body.append(line[indent + 2 :] if line.strip() else "")
    return "\n".join(body) + "\n"


def _run_validation(script: Path, oauth_providers: str) -> subprocess.CompletedProcess[str]:
    """필수 이름을 모두 채운 환경에서 검증 단계를 돌린다. 바뀌는 값은 OAuth 목록 하나뿐이다."""
    workflow = _WORKFLOW.read_text(encoding="utf-8")
    env = {key: value for key, value in os.environ.items() if not key.startswith("NEXT_PUBLIC_")}
    for name in _required_names(_without_comments(workflow)):
        env[name] = "probe-value"
    env["NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY"] = "sb_publishable_probe"
    env["NEXT_PUBLIC_TOSS_CLIENT_KEY"] = "test_ck_probe"
    env["NEXT_PUBLIC_OAUTH_PROVIDERS"] = oauth_providers
    return subprocess.run(
        [_bash(), script.as_posix()],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )


@pytest.mark.parametrize(
    ("providers", "accepted"),
    [
        ("kakao", True),
        ("Kakao", True),
        (" google , apple ", True),
        ("naver,kakao", True),
        ("naver", False),
        ("kakaotalk", False),
        (",", False),
        ("", False),
    ],
    ids=["kakao", "대소문자", "공백", "naver와혼합", "naver만", "모르는이름", "쉼표만", "빈값"],
)
def test_the_validation_step_requires_a_startable_oauth_provider(
    tmp_path: Path, providers: str, accepted: bool
) -> None:
    """🔴 값 모양이 앱의 `startableProviders` 와 같은 규칙으로 걸러지는가 (bash 를 실제로 돌린다).

    `naver` 만 적으면 버튼이 0개인 이미지가 나오고, 모르는 이름은 번들에서 조용히 버려진다.
    그 상태로 배포되면 신규 점주의 가입 경로가 0개다.
    """
    script = tmp_path / "validate.sh"
    body = _validate_step_script(_WORKFLOW.read_text(encoding="utf-8"))
    # 바이트로 쓴다. 텍스트로 쓰면 Windows 가 줄바꿈을 CRLF 로 바꿔 bash 가 `\r` 에서 죽는다.
    script.write_bytes(("set -euo pipefail\n" + body).encode("utf-8"))

    result = _run_validation(script, providers)

    if accepted:
        assert result.returncode == 0, result.stderr
    else:
        assert result.returncode != 0, f"{providers!r} 가 통과했다"
        assert "NEXT_PUBLIC_OAUTH_PROVIDERS" in result.stderr, result.stderr


def test_the_validation_step_script_is_really_extracted() -> None:
    """대조 - 추출이 빈 문자열이면 위 시험이 모두 '통과' 쪽으로 오독된다."""
    script = _validate_step_script(_WORKFLOW.read_text(encoding="utf-8"))
    assert "NEXT_PUBLIC_OAUTH_PROVIDERS" in script
    assert "missing required production configuration" in script
    assert len(script.splitlines()) > 20
