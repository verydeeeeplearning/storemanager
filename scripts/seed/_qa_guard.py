"""QA 시드가 공유하는 대상 DB 가드.

🔒 **`storeos_qa` 외의 DB 는 거부한다.** `storeos` 는 pytest 공유 DB 라 다른 세션의
`pg_migrated` 가 `DROP SCHEMA public CASCADE` 를 돌릴 수 있고, `storeos_dev` 와
`storeos_live` 는 각각 데모 시드와 등록 flow 하네스가 소유한다. QA 시드가 그중 하나에
쓰면 남의 출발 상태를 조용히 망가뜨린다.

이 가드는 `seed_qa_foreign_tenant.py` 와 `seed_qa_screens.py` 에 **같은 본문으로 두 번**
있었다(2026-09-03 실측). 한쪽만 고치면 나머지 하나가 계속 열려 있으므로 한 곳으로 모았다.
"""

from __future__ import annotations

QA_DATABASE = "storeos_qa"


def guard_qa_dsn(dsn: str) -> None:
    """`dsn` 이 QA DB 를 가리키지 않으면 즉시 중단한다."""
    name = dsn.rsplit("/", 1)[-1]
    if name != QA_DATABASE:
        raise SystemExit(f"거부: {name!r} — 이 스크립트는 {QA_DATABASE} 에만 쓴다")
