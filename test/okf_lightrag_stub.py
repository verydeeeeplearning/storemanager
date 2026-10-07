"""LightRAG 가 **런타임에** 만드는 테이블의 최소 대역 (테스트 전용).

## 왜 필요한가 (2026-08-19 — CI 가 빨갰다)

`lightrag_*` 테이블은 우리 마이그레이션이 만들지 않는다. **LightRAG 가 첫 인입 때
직접 만든다.** 그래서 이것에 의존하는 테스트는 *"이 기계에서 예전에 실 인입이 돌았는가"*
라는 **주변 상태**를 탄다:

| 환경 | `lightrag_doc_status` | 결과 |
|---|---|---|
| 개발자 로컬 (PLAN_52 인입을 돌린 뒤) | 있다 | 🟢 통과 |
| CI (fresh kp-db) | **없다** | 🔴 `UndefinedTable` |

로컬 full run 이 초록이었기 때문에 **push 하고 나서야 알았다.** 테스트가 자기 전제를
스스로 세우지 않으면, 통과는 코드가 아니라 기계에 대한 진술이 된다.

## 🔒 이것은 스키마 정본이 아니다

우리가 읽는 **컬럼만** 만든다(`read_doc_status` 는 `workspace`·`id`·`status` 를 본다).
LightRAG 의 실제 스키마와 일치한다고 주장하지 않는다 — 그 대조는 라이브러리를 import 할
수 있는 곳, 즉 PLAN_52 Phase 3 의 조립 스모크(`scripts/checks/smoke_okf_worker_assembly.py`)가
소유한다. 여기서 값을 베껴 적어 비교하면 검사가 아니라 정의가 된다.
"""

from __future__ import annotations

from typing import Any

#: RLS 센서가 "원문이 여기 산다" 고 지목하는 테이블 (`test_okf_kp_rls._LIGHTRAG_TEXT_TABLES`).
LIGHTRAG_TEXT_TABLES = ("lightrag_doc_full", "lightrag_doc_chunks", "lightrag_llm_cache")

#: 인입 성공 확인이 읽는 상태 미러 (`ingest_processor.read_doc_status`).
LIGHTRAG_STATUS_TABLE = "lightrag_doc_status"

#: 레포의 SQL·테스트가 실제로 만지는 컬럼. LightRAG 실 테이블은 이보다 넓다 —
#: 여기 없는 컬럼은 우리가 안 쓴다는 뜻이지 라이브러리에 없다는 뜻이 아니다.
_STATUS_COLUMNS = (
    ("content_summary", "text"),
    ("content_length", "integer"),
    ("file_path", "text"),
    ("error_msg", "text"),
)


def ensure_lightrag_tables(conn: Any) -> None:
    """LightRAG 대역 테이블을 `ag_catalog` 에 만든다 (idempotent).

    kp-db 의 `search_path` 가 `ag_catalog, "$user", public` 이라 LightRAG 는 자기
    테이블을 `ag_catalog` 에 만든다 — 대역도 같은 자리에 둬야 무자격 이름 해소가 같다.
    """
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS ag_catalog.{LIGHTRAG_STATUS_TABLE} ("
        "  workspace text NOT NULL,"
        "  id        text NOT NULL,"
        "  status    text NOT NULL,"
        "  PRIMARY KEY (workspace, id)"
        ")"
    )
    # 🔒 `CREATE TABLE IF NOT EXISTS` 는 **이미 있는 테이블의 모양이 낡았어도 조용히
    #    넘어간다.** 실제로 여기서 걸렸다 — 첫 판이 `content_summary` 를 빠뜨렸는데,
    #    at-rest 픽스처가 먼저 도는 바람에 뒤따르는 미러 테스트가 `UndefinedColumn` 으로
    #    죽었다. 멱등 DDL 은 "존재" 만 보장하지 "일치" 를 보장하지 않는다.
    #    (지금은 없는 `at_rest.ensure_source_audit_table` 이 같은 이유로 같은 방어를 했다.)
    for column, ddl_type in _STATUS_COLUMNS:
        conn.execute(
            f"ALTER TABLE ag_catalog.{LIGHTRAG_STATUS_TABLE} "
            f"ADD COLUMN IF NOT EXISTS {column} {ddl_type}"
        )
    for table in LIGHTRAG_TEXT_TABLES:
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS ag_catalog.{table} ("
            "  workspace text NOT NULL,"
            "  id        text NOT NULL,"
            "  content   text,"
            "  PRIMARY KEY (workspace, id)"
            ")"
        )


def grant_reader_select(conn: Any, *, role: str = "kp_app") -> None:
    """`0002` 의 `GRANT ... ON ALL TABLES IN SCHEMA ag_catalog` 가 만든 **과거 노출**을 재현한다.

    이것이 있어야 `0004` 의 회수가 *무언가를 실제로 회수하는지* 볼 수 있다. 없으면
    갓 만든 테이블에는 애초에 권한이 없어서 검사가 공허하게 통과한다 — 통과의 이유가
    "회수가 동작한다" 가 아니라 "줄 것이 없었다" 가 된다.
    """
    for table in (LIGHTRAG_STATUS_TABLE, *LIGHTRAG_TEXT_TABLES):
        conn.execute(f"GRANT SELECT, INSERT ON ag_catalog.{table} TO {role}")
