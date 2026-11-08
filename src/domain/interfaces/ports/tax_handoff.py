"""P71-F027 세무 담당자 전달 파일 자료 포트.

권한 판정(역할, 매장 범위, 유료 기능)은 구현이 같은 트랜잭션 안에서 한다. 이 포트를 쓰는
유스케이스는 권한을 다시 판단하지 않고 `PermissionDenied`를 그대로 전달한다.

공개 계약은 `ports/__init__.py`에서 다시 내보냅니다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from src.domain.services.tax_handoff import HandoffInput
from src.domain.value_objects.tax_handoff_packet import (
    OwnerHandoverReceipt,
    PacketApproval,
    TaxHandoffEvidenceLink,
    TaxHandoffEvidenceLinkChange,
    TaxHandoffEvidencePolicy,
    TaxHandoffPacket,
    TaxHandoffRecipient,
    TaxHandoffWorkspace,
)
from src.domain.value_objects.tax_original import TaxHandoffOriginal


@dataclass(frozen=True)
class TaxHandoffActor:
    tenant_id: str
    actor_id: str
    role: str
    store_id: str | None = None


class TaxHandoffSource(Protocol):
    def load(
        self, actor: TaxHandoffActor, *, store_id: str, period_start: date, period_end: date
    ) -> HandoffInput:
        """한 매장의 기간 자료를 읽는다. 마진 화면과 같은 함수로 일별 숫자를 만든다."""
        ...


class TaxHandoffPacketRepository(Protocol):
    """현재 권한·정본·저장을 각 동작의 트랜잭션에서 함께 확인합니다.

    준비본은 일관된 원천 snapshot과 검증한 문서로 생성하고 기존 StoragePort에 보존합니다.
    모든 재전송도 현재 권한을 검사합니다. 같은 참조·내용은 원래 기록을 반환하며,
    다른 내용은 IllegalTransition으로 거절합니다. 응답 유실로 승인 기한을 연장하지 않습니다.
    """

    def workspace(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        period_start: date,
        period_end: date,
        observed_at: datetime,
    ) -> TaxHandoffWorkspace:
        """현재 범위에서 설정·증빙 선택지와 기간별 기록을 읽습니다. 파일 본문은 읽지 않습니다."""
        ...

    def store_original(
        self, actor: TaxHandoffActor, original: TaxHandoffOriginal, data: bytes
    ) -> TaxHandoffOriginal:
        """현재 권한으로 원본만 보관합니다. 일반 지식 인입·모델 처리를 만들지 않습니다."""
        ...

    def retry_original(
        self, actor: TaxHandoffActor, *, store_id: str, original_ref: str
    ) -> TaxHandoffOriginal:
        """현재 권한을 확인하고 서버에 보관한 동일 바이트로 저장을 재개합니다."""
        ...

    def get_original(
        self, actor: TaxHandoffActor, *, store_id: str, original_ref: str
    ) -> TaxHandoffOriginal:
        """원본 본문을 반환하지 않고 현재 권한 안에서 보관 상태를 읽습니다."""
        ...

    def save_recipient(
        self, actor: TaxHandoffActor, recipient: TaxHandoffRecipient
    ) -> TaxHandoffRecipient:
        """수신자 식별자는 같은 이름으로만 재전송할 수 있습니다."""
        ...

    def save_evidence_link(
        self, actor: TaxHandoffActor, link: TaxHandoffEvidenceLink
    ) -> TaxHandoffEvidenceLink:
        """현재 매장에서 읽을 수 있는 처리 완료 문서만 기간·종류에 연결합니다."""
        ...

    def save_evidence_link_change(
        self, actor: TaxHandoffActor, change: TaxHandoffEvidenceLinkChange
    ) -> TaxHandoffEvidenceLinkChange:
        """현재 권한·연결 판을 확인하고 이력을 추가합니다. 재전송은 효과를 다시 적용하지 않습니다.

        복원할 때는 원본의 현재 접근·개정 상태도 확인합니다. 이전 요청의 재전송은 저장된
        변경만 돌려주며, 그 뒤 적용한 변경을 취소하지 않습니다.
        """
        ...

    def save_policy(
        self, actor: TaxHandoffActor, policy: TaxHandoffEvidencePolicy
    ) -> TaxHandoffEvidencePolicy:
        """기간별 필요 증빙과 승인 기한을 서버 정본으로 기록합니다."""
        ...

    def revoke_recipient(
        self, actor: TaxHandoffActor, *, store_id: str, recipient_ref: str, revoked_at: datetime
    ) -> TaxHandoffRecipient:
        """수신자를 철회하며 기존 기록을 지우거나 같은 신원으로 되살리지 않습니다."""
        ...

    def prepare_packet(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        packet_ref: str,
        recipient_ref: str,
        period_start: date,
        period_end: date,
        prepared_at: datetime,
    ) -> TaxHandoffPacket:
        """원천·정책·문서·수신자를 서버에서 읽어 같은 준비본을 저장·재조회합니다."""
        ...

    def get_packet(
        self, actor: TaxHandoffActor, *, store_id: str, packet_ref: str
    ) -> TaxHandoffPacket:
        """현재 접근 권한과 저장한 내용 hash를 확인하고 원래 바이트를 반환합니다."""
        ...

    def approve_packet(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        packet_ref: str,
        approval_ref: str,
        expected_fingerprint: str,
        approved_at: datetime,
    ) -> PacketApproval:
        """현재 정책·누락·원본·수신자와 정확한 준비본을 확인합니다. 기한은 서버 정책입니다."""
        ...

    def record_owner_handover(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        packet_ref: str,
        approval_ref: str,
        report_ref: str,
        expected_fingerprint: str,
        handed_over_at: datetime,
        reported_at: datetime,
    ) -> OwnerHandoverReceipt:
        """유효 승인·현재 수신자 권한을 확인합니다. 수령·전문가 검토를 대신하지 않습니다."""
        ...
