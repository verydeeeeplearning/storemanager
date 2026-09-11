"""Tenant/store-scoped distribution inbox and attributable receipt contract."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity


class DeclarationInboxPort(Protocol):
    def list_distributions(
        self, identity: AuthoringIdentity, *, limit: int = 50, cursor: str | None = None
    ) -> dict[str, Any]: ...

    def store_inbox(
        self,
        identity: AuthoringIdentity,
        *,
        store_id: str,
        limit: int = 50,
        cursor: str | None = None,
    ) -> dict[str, Any]: ...

    def detail(
        self, identity: AuthoringIdentity, *, distribution_id: str, store_id: str | None = None
    ) -> dict[str, Any]: ...

    def acknowledge(
        self,
        identity: AuthoringIdentity,
        *,
        distribution_id: str,
        store_id: str,
        expected_content_sha256: str,
    ) -> dict[str, Any]: ...

    def acknowledgements(
        self,
        identity: AuthoringIdentity,
        *,
        distribution_id: str,
        store_id: str,
        limit: int = 50,
        cursor: str | None = None,
    ) -> dict[str, Any]: ...
