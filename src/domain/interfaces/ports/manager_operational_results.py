"""The sole product reader for retained original-owner operational results."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_case import ManagerCase
    from src.domain.entities.manager_operational_result import ManagerOperationalResult
    from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity


class ManagerOperationalResultReadPort(Protocol):
    def read(
        self, identity: AuthoringIdentity, case: ManagerCase
    ) -> ManagerOperationalResult | None:
        """Current role/store and original actor; canonical source/output retention.

        Never use the short run-input TTL as the retained record lifetime. A
        later Case version or lifecycle does not turn old text into completion
        evidence. Return no text for unavailable/currently unauthorized sources.
        """
        ...
