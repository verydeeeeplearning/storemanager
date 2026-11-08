"""지식 문서 업로드 정책 — 무엇을 받아들이는가 (PLAN_32 §3 step1 · #8).

**외부 의존 0**(stdlib). 여기가 소유하는 것은 *무엇을* 받는가이고, *누가* 올릴 수 있는가는
API 층이 소유한다(역할 어휘가 그 층의 것이기 때문 — 아래 ⚠️).

## 왜 선언값을 믿지 않는가

확장자도 content-type 도 **업로더가 고른 문자열**이다. 그래서 셋을 대조한다:

    확장자  ·  content-type  ·  실제 바이트(매직) — 셋이 같은 타입을 가리켜야 통과

같은 판정을 매장 사진 업로드(`infrastructure/drivers/web_upload.py`)가 이미 한다. 여기서
다시 쓰는 이유는 **허용 목록이 다르기 때문**이다(문서 + 멀티모달 vs 사진 전용). 규칙을
복제한 것이 아니라 어휘가 다른 두 표면이다.

⚠️ **텍스트에는 매직바이트가 없다.** `.txt`/`.md` 는 시그니처로 판정할 수 없으므로 다른
질문을 한다 — *"UTF-8 로 디코드되는가, NUL 이 없는가"*. 이 구별을 빼면 둘 중 하나가 된다:
텍스트를 통째로 거부하거나(계획서가 원한 매뉴얼 업로드가 죽는다), 아무 바이너리나
`text/plain` 으로 통과시키거나.

⚠️ **`.docx` 는 zip 이라 `.zip` 과 매직이 같다**(`PK\\x03\\x04`). 매직만으로는 둘을 못
가른다 — content-type 화이트리스트와 크기 상한이 그 자리를 메우고, 최종 판정은 파서가 한다.
이 한계를 숨기지 않고 적어 둔다.

🔴 **악성코드 스캔은 여기 없다.** 계획서(§3 step1)가 *"악성/매크로 스캔"* 을 요구하지만
스캐너가 이 레포에 없다 — 없는 것을 있는 척하지 않는다. 공백은
`test/security/test_knowledge_upload_authz.py` 가 센서로 등재한다(스캐너가 붙으면 그
테스트가 갱신을 요구한다). 지금의 완화책은 업로드 주체가 admin-tier 로 제한되고
(자기 테넌트), 파일이 실행되지 않으며, 크기·타입이 좁다는 것뿐이다.

⚠️ **injection 은 여기서 막지 않는다** — doc 본문은 인입 시점에도 여전히 untrusted 다
(D10 격리 템플릿). 업로드 검증이 그 책임을 대신한다고 읽으면 안 된다.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from uuid import UUID

from src.domain.errors import InvalidValue
from src.domain.value_objects.approval import canonical_payload_hash

# 단건 업로드 상한(기본 20MB). env 를 읽지 않는다 — 도메인은 순수해야 하고, 운영값은
# 호출자가 `max_bytes` 로 넘긴다(가장자리에서 더 좁히는 것은 언제나 허용).
DEFAULT_MAX_UPLOAD_BYTES = 20 * 1024 * 1024

# 확장자 → 정규 타입. content-type → 정규 타입. 셋째(매직)와 함께 3-way 로 대조한다.
_EXT_TO_TYPE: dict[str, str] = {
    "pdf": "pdf",
    "docx": "docx",
    "txt": "text",
    "md": "text",
    "jpg": "jpeg",
    "jpeg": "jpeg",
    "png": "png",
    "webp": "webp",
}
_CT_TO_TYPE: dict[str, str] = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "text/plain": "text",
    "text/markdown": "text",
    "image/jpeg": "jpeg",
    "image/png": "png",
    "image/webp": "webp",
}


def preferred_document_extension(content_type: str) -> str | None:
    """Canonical download suffix from the same upload type whitelist."""
    kind = _CT_TO_TYPE.get(content_type)
    if kind == "text":
        return "md" if content_type == "text/markdown" else "txt"
    return "jpg" if kind == "jpeg" else kind


# 키 조각 화이트리스트 — '/'·'.'·'..' 를 **구조적으로** 배제해 경로 탈출을 막는다.
_KEY_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
# 매장에 매이지 않은 테넌트 문서의 자리 표시자. 화이트리스트를 통과하는 값이어야 한다.
_TENANT_WIDE_SEGMENT = "_tenant"


@dataclass(frozen=True)
class AcceptedDocument:
    """검증을 통과한 업로드. 저장·큐잉에 필요한 것만 담는다."""

    content_type: str
    extension: str
    content_hash: str
    size: int


def _sniff(data: bytes) -> str | None:
    """매직바이트 positive whitelist. 인식 못 하면 None(= 거부 대상)."""
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:4] == b"PK\x03\x04":
        return "docx"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _has_vba_macros(data: bytes) -> bool:
    """OOXML 컨테이너(docx)에 VBA 프로젝트가 들어 있는가 — 계획서의 *"악성/매크로 스캔"* 중
    **매크로** 절반이다 (PLAN_32 §3 step1).

    🔴 **확장자 화이트리스트가 이것을 못 막는다.** `.docm` 은 목록에 없지만, `.docm` 을
    `.docx` 로 **이름만 바꾸면** 확장자·MIME·매직바이트가 전부 통과한다 — 셋 다 zip 을
    보기 때문이다. 매크로가 든 문서는 그렇게 들어온다.

    🔒 `namelist()` 는 **압축을 풀지 않는다** — 중앙 디렉터리만 읽으므로 zip bomb 이
    여기서 터지지 않는다.

    ⚠️ 이것은 **악성코드 스캔이 아니다.** VBA 의 존재만 본다. 실행 파일·매크로 아닌
    익스플로잇은 별도 엔진이 필요하고 그 엔진은 아직 이 레포에 없다 — 없는 것을 있는 척
    하지 않는다.
    """
    import io
    import zipfile

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
    except (zipfile.BadZipFile, OSError):
        # zip 으로 안 읽히면 매직바이트 검사가 이미 걸러낼 몫이다(여기서 판정하지 않는다).
        return False
    return any(name.lower().endswith("vbaproject.bin") for name in names)


def _is_text(data: bytes) -> bool:
    """텍스트인가 — 시그니처가 없으므로 디코드 가능성과 NUL 부재로 판정한다."""
    if b"\x00" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def accept_document(
    *,
    filename: str,
    data: bytes,
    content_type: str,
    max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
) -> AcceptedDocument:
    """업로드 한 건을 판정한다. 통과하면 `AcceptedDocument`, 아니면 `InvalidValue`.

    순서가 의미를 가진다 — **싼 거부를 먼저** 한다(크기 → 선언값 → 실제 바이트).
    바이트를 훑기 전에 크기를 막아야 큰 파일이 메모리를 지나가지 않는다.
    """
    if not data:
        # 빈 파일은 성공한 업로드처럼 보이고 워커에서만 실패한다 — 앞에서 막는다.
        raise InvalidValue("빈 문서는 업로드할 수 없다")
    if len(data) > max_bytes:
        raise InvalidValue(f"업로드 크기 초과: {len(data)} > {max_bytes}")

    declared = _CT_TO_TYPE.get(content_type)
    if declared is None:
        raise InvalidValue(f"허용되지 않은 content-type: {content_type!r}")
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    by_ext = _EXT_TO_TYPE.get(ext)
    if by_ext is None:
        raise InvalidValue(f"허용되지 않은 파일 확장자: {ext!r}")
    if by_ext != declared:
        raise InvalidValue(f"확장자와 content-type 불일치: ext={ext} content_type={content_type}")

    if declared == "text":
        if not _is_text(data):
            raise InvalidValue("텍스트로 선언됐지만 UTF-8 로 읽히지 않는다(위장 업로드 거부)")
    else:
        sniffed = _sniff(data)
        if sniffed is None:
            raise InvalidValue("매직바이트 미인식 — 허용 형식이 아니다(위장 업로드 거부)")
        if sniffed != declared:
            raise InvalidValue(f"선언 타입과 실제 바이트 불일치: 선언={declared} 실제={sniffed}")
        if declared == "docx" and _has_vba_macros(data):
            raise InvalidValue("매크로가 포함된 문서는 업로드할 수 없다(VBA 프로젝트 발견)")

    return AcceptedDocument(
        content_type=content_type,
        extension=ext,
        content_hash=hashlib.sha256(data).hexdigest(),
        size=len(data),
    )


def storage_key_for(
    *, tenant_id: str, store_id: str | None, content_hash: str, extension: str
) -> str:
    """저장 키 — **테넌트 prefix + 내용 주소**. 같은 문서는 같은 키(멱등).

    🔒 조각을 전부 화이트리스트로 검사한 뒤 조립한다. 조립 후 탈출 문자열을 찾는 방식은
    한 번 놓치면 끝이라, *만들 수 있는 문자열의 집합* 자체를 좁힌다.
    """
    if not _KEY_SEGMENT_RE.match(tenant_id.replace("-", "")):
        raise InvalidValue(f"저장 키에 쓸 수 없는 tenant_id: {tenant_id!r}")
    segment = _TENANT_WIDE_SEGMENT if store_id is None else store_id.replace("-", "")
    if not _KEY_SEGMENT_RE.match(segment):
        raise InvalidValue(f"저장 키에 쓸 수 없는 store_id: {store_id!r}")
    if not _HEX64_RE.match(content_hash):
        raise InvalidValue("content_hash 는 sha256 16진 64자여야 한다")
    if extension not in _EXT_TO_TYPE:
        raise InvalidValue(f"저장 키에 쓸 수 없는 확장자: {extension!r}")
    key = f"{tenant_id}/knowledge/{segment}/{content_hash}.{extension}"
    if ".." in key or "//" in key or not key.startswith(f"{tenant_id}/"):
        raise InvalidValue("스토리지 키 경계 위반(경로 탈출 차단)")
    return key


def _identity_scope_id(value: str) -> str:
    try:
        return str(UUID(value))
    except ValueError:
        return value


def document_identity_for(*, tenant_id: str, store_id: str | None, content_hash: str) -> str:
    """새 원본의 신원. 같은 바이트라도 매장·전역 범위가 다르면 분리합니다."""
    storage_key_for(
        tenant_id=tenant_id, store_id=store_id, content_hash=content_hash, extension="txt"
    )
    return "doc-v2-" + canonical_payload_hash(
        {
            "schema": "knowledge-document-v2",
            "tenant_id": _identity_scope_id(tenant_id),
            "store_id": None if store_id is None else _identity_scope_id(store_id),
            "content_hash": content_hash,
        }
    )


def document_identity_matches(
    doc_id: str, *, tenant_id: str, store_id: str | None, content_hash: str
) -> bool:
    """기존 내용 해시 신원과 현재 범위에 맞는 새 신원만 인정합니다."""
    if not isinstance(doc_id, str):
        return False
    try:
        expected = document_identity_for(
            tenant_id=tenant_id, store_id=store_id, content_hash=content_hash
        )
    except InvalidValue:
        return False
    return doc_id in {content_hash, expected}
