"""모델 해석 없이 보관하는 DCM-006 세무 원본의 불변 정보입니다."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from src.domain.errors import InvalidValue
from src.domain.services.knowledge_upload_policy import (
    preferred_document_extension,
    storage_key_for,
)
from src.domain.value_objects.approval import canonical_payload_hash


def tax_original_ref(tenant_id: str, store_id: str, content_hash: str) -> str:
    tenant, store = str(UUID(tenant_id)), str(UUID(store_id))
    storage_key_for(tenant_id=tenant, store_id=store, content_hash=content_hash, extension="txt")
    return str(uuid5(NAMESPACE_URL, f"storeos:tax-original:v1:{tenant}:{store}:{content_hash}"))


@dataclass(frozen=True)
class TaxHandoffOriginal:
    original_ref: str
    tenant_id: str
    store_id: str
    filename: str
    content_type: str
    extension: str
    original_sha256: str
    byte_size: int
    created_by: str
    created_at: datetime
    storage_state: Literal["pending", "ready"] = "pending"
    stored_at: datetime | None = None
    manifest_sha256: str = field(init=False)

    def __post_init__(self) -> None:
        try:
            expected = tax_original_ref(self.tenant_id, self.store_id, self.original_sha256)
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidValue("tax original requires canonical tenant/store identifiers") from exc
        if self.original_ref != expected:
            raise InvalidValue("tax original identity differs from its scoped bytes")
        expected_extension = preferred_document_extension(self.content_type)
        if expected_extension is None or self.extension not in (
            {"jpg", "jpeg"} if expected_extension == "jpg" else {expected_extension}
        ):
            raise InvalidValue("tax original type and suffix differ")
        if (
            not isinstance(self.filename, str)
            or not self.filename.isprintable()
            or not 0 < len(self.filename) <= 300
            or self.filename != self.filename.strip()
        ):
            raise InvalidValue("tax original filename must be bounded and printable")
        if (
            isinstance(self.byte_size, bool)
            or not isinstance(self.byte_size, int)
            or not 1 <= self.byte_size <= 20 * 1024 * 1024
        ):
            raise InvalidValue("tax original byte size is outside the upload limit")
        if not isinstance(self.created_by, str) or not 0 < len(self.created_by.strip()) <= 500:
            raise InvalidValue("tax original requires its server creator")
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise InvalidValue("tax original creation time requires a timezone")
        if self.storage_state == "pending":
            if self.stored_at is not None:
                raise InvalidValue("pending original cannot claim storage confirmation")
        elif self.storage_state != "ready" or self.stored_at is None:
            raise InvalidValue("ready original requires storage confirmation")
        elif (
            self.stored_at.tzinfo is None
            or self.stored_at.utcoffset() is None
            or self.stored_at < self.created_at
        ):
            raise InvalidValue("tax original storage time is invalid")
        self.blob_key()
        object.__setattr__(self, "manifest_sha256", canonical_payload_hash(self.manifest()))

    def manifest(self) -> dict[str, str | int]:
        return {
            "schema": "tax-original-v1",
            "purpose": "tax_handoff",
            "data_class": "DCM-006",
            "tenant_id": self.tenant_id,
            "store_id": self.store_id,
            "original_ref": self.original_ref,
            "filename": self.filename,
            "content_type": self.content_type,
            "extension": self.extension,
            "original_sha256": self.original_sha256,
            "byte_size": self.byte_size,
        }

    def blob_key(self) -> str:
        key = storage_key_for(
            tenant_id=self.tenant_id,
            store_id=self.store_id,
            content_hash=self.original_sha256,
            extension=self.extension,
        )
        return key.replace("/knowledge/", f"/tax-originals/{self.original_ref}/", 1)
