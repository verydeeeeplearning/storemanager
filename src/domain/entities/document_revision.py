"""Immutable document provenance; linking a source does not promote rule maturity."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass

from src.domain.errors import InvalidValue


class DocumentRevisionConflict(RuntimeError):
    """The source, relation or review changed; reload before deciding."""


@dataclass(frozen=True, slots=True)
class DocumentPage:
    index: int
    text: str

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class DocumentManifest:
    pages: tuple[DocumentPage, ...]
    canonicalization: str = "text-pages-nfc-lf-v1"

    def __post_init__(self) -> None:
        if not self.pages or len(self.pages) > 10000:
            raise InvalidValue("document must contain 1 to 10000 pages")
        if tuple(page.index for page in self.pages) != tuple(range(len(self.pages))):
            raise InvalidValue("page indexes must be contiguous and zero based")
        if self.canonicalization != "text-pages-nfc-lf-v1":
            raise InvalidValue("unsupported document canonicalization")

    @classmethod
    def from_pages(cls, pages: Mapping[int, str]) -> DocumentManifest:
        if any(
            type(index) is not int or not isinstance(value, str) for index, value in pages.items()
        ):
            raise InvalidValue("pages require integer indexes and text")
        return cls(
            tuple(
                DocumentPage(
                    index,
                    unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n")),
                )
                for index, text in sorted(pages.items())
            )
        )

    def payload(self) -> dict[str, object]:
        return {
            "canonicalization": self.canonicalization,
            "pages": [
                {"index": page.index, "text": page.text, "digest": page.digest}
                for page in self.pages
            ],
        }

    @property
    def digest(self) -> str:
        data = json.dumps(self.payload(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(data.encode("utf-8")).hexdigest()


def revision_hashes(
    old_doc_id: str,
    old: DocumentManifest,
    new: DocumentManifest,
    page_mapping: tuple[tuple[int, int], ...],
) -> dict[tuple[str, int], str]:
    if any(
        not isinstance(pair, (tuple, list))
        or len(pair) != 2
        or any(type(index) is not int for index in pair)
        for pair in page_mapping
    ):
        raise InvalidValue("page mappings require pairs of integer indexes")
    if not page_mapping or len({pair[0] for pair in page_mapping}) != len(page_mapping):
        raise InvalidValue("revision requires an explicit, unambiguous page mapping")
    result = {}
    for old_page, new_page in page_mapping:
        if (
            type(old_page) is not int
            or type(new_page) is not int
            or not 0 <= old_page < len(old.pages)
            or not 0 <= new_page < len(new.pages)
        ):
            raise InvalidValue("revision page is not present in the parsed manifest")
        result[(old_doc_id, old_page)] = new.pages[new_page].digest
    return result
