"""계획서를 쓰면 **레지스트리에 꽂혔는가** (`PLAN_00_index.md §1.1`).

## 왜 이 센서가 필요한가

`AGENTS.md` 의 "다음 작업 찾기" 4단계는 **레지스트리에서 출발한다.** 그래서 계획서가
레지스트리에 없으면 그 작업은 라우팅에 **존재하지 않는다** — 파일이 있어도 아무도 못 찾는다.

이 실패는 이 레포에서 **두 번** 일어났다:

| 언제 | 무엇 |
|---|---|
| 2026-08-17 | `PLAN_48`·`PLAN_49` 행이 없어, 4단계가 **한 달 전 작업(PLAN_40 WP4)에 착지**했다 |
| 2026-08-19 | `PLAN_52` 가 6 Phase 를 구현·검증·push 하고도 행이 없었다 (인수인계 준비 중 발견) |

첫 번째 때 레지스트리에 *"계획서를 쓰는 것과 그것을 레지스트리에 꽂는 것은 별개의 일이다"*
라는 정정 문단이 추가됐다. **그리고 두 달 뒤 같은 일이 또 일어났다.**
🔒 주의로는 재발을 못 막는다 — 그것이 이 파일이 존재하는 이유다.

## 레지스트리가 쓰는 표기

행 id 는 단일(`| PLAN_49 |`)일 수도 **범위**(`| PLAN_05~05B |`·`| PLAN_08~23 |`)일 수도 있다.
범위를 펼치지 않으면 14개가 거짓 양성으로 뜬다.
"""

from __future__ import annotations

import re
from pathlib import Path

_PLANS_DIR = Path(__file__).resolve().parents[2] / "docs" / "plans"
_REGISTRY = _PLANS_DIR / "PLAN_00_index.md"

_PLAN_FILE = re.compile(r"^(PLAN_\d+[A-Z]?)_.*\.md$")
_ROW_ID = re.compile(r"^\|\s*(PLAN_\d+[A-Z]?)(?:~(\d+[A-Z]?))?\s*\|")

_FOLDED_INTO_NEIGHBOURING_ROWS = frozenset(
    {
        "PLAN_07",  # Phase 2 총괄 — 개별 행 대신 `PLAN_08~23` 묶음 행이 상태를 말한다
        "PLAN_32A",  # PLAN_32 의 하위 계획(인입 품질). 상태는 PLAN_32 행이 소유한다
        "PLAN_32B",  # PLAN_32 의 하위 계획(공식 코퍼스). 위와 같다
    }
)
"""자기 행이 없지만 **이웃 행이 상태를 소유하는** 계획서.

⚠️ 새 계획서를 여기 넣기 전에 물어라 — *"이 계획의 gate_status 를 누가 말하나?"* 에
답할 이웃 행이 실제로 있어야 한다. 없으면 행을 만드는 것이 맞다. 이 목록은 면제가 아니라
**소유권 이전 선언**이다.
"""


def _plan_ids_on_disk() -> set[str]:
    return {m.group(1) for p in _PLANS_DIR.glob("PLAN_*.md") if (m := _PLAN_FILE.match(p.name))}


_TABLE_HEADER = "| plan_id |"


def _table_rows() -> list[str]:
    """**§1.1 표 안의 데이터 행만** 돌려준다.

    🔴 이 범위 제한이 이 파일의 두 번째 교훈이다(2026-09-04). 예전에는 파일 전체에서
    `| PLAN_` 로 시작하는 줄을 셌는데, 그러면 두 가지가 조용히 통과한다.

    첫째, §4 '문서 세트 맵' 은 3열짜리 **역할 지도**인데 행 머리가 같은 모양이라
    등재로 잡혔다. 즉 계획이 §1.1 에 없어도 §4 에 이름만 있으면 초록이었다.

    둘째, 실제로 그 일이 일어났다. `PLAN_58`~`PLAN_63` 여섯 행이 §1.1 이 아니라
    **`### 1.1.1` 제목 아래**에 있었고, `AGENTS.md` 의 4단계가 읽는 표에는 최신 6개가
    없었다. 구 센서는 그 여섯을 등재로 셌다.
    """
    rows: list[str] = []
    seen_header = False
    for line in _REGISTRY.read_text(encoding="utf-8").splitlines():
        if not seen_header:
            seen_header = line.startswith(_TABLE_HEADER)
            continue
        if line.startswith("|---"):
            continue
        if not line.startswith("|"):
            break  # 표가 끝났다. 그 뒤의 같은 모양은 다른 표다.
        rows.append(line)
    return rows


