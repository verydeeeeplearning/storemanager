"""PLAN_66 인수 시나리오(AT-01~16)를 기계가 읽을 수 있게 등재한다 (PLAN_66 §9.2·QA-03).

## 🔴 왜 문서가 아니라 테스트인가

AT-01~16 은 이 계획이 *"고객 업무가 실제로 된다"* 고 말할 수 있는 유일한 근거다.
그런데 2026-09-12 점검 시점에 그 16개는 **산문 표 한 장에만** 있었다. 어떤 테스트
등록부도, 실행 대장도 그 ID 를 알지 못했고, `grep AT-0` 는 실행 대장의 설명 문장
두 줄만 찾아냈다.

⚠️ 이 상태의 위험은 *"아무도 AT 를 통과시켰다고 주장하지 않는다"* 가 아니다. 그 반대다.
개별 시험이 초록이고 브라우저 흐름도 돌아가니, **어느 시나리오가 아직 안 돌았는지
셀 수 있는 자리가 없다.** 이 레포가 이미 아는 모양이다: 발화 0건은 한가함과 구별되지
않는다. 그래서 §9.2 를 `docs/release/plan66/acceptance-tests.json` 에 등재한다.

🔒 이 센서는 **통과를 주장하지 않는다.** QA-03 이 각 시나리오를 실제 출시 증거에
연결하기 전까지 16개 전부 `not_run` 이고, 여기서는 세 가지만 지킨다. 계획서와 대장이
같은 16개를 말하는가. 연결 작업이 실재하는가. 그리고 **선행 작업이 안 끝났는데
`passed` 로 올리지 않았는가.**

🥇 양성 대조를 함께 둔다. §9.2 파서가 빗나가면 위 단언이 전부 공허하게 통과한다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
_PLAN = _ROOT / "docs" / "plans" / "PLAN_66_franchise_b2b_commercial_readiness.md"
_REGISTRY = _ROOT / "docs" / "release" / "plan66" / "acceptance-tests.json"
_STATUS = _ROOT / "docs" / "release" / "plan66" / "implementation-status.json"

#: §12.2 가 선언한 실행 증거 상태 어휘. 대장이 임의 값을 쓰면 판정이 새 뜻을 얻는다.
_STATUS_VOCABULARY = {"not_run", "failed", "blocked", "passed", "superseded"}

_ROW = re.compile(r"^\| (AT-\d{2}) ([^|]+?) \|([^|]*)\|([^|]*)\|([^|]*)\|\s*$", re.M)


def _plan_rows() -> list[tuple[str, str]]:
    """§9.2 표에서 (ID, 제목) 을 읽는다."""
    body = _PLAN.read_text(encoding="utf-8")
    section = body.split("### 9.2 시나리오별 완료 조건")[1].split("### 9.3")[0]
    return [(m[0], m[1].strip()) for m in _ROW.findall(section)]


def _registry() -> dict[str, Any]:
    return json.loads(_REGISTRY.read_text(encoding="utf-8"))


def _task_status() -> dict[str, str]:
    doc = json.loads(_STATUS.read_text(encoding="utf-8"))
    return {task["id"]: task["status"] for task in doc["tasks"]}


def test_the_plan_parser_is_not_blind() -> None:
    """🥇 **양성 대조.** 표 서식이 바뀌면 아래 단언이 0건을 비교하며 통과한다."""
    rows = _plan_rows()

    assert len(rows) == 16, f"§9.2 에서 {len(rows)}행만 읽었다. 표 서식이 바뀌었나?"
    assert all(title for _, title in rows), "제목이 빈 행이 있다. 파서가 열을 잘못 잡았다"


def test_every_plan_scenario_has_exactly_one_registry_row() -> None:
    """계획서와 대장이 같은 16개를 말해야 한다."""
    plan_ids = [at_id for at_id, _ in _plan_rows()]
    registry_ids = [item["id"] for item in _registry()["acceptance_tests"]]

    assert registry_ids == plan_ids, (
        "§9.2 와 인수 시나리오 대장이 어긋난다. 한쪽만 고치면 다음 사람이 "
        f"둘 중 어느 쪽이 정본인지 알 수 없다.\n  계획서: {plan_ids}\n  대장:   {registry_ids}"
    )


def test_registry_titles_match_the_plan() -> None:
    """제목이 갈라지면 같은 ID 가 서로 다른 시나리오를 뜻하게 된다."""
    plan = dict(_plan_rows())
    drift = {
        item["id"]: (plan[item["id"]], item["title"])
        for item in _registry()["acceptance_tests"]
        if plan.get(item["id"]) != item["title"]
    }

    assert not drift, "§9.2 의 제목과 대장의 제목이 다르다:\n  " + "\n  ".join(
        f"{at}: 계획서={a!r} 대장={b!r}" for at, (a, b) in sorted(drift.items())
    )


def test_every_linked_task_exists_in_the_implementation_registry() -> None:
    """연결 작업이 실재해야 아래 선행 조건 검사가 의미를 갖는다."""
    known = _task_status()
    unknown: dict[str, list[str]] = {}
    for item in _registry()["acceptance_tests"]:
        missing = [t for t in item["linked_tasks"] if t not in known]
        if missing:
            unknown[item["id"]] = missing

    assert not unknown, (
        "인수 시나리오가 실행 대장에 없는 작업을 가리킨다. 작업 ID 가 바뀌었거나 "
        f"오타다:\n  {unknown}"
    )
    assert all(item["linked_tasks"] for item in _registry()["acceptance_tests"]), (
        "연결 작업이 빈 시나리오가 있다. 빈 목록은 아래 선행 조건 검사를 무력화한다"
    )


def test_no_scenario_claims_pass_before_its_tasks_are_complete() -> None:
    """🔴 **가장 굵은 경계다.** 작업이 안 끝났는데 인수 통과를 주장할 수 없다."""
    status = _task_status()
    premature: dict[str, list[str]] = {}
    for item in _registry()["acceptance_tests"]:
        assert item["status"] in _STATUS_VOCABULARY, (
            f"{item['id']} 의 상태 {item['status']!r} 는 §12.2 가 선언한 값이 아니다"
        )
        if item["status"] != "passed":
            continue
        pending = [t for t in item["linked_tasks"] if status.get(t) != "complete"]
        if pending:
            premature[item["id"]] = pending

    assert not premature, (
        "선행 작업이 완료되지 않았는데 인수 시나리오를 passed 로 올렸다. 작업을 먼저 "
        f"끝내거나 상태를 되돌려라:\n  {premature}"
    )


def test_a_passed_scenario_carries_evidence() -> None:
    """수치 없는 통과 주장은 다음 사람이 확인할 수 없다."""
    bare = [
        item["id"]
        for item in _registry()["acceptance_tests"]
        if item["status"] == "passed" and not item["evidence"]
    ]

    assert not bare, f"증거 없이 passed 로 적힌 인수 시나리오가 있다: {bare}"
