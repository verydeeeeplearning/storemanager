"""subagent 트랜스크립트에서 보고서를 회수한다 — 최종 텍스트가 유실됐을 때.

🔒 **subagent 는 "마지막 assistant 텍스트"만 반환한다.** 보고서를 다 써 놓고 그 뒤에
   "완료했습니다" 같은 인사말을 한 줄 더 뱉으면 **인사말만** 호출자에게 간다. 실측
   (2026-08-17): 진단용 subagent 5개가 **5개 전부** 이 방식으로 보고서를 흘렸고,
   반환값은 각각 `"-"`, `"."`, `"Noted."` 였다. 조사 자체는 정상적으로 끝나 있었다.

🔒 **그때 재요청하지 마라 — 트랜스크립트에서 꺼내라.** 같은 agent 에 "다시 출력하라"고
   보내면 이미 "완료"로 판단한 상태라 또 한 글자로 답하기 쉽다(실측 2/3 실패). 조사는
   이미 끝났으므로 재조사는 순수 낭비다. 이 스크립트가 그 회수 경로다.

⚠️ **트랜스크립트가 0 바이트여도 "작업이 없었다"가 아니다.** 파일은 agent 가 끝나거나
   resume 될 때 flush 된다 — 실행 중에는 0 바이트로 보인다. 0 바이트를 만나면 그 agent 에
   아무 메시지나 한 번 보내 flush 를 유발한 뒤 다시 읽으면 원본 보고서가 살아난다
   (실측: 799KB 가 그렇게 복구됐다).

⚠️ **트랜스크립트를 `cat`/`tail` 로 열지 마라.** 수백 KB 의 JSONL 이라 호출자 컨텍스트를
   통째로 태운다. 이 스크립트는 assistant 텍스트 블록만 뽑고, 기본 동작은 **본문이 아니라
   목차**다 — 무엇을 꺼낼지 고른 뒤에 그 하나만 출력한다.

사용법:
    uv run python scripts/tools/read_subagent_report.py <transcript.jsonl>
    uv run python scripts/tools/read_subagent_report.py <transcript.jsonl> --best
    uv run python scripts/tools/read_subagent_report.py <transcript.jsonl> --index 3
    uv run python scripts/tools/read_subagent_report.py <transcript.jsonl> --writes
    uv run python scripts/tools/read_subagent_report.py <transcript.jsonl> --write-content <경로>

--writes 는 에이전트가 호출한 Write 도구의 대상 경로와 길이를, --write-content 는 경로 일부가
일치하는 마지막 Write 호출의 파일 내용을 출력한다. 파일 저장이 실패했거나 보고서를 채팅으로만
낸 경우의 두 번째 회수 경로다(2026-09-26 홈 사본에서 이 파일로 옮겼다).

정본은 이 파일이다. 홈 사본(`~/.claude/tools/read_subagent_report.py`)은 이 파일의 복사본이므로,
고칠 때는 이 파일을 먼저 고치고 홈 사본에 복사한다. 시험: test/unit/test_read_subagent_report.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

PREVIEW_CHARS = 90


def assistant_texts(path: Path) -> list[str]:
    """JSONL 트랜스크립트에서 assistant 의 텍스트 블록만 순서대로 뽑는다.

    thinking·tool_use 블록과 user/system 레코드는 버린다. 깨진 줄은 건너뛴다 —
    트랜스크립트는 실행 중 잘릴 수 있고, 마지막 한 줄이 반쪽이라고 앞의 보고서까지
    못 읽으면 이 스크립트의 존재 이유가 없어진다.
    """
    blocks: list[str] = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(record, dict):
                continue
            # 레코드는 보통 API 메시지를 "message" 아래 감싸지만 평평한 판도 있다.
            message = record.get("message")
            if not isinstance(message, dict):
                message = record
            if message.get("role") != "assistant":
                continue
            blocks.extend(_texts_of(message.get("content")))
    return blocks


def _texts_of(content: object) -> list[str]:
    if isinstance(content, str):
        return [content] if content.strip() else []
    if not isinstance(content, list):
        return []
    out: list[str] = []
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "text":
            continue
        text = block.get("text")
        if isinstance(text, str) and text.strip():
            out.append(text)
    return out


def write_calls(path: Path) -> list[tuple[str, str]]:
    """assistant 의 Write 도구 호출을 (file_path, content) 순서대로 뽑는다."""
    calls: list[tuple[str, str]] = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(record, dict):
                continue
            message = record.get("message")
            if not isinstance(message, dict):
                message = record
            if message.get("role") != "assistant":
                continue
            content = message.get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict) or block.get("type") != "tool_use":
                    continue
                if block.get("name") != "Write":
                    continue
                args = block.get("input")
                if not isinstance(args, dict):
                    continue
                file_path = args.get("file_path")
                body = args.get("content")
                if isinstance(file_path, str) and isinstance(body, str):
                    calls.append((file_path, body))
    return calls


def best_index(blocks: list[str]) -> int:
    """가장 긴 블록의 인덱스. 보고서는 거의 언제나 최장 블록이다.

    "마지막 블록"이 아니라 **최장 블록**인 것이 핵심이다 — 유실 사고의 정의상 보고서
    뒤에 짧은 인사말이 붙어 있으므로, 마지막을 고르면 정확히 그 인사말을 집는다.
    """
    return max(range(len(blocks)), key=lambda i: len(blocks[i]))


def _print_index(blocks: list[str]) -> None:
    print(f"assistant 텍스트 블록 {len(blocks)}개 (최장 = [{best_index(blocks)}])")
    for i, text in enumerate(blocks):
        preview = " ".join(text.split())[:PREVIEW_CHARS]
        print(f"[{i}] {len(text):>6}자 | {preview}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcript", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--best", action="store_true", help="최장 블록(보통 보고서)을 출력")
    group.add_argument("--index", type=int, help="이 인덱스의 블록을 출력")
    group.add_argument("--writes", action="store_true", help="Write 호출의 경로와 길이 목록")
    group.add_argument("--write-content", help="경로 일부가 일치하는 마지막 Write 내용을 출력")
    args = parser.parse_args(argv)

    if not args.transcript.exists():
        print(f"없는 파일: {args.transcript}", file=sys.stderr)
        return 2

    if args.transcript.stat().st_size == 0:
        print(
            f"{args.transcript} 이 0 바이트다 — 작업이 없었다는 뜻이 아니다.\n"
            "트랜스크립트는 agent 가 끝나거나 resume 될 때 flush 된다. "
            "그 agent 에 메시지를 한 번 보내 flush 를 유발한 뒤 다시 읽어라.",
            file=sys.stderr,
        )
        return 3

    if args.writes or args.write_content is not None:
        calls = write_calls(args.transcript)
        if args.writes:
            print(f"Write 호출 {len(calls)}개")
            for i, (file_path, body) in enumerate(calls):
                print(f"[{i}] {len(body):>6}자 | {file_path}")
            return 0
        matches = [body for file_path, body in calls if args.write_content in file_path]
        if not matches:
            print(f"경로에 '{args.write_content}' 가 포함된 Write 호출이 없다.", file=sys.stderr)
            return 5
        print(matches[-1])
        return 0

    blocks = assistant_texts(args.transcript)
    if not blocks:
        print(
            "assistant 텍스트 블록이 0개다 — 도구 호출만 있었거나 형식이 다르다.",
            file=sys.stderr,
        )
        return 4

    if args.best:
        print(blocks[best_index(blocks)])
        return 0
    if args.index is not None:
        if not 0 <= args.index < len(blocks):
            print(f"인덱스 범위 밖: 0..{len(blocks) - 1}", file=sys.stderr)
            return 2
        print(blocks[args.index])
        return 0

    _print_index(blocks)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
