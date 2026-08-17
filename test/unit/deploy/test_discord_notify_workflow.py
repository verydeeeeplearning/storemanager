"""Discord 알림 워크플로가 **긴 커밋 메시지에 죽지 않는지** 고정한다.

🔴 왜 생겼나 (2026-08-17): main push 알림이 `curl: (22) ... error: 400` 으로 실패했다.
   원인은 시크릿도 네트워크도 아니고 **커밋 메시지 길이**였다 — 워크플로가 커밋 메시지
   *전문*을 Discord `content` 로 보내는데 그 필드의 한도는 2000자다. 그날 커밋이 2771자.

   이 결함은 워크플로가 처음 만들어진 뒤로 계속 있었고, 그때까지의 커밋이 전부 짧아서
   드러나지 않았을 뿐이다. 알림 실패는 **조용하다** — 배포도 테스트도 막지 않으므로,
   누가 run 목록을 들여다보기 전에는 알림이 안 온다는 사실 자체를 모른다.
"""

import re
import subprocess
from pathlib import Path

import yaml

WORKFLOW = Path(".github/workflows/discord-notify.yml")

# Discord `content` 필드 한도. 넘기면 400 이다.
DISCORD_CONTENT_LIMIT = 2000


def _bash() -> str:
    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    return str(git_bash) if git_bash.is_file() else "bash"


def _notify_script() -> str:
    document = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = document["jobs"]["notify"]["steps"]
    scripts = [step["run"] for step in steps if "run" in step]
    assert scripts, "notify job 에 run 스텝이 없다 — 아래 단언이 공허해진다"
    return "\n".join(scripts)


def _notify_code() -> str:
    """주석을 걷어낸 실행 코드.

    ⚠️ 이 레포에서 두 번 걸린 오탐이다 — 아래 `cut -c` 금지 단언을 처음 돌렸을 때
       **그것을 금지한다고 설명하는 주석 자체**가 위반으로 잡혔다. 오탐이 섞인 센서는
       결국 무시되거나 꺼진다.
    """
    lines = _notify_script().splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("#"))


def test_comment_stripping_is_actually_wired() -> None:
    """공허한 통과 방지 — 걷어내기가 헬퍼에만 있고 호출부에 연결 안 된 적이 있다."""
    script = _notify_script()
    code = _notify_code()
    assert "🔒" in script, "주석이 하나도 없다 — 아래 대조가 무의미해진다"
    assert "🔒" not in code, "주석이 걷혀야 하는데 남아 있다"
    assert "curl" in code, "실행 코드까지 지워 버렸다"


def test_workflow_shape_is_readable() -> None:
    """공허한 통과 방지 — 파일과 페이로드 구성이 실재한다."""
    script = _notify_script()
    assert "curl" in script
    assert "jq" in script
    assert "$WEBHOOK" in script


def test_push_notice_sends_the_subject_line_not_the_whole_message() -> None:
    """본문 전문을 알림에 싣지 않는다 — 본문은 커밋에 있고 알림에는 링크가 있다."""
    script = _notify_script()
    # `$COMMIT_MSG` 를 그대로 문자열에 끼워 넣으면 길이가 커밋 작성자에게 달린다.
    assert "${COMMIT_MSG}" not in script, (
        "커밋 메시지 전문을 알림 본문에 넣고 있다 — 긴 커밋이면 Discord 가 400 을 준다"
    )
    assert "COMMIT_SUBJECT" in script, "제목 줄만 추리는 단계가 없다"


def test_payload_is_clamped_below_the_discord_limit() -> None:
    """제목 줄도 길 수 있고 PR 제목도 길 수 있다 — 마지막 방어선을 둔다."""
    code = _notify_code()
    bounds = [int(value) for value in re.findall(r"\.\[0:(\d+)\]", code)]
    assert bounds, "jq 슬라이스로 길이를 자르는 곳이 없다"
    assert max(bounds) <= DISCORD_CONTENT_LIMIT, (
        f"자르는 길이 {max(bounds)} 가 Discord 한도 {DISCORD_CONTENT_LIMIT} 이상이다"
    )
    # 🔒 바이트가 아니라 **코드포인트**로 잘라야 한다. 한글 본문을 바이트로 자르면
    #    깨진 UTF-8 이 나와 `jq` 가 죽고, 결국 같은 실패(알림 없음)로 끝난다.
    #    로케일에 따라 바이트로 동작하는 자르기 도구를 쓰지 않는다 — jq 슬라이스를 쓴다.
    assert "cut -c" not in code and "head -c" not in code


def test_notify_script_has_valid_bash_syntax(tmp_path: Path) -> None:
    # ⚠️ 스크립트를 stdin 으로 주면 Windows Git Bash 에서 `bash -n` 이 돌아오지 않는다
    #    (`subprocess` 의 timeout 도 안 걸렸다). 파일로 넘긴다 — 기존 워크플로 테스트도
    #    같은 형태다(`test_backend_deploy_workflow.py`).
    script_file = tmp_path / "notify.sh"
    script_file.write_text(_notify_script(), encoding="utf-8")
    result = subprocess.run(
        [_bash(), "-n", script_file.as_posix()],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr
