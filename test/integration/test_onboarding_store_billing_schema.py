"""온보딩 스키마(0074)가 **결정한 대로** 서 있는가 — 실 PostgreSQL (PLAN_47 1.2 · D10).

D10의 핵심 판단은 "차단하지 말고 물어본다"였다. 그 판단은 **스키마에서 가장 조용하게
뒤집힌다** — `UNIQUE` 한 줄이면 분점·양수도·가족 공용 번호가 등록 불가가 되고, 그 실패는
우리 테스트가 아니라 **고객 등록 화면에서** 난다.

`test/harness/test_no_blocking_uniqueness.py` 가 SQL 텍스트를 보고 막지만, 그건 **선언**을
보는 것이다. 여기서는 **실제로 적재된 DB가 그렇게 동작하는지**를 잰다 — 같은 정규화 주소로
두 행, 같은 전화 해시로 두 직원을 실제로 넣어 본다.

격리는 `clean_db` 픽스처가 담당한다(테스트 전 truncate). 그래서 명시 트랜잭션을 쓰지 않는다 —
`conn.transaction()` 안에서는 예외를 기대하는 블록이 트랜잭션 자체를 깨뜨린다.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import psycopg
import pytest

pytestmark = [pytest.mark.integration]

_TENANT = "11111111-1111-4111-8111-111111111111"
_PHONE_HASH = "hash-of-01012345678"
_NORMALIZED = "서울성동구성수동1"


def _seed_tenant(cur: Any) -> None:
    cur.execute("INSERT INTO tenants(id) VALUES (%s) ON CONFLICT DO NOTHING", (_TENANT,))


def _insert_store(cur: Any, *, name: str, normalized: str | None) -> None:
    cur.execute(
        "INSERT INTO stores(id, tenant_id, name, address_normalized, onboarding_state) "
        "VALUES (%s,%s,%s,%s,'STORE_DRAFT')",
        (str(uuid4()), _TENANT, name, normalized),
    )


class TestSimilarStoresAreNotBlocked:
    """🔒 분점·양수도는 정상 경로다 — 같은 주소로 두 매장이 설 수 있어야 한다."""

    def test_two_stores_can_share_a_normalized_address(
        self, clean_db: bool, admin_conn_factory: Any
    ) -> None:
        assert clean_db
        with admin_conn_factory() as conn, conn.cursor() as cur:
            _seed_tenant(cur)
            _insert_store(cur, name="성수점", normalized=_NORMALIZED)
            # 여기서 UNIQUE 가 걸려 있으면 이 INSERT 가 터진다 = 고객이 분점을 못 만든다.
            _insert_store(cur, name="성수점 2호", normalized=_NORMALIZED)
            cur.execute(
                "SELECT count(*) FROM stores WHERE tenant_id=%s AND address_normalized=%s",
                (_TENANT, _NORMALIZED),
            )
            row = cur.fetchone()
            assert row is not None and row[0] == 2

    def test_the_similarity_index_exists_and_is_not_unique(
        self, clean_db: bool, admin_conn_factory: Any
    ) -> None:
        """조회는 되어야 하고(인덱스 존재), 차단은 안 되어야 한다(비유일)."""
        assert clean_db
        with admin_conn_factory() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT indexdef FROM pg_indexes WHERE tablename='stores' AND indexname=%s",
                ("ix_stores_similar",),
            )
            row = cur.fetchone()
            assert row is not None, "유사 조회 인덱스가 없다 — 탐지가 전수 스캔이 된다"
            assert "UNIQUE" not in row[0].upper(), f"유사 인덱스가 UNIQUE 다: {row[0]}"


class TestSameHumanIsDetectedButNotBlocked:
    """🔒 감지하되 차단하지 않는다 — 가족·부부가 한 번호를 쓰는 경우가 실제로 있다."""

    def test_two_staff_can_share_a_phone_hash(
        self, clean_db: bool, admin_conn_factory: Any
    ) -> None:
        assert clean_db
        with admin_conn_factory() as conn, conn.cursor() as cur:
            _seed_tenant(cur)
            for staff_no in ("A01", "B01"):
                cur.execute(
                    "INSERT INTO staff(id, tenant_id, staff_id, phone_hash) VALUES (%s,%s,%s,%s)",
                    (str(uuid4()), _TENANT, staff_no, _PHONE_HASH),
                )
            cur.execute(
                "SELECT count(*) FROM staff WHERE tenant_id=%s AND phone_hash=%s",
                (_TENANT, _PHONE_HASH),
            )
            row = cur.fetchone()
            # 두 행이 서고 조회로 **감지된다** — 급여가 사람을 둘로 세는 것을 막는 씨앗이다.
            assert row is not None and row[0] == 2

    def test_the_existing_staff_id_uniqueness_still_holds(
        self, clean_db: bool, admin_conn_factory: Any
    ) -> None:
        """사번 중복은 여전히 막는다 — 이건 풀지 않았다."""
        assert clean_db
        with admin_conn_factory() as conn, conn.cursor() as cur:
            _seed_tenant(cur)
            cur.execute(
                "INSERT INTO staff(id, tenant_id, staff_id) VALUES (%s,%s,'A01')",
                (str(uuid4()), _TENANT),
            )
            with pytest.raises(psycopg.errors.UniqueViolation):
                cur.execute(
                    "INSERT INTO staff(id, tenant_id, staff_id) VALUES (%s,%s,'A01')",
                    (str(uuid4()), _TENANT),
                )


class TestBillingGate:
    def test_one_subscription_per_tenant(self, clean_db: bool, admin_conn_factory: Any) -> None:
        assert clean_db
        with admin_conn_factory() as conn, conn.cursor() as cur:
            _seed_tenant(cur)
            cur.execute(
                "INSERT INTO billing_subscriptions(id, tenant_id, state) "
                "VALUES (%s,%s,'PAYMENT_PENDING')",
                (str(uuid4()), _TENANT),
            )
            with pytest.raises(psycopg.errors.UniqueViolation):
                cur.execute(
                    "INSERT INTO billing_subscriptions(id, tenant_id, state) "
                    "VALUES (%s,%s,'PAYMENT_ACTIVE')",
                    (str(uuid4()), _TENANT),
                )

    def test_an_unknown_billing_state_is_rejected(
        self, clean_db: bool, admin_conn_factory: Any
    ) -> None:
        """🔒 게이트가 읽는 값이다 — 모르는 상태가 들어오면 판정이 무의미해진다."""
        assert clean_db
        with admin_conn_factory() as conn, conn.cursor() as cur:
            _seed_tenant(cur)
            with pytest.raises(psycopg.errors.CheckViolation):
                cur.execute(
                    "INSERT INTO billing_subscriptions(id, tenant_id, state) "
                    "VALUES (%s,%s,'DEFINITELY_PAID')",
                    (str(uuid4()), _TENANT),
                )

    def test_an_unknown_store_state_is_rejected(
        self, clean_db: bool, admin_conn_factory: Any
    ) -> None:
        assert clean_db
        with admin_conn_factory() as conn, conn.cursor() as cur:
            _seed_tenant(cur)
            with pytest.raises(psycopg.errors.CheckViolation):
                cur.execute(
                    "INSERT INTO stores(id, tenant_id, name, onboarding_state) "
                    "VALUES (%s,%s,'x','TOTALLY_DONE')",
                    (str(uuid4()), _TENANT),
                )

    def test_app_role_cannot_write_the_gate(
        self, clean_db: bool, app_conn_factory: Any, admin_conn_factory: Any
    ) -> None:
        """🔒 에이전트 경로가 스스로 `PAYMENT_ACTIVE` 를 쓸 수 있으면 게이트가 무의미하다."""
        assert clean_db
        with admin_conn_factory() as conn, conn.cursor() as cur:
            _seed_tenant(cur)

        with app_conn_factory() as conn, conn.cursor() as cur:
            cur.execute("SELECT set_config('app.tenant_id', %s, false)", (_TENANT,))
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cur.execute(
                    "INSERT INTO billing_subscriptions(id, tenant_id, state) "
                    "VALUES (%s,%s,'PAYMENT_ACTIVE')",
                    (str(uuid4()), _TENANT),
                )

    def test_app_role_can_read_the_gate(
        self, clean_db: bool, app_conn_factory: Any, admin_conn_factory: Any
    ) -> None:
        """공허한 통과 방지 — 쓰기가 막힌 것이 **테이블이 안 보여서**가 아님을 확인한다."""
        assert clean_db
        with admin_conn_factory() as conn, conn.cursor() as cur:
            _seed_tenant(cur)
            cur.execute(
                "INSERT INTO billing_subscriptions(id, tenant_id, state) "
                "VALUES (%s,%s,'PAYMENT_ACTIVE')",
                (str(uuid4()), _TENANT),
            )

        with app_conn_factory() as conn, conn.cursor() as cur:
            cur.execute("SELECT set_config('app.tenant_id', %s, false)", (_TENANT,))
            cur.execute("SELECT state FROM billing_subscriptions WHERE tenant_id=%s", (_TENANT,))
            row = cur.fetchone()
            assert row is not None and row[0] == "PAYMENT_ACTIVE"