def _cells(row: str) -> list[str]:
    return [c.strip() for c in row.strip().strip("|").split("|")]


def _registered_ids() -> set[str]:
    """행 id 를 펼쳐 반환한다. `PLAN_08~23` → PLAN_08 … PLAN_23."""
    covered: set[str] = set()
    for line in _table_rows():
        m = _ROW_ID.match(line)
        if m is None:
            continue
        start, end = m.group(1), m.group(2)
        covered.add(start)
        if end is None:
            continue
        lo = int(re.sub(r"\D", "", start))
        hi = int(re.sub(r"\D", "", end))
        covered.update(f"PLAN_{n:02d}" for n in range(lo, hi + 1))
        covered.add(f"PLAN_{end}" if end[0].isdigit() else end)
    return covered


def test_enumeration_is_not_vacuous() -> None:
    """양성 대조 — 어느 한쪽이 비면 아래 단언이 공허하게 통과한다.

    파일명 규칙이나 행 표기가 바뀌면 "누락 없음" 과 "아무것도 못 읽음" 이 같은 초록이 된다.
    """
    on_disk, registered = _plan_ids_on_disk(), _registered_ids()
    assert len(on_disk) >= 40, f"계획서를 {len(on_disk)}개만 찾았다 — 파일명 매칭이 깨졌다"
    assert len(registered) >= 40, f"레지스트리 행을 {len(registered)}개만 찾았다 — 행 매칭이 깨졌다"

    # 🔴 **2026-09-05 (SENSOR-5): 이 앵커는 `PLAN_52` 리터럴이었고 11개 뒤처져 있었다.**
    #    공허 통과를 막으려고 둔 앵커가 스스로 낡으면, 그 앵커는 *"가장 최근 계획서가
    #    보인다"* 가 아니라 *"11개 전의 계획서가 보인다"* 를 확인한다. 리터럴을 쓰지 않고
    #    디스크에서 가장 큰 번호를 계산해 앵커로 삼는다. 그러면 낡을 수 없다.
    newest = max(on_disk, key=lambda plan_id: int(re.sub(r"\D", "", plan_id)))
    assert newest in registered, (
        f"가장 최근 계획서 {newest} 가 레지스트리에서 안 보인다 — 이 센서 자체가 대상을 "
        "놓치고 있다"
    )


def test_every_plan_document_has_a_registry_row() -> None:
    """`docs/plans/PLAN_NN_*.md` 는 전부 레지스트리에 행이 있어야 한다."""
    unregistered = _plan_ids_on_disk() - _registered_ids() - _FOLDED_INTO_NEIGHBOURING_ROWS
    assert not unregistered, (
        f"계획서는 있는데 레지스트리 행이 없다: {sorted(unregistered)}.\n"
        "`docs/plans/PLAN_00_index.md §1.1 Active Plan Registry` 에 행을 추가하라 "
        "(`doc_status`·`implementation_status`·`gate_status`·`blocking_gate`·`next_action`). "
        "행이 없으면 `AGENTS.md` 의 결정론적 4단계가 이 계획을 **찾지 못한다** — "
        "파일이 있어도 라우팅에는 존재하지 않는다.\n"
        "이웃 행이 상태를 소유하는 하위 계획이라면 `_FOLDED_INTO_NEIGHBOURING_ROWS` 에 "
        "그 이웃을 주석으로 밝히고 등재하라."
    )


_GATE_STATUS = frozenset({"Open", "Blocking", "Passed", "Waived", "Superseded", "Closed"})
_DOC_STATUS = ("Draft", "Proposed", "Accepted", "Applied", "Superseded", "Archived")

