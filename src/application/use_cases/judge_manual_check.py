"""점검 사진 판정 — append-only 로그에 한 줄 쌓는다 (PLAN_57 Phase 2).

증빙(`manual_checks`)은 손대지 않는다. 전이 규칙은 도메인이 소유하고
(`src/domain/value_objects/manual_check.py`), 여기서는 **지금 상태를 읽어** 그 규칙에
물은 뒤 결과를 적는다. 포트에만 의존한다.

## 🔒 왜 `store_id` 를 인자로 받지 않는가

증빙 행이 이미 자기 매장을 알고 있다. 호출자가 따로 넘기게 하면 *"다른 매장 id 를 적어
넣으면 어떻게 되나"* 라는 질문이 생기고, 그 답이 코드 어딘가에 있어야 한다.
받지 않으면 그 질문 자체가 없다.

## ⚠️ "지금 상태"를 세는 곳이 둘이 되지 않게

화면 봉투도 같은 값을 계산한다(`operations.py`). 그래서 그 규칙을
`effective_manual_check_status` 하나로 두고 양쪽이 부른다 — 두 곳에서 세면 언젠가
갈리고, 갈린 쪽이 맞는지 알 방법이 없다([[upsert-tests-half-the-code]]).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from uuid import uuid4

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import Row, StateRepository, TenantScope
from src.domain.value_objects.manual_check import ManualCheckStatus, judge_manual_check

#: 판정 로그 테이블. 증빙 테이블과 **다른 이름**이라는 것이 이 설계의 요점이다.
JUDGMENT_ENTITY = "manual_check_judgments"
EVIDENCE_ENTITY = "manual_checks"


def _order_key(row: Row) -> tuple[Any, str]:
    """최신 판정을 고르는 순서.

    🔒 `judged_at` 만으로 고르지 않는다 — 같은 트랜잭션에서 두 줄이 들어가면
       `now()` 가 같아 순서가 **비결정적**이 된다. `id` 로 tie-break 한다.
       SQL 인덱스(`manual_check_judgments_latest_idx`)도 같은 순서로 잡혀 있다.
    """
    return (row["judged_at"], str(row["id"]))


def latest_manual_check_judgment(judgments: Sequence[Row]) -> Row | None:
    """가장 최근 판정 행. 판정이 없으면 `None`.

    🔒 최신을 고르는 규칙은 이 함수 하나가 가진다. 봉투가 판정 사유(`note`)를 읽을 때도
       상태와 같은 행을 읽어야 한다. 사유만 따로 고르면 상태는 `PASS` 인데 사유는 이전
       `INVALID` 의 것이 나오는 식으로 갈린다.
    """
    return max(judgments, key=_order_key) if judgments else None


def effective_manual_check_status(evidence: Row, judgments: Sequence[Row]) -> str:
    """증빙의 **지금 상태** — 판정이 있으면 최신 판정, 없으면 제출 상태.

    ⚠️ 제출 상태가 비어 있으면 `received` 로 본다. 증빙은 있는데 상태가 없는 것은
       *"아직 아무 말도 없다"* 이지 오류가 아니다.
    """
    latest = latest_manual_check_judgment(judgments)
    if latest is not None:
        return str(latest["judgment"])
    return str(evidence.get("status") or ManualCheckStatus.RECEIVED.value)


def overlay_manual_check_judgments(
    evidence_rows: Sequence[Row],
    *,
    repo: StateRepository,
    scope: TenantScope,
    judgment_filters: Mapping[str, Any],
) -> list[Row]:
    """증빙 행들의 `status` 를 **지금 판정**으로 바꾼 사본을 돌려준다.

    에이전트 센서와 읽기 도구는 `StateRepository` 로 증빙을 읽는다. 증빙 행의 `status` 는
    언제나 제출 상태(`received`)라 그대로 싣으면 점주가 FAIL 로 판정한 점검도 미판정으로
    보인다. 일일 봉투와 같은 규칙(`effective_manual_check_status`)을 쓰도록 여기서 합친다.

    원본 행은 바꾸지 않는다(append-only 증빙). `judgment_filters` 는 판정 로그를 좁히는
       조건이며, 로그에서 읽은 판정은 읽은 증빙 id 에 속한 것만 쓴다.
    """
    if not evidence_rows:
        return []
    evidence_ids = {str(row["id"]) for row in evidence_rows}
    history: dict[str, list[Row]] = {}
    for judgment in repo.query(JUDGMENT_ENTITY, dict(judgment_filters), scope):
        check_id = str(judgment["manual_check_id"])
        if check_id in evidence_ids:
            history.setdefault(check_id, []).append(judgment)
    return [
        {**row, "status": effective_manual_check_status(row, history.get(str(row["id"]), []))}
        for row in evidence_rows
    ]


def judge_manual_check_evidence(
    *,
    check_id: str,
    judgment: str,
    judged_by: str,
    idempotency_key: str,
    repo: StateRepository,
    scope: TenantScope,
    note: str | None = None,
) -> Row:
    """증빙 하나에 판정을 붙이고, 쌓인 판정 행을 돌려준다."""
    evidence_rows = repo.query(EVIDENCE_ENTITY, {"id": check_id}, scope)
    if not evidence_rows:
        # 🔒 RLS 가 남의 테넌트 증빙을 **없는 것으로** 보여 준다 — 그래서 "없다"와
        #    "남의 것이다"가 같은 응답이 된다. 그것이 의도다(존재 여부가 새지 않는다).
        raise InvalidValue(f"점검 증빙을 찾을 수 없다: {check_id!r}")
    evidence = evidence_rows[0]

    judgments = repo.query(JUDGMENT_ENTITY, {"manual_check_id": check_id}, scope)
    previous = effective_manual_check_status(evidence, judgments)
    target = judge_manual_check(previous, judgment)

    row: Row = {
        "id": str(uuid4()),
        "tenant_id": evidence["tenant_id"],
        # 🔒 매장은 **증빙에서 읽는다**(위 docstring 참조).
        "store_id": evidence["store_id"],
        "manual_check_id": check_id,
        "judgment": target.value,
        "previous_status": previous,
        "judged_by": judged_by,
        "note": note,
        "idempotency_key": idempotency_key,
    }
    return repo.insert(JUDGMENT_ENTITY, row, scope)
