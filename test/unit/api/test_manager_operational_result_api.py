"""Case detail optionally projects private recorded text without changing completion facts."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_operational_result import ManagerOperationalResult
from src.infrastructure.api.manager import PostgresManagerService
from src.infrastructure.api.manager_contracts import OperationalResultDTO
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from test.manager_case_support import make_case_change


@pytest.mark.parametrize("present", [False, True])
def test_case_detail_uses_the_sole_injected_reader_and_never_infers_completion(
    monkeypatch, present
):
    now = datetime.now(UTC)
    case = make_case_change(str(uuid4()), str(uuid4()), opened_at=now).case
    identity = ProductIdentity(case.tenant_id, str(uuid4()), "owner")
    result = ManagerOperationalResult(
        f"manager-operational-output:{uuid4()}", "기록된 확인 결과", now
    )
    calls = []

    class Reader:
        def read(self, actor, current):
            calls.append((actor, current))
            return result if present else None

    service = PostgresManagerService(lambda: None, now=lambda: now, operational_results=Reader())
    service._load_case = lambda actor, case_id: (GucTenantScope(case.tenant_id), case)
    service._cases = SimpleNamespace(list_events=lambda *args, **kwargs: ())
    service._wakeups = SimpleNamespace(active_for_cases=lambda *args, **kwargs: {})
    service._accepted_goals = SimpleNamespace(read=lambda *args: None)
    monkeypatch.setattr(
        "src.infrastructure.api.manager.read_case_stop_progress",
        lambda *args, **kwargs: SimpleNamespace(state="none", delivery="none"),
    )
    payload = service.case_detail(identity, case.case_id).model_dump(mode="json")
    assert calls == [(identity, case)]
    assert payload["completion_status"] != "completed"
    if present:
        assert set(payload["operational_result"]) == {"result_ref", "body", "created_at"}
        assert payload["operational_result"]["body"] == result.body
        assert identity.actor_id not in repr(payload["operational_result"])
    else:
        assert payload["operational_result"] is None


def test_result_dto_rejects_private_metadata_and_naive_or_oversized_text():
    valid = dict(
        result_ref=f"manager-operational-output:{uuid4()}",
        body="기록",
        created_at=datetime.now(UTC),
    )
    for changes in (
        dict(actor_id=str(uuid4())),
        dict(created_at=datetime(2026, 10, 9)),
        dict(body="가" * 3000),
    ):
        with pytest.raises(ValidationError):
            OperationalResultDTO(**(valid | changes))
