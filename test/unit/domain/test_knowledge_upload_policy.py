"""지식 문서 업로드 정책 — 무엇을 받아들이는가 (PLAN_32 §3 step1 · #8).

## 🔴 RED 로 여는 이유

계획서는 업로드 검증을 *"허용 MIME/확장자 화이트리스트, max bytes, 악성/매크로 스캔,
`content_hash` 중복차단"* 한 줄로 적는다. 그 한 줄이 실제로는 **서로 다른 실패 모드 넷**이고,
그중 셋은 선언값을 믿으면 뚫린다 — 확장자·content-type 은 **업로더가 고른 문자열**이다.

이 레포에는 이미 같은 문제를 푼 선례가 있다(`drivers/web_upload.py`, 매장 사진). 거기서
얻은 모양을 그대로 가져온다: **ext·content-type·실제 매직바이트 3-way 일치**.

⚠️ **텍스트는 매직바이트가 없다.** `.txt`/`.md` 는 시그니처로 판정할 수 없으므로 다른 질문을
한다 — *"UTF-8 로 디코드되는가, NUL 바이트가 없는가"*. 이 구별을 안 하면 둘 중 하나가 된다:
텍스트를 통째로 거부하거나(계획서가 원한 매뉴얼 업로드가 죽는다), 아무 바이너리나
`text/plain` 으로 통과시키거나.
"""

from __future__ import annotations

import hashlib

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.knowledge_upload_policy import (
    DEFAULT_MAX_UPLOAD_BYTES,
    accept_document,
    storage_key_for,
)

_PDF = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\n"
_DOCX = b"PK\x03\x04" + b"\x00" * 60
_TEXT = "근로계약서 양식\n주 15시간 이상.\n".encode()

_TENANT = "11111111-1111-4111-8111-111111111111"
_STORE = "22222222-2222-4222-8222-222222222222"


def test_a_pdf_is_accepted_and_addressed_by_its_content() -> None:
    accepted = accept_document(filename="근로계약서.pdf", data=_PDF, content_type="application/pdf")
    assert accepted.extension == "pdf"
    assert accepted.size == len(_PDF)
    # 🔒 해시는 **내용**의 함수다 — 파일명이 바뀌어도 같은 문서다(중복 인입 차단의 근거).
    assert accepted.content_hash == hashlib.sha256(_PDF).hexdigest()
    again = accept_document(filename="사본.pdf", data=_PDF, content_type="application/pdf")
    assert again.content_hash == accepted.content_hash


