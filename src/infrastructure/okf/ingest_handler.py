"""인입 잡 하나를 실제로 처리한다 — 업로드가 만든 잡의 **소비자** (PLAN_32 A10).

`drain_ingest_jobs` 는 claim 과 상태 전이만 안다. 잡 하나를 *무엇으로* 만드는지는 여기다:

    storage_key → 원본 바이트 → (텍스트 | 바이너리) → LightRAG 4-store

## 🔒 `content_type` 은 **MIME 문자열**이다 (실측 2026-08-18)

`accept_document` 가 돌려주는 `content_type` 은 선언된 MIME 그대로이고
(`text/plain`·`application/pdf`·…), 그 값이 잡 행에 저장된다. 도메인 정책 내부의 짧은 이름
(`text`·`pdf`)이 아니다 — 짧은 이름으로 분기하면 **모든 텍스트 문서가 MinerU 경로로 가서**
파서를 통과하지 못하고 실패한다. 확인하지 않았으면 그렇게 썼을 자리다.

## 왜 두 갈래인가

- **텍스트**(`text/plain`·`text/markdown`) — 파싱할 것이 없다. 바로 `ingest_text_job`.
  D12 신뢰 헤더 prepend·D10 격리·D9 임시파일 정리는 그 함수가 소유한다.
- **그 밖**(pdf·docx·이미지) — MinerU 가 파일 경로를 요구하므로 임시 파일로 떨어뜨린 뒤
  `ingest_parsed_document`(furniture 필터 포함)로 넘긴다.

⚠️ `lightrag`·`raganything`·`mineru` 는 **워커 이미지에만** 있다. 그래서 이 모듈은 그것들을
import 하지 않고, 실제 호출 두 개(`ingest_text_job`·`build_rag_anything`)를 **주입 가능한
인자**로 둔다 — 그래야 배선(바이트 가져오기·분기·임시파일)을 로컬 스위트로 검증할 수 있다.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path, PurePosixPath
from typing import Any

from src.domain.entities.document_revision import DocumentManifest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import StoragePort
from src.infrastructure.okf.document_manifest import parsed_manifest
from src.infrastructure.okf.raganything_ingest import DEFAULT_MAX_INDEXED_BLOCKS

_log = logging.getLogger(__name__)

# 파싱이 필요 없는 형식. 나머지는 전부 MinerU 를 거친다.
TEXT_CONTENT_TYPES = frozenset({"text/plain", "text/markdown"})

#: at-rest 보관 대상 scope. 전역 코퍼스(법령·공고)는 **공개 정보**라 암호화 보관이
#: 얻는 것이 없고, 조문 수천 건의 사본만 만든다. 매장이 올린 것만 보관한다.
ARCHIVED_SCOPES = frozenset({"tenant"})


def _suffix_for(storage_key: str) -> str:
    """임시 파일 확장자 — 저장 키가 내용주소+확장자라 거기서 그대로 딴다.

    MinerU 는 확장자로 파서를 고른다. 확장자를 잃으면 PDF 가 알 수 없는 바이너리가 된다.
    """
    suffix = PurePosixPath(storage_key).suffix
    if not suffix:
        raise ValueError(f"저장 키에 확장자가 없다: {storage_key!r}")
    return suffix


def build_ingest_handler(
    *,
    storage: StoragePort,
    kp_dsn: str,
    embedding_func: Any,
    llm_model_func: Any,
    vision_model_func: Any,
    embedding_dim: int,
    max_blocks: int = DEFAULT_MAX_INDEXED_BLOCKS,
    ingest_text: Callable[..., Any] | None = None,
    build_rag: Callable[..., Any] | None = None,
    ingest_parsed: Callable[..., Any] | None = None,
    kp_conn_factory: Callable[[], Any],
    at_rest_key: str | None = None,
) -> Callable[[Mapping[str, Any]], DocumentManifest | None]:
    """잡 하나를 처리하는 동기 콜러블을 만든다 — `drain_ingest_jobs(ingest=...)` 에 넣는다.

    주입 인자 셋(`ingest_text`·`build_rag`·`ingest_parsed`)은 기본값이 **워커 이미지 전용**
    함수다. 로컬 테스트는 이것을 대역으로 바꿔 배선만 검증한다.

    🔒 예외를 삼키지 않는다. 실패는 drain 이 재시도/종단으로 판정해야 하고, 여기서 접으면
    잡이 `processed` 로 끝나면서 색인은 비어 있는 상태가 된다.

    ## 🔴 그런데 그 계약만으로는 부족했다 (실측 2026-08-19)

    LightRAG 는 추출 실패를 **예외로 올리지 않는다** — `doc_status` 에 `failed` 를 적고
    계속 진행한다. 그래서 위 계약은 삼킬 예외가 오지 않아 무력했고, 잡은 `processed` 로
    닫히면서 지식 그래프는 비어 있었다. 그래서 인입 뒤 **상태를 회수한다**(`confirm`).
    성공이 아니면 예외를 올려 drain 의 기존 판정으로 돌린다.

    ## `kp_conn_factory` 는 필수다

    확인이 이 커넥션으로 이뤄지므로 없으면 핸들러를 만들 수 없다. 🔒 예전에는 이 인자가
    at-rest 키가 있을 때만 넘어왔다 — 그대로 뒀다면 `AT_REST_KEY` 를 안 켠 배포에서
    **상태 확인이 조용히 꺼졌을** 것이다. 켜고 끄는 것이 다른 두 관심사가 인자 하나를
    공유하고 있었다.

    ## at-rest 보관 (`at_rest_key`)

    주어지면 원본을 pgcrypto 로 암호화해 `okf_source_audit` 에 보관한다(D9/A10).
    ⚠️ **이것은 사본을 하나 늘리는 일이지 줄이는 일이 아니다.** LightRAG 의
    `lightrag_doc_full.content` 는 여전히 평문이고(그건 검색이 요구한다), 오브젝트
    스토리지의 원본도 그대로다. 보관본의 값어치는 *"파기 시 확실히 지워지는, 검색
    경로가 닿지 않는 사본"* 이라는 데 있다 — 그래서 파기 배선이 같은 커밋에 있다.

    🔒 키가 없으면 **조용히 건너뛴다** — 대신 그 결정을 조립 시점이 진다
    (`composition` 이 prod 에서 키 없이는 워커를 만들지 않는다). 문서마다 경고를
    찍으면 로그만 시끄럽고 아무도 안 고친다.
    """

    archiving = at_rest_key is not None
    if not archiving:
        _log.info("at-rest 보관 비활성 — AT_REST_KEY 가 없다")

    def archive(job: Mapping[str, Any], data: bytes, content_type: str) -> None:
        """원본을 암호화해 보관한다. 색인 **앞**에 둔다 — 색인이 실패해도 원본은 남는다."""
        if not archiving or str(job.get("scope") or "") not in ARCHIVED_SCOPES:
            return
        from src.infrastructure.okf.at_rest import store_source_document

        if content_type in TEXT_CONTENT_TYPES:
            content, encoding = data.decode("utf-8"), "utf-8"
        else:
            # PDF·이미지는 텍스트가 아니다. base64 로 담고 그 사실을 컬럼에 적는다.
            content, encoding = base64.b64encode(data).decode("ascii"), "base64"
        assert at_rest_key is not None  # archiving 이 보장
        # 🔒 **`with` 밖에서 붙잡지 않는다.** 팩토리는 풀의 컨텍스트 매니저를 돌려줄 수
        #    있고, 손으로 `close()` 하면 닫히기만 하고 **풀로 반납되지 않는다**
        #    (`test_connection_factory_contract` 가 잡았다 — 처음엔 try/finally 로 썼다).
        with kp_conn_factory() as conn:
            store_source_document(
                conn,
                doc_id=str(job["doc_id"]),
                tenant=str(job["tenant_id"]),
                content=content,
                key=at_rest_key,
                encoding=encoding,
            )

    def confirm(job: Mapping[str, Any]) -> None:
        """LightRAG 가 성공이라 적었는지 회수한다. 아니면 예외 → drain 이 판정한다.

        🔒 **주입 가능한 인자로 두지 않았다.** `ingest_text`·`build_rag`·`ingest_parsed`
        는 전부 대역으로 갈 수 있어서, 확인까지 주입 인자로 만들면 테스트가 셋을 대역으로
        갈 때 확인도 함께 사라진다 — 이음매만 무검증으로 남는 그 모양이다. 여기서는
        커넥션 팩토리만 받고 질의는 이 모듈이 소유한다.
        """
        from src.infrastructure.okf.ingest_processor import confirm_ingested

        with kp_conn_factory() as conn:
            confirm_ingested(conn, workspace=str(job["workspace"]), doc_id=str(job["doc_id"]))

    def handle(job: Mapping[str, Any]) -> DocumentManifest | None:
        storage_key = str(job["storage_key"])
        data = storage.get(storage_key)
        expected_hash = job.get("content_hash")
        if expected_hash is not None and hashlib.sha256(data).hexdigest() != expected_hash:
            raise InvalidValue("stored document bytes differ from the accepted upload")
        content_type = str(job.get("content_type") or "")
        archive(job, data, content_type)

        already_indexed = False
        if int(job.get("attempts") or 1) > 1:
            from src.infrastructure.okf.ingest_processor import (
                IngestFailedUpstream,
                IngestNotConfirmed,
            )

            try:
                confirm(job)
                already_indexed = True
            except (IngestFailedUpstream, IngestNotConfirmed):
                pass  # A failed/missing KP result still needs normal ingestion.

        if content_type in TEXT_CONTENT_TYPES:
            manifest = DocumentManifest.from_pages({0: data.decode("utf-8")})
            if already_indexed:
                return manifest
            text_fn = ingest_text
            if text_fn is None:
                from src.infrastructure.okf.ingest_processor import ingest_text_job

                text_fn = ingest_text_job
            asyncio.run(
                text_fn(
                    dict(job),
                    kp_dsn=kp_dsn,
                    # 업로드가 UTF-8 로 읽히는지 이미 확인했다(`accept_document`).
                    text=data.decode("utf-8"),
                    llm_model_func=llm_model_func,
                    embedding_func=embedding_func,
                    embedding_dim=embedding_dim,
                )
            )
            confirm(job)
            return manifest

        builder = build_rag
        if builder is None:
            from src.infrastructure.okf.raganything_ingest import build_rag_anything

            builder = build_rag_anything
        parser = ingest_parsed
        if parser is None:
            from src.infrastructure.okf.raganything_ingest import ingest_parsed_document

            parser = ingest_parsed_document

        # D9 — 파싱 산출물은 ephemeral. 원본도 여기서만 존재하고 블록과 함께 사라진다.
        with tempfile.TemporaryDirectory(prefix="okf_ingest_") as tmp:
            source = Path(tmp) / f"{job['doc_id']}{_suffix_for(storage_key)}"
            source.write_bytes(data)
            rag = builder(
                kp_dsn=kp_dsn,
                workspace=str(job["workspace"]),
                embedding_dim=embedding_dim,
                embedding_func=embedding_func,
                llm_model_func=llm_model_func,
                vision_model_func=vision_model_func,
                working_dir=str(Path(tmp) / "work"),
            )
            # 🔒 **명시적으로 넘긴다.** 기본값에만 맡기면 이 이음매가 무검증으로 남는다 —
            #    테스트가 파서를 대역으로 갈기 때문에, 여기서 인자를 빠뜨려도 아무도 못 본다.
            recovery_options: dict[str, Any] = {"skip_index": True} if already_indexed else {}
            partition = asyncio.run(
                parser(
                    rag,
                    file_path=str(source),
                    doc_id=str(job["doc_id"]),
                    max_blocks=max_blocks,
                    **recovery_options,
                )
            )
        confirm(job)
        return parsed_manifest(partition)

    return handle
