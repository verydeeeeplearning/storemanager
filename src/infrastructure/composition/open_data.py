"""공공데이터포털(data.go.kr) 계열 드라이버 조립과 K-Startup 공고 수집 연결 (연동 백로그 L6).

드라이버, 키, 정책, 유스케이스를 이어 붙이는 곳은 여기뿐이다. `parts.py`, `runtime.py` 는 건드리지
않는 별도 조각이다(공통 조립 파일은 다른 흐름이 함께 고친다). 이 조각은 패키지 `__init__` 에서
다시 내보내지 않으며 호출자가 직접 `composition.open_data` 를 import 한다.
(`sales_import` 와 같은 규칙이다.)

## 연결 범위

K-Startup 만 소비자(공고 수집, F030)에 연결했다. 소진공 상가정보(F042), 국토부 실거래가(F042),
기상청 단기예보(F033)는 드라이버 계약과 라이브 시험까지만 있고 소비자 연결은 없다.

## 서비스 키

`DATA_GO_KR_API_KEY` 하나로 네 원천을 모두 호출한다. 원천마다 포털에서 활용신청이 따로 필요하며,
승인 전 호출은 `OpenDataBlockedError` 로 끝난다. 키가 없으면 네트워크로 나가기 전에 같은
오류(`key_missing`)로 끝난다. 키는 env 에서 읽어 transport 에만 주입하고 드라이버, 로그, 오류
메시지에는 싣지 않는다.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, cast

from src.application.use_cases.ingest_grants import IngestReport, ingest_grants
from src.domain.errors.open_data import OpenDataBlockedError
from src.domain.interfaces.ports import StateRepository, TenantScope
from src.domain.interfaces.ports.grant_catalog_revision import GrantCatalogRevisionPort
from src.infrastructure.composition import parts
from src.infrastructure.drivers.base import (
    BaseDriver,
    DriverRequest,
    DriverResponse,
    HttpxTransport,
    Transport,
)
from src.infrastructure.drivers.credential_transport import CredentialInjectingTransport
from src.infrastructure.drivers.data_go_kr import (
    DATA_GO_KR_ARG_KEY,
    DATA_GO_KR_CRED_REF,
    DATA_GO_KR_HOST,
    DATA_GO_KR_KEY_ENV,
    DATA_GO_KR_KEY_PARAM,
    build_data_go_kr_base,
    normalize_service_key,
)
from src.infrastructure.drivers.kstartup import KSTARTUP_API_URL, KStartupDriver


def build_data_go_kr_egress_policy() -> Any:
    """`apis.data.go.kr` 하나만 허용하는 PolicySnapshot. 런타임 권위는 0이다."""
    return parts._single_host_egress_policy(host=DATA_GO_KR_HOST, label="datagokr")


class _MissingKeyTransport:
    """키가 없을 때의 transport. 네트워크로 나가지 않고 영구 차단으로 끝낸다."""

    def __call__(self, request: DriverRequest) -> DriverResponse:
        raise OpenDataBlockedError(
            f"{DATA_GO_KR_KEY_ENV} 가 설정되지 않았습니다",
            code="NO_KEY",
            reason="key_missing",
        )


def build_data_go_kr_base_driver(
    *,
    environ: Mapping[str, str] | None = None,
    inner: Transport | None = None,
    sleeper: Callable[[float], None] | None = None,
) -> BaseDriver:
    """네 원천이 공유하는 `BaseDriver` - 분류 transport, 키 주입, 재시도.

    `environ` 은 시험에서 키를 바꿔 넣는 자리다. 운영 조립은 비워 두면 `os.environ` 을 읽는다.
    """
    env: Mapping[str, str] = os.environ if environ is None else environ
    key = normalize_service_key(env.get(DATA_GO_KR_KEY_ENV))
    transport: Transport
    if key is None:
        transport = _MissingKeyTransport()
    else:
        transport = CredentialInjectingTransport(
            inner if inner is not None else HttpxTransport(),
            resolver=lambda ref: key if ref == DATA_GO_KR_CRED_REF else None,
            arg_key=DATA_GO_KR_ARG_KEY,
            param_name=DATA_GO_KR_KEY_PARAM,
        )
    if sleeper is None:
        return build_data_go_kr_base(transport)
    return build_data_go_kr_base(transport, sleeper=sleeper)


def build_kstartup_driver(
    *,
    environ: Mapping[str, str] | None = None,
    inner: Transport | None = None,
    sleeper: Callable[[float], None] | None = None,
) -> KStartupDriver:
    return KStartupDriver(
        base=build_data_go_kr_base_driver(environ=environ, inner=inner, sleeper=sleeper)
    )


@dataclass(frozen=True)
class KStartupIngestReport:
    """K-Startup 수집 결과 - 읽은 공고와 확인이 필요한 공고를 나눠 적재한 결과.

    `flagged_ids` 는 필수 필드가 비어 낮은 신뢰도로 적재한 공고 번호다. `degraded` 가 참이면 상류가
    실패해 낡은 캐시로 대신한 결과이고, `unreadable_rows` 는 객체가 아니어서 읽지 못한 행 수다.
    """

    complete: IngestReport
    flagged: IngestReport
    flagged_ids: tuple[str, ...]
    total_count: int
    degraded: bool
    unreadable_rows: int


def ingest_kstartup_grants(
    *,
    repo: object,
    scope: object,
    extracted_at: str,
    rows: int = 100,
    max_pages: int = 1,
    revisions: object | None = None,
    driver: KStartupDriver | None = None,
) -> KStartupIngestReport:
    """K-Startup 공고를 수집해 전역 카탈로그에 적재한다 (공고 수집 F030의 두 번째 원천).

    필수 필드(공고 번호, 제목, 접수 마감일, 상세 주소)가 모두 있는 공고는
    소스 기본 신뢰도로 적재한다.
    하나라도 비면 버리지 않고 `low_confidence` 로 적재한다. 신뢰도가 초안 생성 기준(0.6) 아래로
    내려가므로 사람이 원문을 확인하기 전에는 초안을 만들지 못한다. 마감일이 없는 공고를 상시
    모집으로 읽어 조용히 통과시키지 않기 위한 장치다.

    전역 행(tenant_id NULL) 쓰기이므로 `repo`/`scope` 는 플랫폼 service-role 경로여야 한다.
    """
    kstartup = driver if driver is not None else build_kstartup_driver()
    page = kstartup.fetch_all(
        credential_ref=DATA_GO_KR_CRED_REF,
        rows=rows,
        max_pages=max_pages,
        policy=build_data_go_kr_egress_policy(),
    )
    complete = [
        a.to_grant_catalog(source_url=KSTARTUP_API_URL) for a in page.items if not a.needs_review
    ]
    flagged = [
        a.to_grant_catalog(source_url=KSTARTUP_API_URL) for a in page.items if a.needs_review
    ]
    common: dict[str, Any] = {
        "source": "kstartup",
        "repo": cast(StateRepository, repo),
        "scope": cast(TenantScope, scope),
        "extracted_at": extracted_at,
        "revisions": cast("GrantCatalogRevisionPort | None", revisions),
    }
    return KStartupIngestReport(
        complete=ingest_grants(catalogs=complete, **common),
        flagged=ingest_grants(catalogs=flagged, low_confidence=True, **common),
        flagged_ids=tuple(c.external_id for c in flagged),
        total_count=page.total_count,
        degraded=page.degraded,
        unreadable_rows=page.unreadable_rows,
    )
