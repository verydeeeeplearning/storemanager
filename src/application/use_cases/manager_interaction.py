"""User-selected Task collaboration; current identity is resolved on every call."""

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_interaction import InteractionDefault, TaskInteraction
from src.domain.interfaces.ports import ManagerConversationAccessPort, ManagerInteractionPort


class ManagerInteraction:
    def __init__(
        self, store: ManagerInteractionPort, access: ManagerConversationAccessPort
    ) -> None:
        self._store, self._access = store, access

    def get_default(self, identity: ProductIdentity, *, store_id: str) -> InteractionDefault | None:
        return self._store.get_default(self._access.resolve(identity), store_id=store_id)

    def change_default(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        mode: str,
        expected_version: int,
        idempotency_key: str,
    ) -> InteractionDefault:
        return self._store.change_default(
            self._access.resolve(identity),
            store_id=store_id,
            mode=mode,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
        )

    def get(
        self, identity: ProductIdentity, *, store_id: str, case_id: str
    ) -> TaskInteraction | None:
        return self._store.get(self._access.resolve(identity), store_id=store_id, case_id=case_id)

    def change(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        case_id: str,
        mode: str,
        expected_version: int,
        idempotency_key: str,
    ) -> TaskInteraction:
        return self._store.change(
            self._access.resolve(identity),
            store_id=store_id,
            case_id=case_id,
            mode=mode,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
        )
