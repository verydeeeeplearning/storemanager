"""Reference-only credential resolution at trusted composition boundaries."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ScopedCredentialResolver:
    """Resolve only an exact tenant/ref entry from an injected secret mapping."""

    values: Mapping[str, Mapping[str, str]]

    def resolve(self, credential_ref: str, tenant_id: str) -> str:
        tenant = self.values.get(tenant_id)
        if tenant is None:
            raise KeyError("credential tenant is not configured")
        value = tenant.get(credential_ref)
        if not isinstance(value, str) or not value or value.startswith("cred://"):
            raise KeyError("credential reference is unavailable")
        return value

    @classmethod
    def from_json(cls, raw: str) -> ScopedCredentialResolver:
        try:
            value: Any = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("credential mapping must be valid JSON") from exc
        if not isinstance(value, dict):
            raise ValueError("credential mapping must be tenant-scoped")
        normalized: dict[str, dict[str, str]] = {}
        for tenant_id, refs in value.items():
            if not isinstance(tenant_id, str) or not tenant_id or not isinstance(refs, dict):
                raise ValueError("credential mapping must be tenant-scoped")
            if any(
                not isinstance(ref, str)
                or not ref.startswith("cred://")
                or not isinstance(secret, str)
                or not secret
                for ref, secret in refs.items()
            ):
                raise ValueError("credential entries must map cred:// refs to secret strings")
            normalized[tenant_id] = dict(refs)
        return cls(normalized)
