"""A submission download never returns a partial or newly withdrawn file bundle."""

from hashlib import sha256
from types import SimpleNamespace

import pytest
from src.application.use_cases.dossier_attachment_bundle import ReadDossierAttachmentsUseCase
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import DocumentFileMetadata, DocumentFilePin


def source(index, body):
    return DocumentFileMetadata(
        DocumentFilePin(
            f"11111111-1111-1111-1111-{index:012d}", sha256(body).hexdigest(), "b" * 64
        ),
        "text/plain",
        "txt",
        len(body),
    )


def test_unknown_or_excessive_total_size_prevents_every_original_read():
    pins = tuple(
        DocumentFilePin(f"11111111-1111-1111-1111-{i:012d}", "a" * 64, "b" * 64) for i in range(3)
    )
    reads = []
    metadata = {
        pin: DocumentFileMetadata(pin, "application/pdf", "pdf", 20 * 1024 * 1024) for pin in pins
    }
    reader = SimpleNamespace(
        metadata=lambda pin, scope: metadata.get(pin),
        read=lambda pin, scope: reads.append(pin) or b"",
    )
    with pytest.raises(InvalidValue):
        ReadDossierAttachmentsUseCase(reader).read(pins, SimpleNamespace(tenant_id="tenant"))
    assert reads == []
    metadata.pop(pins[0])
    with pytest.raises(PermissionDenied):
        ReadDossierAttachmentsUseCase(reader).read(pins[:1], SimpleNamespace(tenant_id="tenant"))
    assert reads == []


def test_all_files_are_rechecked_after_read_and_corrupt_readers_cannot_return_a_bundle():
    body = b"current original"
    meta = source(1, body)
    state = [meta]

    def read(pin, scope):
        state[0] = None
        return body

    reader = SimpleNamespace(metadata=lambda pin, scope: state[0], read=read)
    with pytest.raises(PermissionDenied):
        ReadDossierAttachmentsUseCase(reader).read((meta.pin,), SimpleNamespace(tenant_id="tenant"))
    state[0] = meta
    reader.read = lambda pin, scope: body + b" "
    with pytest.raises(PermissionDenied):
        ReadDossierAttachmentsUseCase(reader).read((meta.pin,), SimpleNamespace(tenant_id="tenant"))
    reader.read = lambda pin, scope: body
    result = ReadDossierAttachmentsUseCase(reader).read(
        (meta.pin,), SimpleNamespace(tenant_id="tenant")
    )
    assert result == ((meta, body),)
