# ruff: noqa: E501
"""매니저 자료를 자료 반환과 파기의 대상에 포함하는 어댑터 (PLAN_68 R68-16).

매니저 표의 행은 세 가지로 나뉘고, 종류마다 처리가 다르다.

* 점주가 읽을 수 있는 비공개 내용(대화 본문, 사례 메모, 운영 산출물, 점주 기억). 반환에는 담고,
  파기에서는 삭제한다.
* 이 내용에 외래 키와 변경 불가 트리거로 묶인 파생 처리 기록과 판단 원장. 반환에는 사용자에게
  보이는 기록만 담는다. 파기에서는 대상 목록에 올리되 '보류'로 보고한다. 판단 원장의 삭제는
  보존 기간에 대한 결정이 필요하고, 그 결정은 데이터 소유자와 법무가 내려야 하기 때문이다.
* 임대, 하트비트, 서명 키, 재생 캐시 같은 처리 장치. 반환과 파기 어느 쪽에도 담지 않는다.

``MANAGER_TABLE_DISPOSITION`` 은 ``agent_*``, ``manager_*`` 표를 하나도 빠짐없이 분류한다.
센서(``test_governance_manager_scope_pg.py``)는 새 표가 분류되지 않으면 실패한다. 따라서 이후에
추가되는 매니저 표가 다시 조용히 경계 밖에 놓일 수 없다.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from psycopg import sql

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ManagerRepositoryActor
from src.domain.services.governance import GovernanceConflict

MANAGER_RETURN_KINDS: frozenset[str] = frozenset(
    {
        "manager_conversations",
        "manager_intents",
        "manager_cases",
        "manager_memory",
        "agent_workspace",
    }
)


def _unused_connection() -> Any:
    raise RuntimeError("the governance transaction owns this connection")


def bind_manager_reader(cur: Any, identity: ProductIdentity, store_id: str) -> None:
    """매니저 표의 RLS가 요구하는 사람 행위자 문맥을 호출자의 트랜잭션에 묶는다.

    일부 매니저 정책은 ``app.manager_principal_kind`` 와 ``app.manager_membership_ref`` 로 묶인
    사람 행위자만 허용한다. 바인더는 현재 멤버십, 역할, 매장 권한을 다시 확인하므로 요청한
    관리자가 이미 읽을 수 있는 범위를 넓히지 않는다. 같은 트랜잭션이 잡은 잠금을 두 번째 연결이
    기다리게 되므로, 이 함수는 호출자의 커서에서 실행한다.
    """

    from src.infrastructure.persistence.manager_repository_access import (
        PostgresManagerRepositoryAccess,
    )

    cur.execute(
        "SELECT id::text AS id, statement_timestamp() AS authenticated_at FROM tenant_memberships "
        "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' "
        "ORDER BY id LIMIT 1 FOR SHARE",
        (identity.tenant_id, identity.actor_id, identity.role),
    )
    row = cur.fetchone()
    if row is None:
        raise PermissionDenied("current membership is unavailable for manager records")
    actor = ManagerRepositoryActor(
        identity.tenant_id,
        identity.actor_id,
        "human",
        f"membership:{row['id']}",
        row["authenticated_at"],
        0,
    )
    PostgresManagerRepositoryAccess(_unused_connection).bind_in_transaction(
        cur, ManagerWorkScope(identity.tenant_id, store_id), actor
    )


def bind_manager_reader_for(
    cur: Any, identity: ProductIdentity, store_id: str, kinds: Iterable[str]
) -> None:
    """요청이 매니저 자료를 실제로 읽을 때만 바인딩한다."""

    if MANAGER_RETURN_KINDS & set(kinds):
        bind_manager_reader(cur, identity, store_id)


# ── 표 분류 ───────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class TableDisposition:
    """표 하나를 반환과 파기에서 어떻게 다루는지 적는다.

    ``returned_as`` 는 이 표를 담는 반환 종류(manifest kind)이다. ``purged_as`` 는 이 표를 다루는
    파기 종류이다. 두 값이 모두 비어 있으면 어느 쪽에도 담지 않는 표이고, ``reason`` 이 이유이다.
    """

    returned_as: tuple[str, ...]
    purged_as: tuple[str, ...]
    reason: str


def _d(returned: str, purged: str, reason: str) -> TableDisposition:
    return TableDisposition(
        tuple(item for item in returned.split("+") if item),
        tuple(item for item in purged.split("+") if item),
        reason,
    )


_NONE = ""
_CONVERSATION_BOUND = (
    "대화 메시지에 외래 키로 묶인 파생 기록이다. 이 기록이 있는 대화는 삭제하지 않고 보류한다."
)
_LEDGER = "변경 불가 원장이다. 내용이 아니라 식별자와 해시를 담으며, 삭제는 보존 결정이 필요하다."
_WORKFLOW_RECORD = "업무 정의·실행 결과와 결속된 보존 기록이다. 삭제하려면 보존 기준과 참조 순서를 먼저 확정해야 한다."
_MECHANISM = (
    "처리 장치(임대, 하트비트, 재생 캐시, 서명 키 등)이다. 개인 내용이 없어 반환 대상이 아니다."
)

MANAGER_TABLE_DISPOSITION: dict[str, TableDisposition] = {
    "agent_remote_calls": _d(
        "manager_cases",
        "manager_case",
        "모델·도구 호출의 입력 해시와 소비 표이다. 응답 삭제 뒤에도 중복 실행 방지를 위해 보존 검토로 남긴다.",
    ),
    "agent_remote_call_payloads": _d(
        "manager_cases",
        "manager_operational_output",
        "입력 기한을 상속한 일시 응답이다. 유효한 응답만 반환하며 응답을 파기해도 별도 소비 표는 지우지 않는다.",
    ),
    "agent_remote_executions": _d(
        "manager_cases",
        "manager_case",
        "Agent 접수 원천과 실행 소유권을 연결하는 영수증이다. 반환하며 삭제는 기존 사례 원장과 같이 보존 검토로 남긴다.",
    ),
    "agent_remote_operations": _d(
        "manager_cases",
        "manager_case",
        "중복 실행을 막는 일회용 소비·전송·Native run 연결 원장이다. 비밀 표와 입력 본문은 저장하지 않으며 반환하고 삭제는 보류한다.",
    ),
    # Workflow definitions and their pinned execution records retain the existing ledger policy.
    "store_workflows": _d(
        "manager_intents",
        "manager_intent",
        "매장 업무 정의와 배치이다. 반환하고 삭제는 보존 검토로 남긴다.",
    ),
    "store_workflow_revisions": _d(
        "manager_intents",
        "manager_intent",
        "변경 불가 업무 정의 이력이다. 반환하고 삭제는 보류한다. " + _WORKFLOW_RECORD,
    ),
    "store_workflow_commands": _d(
        "manager_intents",
        "manager_intent",
        "업무 편집 명령의 식별자·해시이다. 재생 응답 본문은 반환하지 않는다. " + _WORKFLOW_RECORD,
    ),
    "store_workflow_activations": _d(
        "manager_intents",
        "manager_intent",
        "적용·중지·재개 결정 이력이다. 반환하고 삭제는 보류한다. " + _WORKFLOW_RECORD,
    ),
    "store_workflow_runs": _d(
        "manager_intents",
        "manager_intent",
        "고정한 정의 버전과 실제 실행 결과이다. 반환하고 삭제는 보류한다. " + _WORKFLOW_RECORD,
    ),
    "store_workflow_run_steps": _d(
        "manager_intents",
        "manager_intent",
        "업무 단계의 실제 자료·계산·확인 결과이다. 반환하고 삭제는 보류한다. " + _WORKFLOW_RECORD,
    ),
    "store_workflow_trials": _d(
        "manager_intents",
        "manager_intent",
        "업무 정의의 시험 입력과 경로·결과이다. 합성 입력도 점주가 제공한 업무 자료일 수 있으므로 반환하고 삭제는 보류한다. "
        + _WORKFLOW_RECORD,
    ),
    "store_workflow_change_sets": _d(
        "manager_intents",
        "manager_intent",
        "매니저 수정 연산과 기준 버전, 표준 검사 결과, 적용·막힘·취소·되돌림 결과이다. 반환하고 삭제는 보류한다. "
        + _WORKFLOW_RECORD,
    ),
    "store_workflow_worker_health": _d(
        _NONE,
        _NONE,
        "worker의 동작 여부와 마지막 확인 시각을 담는 처리 장치이다. 업무 결과와 입력 본문은 담지 않아 반환·파기 대상에서 제외한다.",
    ),
    # 대화 접수: 점주의 비공개 대화. 반환하고, 파생 기록이 없으면 삭제한다.
    "agent_conversations": _d(
        "manager_conversations", "manager_conversation", "비공개 대화 본체. 반환과 삭제 대상이다."
    ),
    "agent_conversation_stores": _d(
        _NONE,
        "manager_conversation",
        "대화가 어느 매장에 속하는지 정하는 연결 행이다. 반환 범위를 거르는 데 쓰고, 대화와 함께 삭제한다.",
    ),
    "agent_conversation_contents": _d(
        "manager_conversations", "manager_conversation", "메시지 본문이다. 반환과 삭제 대상이다."
    ),
    "agent_conversation_messages": _d(
        "manager_conversations",
        "manager_conversation",
        "메시지 메타데이터와 선택한 업무·접수 당시 업무 및 진행 방식 버전이다. 반환과 삭제 대상이다.",
    ),
    "agent_message_processing": _d(
        _NONE,
        "manager_conversation",
        "메시지 처리 큐 상태이다. 개인 내용이 없어 반환하지 않고 대화와 함께 삭제한다. 처리 중이면 대기한다.",
    ),
    "agent_conversation_commands": _d(
        _NONE, "manager_conversation", "멱등 재생 캐시이다. 반환하지 않고 대화와 함께 삭제한다."
    ),
    # 옛 단계의 해석, 계획, 항목 결과, 실행 요청, 업무 근거 표는 PLAN_70 8.3(migration 0275~0279,
    # 0292)에서, 책임 접수 표 2개는 0293에서 지웠다.
    "agent_manager_message_publications": _d(
        _NONE, "manager_conversation", "결과 게시 영수증이다. " + _CONVERSATION_BOUND
    ),
    "agent_manager_wakeups": _d(
        _NONE, "manager_conversation", "깨움 준비 기록이다. " + _CONVERSATION_BOUND
    ),
    # 제안, 수락된 작업, 책임, 목표.
    "agent_intent_drafts": _d("manager_intents", "manager_conversation", _CONVERSATION_BOUND),
    "agent_intent_revisions": _d("manager_intents", "manager_conversation", _CONVERSATION_BOUND),
    "agent_intent_dismissals": _d(
        _NONE, "manager_conversation", "제안 기각 영수증이다. " + _CONVERSATION_BOUND
    ),
    "agent_intent_commands": _d(
        _NONE,
        "manager_intent",
        "수락 명령의 멱등 응답 캐시이다. 수락된 내용은 스냅샷으로 반환한다.",
    ),
    "agent_manager_intent_proposals": _d(
        _NONE, "manager_conversation", "자율 제안 영수증이다. " + _CONVERSATION_BOUND
    ),
    "agent_accepted_intent_snapshots": _d(
        "manager_intents",
        "manager_intent",
        "수락된 작업 스냅샷이다. 반환하고 삭제는 보류한다. " + _LEDGER,
    ),
    "agent_accepted_intent_links": _d(_NONE, "manager_intent", "수락 결과 연결이다. " + _LEDGER),
    "agent_responsibilities": _d(
        "manager_intents", "manager_intent", "반복 책임 현재 상태이다. 반환하고 삭제는 보류한다."
    ),
    "agent_manager_native_responsibilities": _d(
        "manager_intents",
        "manager_intent",
        "PLAN_70 반복 책임 부모의 현재 상태이다. 반환하고 삭제는 보류한다.",
    ),
    "manager_goals": _d(
        "manager_intents",
        "manager_intent",
        "수락된 목표 제목이다. 반환하고 삭제는 보류한다. " + _LEDGER,
    ),
    # 사례와 점주 비공개 기록.
    "manager_cases": _d(
        "manager_cases", "manager_case", "업무 사례 본체이다. 반환하고 삭제는 보류한다. " + _LEDGER
    ),
    "agent_manager_case_notes": _d(
        "manager_cases", "manager_case_note", "점주 비공개 메모와 질문이다. 반환과 삭제 대상이다."
    ),
    "agent_manager_question_replies": _d(
        "manager_cases",
        "manager_case_note",
        "점주가 원래 질문에 남긴 비공개 답변이다. 반환과 삭제 대상이다.",
    ),
    "agent_manager_operational_outputs": _d(
        "manager_cases",
        "manager_operational_output",
        "점주 비공개 운영 산출물이다. 반환과 삭제 대상이다.",
    ),
    "agent_manager_human_attestations": _d(
        "manager_cases",
        _NONE,
        "사람 확인 증거이다. DB 트리거가 보존 기한이 지난 행만 삭제를 허용하므로 만료 삭제 함수가 맡는다.",
    ),
    "manager_case_events": _d(_NONE, _NONE, "사례 변경 감사 원장이다. 해시와 참조만 담는다."),
    "manager_case_links": _d(_NONE, _NONE, "사례 참조 연결 감사 원장이다."),
    "agent_manager_case_tool_receipts": _d(
        _NONE, _NONE, "도구 실행 영수증 감사 원장이다. " + _LEDGER
    ),
    "agent_manager_case_run_bindings": _d(
        _NONE, _NONE, "사례와 실행의 결속 감사 원장이다. " + _LEDGER
    ),
    "agent_manager_action_choices": _d(_NONE, _NONE, "선택 서명 감사 원장이다. " + _LEDGER),
    "agent_manager_deadline_sources": _d(_NONE, _NONE, "마감 근거 해시이다. " + _LEDGER),
    "agent_manager_morning_settings": _d(
        _NONE,
        _NONE,
        "아침 점검 매장 설정의 현재 상태이다. 점주가 정한 시각과 월 비용 한도, 근거·동의를 확인한 "
        "사용자와 시각을 담는다. 점검 내용은 담지 않는다.",
    ),
    "agent_manager_morning_days": _d(
        _NONE, _NONE, "아침 점검 하루 증거 원장이다. 점검 결과는 하위 사례로 반환된다. " + _LEDGER
    ),
    "manager_goal_criteria_versions": _d(
        "manager_intents",
        "manager_intent",
        "PLAN71 목표 성공 기준의 판이다. 점주가 말한 문장과 지표를 담으므로 반환하고 삭제는 "
        "보류한다. " + _LEDGER,
    ),
    "manager_goal_outcome_observations": _d(
        "manager_intents",
        "manager_intent",
        "PLAN71 목표 지표의 실제 관측값과 출처이다. 반환하고 삭제는 보류한다. " + _LEDGER,
    ),
    "manager_goal_outcome_evaluations": _d(
        "manager_intents",
        "manager_intent",
        "PLAN71 목표 달성 판정 기록이다. 반환하고 삭제는 보류한다. " + _LEDGER,
    ),
    "manager_goal_plan_heads": _d(
        _NONE,
        _NONE,
        "PLAN71 목표 계획의 현재 head이다. 단계 내용은 담지 않고 revision 번호만 담는다.",
    ),
    "manager_goal_plan_revisions": _d(
        _NONE,
        _NONE,
        "PLAN71 계획 수정 감사 원장이다. 채택한 수정의 단계 참조와 해시만 담고, 단계의 업무 결과는 "
        "하위 사례로 반환된다. " + _LEDGER,
    ),
    "manager_goal_plan_steps": _d(
        _NONE,
        _NONE,
        "PLAN71 계획 단계의 현재 상태이다. 파생 업무 증인과 하위 사례를 가리키는 참조와 generation만 "
        "담는다. 업무 결과는 하위 사례로 반환된다.",
    ),
    "agent_manager_decision_calls": _d(
        _NONE,
        _NONE,
        "PLAN71 동적 Decision 호출 감사 원장이다. 질문, 후보, 근거 출처 참조와 발췌 해시, 확률 결과를 "
        "담고 근거 발췌 원문은 담지 않는다. " + _LEDGER,
    ),
    "manager_demands": _d(
        _NONE,
        _NONE,
        "PLAN71 수요 원장이다. 부족 재고나 결원 같은 수요의 종류, 대상 이름, 필요 기간과 수량만 담고 "
        "개인 내용은 담지 않는다. 열린 뒤 바뀌지 않는다. " + _LEDGER,
    ),
    "manager_demand_allocations": _d(
        _NONE,
        _NONE,
        "PLAN71 수요에 연결한 공급 예정량 원장이다. 참조, 수량, 도착 시각과 받은 양, 풀어 준 양만 담고 "
        "후보자나 공급자의 개인 정보는 담지 않는다. 삭제하지 않는다. " + _LEDGER,
    ),
    "agent_manager_derived_tasks": _d(
        _NONE,
        _NONE,
        "PLAN71 파생 업무 증인 원장이다. 점주의 현재 위임 안에서 운영 run이 연 업무와 그 위임 정책 "
        "판을 담는다. 업무 결과는 하위 사례로 반환된다. " + _LEDGER,
    ),
    # 사건 원장과 책임 이력. 옛 판단 원장 표 4개(결정, 현재 위치, 선택, 서명 키)는 PLAN_70 8.3 후속
    # (migration 0290~0291)에서 지웠다.
    "agent_manager_events": _d(_NONE, _NONE, "관리자 사건 감사 원장이다. " + _LEDGER),
    "agent_responsibility_commands": _d(_NONE, _NONE, "책임 명령 감사 원장이다. " + _LEDGER),
    "agent_manager_native_rounds": _d(
        _NONE,
        _NONE,
        "PLAN_70 반복 책임 회차 원장이다. 회차 결과는 하위 사례로 반환된다. " + _LEDGER,
    ),
    # 처리 장치.
    "agent_wakeup_commitments": _d(_NONE, _NONE, "깨움 약속 원장이다. " + _MECHANISM),
    "agent_wakeup_claims": _d(_NONE, _NONE, "깨움 임대 상태이다. " + _MECHANISM),
    "agent_source_event_receipts": _d(_NONE, _NONE, "원천 사건 접수 임대이다. " + _MECHANISM),
    "agent_manager_worker_heartbeats": _d(_NONE, _NONE, "워커 하트비트이다. " + _MECHANISM),
    "agent_tool_authorizations": _d(_NONE, _NONE, "도구 승인 감사 원장이다. " + _LEDGER),
    "agent_trace_baselines": _d(_NONE, _NONE, "궤적 기준선이다. " + _MECHANISM),
    "agent_trajectory_events": _d(
        _NONE, _NONE, "궤적 이벤트 감사 원장이다. 본문은 참조로만 담는다."
    ),
    # 매장에 귀속되지 않는 사용자 기억과 외부 연락 원장은 이번 단계의 결정 대기 항목이다.
    "agent_soft_memories": _d(
        _NONE,
        _NONE,
        "사용자 단위 선호 기억이며 매장에 귀속되지 않는다. 자체 삭제 표시 경로가 있어 매장 단위 반환·파기 범위 결정이 필요하다.",
    ),
    "agent_soft_memory_events": _d(_NONE, _NONE, "사용자 선호 기억의 추가 전용 감사 기록이다."),
    "manager_vacancy_contact_preparations": _d(
        _NONE,
        _NONE,
        "결원 연락 준비 원장이다. 승인과 발송 경계(outbox)가 소유하며 별도 결정이 필요하다.",
    ),
    "manager_vacancy_contact_runtime_links": _d(_NONE, _NONE, "결원 연락 실행 연결 원장이다."),
    "manager_vacancy_contact_receipts": _d(_NONE, _NONE, "결원 연락 영수증 원장이다."),
    "manager_vacancy_contact_availability_observations": _d(
        _NONE, _NONE, "결원 연락 응답 관측 원장이다."
    ),
    # PLAN_70 7.4·7.5 직원 연락 준비. 결원 연락과 같이 승인·발송 경계가 소유한다.
    "manager_staff_contact_preparations": _d(
        _NONE,
        _NONE,
        "직원 연락 준비 원장이다. 승인과 발송 경계(outbox)가 소유하며 별도 결정이 필요하다.",
    ),
    "manager_staff_contact_grants": _d(_NONE, _NONE, "직원 연락 승인 결속 원장이다."),
    "manager_staff_contact_receipts": _d(_NONE, _NONE, "직원 연락 발송 영수증 원장이다."),
    "manager_staff_contact_deferrals": _d(
        _NONE, _NONE, "직원 연락 야간 보류 기록이다. " + _MECHANISM
    ),
    "agent_store": _d(
        "manager_memory+agent_workspace",
        "manager_memory+agent_workspace",
        "점주 기억, 매장 작업 문서, 업무 진행 방식·접수 선택·변경 영수증을 저장한다. 매장 필드와 대화의 매장 목록으로 반환·파기 범위를 확인한다.",
    ),
}

# 파기 실행기가 실제로 삭제하는 표. 센서가 이 표들에 삭제를 막는 트리거가 없음을 확인한다.
DELETED_TABLES: dict[str, tuple[str, ...]] = {
    "manager_conversation": (
        "agent_message_processing",
        "agent_conversation_commands",
        "agent_conversation_messages",
        "agent_conversation_contents",
        "agent_conversation_stores",
        "agent_conversations",
    ),
    "manager_case_note": ("agent_manager_case_notes", "agent_manager_question_replies"),
    "manager_operational_output": (
        "agent_manager_operational_outputs",
        "agent_remote_call_payloads",
    ),
    "manager_memory": ("agent_store", "pending_writes"),
    "agent_workspace": ("agent_store",),
}

# 대화에 묶인 파생 기록. 하나라도 있으면 그 대화는 삭제하지 않고 보류한다.
CONVERSATION_BOUND_TABLES: tuple[str, ...] = (
    "agent_manager_message_publications",
    "agent_manager_wakeups",
    "agent_intent_drafts",
    "agent_manager_intent_proposals",
)

# 삭제하지 않고 보존 검토로 남기는 파기 종류와 그 이유.
HELD_KINDS: dict[str, str] = {
    "manager_intent": "accepted_work_ledger_retained_pending_retention_decision",
    "manager_case": "case_ledger_retained_pending_retention_decision",
}

MANAGER_PURGE_KINDS: frozenset[str] = frozenset(
    {
        "manager_conversation",
        "manager_intent",
        "manager_case",
        "manager_case_note",
        "manager_operational_output",
        "manager_memory",
        "agent_workspace",
    }
)

_AGENT_STORE_REF = "'agent_store/'||array_to_string(namespace,'/')||'/'||key"
_STORE_PARAM = "%(store_text)s"
WORKSPACE_OWNER_SCOPE_SQL = (
    "(namespace[1]='store' OR value->>'owner_actor_id'="
    "NULLIF(current_setting('request.jwt.claims',true),'')::jsonb->>'sub')"
)


def agent_workspace_scope_sql(store_ref: str | None) -> str:
    """Internal SQL references only; request values remain bound parameters."""
    names = "('manager_task_interaction','manager_task_interaction_receipts','manager_task_feedback','manager_conversation_reply_links','manager_interaction_default','manager_interaction_default_receipts')"
    if store_ref is None:
        return (
            "namespace[1] IN ('store','manager_message_interaction',"
            "'manager_task_interaction','manager_task_interaction_receipts','manager_task_feedback','manager_conversation_reply_links','manager_interaction_default','manager_interaction_default_receipts',"
            "'manager_conversation_draft','manager_conversation_draft_receipts')"
        )
    return (
        f"((namespace[1]='store' AND namespace[2]={store_ref}) OR "
        f"(namespace[1] IN {names} AND value->>'store_id'={store_ref}) OR "
        f"(namespace[1] IN ('manager_message_interaction','manager_conversation_draft',"
        f"'manager_conversation_draft_receipts') AND value->'store_ids' ? {store_ref}))"
    )


def _agent_store_scope(kind: str, *, store: bool) -> str:
    if kind == "agent_workspace":
        return agent_workspace_scope_sql(_STORE_PARAM if store else None)
    names = (
        "('manager_memory','manager_memory_receipts')" if kind == "manager_memory" else "('store')"
    )
    return f"namespace[1] IN {names}" + (f" AND namespace[2]={_STORE_PARAM}" if store else "")


def _conversation_filter(*, store: bool) -> str:
    if not store:
        return ""
    return (
        " AND EXISTS (SELECT 1 FROM agent_conversation_stores s WHERE s.tenant_id=c.tenant_id "
        "AND s.conversation_id=c.conversation_id AND s.store_id=%(store)s) "
        "AND NOT EXISTS (SELECT 1 FROM agent_conversation_stores o WHERE o.tenant_id=c.tenant_id "
        "AND o.conversation_id=c.conversation_id AND o.store_id<>%(store)s)"
    )


def _enumeration_sql(kind: str, *, store: bool) -> str:
    """대상 식별자 목록을 만드는 고정 SQL이다. 호출자 입력은 이름 있는 인자로만 들어간다."""

    store_eq = " AND store_id=%(store)s" if store else ""
    if kind == "manager_conversation":
        return (
            "SELECT c.conversation_id::text AS ref FROM agent_conversations c "
            "WHERE c.tenant_id=%(tenant)s" + _conversation_filter(store=store) + " ORDER BY 1"
        )
    if kind == "manager_case":
        remote_scope = " AND e.source->>'store_id'=%(store_text)s" if store else ""
        return (
            f"SELECT case_id::text AS ref FROM manager_cases WHERE tenant_id=%(tenant)s{store_eq} "
            "UNION ALL SELECT 'remote_execution/'||e.run_id::text "
            "FROM agent_remote_executions e WHERE e.tenant_id=%(tenant)s"
            + remote_scope
            + " UNION ALL SELECT 'remote_operation/'||o.operation_id::text "
            "FROM agent_remote_operations o JOIN agent_remote_executions e "
            "ON e.tenant_id=o.tenant_id AND e.run_id=o.run_id WHERE e.tenant_id=%(tenant)s"
            + remote_scope
            + " UNION ALL SELECT 'remote_call/'||call_id::text FROM agent_remote_calls "
            f"WHERE tenant_id=%(tenant)s{store_eq} "
            "ORDER BY 1"
        )
    if kind == "manager_case_note":
        return (
            "SELECT note_id::text AS ref FROM agent_manager_case_notes "
            f"WHERE tenant_id=%(tenant)s{store_eq} UNION ALL "
            "SELECT 'reply:'||reply_id::text AS ref FROM agent_manager_question_replies "
            f"WHERE tenant_id=%(tenant)s{store_eq} ORDER BY 1"
        )
    if kind == "manager_operational_output":
        return (
            "SELECT output_id::text AS ref FROM agent_manager_operational_outputs "
            f"WHERE tenant_id=%(tenant)s{store_eq} "
            "UNION ALL SELECT 'remote_call_payload/'||call_id::text FROM agent_remote_call_payloads "
            f"WHERE tenant_id=%(tenant)s{store_eq} ORDER BY 1"
        )
    if kind == "manager_intent":
        return (
            "SELECT 'accepted_intent_snapshot/'||snapshot_id::text AS ref "
            f"FROM agent_accepted_intent_snapshots WHERE tenant_id=%(tenant)s{store_eq} "
            "UNION ALL SELECT 'responsibility/'||responsibility_id::text "
            f"FROM agent_responsibilities WHERE tenant_id=%(tenant)s{store_eq} "
            "UNION ALL SELECT 'native_responsibility/'||responsibility_id::text "
            f"FROM agent_manager_native_responsibilities WHERE tenant_id=%(tenant)s{store_eq} "
            "UNION ALL SELECT 'goal/'||goal_id::text "
            f"FROM manager_goals WHERE tenant_id=%(tenant)s{store_eq} "
            "UNION ALL SELECT 'workflow/'||workflow_id::text "
            f"FROM store_workflows WHERE tenant_id=%(tenant)s{store_eq} "
            "UNION ALL SELECT 'workflow_revision/'||workflow_id::text||'/'||revision::text "
            f"FROM store_workflow_revisions WHERE tenant_id=%(tenant)s{store_eq} "
            "UNION ALL SELECT 'workflow_command/'||command_id::text "
            f"FROM store_workflow_commands WHERE tenant_id=%(tenant)s{store_eq} "
            "UNION ALL SELECT 'workflow_activation/'||command_id::text "
            f"FROM store_workflow_activations WHERE tenant_id=%(tenant)s{store_eq} "
            "UNION ALL SELECT 'workflow_run/'||run_id::text "
            f"FROM store_workflow_runs WHERE tenant_id=%(tenant)s{store_eq} "
            "UNION ALL SELECT 'workflow_run_step/'||run_id::text||'/'||node_id "
            f"FROM store_workflow_run_steps WHERE tenant_id=%(tenant)s{store_eq} "
            "UNION ALL SELECT 'workflow_trial/'||trial_id::text "
            f"FROM store_workflow_trials WHERE tenant_id=%(tenant)s{store_eq} "
            "UNION ALL SELECT 'workflow_change/'||change_id::text "
            f"FROM store_workflow_change_sets WHERE tenant_id=%(tenant)s{store_eq} ORDER BY 1"
        )
    if kind in {"manager_memory", "agent_workspace"}:
        query = (
            f"SELECT {_AGENT_STORE_REF} AS ref FROM agent_store WHERE tenant_id=%(tenant)s "
            f"AND {_agent_store_scope(kind, store=store)}"
        )
        if kind == "manager_memory":
            query += (
                " UNION ALL SELECT 'pending_writes/'||id::text FROM pending_writes "
                f"WHERE tenant_id=%(tenant)s{store_eq} AND kind='product_proposal' "
                "AND target='manager_memory'"
            )
        return query + " ORDER BY 1"
    raise GovernanceConflict(f"manager purge enumeration is unavailable for {kind}")


def enumerate_refs(cur: Any, kind: str, *, tenant_id: str, store_id: str | None) -> list[str]:
    """파기 대상 식별자를 서비스 연결로 센다. 비공개 행은 요청자 RLS로는 모두 보이지 않기 때문이다."""

    cur.execute(
        _enumeration_sql(kind, store=store_id is not None),
        # uuid 열과 text 배열 원소는 서로 다른 인자 이름으로 넘겨야 PostgreSQL이 형식을 하나로 추론하지 않는다.
        {"tenant": tenant_id, "store": store_id, "store_text": store_id},
    )
    return [str(row["ref"]) for row in cur.fetchall()]


# ── 파기 실행 ─────────────────────────────────────────────────────────────────────────

Outcome = tuple[str, str, dict[str, Any]]


def _store_clause(store_id: str | None) -> tuple[sql.Composable, list[Any]]:
    if store_id is None:
        return sql.SQL(""), []
    return sql.SQL(" AND store_id=%s"), [store_id]


def _delete_and_verify(
    cur: Any, table: str, key_column: str, ref: str, tenant_id: str, store_id: str | None
) -> Outcome:
    clause, extra = _store_clause(store_id)
    where = sql.SQL("tenant_id=%s AND {}=%s").format(sql.Identifier(key_column)) + clause
    params = [tenant_id, ref, *extra]
    cur.execute(sql.SQL("DELETE FROM {} WHERE ").format(sql.Identifier(table)) + where, params)
    deleted = cur.rowcount
    cur.execute(sql.SQL("SELECT 1 FROM {} WHERE ").format(sql.Identifier(table)) + where, params)
    if cur.fetchone() is not None:
        raise GovernanceConflict("purge DELETE did not remove the approved row")
    return "completed", "postgres_delete", {"table": table, "deleted": deleted, "remaining": 0}


def _uuid(ref: str) -> str:
    try:
        return str(UUID(ref))
    except ValueError as exc:
        raise GovernanceConflict("manager purge reference is not a UUID") from exc


def _conversation_in_scope(cur: Any, tenant_id: str, ref: str, store_id: str | None) -> bool:
    if store_id is None:
        return True
    cur.execute(
        "SELECT EXISTS (SELECT 1 FROM agent_conversation_stores s WHERE s.tenant_id=%(tenant)s "
        "AND s.conversation_id=%(ref)s AND s.store_id=%(store)s) "
        "AND NOT EXISTS (SELECT 1 FROM agent_conversation_stores o WHERE o.tenant_id=%(tenant)s "
        "AND o.conversation_id=%(ref)s AND o.store_id<>%(store)s) AS inside",
        {"tenant": tenant_id, "ref": ref, "store": store_id},
    )
    return bool(cur.fetchone()["inside"])


def _execute_conversation(cur: Any, tenant_id: str, ref: str, store_id: str | None) -> Outcome:
    conversation = _uuid(ref)
    cur.execute(
        "SELECT 1 FROM agent_conversations WHERE tenant_id=%s AND conversation_id=%s FOR UPDATE",
        (tenant_id, conversation),
    )
    if cur.fetchone() is None:
        return (
            "completed",
            "postgres_delete",
            {"table": "agent_conversations", "deleted": 0, "remaining": 0},
        )
    if not _conversation_in_scope(cur, tenant_id, conversation, store_id):
        return "held", "retention_review", {"reason": "conversation_scope_changed"}
    cur.execute(
        "SELECT 1 FROM agent_message_processing WHERE tenant_id=%s AND conversation_id=%s "
        "AND status='processing' LIMIT 1",
        (tenant_id, conversation),
    )
    if cur.fetchone() is not None:
        return "pending", "message_worker", {"reason": "active_message_processing"}
    bound: dict[str, int] = {}
    for table in CONVERSATION_BOUND_TABLES:
        cur.execute(
            sql.SQL(
                "SELECT count(*) AS n FROM {} WHERE tenant_id=%s AND conversation_id=%s"
            ).format(sql.Identifier(table)),
            (tenant_id, conversation),
        )
        count = int(cur.fetchone()["n"])
        if count:
            bound[table] = count
    if bound:
        return (
            "held",
            "retention_review",
            {"reason": "derived_manager_records_retained", "tables": bound},
        )
    deleted: dict[str, int] = {}
    for table in DELETED_TABLES["manager_conversation"]:
        cur.execute(
            sql.SQL("DELETE FROM {} WHERE tenant_id=%s AND conversation_id=%s").format(
                sql.Identifier(table)
            ),
            (tenant_id, conversation),
        )
        deleted[table] = cur.rowcount
    if not _conversation_absent(cur, tenant_id, conversation):
        raise GovernanceConflict("purge DELETE did not remove the approved conversation")
    return (
        "completed",
        "postgres_delete",
        {"table": "agent_conversations", "deleted": deleted, "remaining": 0},
    )


def _conversation_absent(cur: Any, tenant_id: str, conversation: str) -> bool:
    cur.execute(
        "SELECT (SELECT count(*) FROM agent_conversations WHERE tenant_id=%(t)s "
        "AND conversation_id=%(c)s) + (SELECT count(*) FROM agent_conversation_contents "
        "WHERE tenant_id=%(t)s AND conversation_id=%(c)s) + (SELECT count(*) "
        "FROM agent_conversation_messages WHERE tenant_id=%(t)s AND conversation_id=%(c)s) AS n",
        {"t": tenant_id, "c": conversation},
    )
    return int(cur.fetchone()["n"]) == 0


def _execute_agent_store(
    cur: Any, kind: str, tenant_id: str, ref: str, store_id: str | None
) -> Outcome:
    if ref.startswith("pending_writes/"):
        if kind != "manager_memory":
            raise GovernanceConflict("pending write belongs to manager memory only")
        proposal = _uuid(ref.removeprefix("pending_writes/"))
        clause, extra = _store_clause(store_id)
        where = (
            sql.SQL(
                "tenant_id=%s AND id=%s AND kind='product_proposal' AND target='manager_memory'"
            )
            + clause
        )
        params = [tenant_id, proposal, *extra]
        cur.execute(sql.SQL("DELETE FROM pending_writes WHERE ") + where, params)
        deleted = cur.rowcount
        cur.execute(sql.SQL("SELECT 1 FROM pending_writes WHERE ") + where, params)
        if cur.fetchone() is not None:
            raise GovernanceConflict("purge DELETE did not remove the approved proposal")
        return (
            "completed",
            "postgres_delete",
            {"table": "pending_writes", "deleted": deleted, "remaining": 0},
        )
    if not ref.startswith("agent_store/"):
        raise GovernanceConflict("manager store reference has an unknown form")
    store_where = f"tenant_id=%(tenant)s AND {_AGENT_STORE_REF}=%(ref)s AND " + _agent_store_scope(
        kind, store=store_id is not None
    )
    store_params = {"tenant": tenant_id, "ref": ref, "store_text": store_id}
    cur.execute(f"DELETE FROM agent_store WHERE {store_where}", store_params)
    deleted = cur.rowcount
    cur.execute(f"SELECT 1 FROM agent_store WHERE {store_where}", store_params)
    if cur.fetchone() is not None:
        raise GovernanceConflict("purge DELETE did not remove the approved store row")
    return (
        "completed",
        "postgres_delete",
        {"table": "agent_store", "deleted": deleted, "remaining": 0},
    )


def execute_item(cur: Any, request: Any, item: Any) -> Outcome:
    """승인된 목록의 항목 하나를 실행한다. 삭제는 항상 정확한 식별자 하나만 대상으로 한다."""

    kind, ref = str(item["resource_kind"]), str(item["resource_ref"])
    tenant, store = str(request["tenant_id"]), request["store_id"]
    store = str(store) if store is not None else None
    if kind in HELD_KINDS:
        return "held", "retention_review", {"reason": HELD_KINDS[kind]}
    if ref.startswith("empty:"):
        remaining = len(enumerate_refs(cur, kind, tenant_id=tenant, store_id=store))
        return (
            "completed" if remaining == 0 else "failed",
            "postgres_absence",
            {"kind": kind, "remaining": 0 if remaining == 0 else "manifest_changed"},
        )
    if kind == "manager_conversation":
        return _execute_conversation(cur, tenant, ref, store)
    if kind == "manager_case_note":
        if ref.startswith("reply:"):
            return _delete_and_verify(
                cur, "agent_manager_question_replies", "reply_id", _uuid(ref[6:]), tenant, store
            )
        return _delete_and_verify(
            cur, "agent_manager_case_notes", "note_id", _uuid(ref), tenant, store
        )
    if kind == "manager_operational_output":
        if ref.startswith("remote_call_payload/"):
            return _delete_and_verify(
                cur,
                "agent_remote_call_payloads",
                "call_id",
                _uuid(ref.removeprefix("remote_call_payload/")),
                tenant,
                store,
            )
        return _delete_and_verify(
            cur, "agent_manager_operational_outputs", "output_id", _uuid(ref), tenant, store
        )
    if kind in {"manager_memory", "agent_workspace"}:
        return _execute_agent_store(cur, kind, tenant, ref, store)
    raise GovernanceConflict(f"manager purge executor is unavailable for {kind}")


def is_absent(cur: Any, item: Any) -> bool:
    """대사 때 완료 항목의 원천이 다시 나타났는지 확인한다. 복원된 행은 없는 것으로 보지 않는다."""

    kind, ref = str(item["resource_kind"]), str(item["resource_ref"])
    tenant = str(item["tenant_id"])
    store = str(item["store_id"]) if item["store_id"] is not None else None
    if kind in HELD_KINDS:
        return False
    if ref.startswith("empty:"):
        return not enumerate_refs(cur, kind, tenant_id=tenant, store_id=store)
    if kind == "manager_conversation":
        return _conversation_absent(cur, tenant, _uuid(ref))
    return ref not in set(enumerate_refs(cur, kind, tenant_id=tenant, store_id=store))
