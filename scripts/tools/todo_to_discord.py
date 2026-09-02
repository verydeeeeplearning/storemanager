#!/usr/bin/env python3
"""docs/회의록/TODO.md 의 '미완료' 표를 Discord Embed로 송출한다.

Discord 메시지 마크다운은 표(`| … |`)를 렌더링하지 않으므로, TODO.md 표를
**담당자별 그룹 Embed**로 변환해 webhook으로 보낸다. TODO.md 는 SSOT로
표 형식을 유지하고, 이 스크립트가 송출용 포맷만 만든다.

- 입력: `docs/회의록/TODO.md` (repo 상대경로, UTF-8)
- 송출: env `DISCORD_TODO_WEBHOOK_URL` (미설정 시 graceful skip — payload만 출력)
- 의존성 없음(파이썬 표준 라이브러리만). GitHub Actions(todo-digest.yml)에서 호출.

로컬 점검: `python scripts/tools/todo_to_discord.py`  (webhook 미설정 → dry-run 출력)
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

# Windows 콘솔(cp949 등)에서도 한글/em-dash 출력이 깨지지 않도록 UTF-8 강제.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass

# 레포 루트 기준 TODO.md 경로 (scripts/ 의 부모).
REPO_ROOT = Path(__file__).resolve().parent.parent
TODO_PATH = REPO_ROOT / "docs" / "회의록" / "TODO.md"

WEBHOOK_ENV = "DISCORD_TODO_WEBHOOK_URL"
EMBED_COLOR = 0x5865F2  # Discord blurple

# 담당자 표시 순서(나머지는 등장 순서로 뒤에 붙는다).
OWNER_ORDER = ["김태환", "김민수", "황동건", "홍진영", "전원"]

# Discord 제한(여유 있게 보수적으로 자른다).
MAX_FIELDS = 25
MAX_FIELD_VALUE = 1024


def parse_meta(lines: list[str]) -> dict[str, str]:
    """상단 메타(최종 갱신·최근 반영 회의)를 뽑는다."""
    meta = {"updated": "", "meeting": ""}
    for line in lines:
        s = line.strip()
        if s.startswith("- **최종 갱신:**"):
            meta["updated"] = s.split("**최종 갱신:**", 1)[1].strip()
        elif s.startswith("- **최근 반영 회의:**"):
            meta["meeting"] = s.split("**최근 반영 회의:**", 1)[1].strip()
    return meta


def parse_open_rows(lines: list[str]) -> list[dict[str, str]]:
    """'## 미완료' 섹션의 표 행을 파싱한다(다음 '## ' 헤더에서 중단)."""
    rows: list[dict[str, str]] = []
    in_section = False
    for line in lines:
        s = line.strip()
        if s.startswith("## 미완료"):
            in_section = True
            continue
        if in_section and s.startswith("## "):
            break  # 다음 섹션(완료 아카이브 등) 시작 → 종료
        if not in_section or not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        # 헤더/구분선 스킵: | No. | … | 또는 |---|
        if not cells or cells[0] in ("No.", "No") or set(cells[0]) <= {"-", ":"}:
            continue
        if len(cells) < 6:
            continue
        rows.append(
            {
                "no": cells[0],
                "task": cells[1],
                "owner": cells[2],
                "meeting": cells[3],
                "due": cells[4],
                "status": cells[5],
            }
        )
    return rows


def group_by_owner(rows: list[dict[str, str]]) -> list[tuple[str, list[dict[str, str]]]]:
    groups: dict[str, list[dict[str, str]]] = {}
    for r in rows:
        groups.setdefault(r["owner"], []).append(r)
    ordered_keys = [o for o in OWNER_ORDER if o in groups]
    ordered_keys += [o for o in groups if o not in OWNER_ORDER]
    return [(k, groups[k]) for k in ordered_keys]


def _truncate(value: str) -> str:
    if len(value) <= MAX_FIELD_VALUE:
        return value
    return value[: MAX_FIELD_VALUE - 1].rstrip() + "…"


def build_embed(meta: dict[str, str], rows: list[dict[str, str]]) -> dict:
    fields = []
    for owner, items in group_by_owner(rows):
        bullet_lines = []
        for it in items:
            tail = " · ".join(p for p in (it["due"], it["status"]) if p and p != "-")
            line = f"• {it['task']}"
            if tail:
                line += f"  ({tail})"
            bullet_lines.append(line)
        fields.append(
            {
                "name": f"◼ {owner} ({len(items)})",
                "value": _truncate("\n".join(bullet_lines)) or "—",
                "inline": False,
            }
        )

    overflow = ""
    if len(fields) > MAX_FIELDS:
        overflow = f"\n…외 담당자 {len(fields) - MAX_FIELDS}명 생략"
        fields = fields[:MAX_FIELDS]

    desc_bits = []
    if meta.get("updated"):
        desc_bits.append(f"최종 갱신 {meta['updated']}")
    if meta.get("meeting"):
        desc_bits.append(meta["meeting"])
    description = " · ".join(desc_bits) + overflow

    return {
        "title": f"📋 내 가게 매니저 — To-Do (미완료 {len(rows)}건)",
        "description": description.strip(),
        "color": EMBED_COLOR,
        "fields": fields,
        "footer": {"text": "docs/회의록/TODO.md · /todo-extract"},
    }


def post(webhook: str, payload: dict) -> None:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        webhook,
        data=data,
        headers={
            "Content-Type": "application/json",
            # Cloudflare가 User-Agent 없는(Python-urllib 기본) 요청을 1010으로 차단하므로 명시.
            "User-Agent": "store-os-todo-digest/1.0 (+github-actions)",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        if resp.status >= 300:
            raise SystemExit(f"Discord webhook 실패: HTTP {resp.status}")


def main() -> int:
    if not TODO_PATH.exists():
        print(f"TODO.md 없음: {TODO_PATH} — skip")
        return 0

    lines = TODO_PATH.read_text(encoding="utf-8").splitlines()
    meta = parse_meta(lines)
    rows = parse_open_rows(lines)
    if not rows:
        print("미완료 항목 없음 — skip")
        return 0

    payload = {"embeds": [build_embed(meta, rows)]}
    webhook = os.environ.get(WEBHOOK_ENV, "").strip()
    if not webhook:
        print(f"{WEBHOOK_ENV} 미설정 — dry-run(payload 출력):")
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    try:
        post(webhook, payload)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        print(f"Discord webhook HTTP {e.code}: {body}", file=sys.stderr)
        return 1
    except urllib.error.URLError as e:
        print(f"Discord webhook 연결 실패: {e.reason}", file=sys.stderr)
        return 1
    print(f"To-Do digest 송출 완료 (미완료 {len(rows)}건).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
