"""QA 스위트가 **테스트마다** 남긴 관측 파일을 합쳐 요약을 만든다.

## 왜 스위트 안에서 합치지 않는가

Playwright 는 테스트가 실패하면 **워커 프로세스를 새로 만든다.** 모듈 수준 배열에 모아
`afterAll` 에서 한 번 쓰면 그 재시작 때 앞서 잰 것이 통째로 사라진다 — 실측 2026-08-24에
a11y 45장을 재고 **7장만** 파일에 남았고, 아무 오류도 나지 않았다. 유실이 조용하다는 것이
이 방식의 문제다(측정이 줄어드는 것은 실패로 보이지 않는다).

그래서 스위트는 화면 하나를 잴 때마다 자기 파일을 쓰고, 합산은 여기서 한다.

## 무엇을 출력하는가

- `docs/qa/screen-states.json` — 화면별 상태(content/empty/degraded)와 근거
- `docs/qa/a11y-findings.json` — 규칙별 위반 집계
둘 다 **커밋한다** — 커버리지 행렬과 리포트가 이 숫자를 인용하기 때문이다. 인용하는 숫자의
출처가 로컬 임시 파일이면 다음 사람이 확인할 수 없다.

⚠️ 원본이 몇 개인지 **세어서 출력한다.** 46장을 기대하는데 7개만 있으면 그것이 보여야 한다.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_ARTIFACTS = _REPO_ROOT / "e2e" / "qa" / ".artifacts"
_DOCS = _REPO_ROOT / "docs" / "qa"

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

EXPECTED_SCREENS = 46


def _load(directory: Path) -> list[dict]:
    if not directory.is_dir():
        return []
    return [
        json.loads(path.read_text(encoding="utf-8")) for path in sorted(directory.glob("*.json"))
    ]


# UUID 는 남긴다 — 시드 ID 는 재현에 필요하고 비밀이 아니다. 그 외의 긴 불투명 세그먼트는
# 가린다(초대 토큰이 여기 해당한다).
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_OPAQUE_MIN = 24


def _mask_url(url: str) -> str:
    """🔒 **커밋되는 산출물에 토큰을 넣지 않는다.**

    `/invite/[token]` 을 실 초대 토큰으로 열기 때문에, 관측 기록의 `url` 에 그 토큰이
    그대로 들어온다(실측 2026-08-24: `/invite/FCXWx7__…`). 로컬 QA DB 전용이라도 토큰은
    토큰이고, 규칙은 "문서와 커밋에 토큰을 넣지 않는다" 다. 시드 UUID 는 재현에 필요하므로
    남기고, **UUID 가 아닌 24자 이상 불투명 세그먼트만** 가린다.
    """
    parts = url.split("/")
    masked = [
        "<redacted>" if len(part) >= _OPAQUE_MIN and not _UUID.match(part) else part
        for part in parts
    ]
    return "/".join(masked)


def _mixed_runs(records: list[dict]) -> dict[str, list[str]]:
    """🥇 **섞인 측정을 조용히 평균 내지 않는다.**

    스위트는 화면마다 자기 파일을 쓴다(워커 재시작에도 유실되지 않게). 그래서 부분
    실행(`-g`)이나 뮤테이션 실행이 **파일 몇 개만** 덮으면 디렉터리에 서로 다른 실행의
    기록이 남는다. 합산기는 그것을 한 번의 측정으로 읽는다.

    🔴 실제로 그랬다(2026-08-24): 뮤테이션으로 일부러 `loading` 으로 만든 `/today` 기록이
       실측과 합산돼 `loading: 1` 이 나왔고, 그 숫자를 리포트에 적기 직전이었다.

    ⚠️ **측정 시각으로는 못 잡는다.** 뮤테이션 실행이 실측 직후라 전체 폭이 5.5분이었고
       전체 실행 자체가 2분이다 — 시간으로는 "다른 실행"과 "같은 실행의 앞뒤"가 겹친다.
       구별해야 하는 것은 시각이 아니라 **어느 실행인지**이므로 `runId` 로 묶는다.

    반환: `{runId: [route, ...]}`. 키가 2개 이상이면 섞였다.
    """
    groups: dict[str, list[str]] = defaultdict(list)
    for record in records:
        groups[record.get("runId") or "<id 없음>"].append(record["route"])
    return {run: sorted(routes) for run, routes in groups.items()}


def _report_mixed(kind: str, groups: dict[str, list[str]]) -> bool:
    if len(groups) <= 1:
        return False
    print(f"  🔴 {kind}: 서로 다른 실행 {len(groups)}개가 섞였다 — 이 합계는 측정이 아니다")
    for run, routes in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        head = ", ".join(routes[:6]) + (" …" if len(routes) > 6 else "")
        print(f"     {run}: {len(routes)}장 ({head})")
    print("     전체를 한 번 다시 돌린 뒤 합산해라 (부분 실행·뮤테이션 뒤에는 필수).")
    return True


def collect_screens() -> int:
    records = _load(_ARTIFACTS / "screens")
    if not records:
        print("  screens/ 가 비어 있다 — frontend project 를 먼저 돌려라")
        return 0
    tally = Counter(record["state"] for record in records)
    stamps = sorted(record.get("measuredAt", "") for record in records)
    groups = _mixed_runs(records)
    payload = {
        "measured": len(records),
        "expected": EXPECTED_SCREENS,
        "measured_from": stamps[0] or None,
        "measured_to": stamps[-1] or None,
        "run_ids": sorted(groups),
        "tally": dict(sorted(tally.items())),
        "screens": [
            {**record, "url": _mask_url(record["url"])}
            for record in sorted(records, key=lambda record: record["route"])
        ],
    }
    out = _DOCS / "screen-states.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"  {out.relative_to(_REPO_ROOT)} — {len(records)}/{EXPECTED_SCREENS}장, {dict(tally)}")
    if len(records) != EXPECTED_SCREENS:
        print(f"  ⚠️ {EXPECTED_SCREENS - len(records)}장이 빠졌다 — 실패로 중단된 실행일 수 있다")
    if _report_mixed("화면 관측", groups):
        return -1
    return len(records)


def collect_a11y() -> int:
    records = _load(_ARTIFACTS / "a11y")
    if not records:
        print("  a11y/ 가 비어 있다 — a11y project 를 먼저 돌려라")
        return 0
    by_rule: dict[str, dict] = defaultdict(lambda: {"impact": "", "routes": [], "nodes": 0})
    per_screen: dict[str, dict] = {}
    for record in records:
        per_screen[record["route"]] = record["counts"]
        for finding in record["findings"]:
            entry = by_rule[finding["ruleId"]]
            entry["impact"] = finding["impact"]
            entry["routes"].append(finding["route"])
            entry["nodes"] += finding["nodes"]
    groups = _mixed_runs(records)
    payload = {
        "measured": len(records),
        "run_ids": sorted(groups),
        "by_rule": {
            rule: {**info, "routes": sorted(set(info["routes"]))}
            for rule, info in sorted(by_rule.items(), key=lambda kv: -kv[1]["nodes"])
        },
        "per_screen": dict(sorted(per_screen.items())),
    }
    out = _DOCS / "a11y-findings.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    blocking = {
        rule: info
        for rule, info in payload["by_rule"].items()
        if info["impact"] in {"critical", "serious"}
    }
    print(f"  {out.relative_to(_REPO_ROOT)} — {len(records)}장 측정, 규칙 {len(by_rule)}종")
    for rule, info in blocking.items():
        routes = len(info["routes"])
        print(f"    {info['impact']:<9} {rule:<24} {info['nodes']:>4}곳 · 화면 {routes}장")
    if _report_mixed("접근성 측정", groups):
        return -1
    return len(records)


def main() -> int:
    print("QA 관측 합산")
    screens = collect_screens()
    a11y = collect_a11y()
    if screens == 0 and a11y == 0:
        print("\n합산할 것이 없다.")
        return 1
    # 🔒 섞인 합계를 exit 0 으로 돌려주지 않는다 — 그러면 그 숫자가 사실로 인용된다.
    if screens < 0 or a11y < 0:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
