"""Secret Manager 에 값을 넣는다. 값은 화면에도 로그에도 남지 않는다.

## 쓰는 법

    uv run python scripts/ops/put_secrets.py

항목마다 값을 물어본다. 입력은 **화면에 찍히지 않는다**(`getpass`). 그냥 Enter 를 누르면
그 항목을 건너뛴다. 나중에 다시 돌리면 안 채운 것만 다시 물어본다.

한 항목만 넣으려면 이름을 인자로 준다.

    uv run python scripts/ops/put_secrets.py openai-api-key

## 🔒 왜 이 스크립트가 필요한가

명령줄에 값을 적으면 셸 기록과 프로세스 목록에 남는다. 대화창에 붙이면 그 대화가 값을
보관한다. 이 스크립트는 값을 표준입력으로만 받아 `gcloud` 의 표준입력으로 넘긴다.
중간에 파일도 만들지 않고 화면에도 찍지 않는다.

## ⚠️ 끝의 줄바꿈을 벗긴다

메모장 같은 편집기는 파일 끝에 줄바꿈을 붙인다. 그 상태로 넣으면 값이 달라지고, 그 차이는
인증 실패로만 드러나서 원인을 찾기 어렵다. 그래서 양끝 공백을 벗기고 넣는다.
"""

from __future__ import annotations

import getpass
import os
import subprocess
import sys

PROJECT = os.environ.get("GCP_PROJECT_ID", "").strip()

#: (시크릿 이름, 설명, 회전이 선행되는가)
WANTED: tuple[tuple[str, str, bool], ...] = (
    ("openai-api-key", "OpenAI API 키 · OKF 임베딩에 쓴다", True),
    ("deepseek-api-key", "DeepSeek API 키 · ModelGateway 가 쓴다", True),
    ("naver-client-secret", "네이버 로그인 Client Secret", False),
    ("bizinfo-crtfc-key", "기업마당 오픈API 인증키", True),
    (
        "ops-issue-tracker-token",
        "GitHub fine-grained 토큰 · Issues 읽기/쓰기 하나면 된다",
        False,
    ),
)


def has_version(name: str) -> bool:
    """이미 값이 들어 있는가. 값을 읽지 않고 버전 존재만 본다."""
    result = subprocess.run(
        [
            "gcloud",
            "secrets",
            "versions",
            "list",
            name,
            f"--project={PROJECT}",
            "--format=value(name)",
        ],
        capture_output=True,
        text=True,
        shell=True,
    )
    return result.returncode == 0 and bool(result.stdout.strip())


def put(name: str, value: str) -> None:
    result = subprocess.run(
        ["gcloud", "secrets", "versions", "add", name, f"--project={PROJECT}", "--data-file=-"],
        input=value.encode("utf-8"),
        capture_output=True,
        shell=True,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace")[:300]
        print(f"  실패: {detail}", file=sys.stderr)
        return
    print("  넣었다.")


def main(argv: list[str]) -> int:
    if not PROJECT:
        raise SystemExit("GCP_PROJECT_ID must name an approved deployment project")
    only = set(argv[1:])
    targets = [item for item in WANTED if not only or item[0] in only]
    if only and not targets:
        print(f"모르는 이름이다: {sorted(only)}", file=sys.stderr)
        return 2

    print("값은 화면에 찍히지 않는다. 건너뛰려면 그냥 Enter 를 누른다.\n")
    for name, why, rotate_first in targets:
        filled = has_version(name)
        mark = "이미 값 있음" if filled else "비어 있음"
        print(f"[{mark}] {name}")
        print(f"  {why}")
        if rotate_first:
            print("  🔴 `.env.bak.20260815` 로 노출된 키다. **폐기하고 새로 발급한 값**을 넣는다.")
        if filled:
            print("  덮어쓰려면 새 값을 입력한다. 그대로 두려면 Enter.")

        value = getpass.getpass("  값: ").strip()
        if not value:
            print("  건너뛴다.\n")
            continue
        put(name, value)
        print()

    print("=== 결과 ===")
    for name, _, _ in WANTED:
        print(f"  {name:28s} {'값 있음' if has_version(name) else '비어 있음'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
