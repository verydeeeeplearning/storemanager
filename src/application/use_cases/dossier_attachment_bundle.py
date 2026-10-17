"""Read a complete bounded attachment set through the canonical file access port."""

from collections.abc import Sequence
from hashlib import sha256

from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    DocumentFileMetadata,
    DocumentFilePin,
    DocumentFileReaderPort,
    TenantScope,
)


class ReadDossierAttachmentsUseCase:
    def __init__(self, reader: DocumentFileReaderPort) -> None:
        self._reader = reader

    def read(
        self, pins: Sequence[DocumentFilePin], scope: TenantScope
    ) -> tuple[tuple[DocumentFileMetadata, bytes], ...]:
        if not pins or len(pins) > 20 or len(set(pins)) != len(pins):
            raise InvalidValue("attachment bundle requires one to twenty unique source pins")
        metadata = []
        for pin in pins:
            meta = self._reader.metadata(pin, scope)
            if meta is None or meta.pin != pin:
                raise PermissionDenied("an attachment no longer matches its approved source")
            metadata.append(meta)
        if sum(meta.size_bytes for meta in metadata) > 40 * 1024 * 1024:
            raise InvalidValue("attachment bundle exceeds forty megabytes")
        files = []
        for meta in metadata:
            body = self._reader.read(meta.pin, scope)
            if len(body) != meta.size_bytes or sha256(body).hexdigest() != meta.pin.content_sha256:
                raise PermissionDenied("attachment reader returned bytes outside its source pin")
            files.append((meta, body))
        if any(self._reader.metadata(meta.pin, scope) != meta for meta in metadata):
            raise PermissionDenied("attachment authority changed while assembling the bundle")
        return tuple(files)
