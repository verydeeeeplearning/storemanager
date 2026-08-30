"""`store_id IS NULL` 멤버십에 문을 열어 주는 자리들 (PLAN_54 C2 Phase 6).

## 왜 이 센서인가

가입이 만드는 유일한 점주 멤버십은 **`store_id IS NULL`, role `owner`** 다
(`onboarding._grant_membership`). 매장 범위 행은 초대받은 직원에게만 생긴다. 그래서
"이 사람이 이 매장에 권한이 있나" 를 묻는 모든 자리는 NULL 행을 어떻게 볼지 정해야 한다.

읽기 층은 2026-08-17 에 정했다 — `authz.TENANT_WIDE_ROLES_DEFAULT = {owner, hq_admin}`.
그런데 **SQL 트리거들은 그보다 먼저 쓰였고 `hq_admin` 에게만 예외를 줬다.** 두 층이
어긋나면 증상이 고약하다: 조회는 200 인데 쓰기만 `42501` 로 막히고, 화면에는 원인 없는
500 이 뜬다. C2 Phase 6 에서 마진 관찰 기록이 정확히 그 모양이었다(migration `0086`).

## 이 센서가 하는 일

좁은 형태(`role='hq_admin'`)를 쓰는 마이그레이션 **집합을 고정**한다. 새로 하나가 늘면
빨개진다 — 문서에 적어 두면 다음 사람이 같은 함정을 다시 판다.

## 이 센서가 대신하지 못하는 것

⚠️ **텍스트는 "지금 무엇이 유효한지" 를 모른다.** `CREATE OR REPLACE FUNCTION` 은 나중
파일이 앞 파일을 덮으므로, 좁은 절이 파일에 남아 있어도 이미 무력할 수 있다(`0066` 이
그렇다 — `0086` 이 덮었다). 실제 동작은 DB 를 세워 확인해야 한다:
`test/security/test_finance_data_scope.py::test_only_tenant_wide_roles_may_record_with_a_null_store_membership`.
"""

from __future__ import annotations

import re
from pathlib import Path

_MIGRATIONS = Path(__file__).resolve().parents[2] / "src/infrastructure/persistence/migrations"

#: 🔒 주석을 걷어내고 본다 — 이 레포는 설명 밀도가 높아서 문자열 센서가 자기 설명문에
#:    헛맞은 적이 있다(`0086` 머리말이 `'hq_admin'` 을 인용한다).
_COMMENT = re.compile(r"^\s*--.*$", re.M)
_EXEMPTION = re.compile(
    r"store_id IS NULL AND (?:\w+\.)?(?:authenticated_)?role\s*(?P<pred>=\s*'[a-z_]+'|IN \([^)]*\))"
)

#: 좁은 예외(`hq_admin` 만)를 **아직 파일에 들고 있는** 마이그레이션.
_NARROW = frozenset(
    {
        # 🔴 살아 있는 쌍둥이. F06 지원사업 서류함도 tenant-wide 점주가 만들 수 없다.
        #    C9(지원사업) 에서 준비실 화면을 붙일 때 같은 벽을 만난다 — 그때 넓히고
        #    이 줄을 지워라. 지금 고치지 않는 이유는 F06 쓰기 경로에 production
        #    호출자가 아직 없어 **동작을 확인할 방법이 없기 때문**이다.
        "0060_f06_dossier_cases.sql",
        # ✅ `0086` 이 `CREATE OR REPLACE` 로 덮었다 — 파일에는 남지만 무력하다.
        #    원본을 고쳐 쓰면 이미 적용된 DB 는 바뀌지 않으므로 원본은 그대로 둔다.
        "0066_margin_observations.sql",
    }
)


def _exemptions() -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for path in sorted(_MIGRATIONS.glob("*.sql")):
        sql = _COMMENT.sub("", path.read_text(encoding="utf-8"))
        preds = [match.group("pred") for match in _EXEMPTION.finditer(sql)]
        if preds:
            found[path.name] = preds
    return found


def test_the_scan_still_finds_something() -> None:
    """🔒 양성 대조 — 패턴이 눈멀면 아래 대조가 **공허하게** 통과한다."""

    found = _exemptions()
    assert len(found) >= 4, f"NULL-store 예외를 {len(found)}개 파일에서만 찾았다 — 패턴이 낡았다"
    assert "0086_tenant_wide_owner_can_record_margin_observation.sql" in found, (
        "넓힌 형태를 못 찾았다 — 패턴이 `IN (...)` 을 놓치고 있다"
    )


def test_narrow_hq_admin_only_exemptions_are_a_registered_set() -> None:
    narrow = frozenset(
        name for name, preds in _exemptions().items() if any("owner" not in p for p in preds)
    )

    assert narrow == _NARROW, (
        "`store_id IS NULL` 예외를 `hq_admin` 에게만 주는 마이그레이션 목록이 바뀌었다.\n"
        f"새로 생김: {sorted(narrow - _NARROW)}\n"
        f"사라짐: {sorted(_NARROW - narrow)}\n"
        "새로 추가했다면 의도인지 확인하라 — 가입한 점주의 멤버십은 `store_id IS NULL` "
        "이므로 좁은 예외는 점주를 통째로 막는다. 읽기는 통과하고 쓰기만 42501 이라 "
        "화면에는 원인 없는 500 으로 보인다."
    )