_STATUS_DIVERGENCE_UNRESOLVED: dict[str, str] = {}
"""계획서와 레지스트리가 서로 다른 doc_status 를 말하는데 **아직 해소하지 않은** 것.

🔒 면제가 아니라 **미해소 선언**이다. 여기 넣으려면 왜 지금 판정할 수 없는지 적어야 한다.
   판정에 사람의 결정이 필요하면 그 사실이 곧 이유다. 반대로 판정할 수 있으면 넣지 말고
   둘 중 하나를 고쳐라.

⚠️ 이 목록을 비우는 것이 목표다. 항목이 늘면 레지스트리가 상태를 말하는 자리로서
   신뢰를 잃는다.

✅ **2026-09-05 에 비었다.** 등재돼 있던 `PLAN_45`·`PLAN_60` 은 둘 다 *"승인 없이 실행된
   것인지 계획서가 낡은 것인지 코드로 판정할 수 없다"* 는 이유였다. 사용자가 그 판정을
   내렸다 - 레지스트리가 참이고 계획서 머리말이 낡았다. 그래서 머리말을 실제 진척으로
   고쳤고 두 항목을 지웠다. 아래 `test_the_register_does_not_outlive_the_divergence` 가
   되살아나는 것을 막는다.
"""


def _declared_doc_status(path: Path) -> str | None:
    """계획서 본문이 선언한 doc_status 어휘. 선언하지 않았으면 None.

    두 표기를 다 받는다. 표 행(`| 상태 | ... |`)과 머리말 줄(`**Status**: ...`)이다.
    ⚠️ 많은 계획서는 이 자리에 doc_status 가 아니라 **구현 상태**(`Complete`,
    `In Progress`)를 적는다. 그런 문서는 대조 대상이 아니므로 None 을 돌려준다.
    """
    text = path.read_text(encoding="utf-8")
    m = re.search(r"^\|\s*상태\s*\|\s*(.+?)\s*\|\s*$", text, re.M)
    if m is None:
        m = re.search(r"^\*{0,2}Status\*{0,2}\s*:?\s*(.+?)\s*$", text, re.M)
    if m is None:
        return None
    value = m.group(1).replace("*", "").strip().lstrip(":").strip()
    return next((word for word in _DOC_STATUS if value.startswith(word)), None)


def test_the_registry_is_one_contiguous_table() -> None:
    """🚨 **정본 RED**: 표가 조각나면 그 조각은 라우팅 밖으로 나간다 (2026-09-04).

    실제로 그랬다. `PLAN_46` 과 `PLAN_47` 사이에 빈 줄이 하나 있어 표가 둘로 갈렸고,
    `PLAN_58`~`PLAN_63` 여섯 행은 아예 `### 1.1.1` 제목 아래에 있었다. `AGENTS.md` 의
    다음 작업 4단계가 읽는 표에 **최신 계획 6개가 없었다.**
    """
    rows = _table_rows()
    assert len(rows) >= 45, f"§1.1 표에서 행을 {len(rows)}개만 읽었다. 표 범위 판정이 깨졌다"

    malformed = [_cells(r)[0] for r in rows if len(_cells(r)) != 8]
    assert not malformed, (
        f"열 수가 8이 아닌 행: {malformed}. 표가 깨지면 아래 열 검사가 엉뚱한 칸을 읽는다."
    )

    # 🔒 여기도 리터럴을 쓰지 않는다. 같은 이유다(SENSOR-5).
    ids = _registered_ids()
    newest = max(_plan_ids_on_disk(), key=lambda plan_id: int(re.sub(r"\D", "", plan_id)))
    assert newest in ids, (
        f"가장 최근 계획 {newest} 가 §1.1 표 안에 없다. 표 밖(예: §1.1.1 아래)에 있으면 "
        "파일에는 보이지만 라우팅에는 존재하지 않는다."
    )


def test_every_gate_status_is_a_declared_value() -> None:
    """🚨 **정본 RED**: `gate_status` 는 `AGENTS.md` 4단계가 읽는 **유일한 열**이다.

    1단계가 `gate_status=Blocking` 행을 찾으므로, 이 열에 열거값 밖의 값이 들어가면 그
    행은 차단 목록에서 조용히 사라진다. 굵게 표시(`**Blocking**`)는 허용하되 값 자체는
    열거값이어야 한다.
    """
    offenders = []
    for row in _table_rows():
        cells = _cells(row)
        if len(cells) != 8:
            continue
        value = cells[3].replace("*", "").strip()
        if value not in _GATE_STATUS:
            offenders.append(f"{cells[0]}: {value!r}")

    assert not offenders, (
        f"`gate_status` 가 열거값 밖이다: {offenders}. 허용값은 {sorted(_GATE_STATUS)} 다. "
        "값을 늘려야 한다면 이 집합과 §1.1 표 아래 범례를 **함께** 고쳐라."
    )


