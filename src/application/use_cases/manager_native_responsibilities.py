"""Query and stop native repeating responsibilities for the current store managers.

PLAN_70 Phase 7.3. The role and the identifiers are checked here once; the controls port rechecks
the current membership, the store scope and the acceptor-only review in its own transaction.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.domain.entities.manager_conversation import _uuid
from src.domain.errors import InvalidValue, PermissionDenied

if TYPE_CHECKING:
    from src.domain.interfaces.ports import AuthoringIdentity
    from src.domain.interfaces.ports.manager_native_responsibility import (
        ManagerNativeResponsibilityControlsPort,
        NativeResponsibilityView,
    )

_ROLES = frozenset({"owner", "hq_admin", "store_manager"})


class ManagerNativeResponsibilities:
    def __init__(self, controls: ManagerNativeResponsibilityControlsPort) -> None:
        self._controls = controls

    @staticmethod
    def _require(identity: AuthoringIdentity, store_id: str, responsibility_id: str | None) -> None:
        if identity.role not in _ROLES:
            raise PermissionDenied("responsibilities require a current operations role")
        _uuid(store_id, "responsibility store")
        if responsibility_id is not None:
            _uuid(responsibility_id, "responsibility")

    def list(
        self, identity: AuthoringIdentity, *, store_id: str
    ) -> tuple[NativeResponsibilityView, ...]:
        self._require(identity, store_id, None)
        return self._controls.list(identity, store_id=store_id)

    def get(
        self, identity: AuthoringIdentity, responsibility_id: str, *, store_id: str
    ) -> NativeResponsibilityView:
        self._require(identity, store_id, responsibility_id)
        return self._controls.get(identity, responsibility_id, store_id=store_id)

    def stop(
        self,
        identity: AuthoringIdentity,
        responsibility_id: str,
        *,
        store_id: str,
        expected_version: int,
        expected_stop_epoch: int,
        idempotency_key: str,
    ) -> NativeResponsibilityView:
        self._require(identity, store_id, responsibility_id)
        if type(expected_version) is not int or expected_version < 1:
            raise InvalidValue("responsibility stop needs the observed version")
        if type(expected_stop_epoch) is not int or expected_stop_epoch < 0:
            raise InvalidValue("responsibility stop needs the observed stop epoch")
        return self._controls.stop(
            identity,
            responsibility_id,
            store_id=store_id,
            expected_version=expected_version,
            expected_stop_epoch=expected_stop_epoch,
            idempotency_key=idempotency_key,
        )

    def resume(
        self, identity: AuthoringIdentity, responsibility_id: str, *, store_id: str
    ) -> NativeResponsibilityView:
        self._require(identity, store_id, responsibility_id)
        return self._controls.resume(identity, responsibility_id, store_id=store_id)
