"""드라이버/표면 어댑터 계약 — notify·매출 수집·스토리지·노무사 핸드오프·문의하기
(PLAN_02 · PLAN_36 §7.4 · PLAN_37 §2)."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from src.domain.interfaces.ports.common import Payload, UserRef
from src.domain.interfaces.ports.policy import PolicySnapshot
from src.domain.value_objects.driver_data import DeliveryResult, SalesSnapshot


@runtime_checkable
class NotifyPort(Protocol):
    """알림 — PLAN_02가 구현. Phase 1: 모바일웹/대시보드 인앱. [Phase 2: 카카오]."""

    def send(self, target: UserRef, message: Payload, channel: str) -> DeliveryResult: ...


@runtime_checkable
class SalesSourcePort(Protocol):
    """[Phase2 실POS] 매출 수집 — POS/카드사 raw를 SalesSnapshot으로 정규화 (§5.3 · PLAN_02).

    토스플레이스 Open API·per-POS 제휴·쿠콘 CODEF 3경로 공통 표면. tenant 스코프 매출을
    period로 조회한다. credential_ref(`cred://…`)만 받고(raw secret 금지), egress는 policy
    allowlist로 fail-closed. 실 파트너십/엔드포인트 확정 전에는 fake 위장 금지(DriverError).
    """

    def fetch(
        self,
        *,
        tenant_id: str,
        period_start: str,
        period_end: str,
        credential_ref: str,
        policy: PolicySnapshot | None = None,
    ) -> SalesSnapshot: ...


@runtime_checkable
class StoragePort(Protocol):
    """오브젝트 스토리지 — tenant prefix 키, append-only, signed URL (PLAN_02 Phase 2)."""

    def put(self, key: str, data: bytes, *, content_type: str) -> str: ...
    def signed_url(self, key: str, *, ttl_s: int = 3600) -> str: ...
    def exists(self, key: str) -> bool: ...

    # 🔴 **읽기가 없었다** (2026-08-18). 업로드 표면이 만든 인입 잡은 `storage_key` 만 들고
    #    있어서, 워커가 원본 바이트를 되읽을 계약이 이 포트에 **아예 없었다**. signed URL 로
    #    우회하지 않는다 — 워커가 자기 자격증명 대신 URL 을 신뢰하게 되고 만료·재발급이
    #    인입 실패 사유로 섞인다.
    # 🔒 없는 키는 **예외**다(`LookupError`). `b""` 를 돌려주면 인입이 빈 문서를 색인하고
    #    상태만 `processed` 가 된다 — 실패가 아니라 침묵이다.
    def get(self, key: str) -> bytes: ...


# LAB-01(노무) 자격 필요 행위 위임 경계 (PLAN_36 §7.4). 도메인 타입 placeholder.
LaborerHandoff = Any
HandoffResult = Any


@runtime_checkable
class LaborerOutsourcingPort(Protocol):
    """노무사 아웃소싱 핸드오프 — 자격·법적책임 필요 행위(신고 제출·분쟁·근로자성 판단)의
    단일 위임 경계. AI는 계산/초안만 수행하고, 제출/판단은 이 포트로 위임한다.
    R4 자동제출 금지: LaborFilingDraft는 직접 제출되지 않고 반드시 handoff를 거친다."""

    def handoff(self, request: LaborerHandoff) -> HandoffResult: ...


# 문의하기(역할 escalation) 경계 (PLAN_37 §2). 도메인 타입 placeholder — web 표면 구현 시 구체화.
InquiryThread = Any
InquiryResult = Any


@runtime_checkable
class InquiryPort(Protocol):
    """역할 계층 문의 라인 — 👍👎 위젯 대체(PLAN_37 §2). 라우팅은 조직 계층 위에서 결정된다:
    본사 운영총괄 → 개발자 / 점주 → 본사 / 직원 → 점주. 격리(RLS): from/to 당사자만 열람,
    본사는 산하 매장 문의 수신. 자유 입력은 InquiryThread DTO로 경계를 넘는다."""

    def open(self, thread: InquiryThread) -> InquiryResult: ...
    def reply(self, thread_id: str, message: str, from_role: str) -> InquiryResult: ...