def test_the_legend_declares_every_gate_status_in_use() -> None:
    """🔒 범례가 데이터보다 낡지 않게 한다.

    한때 범례는 `Open / Blocking / Passed / Waived / Superseded` 였고 표는 `Closed` 를
    쓰고 있었다. 범례가 산문이라 아무도 그 차이를 보지 못했다.
    """
    body = _REGISTRY.read_text(encoding="utf-8")
    legend = [line for line in body.splitlines() if line.startswith("- `gate_status`")]
    assert len(legend) == 1, f"`gate_status` 범례 줄이 {len(legend)}개다(기대 1)"

    used = {_cells(r)[3].replace("*", "").strip() for r in _table_rows() if len(_cells(r)) == 8}
    missing = sorted(value for value in used if value not in legend[0])
    assert not missing, (
        f"표가 쓰는 값 {missing} 가 범례에 없다. 범례는 표를 설명하는 문장이지 "
        "표와 별개의 주장이 아니다."
    )


def test_registry_doc_status_matches_the_plan_document() -> None:
    """🚨 **정본 RED**: 상태를 말하는 자리가 둘이면 둘이 갈라진다 (2026-09-04).

    계획서 본문과 레지스트리 행이 서로 다른 `doc_status` 를 말하는 일이 실제로 있었다.
    그러면 *"이 계획이 승인됐는가"* 에 대한 답이 어느 문서를 열었느냐에 달린다.

    🔒 **doc_status 어휘를 선언한 문서만 대조한다.** 많은 계획서는 그 자리에 구현 상태를
       적는데(`Complete`, `In Progress`), 그것은 다른 질문에 대한 답이므로 비교 대상이
       아니다. 그 사실 자체는 §1.1 범례가 적는다.
    """
    rows = {_cells(r)[0]: _cells(r)[1].replace("*", "").strip() for r in _table_rows()}
    compared, mismatched = 0, []

    for path in sorted(_PLANS_DIR.glob("PLAN_*.md")):
        m = _PLAN_FILE.match(path.name)
        if m is None or m.group(1) not in rows:
            continue
        declared = _declared_doc_status(path)
        if declared is None:
            continue
        compared += 1
        registry = rows[m.group(1)].split()[0] if rows[m.group(1)] else ""
        if declared != registry:
            mismatched.append(f"{m.group(1)}: 문서={declared} / 레지스트리={registry}")

    # 🔒 양성 대조. 대조 대상이 0이면 아래 단언이 공허하다.
    assert compared >= 10, f"doc_status 를 선언한 계획서를 {compared}개만 찾았다. 파서가 죽었다"

    unresolved = {name.split(":")[0] for name in mismatched}
    surprises = sorted(unresolved - set(_STATUS_DIVERGENCE_UNRESOLVED))
    assert not surprises, (
        f"계획서와 레지스트리의 doc_status 가 새로 갈라졌다: "
        f"{[m for m in mismatched if m.split(':')[0] in surprises]}. 둘 중 하나를 고치거나, "
        "지금 판정할 수 없다면 `_STATUS_DIVERGENCE_UNRESOLVED` 에 **이유와 함께** 등재하라."
    )


