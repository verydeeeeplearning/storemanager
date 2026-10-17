"""K-Startup 사업 공고 어댑터 - getAnnouncementInformation01 응답 → KStartupAnnouncement.

연동 백로그 L6 / F030.

창업진흥원 K-Startup 사업 통합 공고 조회 서비스(data.go.kr 15125364)를 `BaseDriver` 위에 올린다.
기업마당 드라이버(`bizinfo.py`)와 같은 구조이며, 공고 수집의 두 번째 원천이다.

## 확인한 것과 추정한 것

- 확인: 서비스 URL `https://apis.data.go.kr/B552735/kisedKstartupService01`, 오퍼레이션 이름,
  개발계정 일 10,000건(공식 서비스 페이지와 제3자 문서 NomaDamas/k-skill).
- 제3자 문서로만 확인: 공고 항목 필드 이름(`biz_pbanc_nm`, `intg_pbanc_biz_nm`, `supt_regin`,
  `supt_biz_clsfc`, `aply_trgt`, `pbanc_rcpt_bgng_dt`, `pbanc_rcpt_end_dt`, `detl_pg_url`,
  `rcrt_prgs_yn`, `pbanc_sn`)와 날짜 형식 `YYYYMMDD`.
- 추정: 요청 파라미터 `page`, `perPage`, `returnType` 의 정확한 이름, 응답 봉투의
  `totalCount`/`matchCount`/`currentCount`, 기관 이름 필드 `pbanc_ntrp_nm`.
  라이브 시험(`test/integration/test_data_go_kr_live.py`)이 확정한다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from src.domain.interfaces.ports import PolicySnapshot
from src.domain.interfaces.ports.open_data import GrantAnnouncementSourcePort
from src.domain.value_objects.open_data import KStartupAnnouncement, OpenDataPage
from src.infrastructure.drivers.data_go_kr import (
    DATA_GO_KR_HOST,
    DataGoKrDriverBase,
    clean_text,
    find_items,
    find_total,
    require_positive,
    rows_from,
)

KSTARTUP_PATH = "/B552735/kisedKstartupService01/getAnnouncementInformation01"
KSTARTUP_API_URL = f"https://{DATA_GO_KR_HOST}{KSTARTUP_PATH}"


def _flag(value: Any) -> bool | None:
    text = clean_text(value)
    if text is None:
        return None
    upper = text.upper()
    if upper == "Y":
        return True
    if upper == "N":
        return False
    return None


def map_kstartup_item(raw: Mapping[str, Any]) -> KStartupAnnouncement:
    """공고 1건 → KStartupAnnouncement. 빠진 필드는 `None` 으로 두고 행은 남긴다."""
    return KStartupAnnouncement(
        announcement_id=clean_text(raw.get("pbanc_sn")),
        title=clean_text(raw.get("biz_pbanc_nm")) or clean_text(raw.get("intg_pbanc_biz_nm")),
        apply_start=clean_text(raw.get("pbanc_rcpt_bgng_dt")),
        apply_end=clean_text(raw.get("pbanc_rcpt_end_dt")),
        region=clean_text(raw.get("supt_regin")),
        support_category=clean_text(raw.get("supt_biz_clsfc")),
        target=clean_text(raw.get("aply_trgt")),
        detail_url=clean_text(raw.get("detl_pg_url")),
        recruiting=_flag(raw.get("rcrt_prgs_yn")),
        organization=clean_text(raw.get("pbanc_ntrp_nm")),
    )


def _normalizer(page: int, rows: int) -> Any:
    def normalize(body: Any) -> OpenDataPage[KStartupAnnouncement]:
        raw_rows = rows_from(find_items(body))
        items = tuple(map_kstartup_item(r) for r in raw_rows if isinstance(r, Mapping))
        total = find_total(body)
        return OpenDataPage(
            items=items,
            total_count=len(raw_rows) if total is None else total,
            page_no=page,
            num_of_rows=rows,
            unreadable_rows=len(raw_rows) - len(items),
        )

    return normalize


@dataclass
class KStartupDriver(DataGoKrDriverBase, GrantAnnouncementSourcePort):
    """K-Startup 공고 수집. 서비스 키는 credential_ref 로만 받는다."""

    def fetch_page(
        self,
        *,
        credential_ref: str,
        page: int,
        rows: int = 100,
        policy: PolicySnapshot | None = None,
        trace_id: str = "",
        span_id: str = "",
    ) -> OpenDataPage[KStartupAnnouncement]:
        require_positive("page", page)
        require_positive("rows", rows)
        request = self._request(
            KSTARTUP_PATH,
            {"page": str(page), "perPage": str(rows), "returnType": "json"},
            credential_ref,
        )
        result = self._call(
            request,
            cache_key=f"kstartup:p{page}:r{rows}",
            normalizer=_normalizer(page, rows),
            policy=policy,
            trace_id=trace_id,
            span_id=span_id,
        )
        out: OpenDataPage[KStartupAnnouncement] = result.normalized
        return replace(out, degraded=result.degraded)

    def fetch_all(
        self,
        *,
        credential_ref: str,
        rows: int = 100,
        max_pages: int = 100,
        policy: PolicySnapshot | None = None,
    ) -> OpenDataPage[KStartupAnnouncement]:
        """합계를 채울 때까지 쪽을 순회한다. 일 한도와 `max_pages` 가 상한이다."""
        return self._collect_pages(
            lambda page: self.fetch_page(
                credential_ref=credential_ref, page=page, rows=rows, policy=policy
            ),
            rows=rows,
            max_pages=max_pages,
        )
