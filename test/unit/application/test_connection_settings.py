"""연결 설정 use case (P71-F049 L2): 역할, 입력, 동의 확인은 포트를 부르기 전에 끝난다.

포트는 대역이다. 대역은 호출 인수를 기록할 뿐 규칙을 구현하지 않는다. 그래서 거절 시험은
'포트가 한 번도 불리지 않았다'를 함께 확인한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from src.application.use_cases.connection_settings import ConnectionSettings
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.provider_connection import CONNECTION_CONSENT_VERSION
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.connection_settings import ConnectionChange, ConnectionRecord

TENANT, STORE, CONNECTION = str(uuid4()), str(uuid4()), str(uuid4())
NOW = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)


def _record(status: str = "pending") -> ConnectionRecord:
    return ConnectionRecord(
        connector="pos",
        connection_id=CONNECTION,
        store_id=STORE,
        provider="tossplace",
        status=status,  # type: ignore[arg-type]
        external_ref_set=False,
        configured_at=NOW,
        status_changed_at=NOW,
        revoked_at=None,
        status_reason=None,
        next_action="none" if status == "active" else "wait_for_provider",
    )


@dataclass
class FakePort:
    calls: list[tuple[str, dict[str, Any]]]

    def add(self, identity: Any, **kwargs: Any) -> ConnectionChange:
        self.calls.append(("add", kwargs))
        return ConnectionChange(_record(), "created")

    def update(self, identity: Any, **kwargs: Any) -> ConnectionChange:
        self.calls.append(("update", kwargs))
        return ConnectionChange(_record(), "updated")

    def revoke(self, identity: Any, **kwargs: Any) -> ConnectionChange:
        self.calls.append(("revoke", kwargs))
        return ConnectionChange(_record("revoked"), "revoked")

    def record_verification(self, tenant_id: str, **kwargs: Any) -> ConnectionChange:
        self.calls.append(("record_verification", {"tenant_id": tenant_id, **kwargs}))
        return ConnectionChange(_record("active"), "verified")


def _identity(role: str) -> ProductIdentity:
    return ProductIdentity(TENANT, str(uuid4()), role, STORE)  # type: ignore[arg-type]


@pytest.fixture
def port() -> FakePort:
    return FakePort([])


@pytest.fixture
def use_case(port: FakePort) -> ConnectionSettings:
    return ConnectionSettings(port)  # type: ignore[arg-type]


def _add(use_case: ConnectionSettings, role: str = "owner", **overrides: Any) -> ConnectionChange:
    values: dict[str, Any] = {
        "store_id": STORE,
        "connector": "pos",
        "provider": "tossplace",
        "external_ref": "M-1",
        "consent_acknowledged": True,
    }
    values.update(overrides)
    return use_case.add(_identity(role), **values)


@pytest.mark.parametrize("role", ["owner", "hq_admin"])
def test_owner_and_head_office_can_add(
    use_case: ConnectionSettings, port: FakePort, role: str
) -> None:
    change = _add(use_case, role)

    assert change.outcome == "created"
    assert port.calls == [
        (
            "add",
            {
                "store_id": STORE,
                "connector": "pos",
                "provider": "tossplace",
                "external_ref": "M-1",
                "consent_version": CONNECTION_CONSENT_VERSION,
            },
        )
    ]


@pytest.mark.parametrize("role", ["store_manager", "staff", "auditor", "platform", ""])
def test_other_roles_are_refused_before_the_port(
    use_case: ConnectionSettings, port: FakePort, role: str
) -> None:
    with pytest.raises(PermissionDenied):
        _add(use_case, role)
    with pytest.raises(PermissionDenied):
        use_case.update(
            _identity(role), connector="pos", connection_id=CONNECTION, external_ref="M-2"
        )
    with pytest.raises(PermissionDenied):
        use_case.revoke(_identity(role), connector="pos", connection_id=CONNECTION, confirmed=True)
    assert port.calls == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"provider": "google"},
        {"connector": "sms"},
        {"store_id": "not-a-uuid"},
        {"external_ref": "cred://pos/secret"},
        {"external_ref": "two words"},
        {"consent_acknowledged": False},
        {"consent_acknowledged": None},
        {"consent_acknowledged": "true"},
        {"consent_acknowledged": 1},
    ],
)
def test_a_bad_request_is_refused_before_the_port(
    use_case: ConnectionSettings, port: FakePort, overrides: dict[str, Any]
) -> None:
    with pytest.raises(InvalidValue):
        _add(use_case, **overrides)
    assert port.calls == []


def test_a_blank_external_ref_is_sent_as_unset(
    use_case: ConnectionSettings, port: FakePort
) -> None:
    _add(use_case, external_ref="   ")
    assert port.calls[0][1]["external_ref"] is None


def test_update_normalizes_the_ref_and_checks_the_ids(
    use_case: ConnectionSettings, port: FakePort
) -> None:
    use_case.update(
        _identity("owner"), connector="pos", connection_id=CONNECTION, external_ref=" M-9 "
    )
    assert port.calls == [
        ("update", {"connector": "pos", "connection_id": CONNECTION, "external_ref": "M-9"})
    ]
    with pytest.raises(InvalidValue):
        use_case.update(_identity("owner"), connector="pos", connection_id="x", external_ref="M-9")
    with pytest.raises(InvalidValue):
        use_case.update(
            _identity("owner"), connector="pos", connection_id=CONNECTION, external_ref="a b"
        )
    assert len(port.calls) == 1


def test_revoke_needs_an_explicit_confirmation(
    use_case: ConnectionSettings, port: FakePort
) -> None:
    for confirmed in (False, None, "yes", 1):
        with pytest.raises(InvalidValue):
            use_case.revoke(
                _identity("owner"), connector="pos", connection_id=CONNECTION, confirmed=confirmed
            )
    assert port.calls == []
    change = use_case.revoke(
        _identity("owner"), connector="pos", connection_id=CONNECTION, confirmed=True
    )
    assert change.outcome == "revoked"
    assert port.calls == [("revoke", {"connector": "pos", "connection_id": CONNECTION})]


def test_verification_is_not_a_human_action(use_case: ConnectionSettings, port: FakePort) -> None:
    """공급자 자격 확인 결과는 서버 쪽 호출자만 기록한다. 이유 코드는 고정 형식이다."""
    change = use_case.record_verification(
        TENANT, connector="pos", connection_id=CONNECTION, outcome="verified", reason=None
    )
    assert change.record.status == "active"
    with pytest.raises(InvalidValue):
        use_case.record_verification(
            TENANT, connector="pos", connection_id=CONNECTION, outcome="failed", reason="Has Space"
        )
    with pytest.raises(InvalidValue):
        use_case.record_verification(
            TENANT,
            connector="pos",
            connection_id=CONNECTION,
            outcome="maybe",
            reason=None,  # type: ignore[arg-type]
        )
    assert [name for name, _ in port.calls] == ["record_verification"]
