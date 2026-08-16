"""**차단하지 않는다**는 결정을 스키마가 배신하지 못하게 막는다 (D10 · D3 · D4).

## 왜 이 센서가 생겼나 (2026-08-16, PLAN_48)

온보딩 인증을 제거하면서 악용 방어 3건이 근거를 잃었다 — 어뷰저의 남의 가게 등록,
알바의 선점 등록, 관리주체 무통지 이관. 셋 다 뿌리가 같았다:

    canonical_key UNIQUE  →  "전역 단일 ACTIVE Claim"이라는 **희소 자원**
                          →  뺏을 자리가 있으니 뺏긴다

해법은 방어를 메우는 것이 아니라 **자원을 만들지 않는 것**이었다. 두 tenant가 같은 물리
업장에 대해 각자 자기 행을 가지면 경합 자체가 없다. 그래서 D3는 유사 탐지를
**조회 기반**으로 확정했다 — 서버가 후보를 알려주고 **사용자가 정한다**.

## 이 결정은 조용히 뒤집히기 쉽다

`UNIQUE`는 개발자에게 자연스러운 선택이다. "중복을 막아야 하니까" 한 줄 붙이면 끝이고,
붙인 순간 **분점·양수도·동명이인이 전부 막힌다.** 그리고 그 실패는 우리 테스트가 아니라
**고객 등록 화면에서** 나타난다.

같은 함정이 직원 축에도 있다. `phone_hash`(D4)는 같은 사람의 다중 사번을 **감지**하려는
것이지 **차단**하려는 것이 아니다. UNIQUE를 걸면 부부·가족이 한 번호를 쓰는 흔한 경우가
등록 불가가 된다.

## 판정 규칙

마이그레이션 SQL 전량에서 UNIQUE 제약·인덱스를 뽑아, 아래에 닿으면 실패시킨다:

- 금지 **컬럼**: `canonical_key` · `address_normalized` · `phone_hash`
- 금지 **이름**: `uq_store_claims_single_active` · `uq_biz_verif_active`

`UNIQUE (tenant_id, staff_id)` 같은 기존 제약은 **그대로 둔다** — 사번 중복을 막는 것은
정상이다. 막지 말아야 할 것은 *사람의 동일성*과 *매장의 동일성*이다.

## 공허한 통과 방지

인벤토리가 비면 이 센서는 아무것도 검사하지 않고 초록이 된다. 그래서 ① 마이그레이션
파일이 존재하고 ② 파서가 **실재하는 UNIQUE를 실제로 찾아낸다**는 것을 함께 고정한다
(양성 대조). 파서가 고장 나면 금지 항목도 못 찾을 것이므로, 양성 대조가 없으면
이 센서 전체가 무의미하다.

정본: `docs/plans/PLAN_48_verification_removal.md` §3.4 · `24` §3.1·§3.2·§7
"""

from __future__ import annotations

import re
from pathlib import Path

_MIGRATIONS = Path(__file__).resolve().parents[2] / "src/infrastructure/persistence/migrations"

# 🔒 D3·D4 — 이 컬럼들에 UNIQUE 를 걸면 "차단하지 않는다"가 깨진다.
_FORBIDDEN_COLUMNS = ("canonical_key", "address_normalized", "phone_hash")

# 🔒 D10 — 인증과 함께 소멸한 불변식. 되살아나면 희소 자원이 다시 생긴다.
_FORBIDDEN_INDEX_NAMES = ("uq_store_claims_single_active", "uq_biz_verif_active")

# `UNIQUE (a, b)` / `CREATE UNIQUE INDEX name ON t (cols)` / 컬럼 인라인 `col type UNIQUE`
_UNIQUE_INDEX = re.compile(
    r"CREATE\s+UNIQUE\s+INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?(?P<name>\w+)"
    r"[\s\S]*?ON\s+\w+\s*\((?P<cols>[^)]*)\)",
    re.IGNORECASE,
)
_UNIQUE_CONSTRAINT = re.compile(r"UNIQUE\s*\((?P<cols>[^)]*)\)", re.IGNORECASE)


def _sql_files() -> list[Path]:
    return sorted(_MIGRATIONS.glob("*.sql"))


def _strip_comments(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def _unique_targets(sql: str) -> list[tuple[str, str]]:
    """(인덱스명, 컬럼목록) 쌍을 모은다. 이름 없는 제약은 빈 문자열."""
    body = _strip_comments(sql)
    found = [(m.group("name"), m.group("cols")) for m in _UNIQUE_INDEX.finditer(body)]
    found += [("", m.group("cols")) for m in _UNIQUE_CONSTRAINT.finditer(body)]
    return found


def test_migration_inventory_is_not_empty() -> None:
    """공허한 통과 방지 — 검사 대상이 실제로 존재한다."""
    files = _sql_files()
    assert files, f"마이그레이션 SQL을 하나도 찾지 못했다: {_MIGRATIONS}"


def test_parser_actually_finds_existing_unique_constraints() -> None:
    """공허한 통과 방지(양성 대조) — 파서가 실재하는 UNIQUE 를 찾아낸다.

    파서가 고장 나면 금지 항목도 못 찾으므로, 이 대조가 없으면 아래 두 테스트는
    아무것도 보장하지 않는다.
    """
    all_cols = [
        cols for f in _sql_files() for _, cols in _unique_targets(f.read_text(encoding="utf-8"))
    ]
    normalized = {re.sub(r"\s+", "", c) for c in all_cols}
    sample = sorted(normalized)[:10]
    # 0001_init.sql 의 복합 FK 대상키 · 0010_peo01_staff.sql 의 사번 유일
    assert "tenant_id,id" in normalized, f"기존 UNIQUE 를 못 찾았다 — 파서 고장 의심: {sample}"
    assert "tenant_id,staff_id" in normalized, "staff 사번 UNIQUE 를 못 찾았다 — 파서 고장 의심"


def test_similarity_and_identity_columns_are_never_unique() -> None:
    """🔒 유사 매장·동일 직원은 **차단 대상이 아니라 질문 대상**이다 (D3·D4)."""
    violations: list[str] = []
    for f in _sql_files():
        for name, cols in _unique_targets(f.read_text(encoding="utf-8")):
            hit = [c for c in _FORBIDDEN_COLUMNS if c in cols]
            if hit:
                label = name or "(이름 없는 UNIQUE 제약)"
                violations.append(f"{f.name}: {label} → ({cols.strip()}) 에 {hit}")
    assert not violations, (
        "차단하지 않기로 한 컬럼에 UNIQUE 가 붙었다 — 분점·양수도·동명이인이 등록 불가가 된다.\n"
        "탐지는 조회 기반이어야 한다(PLAN_48 §3.4 · 24 §3.1).\n  " + "\n  ".join(violations)
    )


def test_removed_scarcity_invariants_do_not_come_back() -> None:
    """🔒 D10 으로 소멸한 전역 불변식이 되살아나지 않는다."""
    violations: list[str] = []
    for f in _sql_files():
        body = _strip_comments(f.read_text(encoding="utf-8"))
        for banned in _FORBIDDEN_INDEX_NAMES:
            if banned in body:
                violations.append(f"{f.name}: {banned}")
    assert not violations, (
        "인증과 함께 소멸한 불변식이 되살아났다 — 전역 단일 ACTIVE Claim 이라는 희소 자원이\n"
        "다시 생기면 선점·무통지 이관 위험도 함께 돌아온다(32 §8.1).\n  " + "\n  ".join(violations)
    )
