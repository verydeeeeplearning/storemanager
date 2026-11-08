from uuid import uuid4

import pytest
from src.domain.errors import PermissionDenied

from test.unit.agents.test_execution_authority import setup as setup
from test.unit.agents.test_remote_port_service import ports as ports


@pytest.mark.parametrize("namespace", [["shared"], ["memory"], ["store", str(uuid4())]])
def test_runtime_store_cannot_write_shared_protected_or_another_store(ports, namespace):
    effects = []
    ports.service.store_for = lambda _: effects.append("store opened")
    with pytest.raises(PermissionDenied):
        ports.transport.call(
            method="store.batch",
            call_id="denied-store",
            payload={
                "operations": [
                    {"op": "put", "namespace": namespace, "key": "synthetic", "value": {"v": 1}}
                ]
            },
        )
    assert not effects


def test_heartbeat_requires_the_consumed_operation_and_current_authority(ports):
    effects = []
    ports.service.heartbeat_for = lambda record: effects.append(record.run_id)
    ports.transport.heartbeat()
    assert effects == [ports.record.run_id]
    ports.state["revoked"] = True
    with pytest.raises(PermissionDenied):
        ports.transport.heartbeat()
    assert effects == [ports.record.run_id]
