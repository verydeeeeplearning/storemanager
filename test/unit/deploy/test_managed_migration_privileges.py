from types import SimpleNamespace

import pytest
from psycopg.pq import TransactionStatus
from scripts.db import migrate_storeos as migrations
from scripts.db.migration_compatibility import execution_sql
from test.support.removed_writer_objects import WRITER_ROLE


class _Connection:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []
        self.info = SimpleNamespace(transaction_status=TransactionStatus.INTRANS)

    def execute(self, query, params=None):
        self.calls.append((str(query), params))
        return SimpleNamespace(fetchall=lambda: self.rows)


def _role(name=WRITER_ROLE, *, can_create=False, privilege=None):
    flags = [False] * 6
    if privilege is not None:
        flags[privilege] = True
    return (name, *flags, can_create)


def test_only_missing_create_for_restricted_owners_is_temporary():
    conn = _Connection([_role(), _role("document_source_witness", can_create=True)])
    added = migrations._grant_function_owner_create(conn)
    assert added == (WRITER_ROLE,)
    migrations._revoke_function_owner_create(conn, added)
    grants = [query for query, _ in conn.calls if query.startswith("GRANT")]
    assert grants == [f'GRANT CREATE ON SCHEMA app TO "{WRITER_ROLE}"']
    assert conn.calls[-1][0] == f'REVOKE CREATE ON SCHEMA app FROM "{WRITER_ROLE}"'


@pytest.mark.parametrize("privilege", range(6))
def test_an_elevated_or_login_owner_stops_before_any_grant(privilege):
    conn = _Connection([_role(privilege=privilege)])
    with pytest.raises(RuntimeError, match="restricted function owner"):
        migrations._grant_function_owner_create(conn)
    assert not any(query.startswith("GRANT") for query, _ in conn.calls)


def test_unknown_roles_and_non_transactional_calls_are_rejected():
    with pytest.raises(RuntimeError, match="restricted function owner"):
        migrations._grant_function_owner_create(_Connection([_role("app")]))
    conn = _Connection([_role()])
    conn.info.transaction_status = TransactionStatus.IDLE
    with pytest.raises(RuntimeError, match="transaction"):
        migrations._grant_function_owner_create(conn)
    assert conn.calls == []


def test_unknown_migrations_keep_exact_bytes_and_pinned_history_refuses_edits():
    assert execution_sql("9999_custom.sql", b"SELECT 1;\n") == "SELECT 1;\n"
    with pytest.raises(RuntimeError, match="source checksum changed"):
        execution_sql("0028_checkpoint_rls.sql", b"ALTER ROLE app BYPASSRLS;")
