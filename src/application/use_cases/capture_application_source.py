"""Capture admitted source bytes through the canonical port without inferring requirements."""

from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import (
    ApplicationSourceCapturePort,
    ApplicationSourceRequest,
    FetchedApplicationSource,
    TenantScope,
)


class CaptureApplicationSourceUseCase:
    def __init__(self, source: ApplicationSourceCapturePort) -> None:
        self._source = source

    def capture(
        self, request: ApplicationSourceRequest, scope: TenantScope
    ) -> FetchedApplicationSource:
        if scope.tenant_id != request.tenant_id:
            raise PermissionDenied("source capture must remain in the verified case scope")
        result = self._source.fetch(request, scope)
        if result.source_url != request.source_url:
            raise PermissionDenied("captured source differs from the admitted notice")
        return result
