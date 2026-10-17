"""F06 지원사업 화면이 **봉투에 실린 것을 다 읽는가** (PLAN_54 C9 Phase 3).

## 🔴 무엇이 있었나 (실측 2026-08-23)

`GrantMatchDTO` 는 점주가 판단할 재료를 **22개** 실어 보낸다. 화면은 그 중 **둘**만
읽었다 — 제목과 요건 판정. 나머지는 전부 왕복해서 도착한 뒤 버려졌다.

특히 셋이 결정적이었다:

· **마감** — 백엔드는 목록을 마감 순으로 **정렬까지 해서** 보낸다. 그런데 날짜가 화면에
  없으니 그 순서는 임의로 보이고, "이번 주에 뭘 해야 하나" 에 답하지 못한다.
· **어느 조건이 안 맞나**(`failed_rules`·`unknown_rules`) — '조건에 맞지 않음' 만으로는
  점주가 고칠 방법이 없다. 연 매출을 안 적어서 못 본 것인지, 지역이 달라서 안 되는
  것인지가 갈린다.
· **출처 링크**(`source_url`) — 이 제품은 접수를 대신 하지 않는다고 화면에 적어 두고
  **어디로 가야 하는지는 말하지 않았다.** 갈 곳 없는 안내는 떠넘기기다.

## 🔒 이 센서가 하는 일

읽지 않는 필드를 **금지하지 않는다.** 안 읽는 것이 옳은 필드도 있다(64자 해시,
우리에게 하는 지시). 대신 **이유와 함께 등재**하게 만든다 — 그래야 계약이 필드를
늘렸을 때 *"보여 줄지 말지"* 를 누군가 한 번은 판단한다. 지금 빠져 있는 것과 일부러
빼 둔 것이 문서상 구별되지 않으면, 다음 사람은 둘 다 "원래 그런 것" 으로 읽는다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_GRANTS_PY = _ROOT / "src" / "infrastructure" / "api" / "grants.py"
_FEATURE_VIEWS = _ROOT / "web" / "lib" / "feature-views.ts"
_GRANT_OPPORTUNITY = _ROOT / "web" / "lib" / "grant-opportunity.ts"
_GRANT_DOSSIER = _ROOT / "web" / "lib" / "grant-dossier.ts"

#: 지원사업 목록을 만드는 웹 함수들. 🔒 **파일 전체를 보지 않는다** — `row.title` 처럼
#: 다른 파서도 쓰는 이름이 있어서, 전체를 보면 그 파서 덕분에 "읽는다"로 잘못 세진다.
_GRANT_FUNCTIONS = (
    "parseGrantView",
    "grantItem",
    "grantBlockReasons",
    "grantDeadlineLine",
    "grantSourceLink",
    "grantBoundaryNote",
)

#: 일부러 읽지 않는 필드와 **그 이유**.
_NOT_SHOWN: dict[str, str] = {
    "matched_rules": (
        "'맞는 조건' 으로 부를 수 없다 — `pass` 는 *공고가 그 조건을 제한하지 않음*"
        "까지 포함한다. 그렇게 부르면 C9 Phase 2 에서 걷어낸 거짓이 되살아난다."
    ),
    "rules": "`failed_rules`·`unknown_rules` 가 같은 사실을 이미 담는다(3필드 중 2를 읽는다).",
    "likelihood_label": (
        "요건 판정의 **다른 이름**이다(기계적 파생). 둘 다 그리면 같은 사실이 두 배지가 "
        "된다. 파생이 아니게 되는 순간을 `test_contract_enum_label_parity` 가 감시한다."
    ),
    "source_version": "64자 해시 — 진단용이지 점주가 읽을 것이 아니다.",
    "source_refs": "`source_url` 한 개와 같은 값이다(생산자: `source_refs=(grant.source_url,)`).",
    "stale_after": "`observed_at`(마지막 확인) + 준비 차단 사유가 같은 질문에 이미 답한다.",
    "is_stale": (
        "참이면 **항상** `source_stale_or_unversioned` 가 차단 사유로 실린다"
        "(`if stale: draft_reasons.append(...)`). 두 번 말하지 않는다."
    ),
    "store_id": "URL 이 이미 매장을 정한다 — 화면에 다시 적으면 소음이다.",
    "status_filter": (
        "🔒 **등재된 공백** — 목록에 판정 필터 UI 가 없다. 필터를 만들면 그것이 이 값의 "
        "첫 소비자이고, 그때 이 줄을 지워야 한다."
    ),
    "profile_watermark": "64자 해시 — 진단용.",
    "forbidden_claims": (
        "**우리에게 하는 지시**이지 점주에게 보여 줄 문장이 아니다. 구 프로토타입 표면은 "
        "이것을 화면에 그대로 쏟아 냈다. 지켜지는지는 코드가 강제한다"
        "(`test_contract_enum_label_parity` 의 금지 주장 검사)."
    ),
    "external_effect_count": "0 고정. 경계 문장(`preparation_boundary`)이 사람 말로 대신한다.",
}


def _dto_fields(class_name: str) -> list[str]:
    """pydantic DTO 의 필드 이름(선언 순서)."""
    tree = ast.parse(_GRANTS_PY.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or node.name != class_name:
            continue
        return [
            stmt.target.id
            for stmt in node.body
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name)
        ]
    return []


def _grant_source() -> str:
    """지원사업 함수들의 본문만 이어 붙인다 — **주석은 걷어낸다.**

    ⚠️ 이 파일의 주석에는 안 읽는 필드 이름이 설명으로 인용돼 있다(`matched_rules` 는
       왜 안 싣는가). 걷어내지 않으면 센서가 자기 설명문을 읽고 "읽는다"로 센다 —
       이 레포가 이미 여러 번 만든 실수다.
    """
    source = _FEATURE_VIEWS.read_text(encoding="utf-8")
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    source = re.sub(r"//[^\n]*", "", source)
    bodies: list[str] = []
    for name in _GRANT_FUNCTIONS:
        match = re.search(rf"^(?:export )?(?:const |function ){name}\b", source, re.MULTILINE)
        assert match is not None, f"`{name}` 을 못 찾았다 — 이름이 바뀌었으면 이 목록도 따라가라."
        rest = source[match.start() :]
        end = rest.find("\n}\n")
        bodies.append(rest[: end if end != -1 else len(rest)])
    return "\n".join(bodies)


def _read_fields(fields: list[str], holder: str, source: str | None = None) -> set[str]:
    body = _grant_source() if source is None else source
    return {field for field in fields if re.search(rf"\b{holder}\.{field}\b", body)}


def _file_source(path: Path) -> str:
    """파일 하나가 통째로 그 화면 것이라 함수로 자르지 않는다 — 주석만 걷어낸다."""
    source = path.read_text(encoding="utf-8")
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", source)


def _detail_source() -> str:
    return _file_source(_GRANT_OPPORTUNITY)


def _dossier_source() -> str:
    return _file_source(_GRANT_DOSSIER)


#: 상세 화면이 일부러 읽지 않는 필드와 **그 이유**.
_DETAIL_NOT_SHOWN: dict[str, str] = {
    "external_id": (
        "🔒 **등재된 공백** — 화면에는 안 싣지만 목록의 링크가 이 값으로도 착지할 수 있다"
        "(`WHERE id::text=%s OR external_id=%s`). 공고번호를 보여 줄 자리가 생기면 지워라."
    ),
    "source_version": "64자 해시 — 진단용이지 점주가 읽을 것이 아니다.",
}


def test_the_grant_detail_reads_or_registers_every_field() -> None:
    """🔴 **상세 화면이 0장이었다** (실측 2026-08-23).

    엔드포인트도 BFF 도 있었는데 그 문을 지나는 사람이 없었다. 이 레포가 F08·F09 에서
    이미 한 번 겪은 모양 그대로다(C7 Phase 2). 화면을 세웠으니 **봉투를 다 읽는지**를
    같이 고정한다 — 화면만 세우고 두 필드만 읽으면, C9 Phase 3 이 목록에서 걷어낸 상태가
    상세에서 그대로 다시 생긴다.
    """
    fields = _dto_fields("GrantOpportunityDTO")
    assert len(fields) == 24, (
        f"`GrantOpportunityDTO` 가 {len(fields)}개다(24개인 줄 알았다). 필드가 늘었으면 "
        f"**보여 줄지 말지**를 판단하고 이 숫자를 함께 고쳐라."
    )
    read = _read_fields(fields, "data", _detail_source())
    assert len(read) >= 15, f"읽는 필드가 {len(read)}개뿐 — 추출이 헛돌면 이 검사는 공허하다."

    unaccounted = [f for f in fields if f not in read and f not in _DETAIL_NOT_SHOWN]
    assert not unaccounted, (
        f"상세가 읽지도 않고 이유도 없는 필드: {unaccounted}. 보여 주거나, "
        f"`_DETAIL_NOT_SHOWN` 에 **왜 안 보여 주는지**를 적어라."
    )
    stale = sorted(set(_DETAIL_NOT_SHOWN) - set(fields))
    assert not stale, f"계약에 없는 필드가 상세 이유 목록에 남아 있다: {stale}."


#: 준비실 화면이 일부러 읽지 않는 필드와 **그 이유** (PLAN_54 C9 Phase 5).
_DOSSIER_NOT_SHOWN: dict[str, str] = {
    "store_id": "셸이 고른 매장 안에서만 열린다 — 화면에 다시 적으면 소음이다.",
    "opportunity_id": (
        "🔒 **등재된 공백** — 공고 상세로 **돌아가는 링크**를 만들 재료다. 지금은 목록으로만"
        " 돌아간다. Phase 6 이 들어가는 문을 만들 때 돌아가는 길도 함께 만든다."
    ),
    "source_ref": "`grants_catalog:<id>` 내부 참조 — 사람이 읽을 것이 아니다.",
    "source_version": "64자 해시. `source_changed` 가 사람 말로 대신한다.",
    "current_source_version": "64자 해시. 위와 같다 — 다른 것은 `source_changed` 가 말한다.",
    "purpose": "고정값(`grant_application_preparation`). '하지 않는 일' 이 사람 말로 대신한다.",
    "consent_ref": (
        "동의 **기록의 참조 문자열**이다. 화면에 적을 것은 동의 여부이지 ref 가 아니다 —"
        " 동의 상태는 Phase 6 이 문을 만들 때 다룬다."
    ),
    "updated_at": "`created_at` + 기록 목록이 '언제 무엇이 있었는가' 를 이미 말한다.",
}


def test_the_dossier_room_reads_or_registers_every_field() -> None:
    """🔴 **준비실은 이 제품에서 가장 깊은 표면인데 웹에 파일이 없었다** (실측 2026-08-23).

    읽기 모델 28필드, 쓰기 6종, 상태 9개, 전용 마이그레이션에 테이블 여섯과 RLS 트리거.
    라우트도 BFF 도 실재하는데 화면이 0장이라 그 전부가 도착한 적이 없다.

    🔒 필드가 많을수록 "화면은 세웠고 두 개만 읽는" 상태가 되기 쉽다 — C9 Phase 3 이
       목록에서 걷어낸 것이 정확히 그 상태였다. 그래서 세우는 것과 **다 읽는 것**을
       같은 커밋에서 고정한다.
    """
    fields = _dto_fields("GrantDossierDTO")
    assert len(fields) == 33, (
        f"`GrantDossierDTO` 가 {len(fields)}개다(33개인 줄 알았다). 필드가 늘었으면 "
        f"**보여 줄지 말지**를 판단하고 이 숫자를 함께 고쳐라."
    )
    read = _read_fields(fields, "data", _dossier_source())
    assert {"parent_preparation", "next_preparations", "preparation_context"} <= read
    assert "fact_eligibility_status" in read
    assert "rejected_result" in read
    assert len(read) >= 18, f"읽는 필드가 {len(read)}개뿐 — 추출이 헛돌면 이 검사는 공허하다."

    unaccounted = [f for f in fields if f not in read and f not in _DOSSIER_NOT_SHOWN]
    assert not unaccounted, (
        f"준비실이 읽지도 않고 이유도 없는 필드: {unaccounted}. 보여 주거나, "
        f"`_DOSSIER_NOT_SHOWN` 에 **왜 안 보여 주는지**를 적어라."
    )
    stale = sorted(set(_DOSSIER_NOT_SHOWN) - set(fields))
    assert not stale, f"계약에 없는 필드가 준비실 이유 목록에 남아 있다: {stale}."


def test_the_dossier_room_reads_the_actions_the_envelope_computed() -> None:
    """🔒 `available_actions` 는 `data` 가 **아니라 봉투**에 있다.

    🔴 파서가 그것을 놓치면 "지금 할 수 있는 일" 이 영원히 비고, 그 빈 줄은 *"막혔다"* 와
       구별되지 않는다. 필드 전수 검사는 `data.*` 만 세므로 이 한 줄을 따로 못박는다.
    """
    source = _dossier_source()
    assert "available_actions" in source, (
        "준비실이 봉투의 조치 목록을 읽지 않는다 — 화면이 상태를 보고 짐작하게 된다."
    )


def test_the_grant_row_reads_or_registers_every_field() -> None:
    fields = _dto_fields("GrantMatchDTO")
    assert len(fields) == 22, (
        f"`GrantMatchDTO` 가 {len(fields)}개다(22개인 줄 알았다). 필드가 늘었으면 "
        f"**보여 줄지 말지**를 판단하고 이 숫자를 함께 고쳐라."
    )
    read = _read_fields(fields, "row")
    assert len(read) >= 10, f"읽는 필드가 {len(read)}개뿐 — 추출이 헛돌면 이 검사는 공허하다."

    unaccounted = [field for field in fields if field not in read and field not in _NOT_SHOWN]
    assert not unaccounted, (
        f"화면이 읽지도 않고 이유도 없는 필드: {unaccounted}. 보여 주거나, "
        f"`_NOT_SHOWN` 에 **왜 안 보여 주는지**를 적어라."
    )


def test_the_grant_list_reads_or_registers_every_read_model_field() -> None:
    fields = _dto_fields("GrantMatchReadModelDTO")
    assert len(fields) == 9, f"`GrantMatchReadModelDTO` 가 {len(fields)}개다(9개인 줄 알았다)."
    read = _read_fields(fields, "data")
    assert len(read) >= 3, f"읽는 필드가 {len(read)}개뿐 — 추출이 헛돌면 이 검사는 공허하다."

    unaccounted = [field for field in fields if field not in read and field not in _NOT_SHOWN]
    assert not unaccounted, f"읽지도 않고 이유도 없는 목록 필드: {unaccounted}."


def test_the_registered_gaps_are_still_real_fields() -> None:
    """🔒 **죽은 등재를 남기지 않는다.**

    이유 목록은 시간이 지나면 계약에 없는 이름을 붙들고 있게 된다. 그러면 목록이
    커지기만 하고 아무 말도 하지 않는 상태가 된다 — 그 상태가 되면 다음 사람은 목록을
    읽지 않는다.
    """
    known = set(_dto_fields("GrantMatchDTO")) | set(_dto_fields("GrantMatchReadModelDTO"))
    assert known, "계약을 못 읽었다 — 이 검사가 공허하다."
    stale = sorted(set(_NOT_SHOWN) - known)
    assert not stale, f"계약에 없는 필드가 이유 목록에 남아 있다: {stale}."


def test_the_three_facts_that_were_missing_are_actually_read() -> None:
    """🔒 위 검사는 집합 연산이라 *"전부 `_NOT_SHOWN` 에 넣기"* 로도 통과한다.

    이 Phase 가 실제로 연 것 셋은 **이름을 박아서** 고정한다 — 마감·안 맞는 조건·출처.
    """
    source = _grant_source()
    for field in ("deadline", "days_to_deadline", "urgent", "failed_rules", "source_url"):
        assert re.search(rf"\brow\.{field}\b", source), f"`{field}` 를 다시 안 읽게 됐다."
    assert "deadline" not in _NOT_SHOWN, (
        "마감을 다시 `_NOT_SHOWN` 에 넣었다 — 이 Phase 가 연 것을 도로 닫는 변경이다."
    )
