"""subagent 보고서 회수기 (`scripts/tools/read_subagent_report.py`).

이 스크립트가 존재하는 이유는 **보고서를 흘린 뒤**에야 필요해진다는 것이다 — 즉 쓰는
시점에 그것이 도는지 확인할 기회가 없다. 그래서 회수 자체의 성질을 여기에 고정한다.

여기서 고정하는 것 7가지:
1. 보고서는 **최장** 블록이지 마지막 블록이 아니다 (유실 사고의 정의상 뒤에 인사말이 붙는다)
2. 깨진 줄이 있어도 앞의 보고서를 읽어낸다 (트랜스크립트는 실행 중 잘린다)
3. 도구 호출·thinking·user 레코드를 본문으로 착각하지 않는다
4. 0 바이트는 "블록 없음"과 **다른 신호**다 (flush 안 됨 ≠ 작업 없음)
5. `--writes` 는 Write 도구 호출의 경로와 길이만 목록으로 낸다 (두 번째 회수 경로)
6. `--write-content` 는 경로 일부가 일치하는 **마지막** Write 의 내용을 낸다
7. 일치하는 Write 가 없으면 종료 코드 5 로 다른 실패와 구별한다
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO_ROOT / "scripts" / "tools" / "read_subagent_report.py"


def _load():
    spec = importlib.util.spec_from_file_location("read_subagent_report", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["read_subagent_report"] = module
    spec.loader.exec_module(module)
    return module


def _assistant(*blocks: dict) -> str:
    return json.dumps({"message": {"role": "assistant", "content": list(blocks)}})


def _text(value: str) -> dict:
    return {"type": "text", "text": value}


def test_it_recovers_the_report_and_ignores_the_trailing_pleasantry(tmp_path: Path) -> None:
    """🔒 최장 블록 — 이 한 줄이 스크립트의 존재 이유다.

    실제 사고의 모양: 보고서를 다 쓰고 그 뒤에 "완료했습니다"를 한 줄 더 뱉는다.
    `--best` 가 '마지막'을 고르도록 짜여 있으면 정확히 그 인사말을 집어 온다 —
    도구가 사고를 **재현**하게 된다. 그래서 양성 대조로 짧은 꼬리를 붙여 둔다.
    """
    module = _load()
    transcript = tmp_path / "t.jsonl"
    transcript.write_text(
        "\n".join(
            [
                _assistant(_text("조사를 시작한다")),
                _assistant(_text("# 보고서\n" + "본문 " * 200)),
                _assistant(_text("완료했습니다.")),
            ]
        ),
        encoding="utf-8",
    )

    blocks = module.assistant_texts(transcript)

    assert len(blocks) == 3
    assert blocks[-1] == "완료했습니다."  # 반환값이 됐던 바로 그것
    assert module.best_index(blocks) == 1
    assert blocks[module.best_index(blocks)].startswith("# 보고서")


def test_a_truncated_line_does_not_hide_the_report(tmp_path: Path) -> None:
    """트랜스크립트는 실행 중 잘린다 — 마지막 반쪽 줄 때문에 앞을 못 읽으면 안 된다."""
    module = _load()
    transcript = tmp_path / "t.jsonl"
    transcript.write_text(
        _assistant(_text("# 보고서 본문")) + "\n" + '{"message": {"role": "assis',
        encoding="utf-8",
    )

    assert module.assistant_texts(transcript) == ["# 보고서 본문"]


def test_it_reads_only_assistant_prose(tmp_path: Path) -> None:
    """도구 호출·thinking·user 발화가 본문으로 섞이면 회수한 보고서가 오염된다."""
    module = _load()
    transcript = tmp_path / "t.jsonl"
    transcript.write_text(
        "\n".join(
            [
                json.dumps({"message": {"role": "user", "content": [_text("이걸 조사해라")]}}),
                _assistant(
                    {"type": "thinking", "thinking": "속으로 생각한 것"},
                    {"type": "tool_use", "id": "x", "name": "Bash", "input": {}},
                    _text("실제 보고서"),
                ),
                json.dumps({"type": "system", "subtype": "hook"}),
            ]
        ),
        encoding="utf-8",
    )

    assert module.assistant_texts(transcript) == ["실제 보고서"]


def test_it_also_reads_the_flat_record_shape(tmp_path: Path) -> None:
    """레코드가 `message` 로 감싸지 않은 판도 있다 — 형식 하나만 알면 조용히 0건이 된다."""
    module = _load()
    transcript = tmp_path / "t.jsonl"
    transcript.write_text(
        json.dumps({"role": "assistant", "content": "문자열 content"}),
        encoding="utf-8",
    )

    assert module.assistant_texts(transcript) == ["문자열 content"]


def test_an_empty_transcript_is_a_distinct_signal(tmp_path: Path, capsys) -> None:
    """🔒 0 바이트 ≠ 블록 0개.

    실측: 파일은 agent 가 끝나거나 **resume 될 때** flush 된다. 실행 중에는 0 바이트라
    "아무것도 안 했다"로 읽히기 쉬운데, 실제로는 메시지를 한 번 보내면 799KB 가 살아났다.
    두 경우를 같은 종료코드로 접으면 사용자는 되살릴 수 있는 것을 포기한다.
    """
    module = _load()
    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    only_tools = tmp_path / "tools.jsonl"
    only_tools.write_text(
        _assistant({"type": "tool_use", "id": "x", "name": "Bash", "input": {}}),
        encoding="utf-8",
    )

    assert module.main([str(empty)]) == 3
    assert "flush" in capsys.readouterr().err

    assert module.main([str(only_tools)]) == 4
    assert module.main([str(tmp_path / "nope.jsonl")]) == 2


def _write(path: str, content: str) -> dict:
    return {
        "type": "tool_use",
        "id": "w",
        "name": "Write",
        "input": {"file_path": path, "content": content},
    }


def _write_transcript(tmp_path: Path) -> Path:
    """Write 호출 셋(같은 파일을 두 번 쓴 경우 포함)과 Write 가 아닌 도구 호출 하나."""
    transcript = tmp_path / "writes.jsonl"
    transcript.write_text(
        "\n".join(
            [
                _assistant(_write("C:/out/report.md", "# 초안")),
                _assistant({"type": "tool_use", "id": "b", "name": "Bash", "input": {"cmd": "ls"}}),
                _assistant(_write("C:/out/notes.md", "메모 본문")),
                _assistant(_write("C:/out/report.md", "# 최종본\n" + "본문 " * 20)),
                _assistant(_text("saved: C:/out/report.md")),
            ]
        ),
        encoding="utf-8",
    )
    return transcript


def test_writes_lists_only_write_tool_calls_with_path_and_length(tmp_path: Path, capsys) -> None:
    """`--writes` — 보고서를 채팅이 아니라 파일로 냈을 때의 두 번째 회수 경로.

    Bash 같은 다른 도구 호출은 목록에 섞이지 않고, 같은 경로를 두 번 쓴 호출은 둘 다 보인다.
    """
    module = _load()
    transcript = _write_transcript(tmp_path)

    assert module.main([str(transcript), "--writes"]) == 0

    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0] == "Write 호출 3개"
    assert [line.split("| ")[1] for line in lines[1:]] == [
        "C:/out/report.md",
        "C:/out/notes.md",
        "C:/out/report.md",
    ]
    assert lines[1].startswith("[0]") and lines[3].startswith("[2]")


def test_write_content_returns_the_last_matching_write(tmp_path: Path, capsys) -> None:
    """같은 파일을 여러 번 썼으면 **마지막** 내용이 최종본이다. 경로는 일부만 맞아도 된다."""
    module = _load()
    transcript = _write_transcript(tmp_path)

    assert module.main([str(transcript), "--write-content", "report"]) == 0

    out = capsys.readouterr().out
    assert out.startswith("# 최종본")
    assert "# 초안" not in out and "메모 본문" not in out  # 양성 대조: 다른 Write 가 섞이지 않는다


def test_write_content_without_a_match_exits_with_code_5(tmp_path: Path, capsys) -> None:
    """🔒 일치하는 Write 가 없음(5)은 0 바이트(3)·블록 없음(4)·없는 파일(2)과 다른 신호다."""
    module = _load()
    transcript = _write_transcript(tmp_path)

    assert module.main([str(transcript), "--write-content", "no-such-file"]) == 5

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "no-such-file" in captured.err
