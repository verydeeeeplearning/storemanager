"""Server-bound official application source capture; origin admission is the adapter's job."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from typing import Protocol
from urllib.parse import urlsplit
from uuid import UUID

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.state_runtime import TenantScope

APPLICATION_SOURCE_MAX_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class ApplicationSourceRequest:
    tenant_id: str
    store_id: str
    case_id: str
    opportunity_id: str
    source_version: str
    external_id: str
    source_url: str

    def __post_init__(self) -> None:
        for value in (self.tenant_id, self.store_id, self.case_id, self.opportunity_id):
            try:
                if str(UUID(value)) != value:
                    raise ValueError
            except (ValueError, TypeError, AttributeError) as exc:
                raise InvalidValue("application source scope must use canonical UUIDs") from exc
        if (
            not isinstance(self.source_version, str)
            or len(self.source_version) != 64
            or any(c not in "0123456789abcdef" for c in self.source_version)
        ):
            raise InvalidValue("application source version is invalid")
        if (
            not isinstance(self.external_id, str)
            or not self.external_id
            or len(self.external_id) > 500
        ):
            raise InvalidValue("application notice identifier is invalid")
        try:
            url = urlsplit(self.source_url)
            if (
                url.scheme != "https"
                or not url.hostname
                or url.username is not None
                or url.password is not None
                or url.fragment
                or url.port not in {None, 443}
                or len(self.source_url) > 2048
                or any(ord(c) < 32 for c in self.source_url)
            ):
                raise ValueError
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidValue("application source URL must be an absolute HTTPS URL") from exc


@dataclass(frozen=True, slots=True)
class FetchedApplicationSource:
    source_url: str
    content_type: str
    body: bytes
    observed_at: datetime

    def __post_init__(self) -> None:
        if type(self.body) is not bytes or not 0 < len(self.body) <= APPLICATION_SOURCE_MAX_BYTES:
            raise InvalidValue("application source bytes are empty or oversized")
        if self.content_type not in {
            "text/html",
            "application/pdf",
        }:
            raise InvalidValue("application source content type is unsupported")
        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise InvalidValue("application source observation time must be timezone-aware")

    @property
    def content_sha256(self) -> str:
        return sha256(self.body).hexdigest()


class ApplicationSourceCapturePort(Protocol):
    def fetch(
        self, request: ApplicationSourceRequest, scope: TenantScope
    ) -> FetchedApplicationSource: ...
