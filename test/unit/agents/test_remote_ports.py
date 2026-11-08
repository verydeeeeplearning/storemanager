from datetime import timedelta
from uuid import uuid4

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.agent_execution.call_ledger import SqliteCallLedger

from test.unit.agents.test_execution_authority import NOW


def test_call_receipt_survives_restart_and_never_reexecutes_after_payload_deletion(tmp_path):
    path = tmp_path / "calls.sqlite"
    first = SqliteCallLedger(path, evaluation_only=True)
    call_id = str(uuid4())
    scope = {
        "tenant_id": str(uuid4()),
        "run_id": str(uuid4()),
        "store_id": str(uuid4()),
        "operation_ref": str(uuid4()),
        "method": "tool",
    }
    assert first.begin(call_id, "a" * 64, NOW + timedelta(minutes=5), scope)
    first.finish(call_id, {"content": "stored result"})
    other = SqliteCallLedger(path, evaluation_only=True)
    assert not other.begin(call_id, "a" * 64, NOW + timedelta(minutes=5), scope)
    assert other.read(call_id, now=NOW)["reply"] == {"content": "stored result"}
    assert other.expire(now=NOW + timedelta(minutes=5)) == 1
    assert other.read(call_id, now=NOW + timedelta(minutes=5))["state"] == "done"
    assert other.read(call_id, now=NOW + timedelta(minutes=5))["reply"] is None
    assert not other.begin(call_id, "a" * 64, NOW + timedelta(minutes=5), scope)


def test_call_id_cannot_be_rebound_to_changed_input(tmp_path):
    ledger = SqliteCallLedger(tmp_path / "calls.sqlite", evaluation_only=True)
    call_id = str(uuid4())
    ledger.begin(call_id, "a" * 64, NOW + timedelta(minutes=5), {})
    with pytest.raises(InvalidValue):
        ledger.begin(call_id, "b" * 64, NOW + timedelta(minutes=5), {})


def test_call_storage_is_evaluation_only(tmp_path):
    with pytest.raises(ValueError):
        SqliteCallLedger(tmp_path / "calls.sqlite", evaluation_only=False)


def test_concurrent_admission_consumes_the_call_only_once(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    ledger = SqliteCallLedger(tmp_path / "race.sqlite", evaluation_only=True)
    call_id = str(uuid4())

    def admit(_):
        return ledger.begin(call_id, "a" * 64, NOW + timedelta(minutes=5), {})

    with ThreadPoolExecutor(max_workers=8) as workers:
        assert sum(workers.map(admit, range(20))) == 1