def test_the_divergence_register_does_not_outlive_the_divergence() -> None:
    """🔒 미해소 목록이 문제보다 오래 살아남지 않게 한다.

    해소했는데 등재가 남으면, 다음에 같은 계획이 다시 갈라져도 근거 없이 면제된다.
    """
    rows = {_cells(r)[0]: _cells(r)[1].replace("*", "").strip() for r in _table_rows()}
    still_diverging = set()
    for path in sorted(_PLANS_DIR.glob("PLAN_*.md")):
        m = _PLAN_FILE.match(path.name)
        if m is None or m.group(1) not in rows:
            continue
        declared = _declared_doc_status(path)
        if declared is None:
            continue
        if declared != (rows[m.group(1)].split()[0] if rows[m.group(1)] else ""):
            still_diverging.add(m.group(1))

    stale = sorted(set(_STATUS_DIVERGENCE_UNRESOLVED) - still_diverging)
    assert not stale, (
        f"등재된 미해소 항목이 이미 해소됐다: {stale}. `_STATUS_DIVERGENCE_UNRESOLVED` 에서 지워라."
    )


def test_folded_plans_still_exist() -> None:
    """면제 목록이 실물보다 오래 살아남지 않게 한다."""
    on_disk = _plan_ids_on_disk()
    stale = {name for name in _FOLDED_INTO_NEIGHBOURING_ROWS if name not in on_disk}
    assert not stale, (
        f"등재된 하위 계획 파일이 사라졌다: {sorted(stale)}. "
        "`_FOLDED_INTO_NEIGHBOURING_ROWS` 에서도 지워라 — "
        "남겨 두면 다음에 같은 번호가 재사용될 때 근거 없이 면제된다."
    )


# ---------------------------------------------------------------------------
# 계획서 머리말이 "아직 시작 안 했다" 인데 레지스트리는 완료를 기록한다 (2026-09-04)
# ---------------------------------------------------------------------------

_DONE_MARKERS = ("Complete", "착지", "GREEN")
_NOT_STARTED_MARKERS = ("착수 승인 대기", "착수 대기", "미착수")

_HEADER_SAYS_NOT_STARTED_UNRESOLVED: dict[str, str] = {}
"""머리말과 레지스트리가 정면으로 어긋난 계획 (2026-09-04 실측 3건, 2026-09-05 해소).

🔴 이 셋은 `doc_status` 가 양쪽 다 `Draft` 라서 어휘 대조를 그대로 통과한다. 즉 위쪽
   `test_registry_doc_status_matches_the_plan_document` 는 이 모순을 볼 수 없다.
   독립 검토가 이 사각지대를 찾았다.

✅ **2026-09-05 에 비었다.** 등재 사유는 *"승인이 사람의 사실이라 코드로 판정할 수 없다"*
   였다. 사용자가 그 판정을 내렸다 - 세 계획 모두 실제로 진행됐고 머리말이 낡은 쪽이다.
   `PLAN_54`·`PLAN_61`·`PLAN_62` 머리말을 레지스트리가 적는 진척으로 고쳤다.

⚠️ 셋 다 **완료가 아니다.** 잔여가 각각 남아 있으므로 머리말은 그 잔여도 함께 적는다
   (`PLAN_61` 은 Phase 8.5, `PLAN_62` 는 Phase 7). 머리말에 완료만 적으면 다음 사람이
   남은 일을 못 본다.
"""

_HEADER_STATE_PATTERNS = (
    re.compile(r"^\|\s*상태\s*\|(.+?)\|", re.M),
    re.compile(r"\*\*Status\*\*\s*:\s*(.+)"),
    re.compile(r"\*\*상태\*\*\s*:\s*(.+)"),
)
"""계획서 머리말이 상태를 적는 **세 가지** 형식.

🔴 처음에는 표 형식 하나만 읽었고, 그러면 66개 중 13개만 대상이 된다(실측 2026-09-04).
   나머지 53개는 규칙 밖으로 조용히 빠진다. 형식이 여럿인 것을 모르면 센서는
   *"위반 없음"* 이 아니라 **"거의 아무것도 보지 않음"** 이 된다.

⚠️ 그래도 7개는 어느 형식도 쓰지 않아 여전히 규칙 밖이다
   (`PLAN_33`·`40`·`41`·`42`·`43`·`47`·`63`). 그 공백을 아래 대조가 수치로 고정한다.
"""


def _implementation_status_by_id() -> dict[str, str]:
    found: dict[str, str] = {}
    for row in _table_rows():
        cells = _cells(row)
        if len(cells) >= 3 and cells[0].startswith("PLAN_"):
            found[cells[0]] = cells[2]
    return found