def test_a_docx_is_accepted() -> None:
    accepted = accept_document(
        filename="운영매뉴얼.docx",
        data=_DOCX,
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    assert accepted.extension == "docx"


@pytest.mark.parametrize(
    "filename,content_type", [("메모.txt", "text/plain"), ("메모.md", "text/markdown")]
)
def test_plain_text_is_accepted_without_magic_bytes(filename: str, content_type: str) -> None:
    """텍스트에는 시그니처가 없다 — 그래서 **디코드 가능성**을 대신 묻는다."""
    accepted = accept_document(filename=filename, data=_TEXT, content_type=content_type)
    assert accepted.size == len(_TEXT)


def test_an_executable_renamed_to_pdf_is_rejected() -> None:
    """🔒 선언값을 믿지 않는다 — ELF 를 `.pdf`·`application/pdf` 로 선언해도 막힌다."""
    with pytest.raises(InvalidValue):
        accept_document(
            filename="악성.pdf",
            data=b"\x7fELF\x02\x01\x01" + b"\x00" * 32,
            content_type="application/pdf",
        )


def test_a_binary_declared_as_text_is_rejected() -> None:
    """NUL 바이트가 있는 것은 텍스트가 아니다 — 텍스트 경로가 우회로가 되면 안 된다."""
    with pytest.raises(InvalidValue):
        accept_document(
            filename="메모.txt", data=b"ok\x00\x01\x02binary", content_type="text/plain"
        )


def test_the_declared_type_must_agree_with_the_extension() -> None:
    """확장자와 content-type 이 어긋나면 거부 — 둘 다 업로더가 고른 값이라 대조가 필요하다."""
    with pytest.raises(InvalidValue):
        accept_document(filename="문서.pdf", data=_PDF, content_type="text/plain")


def test_an_unknown_content_type_is_rejected() -> None:
    with pytest.raises(InvalidValue):
        accept_document(filename="페이지.html", data=b"<html></html>", content_type="text/html")


def test_an_oversized_document_is_rejected() -> None:
    with pytest.raises(InvalidValue):
        accept_document(
            filename="큰문서.pdf",
            data=_PDF + b"\x00" * DEFAULT_MAX_UPLOAD_BYTES,
            content_type="application/pdf",
        )


def test_an_empty_document_is_rejected() -> None:
    """빈 파일은 성공한 업로드처럼 보이고 워커에서만 실패한다 — 앞에서 막는다."""
    with pytest.raises(InvalidValue):
        accept_document(filename="빈문서.pdf", data=b"", content_type="application/pdf")


def test_the_cap_is_overridable_so_the_edge_can_tighten_it() -> None:
    with pytest.raises(InvalidValue):
        accept_document(filename="문서.pdf", data=_PDF, content_type="application/pdf", max_bytes=8)


def test_the_storage_key_is_tenant_prefixed_and_content_addressed() -> None:
    key = storage_key_for(
        tenant_id=_TENANT, store_id=_STORE, content_hash="a" * 64, extension="pdf"
    )
    assert key.startswith(f"{_TENANT}/")
    assert key.endswith(".pdf")
    assert "a" * 64 in key


def test_the_same_document_in_the_same_store_gets_the_same_key() -> None:
    """내용 주소라 재업로드가 새 객체를 만들지 않는다(멱등)."""
    args = {"tenant_id": _TENANT, "store_id": _STORE, "content_hash": "b" * 64, "extension": "pdf"}
    assert storage_key_for(**args) == storage_key_for(**args)


@pytest.mark.parametrize("bad", ["../other", "a/b", "..", "", "x" * 100])
def test_a_store_id_that_could_escape_the_prefix_is_rejected(bad: str) -> None:
    """🔒 키 경계는 **크로스테넌트 write** 문제다 — `store_id` 는 요청이 고른 값이다."""
    with pytest.raises(InvalidValue):
        storage_key_for(tenant_id=_TENANT, store_id=bad, content_hash="c" * 64, extension="pdf")


def test_a_tenant_scoped_document_may_have_no_store() -> None:
    """테넌트 전체 문서(매장 무관)도 있다 — 그때도 키는 테넌트로 시작해야 한다."""
    key = storage_key_for(tenant_id=_TENANT, store_id=None, content_hash="d" * 64, extension="pdf")
    assert key.startswith(f"{_TENANT}/")
    assert ".." not in key and "//" not in key


def test_a_forged_content_hash_cannot_bend_the_key() -> None:
    """해시 자리에 경로를 넣어도 키가 밖으로 나가지 못한다."""
    with pytest.raises(InvalidValue):
        storage_key_for(
            tenant_id=_TENANT, store_id=_STORE, content_hash="../../etc/passwd", extension="pdf"
        )


def _docx(*, with_macro: bool) -> bytes:
    """최소 OOXML 컨테이너. 매크로 유무만 다르다 — 둘 다 매직바이트는 동일한 zip 이다."""
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<document>취업규칙</document>")
        if with_macro:
            archive.writestr("word/vbaProject.bin", b"\x00\x01macro")
    return buf.getvalue()


_DOCX_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def test_a_macro_bearing_document_is_rejected() -> None:
    """🔴 **확장자 화이트리스트가 이것을 못 막는다** (PLAN_32 §3 — 악성/매크로 스캔).

    `.docm` 은 허용 목록에 없지만 **이름만 `.docx` 로 바꾸면** 확장자·MIME·매직바이트가
    전부 통과한다 — 셋 다 zip 을 보기 때문이다. 매크로 문서는 정확히 그 경로로 들어온다.
    """
    with pytest.raises(InvalidValue, match="매크로"):
        accept_document(
            filename="취업규칙.docx",
            data=_docx(with_macro=True),
            content_type=_DOCX_CT,
        )


def test_a_plain_docx_still_passes() -> None:
    """🔒 양성 대조 — 매크로 검사가 office 업로드 자체를 막아 버리면 안 된다."""
    accepted = accept_document(
        filename="취업규칙.docx",
        data=_docx(with_macro=False),
        content_type=_DOCX_CT,
    )

    assert accepted.extension == "docx"


def test_the_macro_check_does_not_fire_on_other_formats() -> None:
    """PDF·이미지는 zip 이 아니라 검사가 무의미하다 — 여기서 오탐이 나면 전 형식이 막힌다."""
    accepted = accept_document(
        filename="메뉴판.pdf", data=b"%PDF-1.7\nbody", content_type="application/pdf"
    )
    assert accepted.extension == "pdf"