def _header_state(path: Path) -> str | None:
    """계획서 머리말 표의 `상태` 칸. 없으면 None."""
    head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:20])
    for pattern in _HEADER_STATE_PATTERNS:
        match = pattern.search(head)
        if match:
            return match.group(1).strip()
    return None


def _plans_whose_header_denies_the_registry() -> dict[str, tuple[str, str]]:
    statuses = _implementation_status_by_id()
    found: dict[str, tuple[str, str]] = {}
    for path in sorted(_PLANS_DIR.glob("PLAN_*.md")):
        match = re.match(r"(PLAN_\d+)", path.name)
        if match is None or match.group(1) not in statuses:
            continue
        plan_id = match.group(1)
        state = _header_state(path)
        impl = statuses[plan_id]
        if state is None:
            continue
        if any(d in impl for d in _DONE_MARKERS) and any(n in state for n in _NOT_STARTED_MARKERS):
            found[plan_id] = (state, impl)
    return found


def test_the_header_state_reader_is_not_blind() -> None:
    """🔒 양성·음성 대조. 머리말을 못 읽으면 아래 규칙이 공허하게 통과한다."""
    statuses = _implementation_status_by_id()
    assert len(statuses) >= 40, f"레지스트리 행을 {len(statuses)}개만 읽었다"

    read = [
        path.name
        for path in sorted(_PLANS_DIR.glob("PLAN_*.md"))
        if _header_state(path) is not None
    ]
    assert len(read) >= 55, (
        f"머리말 상태를 {len(read)}개 계획서에서만 읽었다. 실측 대상은 59개다. "
        "형식이 하나 더 생겼는데 못 읽고 있을 수 있다."
    )

    for planted in (
        "# X\n\n| 항목 | 내용 |\n|---|---|\n| 상태 | Draft - 착수 승인 대기 |\n",
        "# X\n\n**Status**: Draft - 착수 승인 대기\n",
        "# X\n\n**상태**: Draft - 착수 승인 대기\n",
    ):
        found = next(
            (m.group(1).strip() for p in _HEADER_STATE_PATTERNS if (m := p.search(planted))),
            None,
        )
        assert found == "Draft - 착수 승인 대기", f"심어 둔 머리말 형식을 못 읽는다: {planted!r}"

    assert not any(p.search("# X\n\n본문만 있다\n") for p in _HEADER_STATE_PATTERNS), (
        "없는 머리말에 값을 만든다"
    )


def test_no_plan_header_denies_progress_the_registry_records() -> None:
    """🚨 **정본 RED**: 머리말이 '착수 대기' 인데 레지스트리가 완료를 적으면 안 된다.

    이 모순은 `doc_status` 대조를 그대로 통과한다. 양쪽 다 `Draft` 이기 때문이다. 그런데
    다음 작업을 고르는 4단계는 레지스트리를 읽고, 계획서를 여는 사람은 머리말을 읽는다.
    둘이 반대를 말하면 **누가 무엇을 근거로 삼았는지에 따라 결론이 갈린다.**
    """
    surprises = sorted(
        f"{plan_id}: 머리말 {state!r} / 레지스트리 {impl[:60]!r}"
        for plan_id, (state, impl) in _plans_whose_header_denies_the_registry().items()
        if plan_id not in _HEADER_SAYS_NOT_STARTED_UNRESOLVED
    )
    assert not surprises, (
        f"머리말과 레지스트리가 정면으로 어긋난다: {surprises}. "
        "낡은 쪽을 고쳐라. 어느 쪽이 참인지 코드로 판정할 수 없다면 이유와 함께 "
        "`_HEADER_SAYS_NOT_STARTED_UNRESOLVED` 에 등재하라."
    )


def test_the_header_register_does_not_outlive_the_contradiction() -> None:
    """🔒 모순이 풀렸는데 등재가 남으면, 다음에 같은 계획이 다시 어긋나도 조용하다."""
    stale = sorted(
        set(_HEADER_SAYS_NOT_STARTED_UNRESOLVED) - set(_plans_whose_header_denies_the_registry())
    )
    assert not stale, (
        f"등재된 모순이 이미 해소됐다: {stale}. `_HEADER_SAYS_NOT_STARTED_UNRESOLVED` 에서 지워라."
    )
