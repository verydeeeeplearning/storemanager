"""Sealed, bounded state-data returns without retaining another personal-data copy.

Cutoff selects source events. Mutable profile/current rows are explicitly labelled
as preparation-time snapshots, not reconstructed historical states. External
objects, KP indexes and durable framework checkpoint exports require their own
verified adapters and cannot silently become empty successful returns.
"""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import PurePosixPath
from typing import Any
from uuid import UUID, uuid4

from psycopg import sql
from psycopg.types.json import Jsonb

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import StoragePort
from src.domain.services.governance import GovernanceConflict
from src.domain.services.knowledge_upload_policy import storage_key_for
from src.domain.services.korea_time import kst_date
from src.infrastructure.governance.manager_data import (
    WORKSPACE_OWNER_SCOPE_SQL,
    agent_workspace_scope_sql,
)

MAX_RETURN_ROWS = 10000
MAX_RETURN_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True)
class ReturnSource:
    """반환 종류 하나가 읽는 원천 표 하나이다.

    ``scope_sql`` 은 매장 열로 바로 거를 수 없는 표(대화의 매장 목록, agent_store 이름공간)에서
    ``store_column`` 비교를 대신한다. 호출자 입력이 아니라 고정 코드이며, 이름 있는 인자
    ``tenant``, ``store``, ``cutoff`` 만 쓸 수 있다. ``identity`` 는 첫 열이 유일하지 않은 표에서
    행을 식별하는 열 목록이다.
    """

    table: str
    columns: str
    event_time: str | None
    store_column: str = "store_id"
    date_only: bool = False
    scope_sql: str | None = None
    identity: tuple[str, ...] | None = None

    @property
    def identity_columns(self) -> tuple[str, ...]:
        return self.identity or (self.columns.split(",")[0],)


def _conversation_scope(table: str) -> str:
    """요청한 매장에만 속하는 대화의 행으로 거른다.

    다른 매장도 함께 적힌 대화는 한 매장 반환에 담지 않는다. 그 대화의 내용이 다른 매장에 관한
    것일 수 있기 때문이다. 이 제외는 반환 대상 설명(manifest reason)에도 적는다.
    """

    return (
        f"{table}.conversation_id IN (SELECT s.conversation_id FROM agent_conversation_stores s "
        "WHERE s.tenant_id=%(tenant)s AND s.store_id=%(store)s) "
        "AND NOT EXISTS (SELECT 1 FROM agent_conversation_stores o "
        f"WHERE o.tenant_id=%(tenant)s AND o.conversation_id={table}.conversation_id "
        "AND o.store_id<>%(store)s)"
    )


_INTENT_DRAFT_SCOPE = (
    "agent_intent_revisions.intent_id IN (SELECT d.intent_id FROM agent_intent_drafts d "
    "WHERE d.tenant_id=%(tenant)s AND d.created_at<=%(cutoff)s AND "
    + _conversation_scope("d")
    + ")"
)
_MEMORY_SCOPE = "namespace[1]='manager_memory' AND namespace[2]=%(store)s"
_WORKSPACE_SCOPE = agent_workspace_scope_sql("%(store)s") + " AND " + WORKSPACE_OWNER_SCOPE_SQL


RETURN_SOURCES: dict[str, tuple[ReturnSource, ...]] = {
    "notification_reminder_attempts": (
        ReturnSource(
            "notification_reminder_attempts",
            "attempt_ref,topic_ref,case_ref,run_id,run_version,recipient_ref,notification_key,"
            "notification_ref,outbox_ref,policy_version,max_repeats,minimum_interval_seconds,created_at,"
            "native_receipt_id,disposition,suppression_reason,retry_at",
            "created_at",
            identity=("attempt_ref",),
        ),
    ),
    "tax_handoff_originals": (
        ReturnSource(
            "tax_handoff_originals",
            "original_ref,filename,content_type,extension,original_sha256,byte_size,"
            "manifest,manifest_sha256,storage_state,created_by,created_at,stored_at",
            "created_at",
        ),
    ),
    "tax_handoff_original_storage_attempts": (
        ReturnSource(
            "tax_handoff_original_storage_attempts",
            "attempt_ref,original_ref,created_by,created_at,outcome,finished_at",
            "created_at",
        ),
    ),
    "tax_handoff_document_sources": (
        ReturnSource(
            "tax_handoff_document_sources",
            "document_ref,legacy_track_id,private_original_ref,created_by,created_at",
            "created_at",
        ),
    ),
    "tax_handoff_recipients": (
        ReturnSource(
            "tax_handoff_recipients",
            "recipient_ref,display_name,created_by,created_at",
            "created_at",
        ),
    ),
    "tax_handoff_recipient_revocations": (
        ReturnSource(
            "tax_handoff_recipient_revocations", "recipient_ref,created_by,created_at", "created_at"
        ),
    ),
    "tax_handoff_evidence_policies": (
        ReturnSource(
            "tax_handoff_evidence_policies",
            "policy_ref,period_start,period_end,required_kinds,"
            "approval_valid_for_seconds,created_by,created_at",
            "created_at",
        ),
    ),
    "tax_handoff_evidence_links": (
        ReturnSource(
            "tax_handoff_evidence_links",
            "link_ref,period_start,period_end,kind_key,track_id,created_by,created_at",
            "created_at",
        ),
    ),
    "tax_handoff_evidence_link_changes": (
        ReturnSource(
            "tax_handoff_evidence_link_changes",
            "change_ref,link_ref,version,active,reason,changed_by,changed_at,created_at",
            "created_at",
        ),
    ),
    "tax_handoff_packets": (
        ReturnSource(
            "tax_handoff_packets",
            "packet_ref,recipient_ref,policy_ref,period_start,period_end,"
            "required_kinds,source_gaps,documents,state,content_sha256,fingerprint,byte_size,"
            "created_by,created_at,stored_at,evidence_revision",
            "created_at",
        ),
    ),
    "tax_handoff_packet_approvals": (
        ReturnSource(
            "tax_handoff_packet_approvals",
            "approval_ref,packet_ref,packet_fingerprint,approver_ref,approved_at,expires_at",
            "approved_at",
        ),
    ),
    "tax_handoff_owner_reports": (
        ReturnSource(
            "tax_handoff_owner_reports",
            "report_ref,packet_ref,approval_ref,packet_fingerprint,"
            "owner_ref,handed_over_at,reported_at,provider_receipt,"
            "recipient_acknowledged,professional_review_done",
            "reported_at",
        ),
    ),
    "grant_application_sources": (
        ReturnSource(
            "grant_application_sources",
            "id,case_id,opportunity_id,source_version,source_url,content_type,"
            "content_sha256,observed_at,retention_until",
            "observed_at",
        ),
    ),
    "store_profile": (
        ReturnSource(
            "stores",
            "id,name,biz_type,region,address,annual_revenue_krw,"
            "employee_count,business_day_cutoff_hour",
            None,
            "id",
        ),
    ),
    "staff": (
        ReturnSource(
            "tenant_memberships", "id,user_id,store_id,role,status,created_at", "created_at"
        ),
    ),
    "attendance": (
        ReturnSource(
            "attendance_records",
            "id,work_date,staff_id,status,late_minutes,early_minutes,"
            "worked_hours,planned_hours,early_leave_reason",
            "work_date",
            date_only=True,
        ),
    ),
    "sales": (
        ReturnSource(
            "sales",
            "id,sold_at,menu_id,qty,amount,units_sold,source,source_row_id,"
            "business_date,ingested_at",
            "sold_at",
        ),
    ),
    "sales_file_import_batches": (
        # 원본 파일 바이트(original_file)는 일부러 뺀다. 점주가 올린 파일이므로 사본을 하나 더
        # 만들지 않고, 같은 파일임을 확인할 해시만 싣는다.
        ReturnSource(
            "sales_file_import_batches",
            "id,source_label,format_key,format_status,basis,column_mapping,identity_basis,"
            "encoding,file_sha256,byte_size,approval_digest,row_total,row_applied,"
            "row_skipped_existing,row_invalid,accepted_invalid_rows,created_by,created_at",
            "created_at",
        ),
        ReturnSource(
            "sales_file_import_rows",
            "batch_id,row_no,source_row_id,business_date,menu_id,units_sold,amount_krw,"
            "idempotency_key,status,error_codes,sale_id,created_at",
            "created_at",
            identity=("batch_id", "row_no"),
        ),
    ),
    "settlement_ledger_entries": (
        ReturnSource(
            "settlement_ledger_entries",
            "id,entry_kind,source_label,source_ref,currency,amount_minor,gross_minor,"
            "cancel_minor,fee_minor,period_start_at,period_end_at,first_business_date,"
            "last_business_date,period_aligned,cutoff_hour,expected_deposit_on,deposited_at,"
            "deposited_on,settles_label_key,settles_ref,created_by,created_at,"
            "replaces_entry_id,correction_reason,is_void",
            "created_at",
        ),
    ),
    # 추가만 가능한 원장. 중복 방지용 idempotency_key는 점주 반환 자료가 아니라서 뺀다.
    "schedule_participant_objections": (
        ReturnSource(
            "schedule_participant_objections",
            "objection_id,cycle_id,confirmation_id,draft_version,actor_id,membership_id,"
            "assignment_id,reason,created_at",
            "created_at",
        ),
    ),
    "schedule_objection_responses": (
        ReturnSource(
            "schedule_objection_responses",
            "response_id,objection_id,responder_id,outcome,note,created_at",
            "created_at",
        ),
    ),
    "store_staffing_demand_versions": (
        ReturnSource(
            "store_staffing_demand_versions",
            "version,slots,created_by,created_at",
            "created_at",
        ),
    ),
    "attendance_manual_entries": (
        ReturnSource(
            "attendance_manual_entries",
            "attendance_id,entry_kind,entered_by,reason,created_at",
            "created_at",
        ),
    ),
    "inventory": (
        ReturnSource(
            "inventory_policies",
            "id,sku,version,unit,target_cover_days,safety_stock_units,lead_time_days,"
            "pack_size,min_order_qty,supplier_id,freshness_max_hours,created_at",
            "created_at",
        ),
        ReturnSource(
            "inventory_items", "id,sku,name,on_hand,unit_cost_krw,updated_at", "updated_at"
        ),
        ReturnSource(
            "inventory_snapshots",
            "id,observed_at,source_mode,source_watermark,lines,created_at",
            "observed_at",
        ),
        ReturnSource(
            "inventory_snapshot_coverage",
            "snapshot_id,known_revision,basis,included_refs",
            None,
            scope_sql="snapshot_id IN (SELECT id FROM inventory_snapshots "
            "WHERE tenant_id=%(tenant)s AND store_id=%(store)s AND observed_at<=%(cutoff)s)",
        ),
        ReturnSource(
            "inventory_movements",
            "id,sku,quantity,unit,kind,occurred_at,source_ref,evidence_basis,created_by,"
            "created_at,recorded_revision",
            "created_at",
        ),
        ReturnSource(
            "inventory_reservations",
            "id,sku,quantity,unit,expires_at,source_ref,created_by,created_at,recorded_revision",
            "created_at",
        ),
        ReturnSource(
            "inventory_reservation_events",
            "id,reservation_id,sku,kind,input_quantity,input_unit,quantity,allocated_quantity,"
            "unallocated_quantity,occurred_at,source_ref,created_by,created_at,recorded_revision",
            "created_at",
        ),
        ReturnSource("inventory_stock_heads", "store_id,revision", None),
        ReturnSource(
            "manager_demands",
            "demand_id,kind,subject,source_ref,needed_from,needed_until,quantity,allowed_surplus,"
            "opened_by_actor_id,opened_by_run_id,created_at",
            "created_at",
            scope_sql="store_id=%(store)s AND kind='inventory'",
        ),
        ReturnSource(
            "manager_demand_allocations",
            "allocation_id,demand_id,source_ref,quantity,available_at,state,received,released,"
            "created_by_actor_id,created_by_run_id,created_at,updated_at",
            "created_at",
            scope_sql="store_id=%(store)s AND demand_id IN (SELECT demand_id FROM "
            "inventory_demand_specs WHERE tenant_id=%(tenant)s AND store_id=%(store)s)",
        ),
        ReturnSource(
            "inventory_demand_specs",
            "demand_id,sku,unit,substitutions,conversion_version,created_by,created_at",
            "created_at",
        ),
        ReturnSource(
            "inventory_order_allocations",
            "allocation_id,demand_id,proposal_id,proposal_version,sku,unit,ordered_quantity,"
            "canonical_quantity,available_at,created_by,created_at",
            "created_at",
        ),
        ReturnSource(
            "inventory_supply_receipts",
            "id,demand_id,allocation_id,arrival_event_id,sku,unit,quantity,canonical_quantity,"
            "allocated_quantity,surplus_quantity,released_quantity,arrived_at,evidence_basis,"
            "created_by,created_at",
            "created_at",
        ),
        ReturnSource(
            "inventory_supplier_events",
            "id,demand_id,allocation_id,kind,attestation_id,requested_quantity,requested_unit,"
            "accepted_quantity,cancelled_quantity,released_quantity,"
            "unallocated_accepted_quantity,occurred_at,source_ref,"
            "evidence_basis,created_by,created_at",
            "created_at",
        ),
        ReturnSource(
            "inventory_delivery_promises",
            "id,demand_id,allocation_id,expected_arrival,occurred_at,source_ref,evidence_basis,"
            "created_by,created_at",
            "created_at",
        ),
        ReturnSource(
            "inventory_pending_reallocations",
            "id,source_allocation_id,source_demand_id,demand_id,allocation_id,canonical_quantity,"
            "source_received_before,expected_arrival,source_ref,created_by,created_by_run_id,"
            "authority_basis,case_id,delegation_policy_refs,authorization_digest,created_at",
            "created_at",
        ),
        ReturnSource(
            "inventory_reallocation_settlements",
            "id,reallocation_id,demand_id,allocation_id,source_receipt_id,source_supplier_event_id,"
            "received_quantity,released_quantity,source_quantity,"
            "reservation_id,created_by,created_at",
            "created_at",
        ),
        ReturnSource(
            "inventory_order_reconciliations",
            "id,demand_id,allocation_id,attestation_id,quantity,unit,canonical_quantity,"
            "released_quantity,ordered_at,created_by,created_at",
            "created_at",
        ),
        ReturnSource(
            "inventory_supply_apportionments",
            "id,demand_id,allocation_id,source_receipt_id,quantity,unit,canonical_quantity,"
            "created_by,created_by_run_id,created_at",
            "created_at",
        ),
    ),
    "orders": (
        ReturnSource(
            "orders", "id,item,qty,recommended_at,status,amount_krw,proposal", "recommended_at"
        ),
        ReturnSource(
            "order_proposal_versions",
            "id,proposal_id,version,supplier_id,item_lines,expected_cost_krw,policy_versions,"
            "inventory_watermark,demand_watermark,warnings,delivery_evidence_level,"
            "data_source_mode,effect_capability,actual_order_contract,created_by,created_at",
            "created_at",
        ),
        ReturnSource(
            "order_proposal_exports",
            "id,proposal_id,proposal_version,format,artifact_content,external_order_performed,"
            "created_by,created_at",
            "created_at",
        ),
        ReturnSource(
            "manual_order_attestations",
            "id,proposal_id,proposal_version,ordered_at,reference,edited_lines,expected_arrival,"
            "manual,provider_receipt,status_basis,created_by,created_at",
            "created_at",
        ),
        ReturnSource(
            "order_arrival_events",
            "id,proposal_id,proposal_version,event_type,arrived_at,received_lines,evidence_ref,"
            "source_mode,provider_receipt,created_by,created_at",
            "created_at",
        ),
    ),
    "forecasts": (
        ReturnSource(
            "forecasts",
            "id,type,horizon,value,quality_score,data_source,created_at,payload",
            "created_at",
        ),
        ReturnSource(
            "forecast_evaluations",
            "id,forecast_id,revision,predicted_units,actual_units,absolute_error_units,"
            "relative_error,actuals,source_ref,created_by,created_at",
            "created_at",
        ),
    ),
    "campaigns": (
        ReturnSource(
            "campaigns",
            "id,name,kind,status,channel,scheduled_at,segment_id,template_id,message,frequency_cap",
            "scheduled_at",
        ),
    ),
    "reviews": (
        ReturnSource("reviews", "id,platform,body,rating,source_row_id,captured_at", "captured_at"),
        ReturnSource("review_replies", "id,review_id,draft,status,published_at", "published_at"),
    ),
    "operations": (
        ReturnSource(
            "operation_sessions",
            "session_id,operation_kind,business_date,template_id,"
            "template_version,template_sha256,template_snapshot,lifecycle,opened_at,due_at,closed_at,version,created_at,updated_at",
            "created_at",
        ),
    ),
    "operation_evidence": (
        ReturnSource(
            "operation_item_evidence",
            "evidence_id,session_id,item_id,assignment_generation,"
            "evidence_ref,kind,submitted_by,observed_at,received_at,content_sha256,purpose,consent_ref,retention_until,privacy_class,created_at",
            "observed_at",
        ),
    ),
    "pos_connection": (
        ReturnSource(
            "pos_connections",
            "id,provider,merchant_ref,consent_version,status,connected_at,"
            "contract_version,contract_migration_state",
            "connected_at",
        ),
    ),
    "runtime_runs": (
        ReturnSource(
            "graph_runs",
            "run_id,run_version,status,termination_reason,created_at,"
            "updated_at,capability,execution_mode,stop_requested_at,stop_reason,workflow_declaration_ref",
            "created_at",
        ),
    ),
    "telemetry": (ReturnSource("telemetry", "id,capability,metric,value,ts", "ts"),),
    "redacted_summaries": (
        ReturnSource(
            "redacted_summaries",
            "id,purpose,body,body_sha256,author_id,author_role,created_at,retention_until",
            "created_at",
        ),
    ),
    # PLAN_68 R68-16. 비공개 매니저 표는 요청자 본인의 RLS로 읽는다. 따라서 파일에는 요청한
    # 관리자가 이미 읽을 수 있는 행만 담긴다.
    "manager_conversations": (
        ReturnSource(
            "agent_conversations",
            "conversation_id,owner_actor_id,scope_count,version,last_sequence,status,"
            "created_at,updated_at,expires_at,retention_policy_ref",
            "created_at",
            scope_sql=_conversation_scope("agent_conversations"),
        ),
        ReturnSource(
            "agent_conversation_contents",
            "content_id,conversation_id,owner_actor_id,body,content_sha256,"
            "retention_policy_ref,created_at,expires_at",
            "created_at",
            scope_sql=_conversation_scope("agent_conversation_contents"),
        ),
        ReturnSource(
            "agent_conversation_messages",
            "message_id,conversation_id,client_message_id,sequence,role,content_id,"
            "content_sha256,created_at,selected_store_id,target_case_id,"
            "target_case_version,target_interaction_version,selected_workflow_id,"
            "expected_workflow_revision,workflow_run_id",
            "created_at",
            scope_sql=_conversation_scope("agent_conversation_messages"),
        ),
    ),
    "manager_intents": (
        ReturnSource(
            "store_workflows",
            "workflow_id,store_id,draft_revision,active_revision,layout_revision,layout,state,"
            "created_by,created_at,updated_at,control_version,cancellation_epoch,"
            "current_activation_command_id,next_due_at,last_schedule_error,last_schedule_checked_at",
            "created_at",
        ),
        ReturnSource(
            "store_workflow_revisions",
            "workflow_id,store_id,revision,definition,semantic_digest,created_by,created_at",
            "created_at",
            identity=("workflow_id", "revision"),
        ),
        ReturnSource(
            "store_workflow_commands",
            "command_id,store_id,workflow_id,actor_id,operation,request_digest,created_at",
            "created_at",
        ),
        ReturnSource(
            "store_workflow_activations",
            "command_id,store_id,workflow_id,revision,state,actor_id,created_at,"
            "acting_for_role,membership_ref",
            "created_at",
        ),
        ReturnSource(
            "store_workflow_runs",
            "run_id,store_id,workflow_id,revision,semantic_digest,requested_by,command_id,"
            "business_date,status,conversation_id,message_id,agent_run_id,result,error_code,"
            "created_at,updated_at,trigger_kind,activation_command_id,scheduled_for_at,"
            "cancellation_epoch,coalesced_from_at",
            "created_at",
        ),
        ReturnSource(
            "store_workflow_run_steps",
            "run_id,store_id,node_id,node_type,ordinal,output,created_at,started_at,"
            "finished_at,status,reason_codes,source_refs,branch",
            "created_at",
            identity=("run_id", "node_id"),
        ),
        ReturnSource(
            "store_workflow_trials",
            "trial_id,store_id,workflow_id,revision,semantic_digest,definition,command_id,"
            "requested_by,request_digest,business_date,input_snapshot,runtime,runtime_version,"
            "mode,simulation_only,status,steps,simulation_result,error_code,created_at",
            "created_at",
        ),
        ReturnSource(
            "store_workflow_change_sets",
            "change_id,store_id,workflow_id,command_id,request_digest,actor_id,origin,"
            "source_message_id,operations,summary,base_draft_revision,base_active_revision,"
            "base_control_version,base_state,proposed_definition,proposed_semantic_digest,"
            "check_report,status,result_revision,undo_revision,failure_code,closed_command_id,"
            "closed_by,closed_at,created_at,updated_at",
            "created_at",
        ),
        ReturnSource(
            "agent_intent_drafts",
            "intent_id,conversation_id,owner_actor_id,source_message_id,item_index,"
            "source_claim_generation,current_version,created_at,expires_at,producer_run_id,"
            "goal_id",
            "created_at",
            scope_sql=_conversation_scope("agent_intent_drafts"),
        ),
        ReturnSource(
            "agent_intent_revisions",
            "intent_id,draft_version,payload,preview_hash",
            None,
            scope_sql=_INTENT_DRAFT_SCOPE,
            identity=("intent_id", "draft_version"),
        ),
        ReturnSource(
            "agent_accepted_intent_snapshots",
            "snapshot_id,store_id,accepted_by,command_receipt_id,intent_id,draft_version,"
            "item_index,review_hash,producer_run_id,case_id,payload,accepted_at,expires_at,"
            "retention_policy_ref,producer_kind,goal_id",
            "accepted_at",
        ),
        ReturnSource(
            "agent_responsibilities",
            "responsibility_id,store_id,state,version,stop_epoch,policy_id,policy_version,"
            "payload,created_at,updated_at,expires_at,accepted_snapshot_id",
            "created_at",
        ),
        ReturnSource(
            "agent_manager_native_responsibilities",
            "responsibility_id,store_id,snapshot_id,origin_case_id,accepted_by,acting_for_role,"
            "feature_id,starts_at,ends_at,recurrence_seconds,restart_mode,expires_at,state,"
            "version,stop_epoch,stopped_at,stopped_by,created_at,updated_at",
            "created_at",
        ),
        ReturnSource(
            "manager_goals",
            "goal_id,store_id,accepted_by,title,command_receipt_id,producer_run_id,item_count,"
            "accepted_at,expires_at",
            "accepted_at",
        ),
        ReturnSource(
            "manager_goal_criteria_versions",
            "goal_id,version,store_id,statement,metrics,window_start,window_end,effective_from,"
            "supersedes_version,revision_kind,proposer,acting_for_actor_id,tool_call_ref,reason,"
            "recorded_at",
            "recorded_at",
            identity=("goal_id", "version"),
        ),
        ReturnSource(
            "manager_goal_outcome_observations",
            "observation_id,goal_id,store_id,metric_key,value,observed_on,source_ref,recorded_by,"
            "recorded_at",
            "recorded_at",
        ),
        ReturnSource(
            "manager_goal_outcome_evaluations",
            "evaluation_id,goal_id,store_id,criteria_version,verdict,unobserved,failed,"
            "used_observation_ids,owner_confirmed_measurement,evaluated_by,evaluated_at",
            "evaluated_at",
        ),
    ),
    "manager_cases": (
        ReturnSource(
            "agent_remote_calls",
            "call_id,run_id,operation_ref,store_id,method,request_sha256,"
            "state,created_at,completed_at,expires_at",
            "created_at",
        ),
        ReturnSource(
            "agent_remote_call_payloads",
            "call_id,run_id,store_id,reply,created_at,expires_at",
            "created_at",
            scope_sql="store_id=%(store)s AND expires_at>clock_timestamp()",
        ),
        ReturnSource(
            "agent_remote_executions",
            "run_id,source,stopped,last_polled_at,result_key,result_ref,result_sha256,"
            "result_status,result_message_id,result_native_run_id,settled_run_version",
            None,
            scope_sql="source->>'store_id'=%(store)s::text",
        ),
        ReturnSource(
            "agent_remote_operations",
            "operation_id,run_id,value,sending,consumed,native_run_id,created_at",
            "created_at",
            scope_sql=(
                "run_id IN (SELECT e.run_id FROM agent_remote_executions e "
                "WHERE e.tenant_id=%(tenant)s AND e.source->>'store_id'=%(store)s::text)"
            ),
        ),
        ReturnSource(
            "manager_cases",
            "case_id,store_id,kind,feature_id,primary_capability_id,source_type,source_ref,"
            "goal_ref,title,severity,user_attention,next_user_action,owner_kind,owner_ref,"
            "due_at,next_check_at,confidence,confidence_basis,data_source_mode,"
            "effect_capability,canonical_refs,run_refs,approval_refs,outbox_refs,receipt_refs,"
            "evidence_refs,lifecycle,version,opened_at,updated_at,resolved_at,created_at",
            "created_at",
        ),
        ReturnSource(
            "agent_manager_case_notes",
            "note_id,case_id,store_id,receipt_id,owner_actor_id,kind,body,content_sha256,"
            "created_at,expires_at,retention_policy_ref,conflicting_instructions,question_purpose",
            "created_at",
        ),
        ReturnSource(
            "agent_manager_question_replies",
            "reply_id,note_id,case_id,store_id,owner_actor_id,owner_role,body,content_sha256,"
            "case_version,next_check_at,created_at,expires_at,retention_policy_ref",
            "created_at",
        ),
        ReturnSource(
            "agent_manager_operational_outputs",
            "output_id,run_id,tool_call_id,case_id,case_version,store_id,owner_actor_id,"
            "owner_role,body,content_sha256,created_at,expires_at,retention_policy_ref",
            "created_at",
        ),
        ReturnSource(
            "agent_manager_human_attestations",
            "attestation_id,sequence,store_id,case_id,accepted_snapshot_id,contract_hash,"
            "case_version,confirmed,actor_id,actor_role,evidence_ref,recorded_at,expires_at,"
            "retention_policy_ref",
            "recorded_at",
        ),
    ),
    "manager_memory": (
        ReturnSource(
            "agent_store",
            "namespace,key,value,created_at,updated_at",
            "created_at",
            scope_sql=_MEMORY_SCOPE,
            identity=("namespace", "key"),
        ),
        ReturnSource(
            "pending_writes",
            "id,kind,target,diff,proposer,rationale,status,created_at,actor_id,store_id,"
            "risk_tier,preview_hash,decided_by,decided_at",
            "created_at",
            scope_sql="kind='product_proposal' AND target='manager_memory' AND store_id=%(store)s",
        ),
    ),
    "agent_workspace": (
        ReturnSource(
            "agent_store",
            "namespace,key,value,created_at,updated_at",
            "created_at",
            scope_sql=_WORKSPACE_SCOPE,
            identity=("namespace", "key"),
        ),
    ),
}


def capture_resource(
    cur: Any, tenant_id: str, store_id: str, cutoff: datetime, kind: str
) -> dict[str, Any]:
    if kind not in RETURN_SOURCES:
        raise GovernanceConflict(f"verified return adapter is unavailable for {kind}")
    rows: list[dict[str, Any]] = []
    selection: dict[str, str] = {}
    for source in RETURN_SOURCES[kind]:
        columns = source.columns.split(",")
        scope = (
            sql.SQL(source.scope_sql)
            if source.scope_sql
            else sql.SQL("{}=%(store)s").format(sql.Identifier(source.store_column))
        )
        statement = sql.SQL(
            "SELECT {columns} FROM {table} WHERE tenant_id=%(tenant)s AND ({scope})"
        ).format(
            columns=sql.SQL(",").join(map(sql.Identifier, columns)),
            table=sql.Identifier(source.table),
            scope=scope,
        )
        params: dict[str, Any] = {
            "tenant": tenant_id,
            "store": store_id,
            "cutoff": cutoff,
            "limit": MAX_RETURN_ROWS + 1,
        }
        if source.event_time:
            statement += sql.SQL(" AND {}<=%(event_cutoff)s").format(
                sql.Identifier(source.event_time)
            )
            params["event_cutoff"] = kst_date(cutoff) if source.date_only else cutoff
            selection[source.table] = source.event_time
        else:
            selection[source.table] = "current_profile_at_preparation"
        statement += sql.SQL(" ORDER BY {} LIMIT %(limit)s").format(
            sql.SQL(",").join(map(sql.Identifier, source.identity_columns))
        )
        cur.execute(statement, params)
        rows.extend({"sourceTable": source.table, **dict(row)} for row in cur.fetchall())
        if len(rows) > MAX_RETURN_ROWS:
            raise InvalidValue("return scope exceeds the bounded row limit; narrow the request")
    return {
        "selectionColumns": selection,
        "valueBasis": "current values observed at preparation; no historical state reconstruction",
        "rows": rows,
    }


def _json_value(value: Any) -> str:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, (date, Decimal, UUID)):
        return str(value)
    raise TypeError(f"unsupported return value: {type(value).__name__}")


def selection_digest(kind: str, rows: list[dict[str, Any]]) -> str:
    keys = {source.table: source.identity_columns for source in RETURN_SOURCES.get(kind, ())}
    keys["okf_ingest_jobs"] = ("trackId",)
    identities = sorted(
        (row["sourceTable"], "|".join(str(row[column]) for column in keys[row["sourceTable"]]))
        for row in rows
    )
    return hashlib.sha256(json.dumps(identities, separators=(",", ":")).encode()).hexdigest()


def capture_originals(
    cur: Any, request: dict[str, Any], storage: StoragePort | None
) -> dict[str, Any]:
    if storage is None:
        raise GovernanceConflict("verified original-document storage is unavailable")
    tenant, store = str(request["tenant_id"]), str(request["store_id"])
    cur.execute(
        "SELECT track_id,doc_id,storage_key,content_type,content_hash,status,size_bytes "
        "FROM okf_ingest_jobs WHERE tenant_id=%s AND store_id=%s AND created_at<=%s "
        "ORDER BY track_id LIMIT %s",
        (tenant, store, request["return_cutoff_at"], MAX_RETURN_ROWS + 1),
    )
    sources = cur.fetchall()
    if len(sources) > MAX_RETURN_ROWS:
        raise InvalidValue("original return exceeds the bounded row limit")
    rows = []
    total = 0
    for source in sources:
        if source["status"] in {"purge_pending", "purging"}:
            raise GovernanceConflict("original document has an active purge request")
        extension = PurePosixPath(source["storage_key"]).suffix.lstrip(".")
        expected = storage_key_for(
            tenant_id=tenant,
            store_id=store,
            content_hash=source["content_hash"],
            extension=extension,
        )
        if expected != source["storage_key"]:
            raise GovernanceConflict("original document key is outside its verified source scope")
        try:
            content = storage.get(expected)
        except Exception as exc:
            raise GovernanceConflict("original document could not be read") from exc
        if hashlib.sha256(content).hexdigest() != source["content_hash"]:
            raise GovernanceConflict("original document bytes differ from the accepted source")
        encoded = base64.b64encode(content).decode("ascii")
        total += len(encoded)
        if total > MAX_RETURN_BYTES:
            raise InvalidValue("original documents exceed the bounded return size")
        rows.append(
            {
                "sourceTable": "okf_ingest_jobs",
                "trackId": str(source["track_id"]),
                "docId": source["doc_id"],
                "fileName": f"{source['content_hash']}.{extension}",
                "contentType": source["content_type"],
                "contentSha256": source["content_hash"],
                "encoding": "base64",
                "contentBase64": encoded,
            }
        )
    return {
        "selectionColumns": {"okf_ingest_jobs": "created_at"},
        "valueBasis": "verified immutable upload bytes",
        "rows": rows,
    }


def capture_tax_packets(
    cur: Any, request: dict[str, Any], storage: StoragePort | None
) -> dict[str, Any]:
    from src.domain.interfaces.ports import TaxHandoffActor
    from src.infrastructure.persistence.tax_handoff_packets import PostgresTaxHandoffPackets

    tenant, store = str(request["tenant_id"]), str(request["store_id"])
    cur.execute("SELECT app.current_actor_id() AS actor,app.current_actor_role() AS role")
    identity = cur.fetchone()
    actor = TaxHandoffActor(tenant, identity["actor"], identity["role"], store)
    resource = capture_resource(
        cur, tenant, store, request["return_cutoff_at"], "tax_handoff_packets"
    )
    total = 0
    for row in resource["rows"]:
        for evidence in row["documents"]:
            try:
                original = PostgresTaxHandoffPackets._document(
                    cur, actor, store, evidence["revision_ref"]
                )
            except Exception as exc:
                raise GovernanceConflict("tax packet original source access changed") from exc
            if original is None or (original["content_hash"], original["digest"]) != (
                evidence["original_sha256"],
                evidence["manifest_sha256"],
            ):
                raise GovernanceConflict("tax packet original source access changed")
        cur.execute(
            "SELECT pending_content,blob_key,state FROM tax_handoff_packets "
            "WHERE tenant_id=%s AND store_id=%s AND packet_ref=%s",
            (tenant, store, row["packet_ref"]),
        )
        source = cur.fetchone()
        expected = (
            f"{tenant}/stores/{store}/tax-handoff/{row['packet_ref']}/{row['content_sha256']}.zip"
        )
        if source is None or source["blob_key"] != expected:
            raise GovernanceConflict("tax packet source is outside its verified scope")
        if source["state"] == "pending":
            content = bytes(source["pending_content"])
        else:
            if storage is None:
                raise GovernanceConflict("verified tax packet storage is unavailable")
            try:
                content = storage.get(expected)
            except Exception as exc:
                raise GovernanceConflict("tax packet could not be read") from exc
        if (
            not isinstance(content, bytes)
            or len(content) != row["byte_size"]
            or hashlib.sha256(content).hexdigest() != row["content_sha256"]
        ):
            raise GovernanceConflict("tax packet bytes differ from their prepared source")
        encoded = base64.b64encode(content).decode("ascii")
        total += len(encoded)
        if total > MAX_RETURN_BYTES:
            raise InvalidValue("tax packets exceed the bounded return size")
        row.update(contentBase64=encoded, encoding="base64", contentType="application/zip")
    return resource


def capture_private_tax_originals(
    cur: Any, request: dict[str, Any], storage: StoragePort | None
) -> dict[str, Any]:
    from src.infrastructure.persistence.tax_handoff_packets import PostgresTaxHandoffPackets

    tenant, store = str(request["tenant_id"]), str(request["store_id"])
    resource = capture_resource(
        cur, tenant, store, request["return_cutoff_at"], "tax_handoff_originals"
    )
    total = 0
    for item in resource["rows"]:
        row = PostgresTaxHandoffPackets._original_row(
            cur, tenant, store, item["original_ref"], body=True
        )
        try:
            original = PostgresTaxHandoffPackets._original_value(row)
            content = (
                bytes(row["pending_content"])
                if original.storage_state == "pending"
                else storage.get(original.blob_key())
                if storage is not None
                else None
            )
        except Exception as exc:
            raise GovernanceConflict("private tax original cannot be verified") from exc
        if (
            not isinstance(content, bytes)
            or len(content) != original.byte_size
            or hashlib.sha256(content).hexdigest() != original.original_sha256
        ):
            raise GovernanceConflict("private tax original bytes differ from their source")
        encoded = base64.b64encode(content).decode("ascii")
        total += len(encoded)
        if total > MAX_RETURN_BYTES:
            raise InvalidValue("private tax originals exceed the bounded return size")
        item.update(contentBase64=encoded, encoding="base64", contentType=original.content_type)
    return resource


def _payload(
    cur: Any,
    request: dict[str, Any],
    generated_at: datetime,
    storage: StoragePort | None = None,
) -> tuple[bytes, dict[str, int]]:
    resources = {
        kind: capture_originals(cur, request, storage)
        if kind == "knowledge_original"
        else capture_tax_packets(cur, request, storage)
        if kind == "tax_handoff_packets"
        else capture_private_tax_originals(cur, request, storage)
        if kind == "tax_handoff_originals"
        else capture_resource(
            cur,
            str(request["tenant_id"]),
            str(request["store_id"]),
            request["return_cutoff_at"],
            kind,
        )
        for kind in sorted(request["return_scope"])
    }
    cur.execute(
        "SELECT resource_kind,row_count,selection_digest FROM store_offboarding_manifest_items "
        "WHERE tenant_id=%s AND request_id=%s AND included",
        (request["tenant_id"], request["request_id"]),
    )
    approved = {row["resource_kind"]: row for row in cur.fetchall()}
    if set(resources) != set(approved) or any(
        len(resource["rows"]) != approved[kind]["row_count"]
        or selection_digest(kind, resource["rows"]) != approved[kind]["selection_digest"]
        for kind, resource in resources.items()
    ):
        raise GovernanceConflict(
            "approved return selection changed; create and approve a new request"
        )
    body = {
        "schemaVersion": 1,
        "requestId": str(request["request_id"]),
        "tenantId": str(request["tenant_id"]),
        "storeId": str(request["store_id"]),
        "selectionCutoffAt": request["return_cutoff_at"],
        "preparedAt": generated_at,
        "approvedManifestDigest": request["manifest_digest"],
        "approvedSelectionDigests": {
            kind: row["selection_digest"] for kind, row in approved.items()
        },
        "resources": resources,
        "limitations": [
            "Source event time selects rows; mutable values are observed at preparation.",
            "Selected knowledge originals contain verified bytes. Operation attachment bytes, "
            "external KP indexes and durable framework checkpoints are separate returns.",
            "Rows without a source event timestamp cannot be represented as pre-cutoff events.",
            "Private manager records (conversations, notes, operational outputs) contain only "
            "what the requesting administrator may already read. Other users' private records "
            "and conversations that also cover another store are not part of this file.",
        ],
    }
    data = (
        json.dumps(
            body,
            default=_json_value,
            ensure_ascii=False,
            sort_keys=True,
            allow_nan=False,
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")
    if len(data) > MAX_RETURN_BYTES:
        raise InvalidValue("return exceeds the bounded file size; narrow the request")
    return data, {kind: len(value["rows"]) for kind, value in resources.items()}


def artifact_metadata(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "artifactId": str(row["artifact_id"]),
        "artifactRef": row["artifact_ref"],
        "version": row["version"],
        "contentSha256": row["content_sha256"],
        "byteCount": row["byte_count"],
        "rowCounts": row["row_counts"],
        "preparedAt": row["generated_at"].isoformat(),
    }


def prepare_return_artifact(
    cur: Any,
    request: dict[str, Any],
    actor_id: str,
    key: str,
    *,
    storage: StoragePort | None = None,
) -> dict[str, Any]:
    if not isinstance(key, str) or not 1 <= len(key.strip()) <= 200:
        raise InvalidValue("return preparation requires a bounded idempotency key")
    tenant, request_id = request["tenant_id"], request["request_id"]
    cur.execute(
        "SELECT * FROM store_return_artifacts WHERE tenant_id=%s AND request_id=%s "
        "AND idempotency_key=%s",
        (tenant, request_id, key),
    )
    previous = cur.fetchone()
    if previous:
        return artifact_metadata(previous)
    prepared_at = datetime.now(UTC)
    data, counts = _payload(cur, request, prepared_at, storage)
    digest = hashlib.sha256(data).hexdigest()
    artifact_id = str(uuid4())
    reference = f"urn:storeos:return:{artifact_id}:{digest}"
    cur.execute(
        "SELECT COALESCE(max(version),0)+1 AS version FROM store_return_artifacts "
        "WHERE tenant_id=%s AND request_id=%s",
        (tenant, request_id),
    )
    version = cur.fetchone()["version"]
    cur.execute(
        "INSERT INTO store_return_artifacts(tenant_id,request_id,artifact_id,version,"
        "idempotency_key,artifact_ref,content_sha256,byte_count,row_counts,"
        "generated_by,generated_at) "
        "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (
            tenant,
            request_id,
            artifact_id,
            version,
            key,
            reference,
            digest,
            len(data),
            Jsonb(counts),
            actor_id,
            prepared_at,
        ),
    )
    return artifact_metadata(cur.fetchone())


def download_return_artifact(
    cur: Any, request: dict[str, Any], artifact_id: str, *, storage: StoragePort | None = None
) -> bytes:
    cur.execute(
        "SELECT * FROM store_return_artifacts WHERE tenant_id=%s AND request_id=%s "
        "AND artifact_id=%s",
        (request["tenant_id"], request["request_id"], artifact_id),
    )
    artifact = cur.fetchone()
    if artifact is None:
        raise GovernanceConflict("return artifact was not prepared for this request")
    data, counts = _payload(cur, request, artifact["generated_at"], storage)
    if (
        hashlib.sha256(data).hexdigest() != artifact["content_sha256"]
        or len(data) != artifact["byte_count"]
        or counts != artifact["row_counts"]
    ):
        raise GovernanceConflict("return sources changed; prepare and verify a new artifact")
    return data


def verify_return_reference(
    cur: Any, request: dict[str, Any], reference: str, *, storage: StoragePort | None = None
) -> dict[str, Any]:
    cur.execute(
        "SELECT * FROM store_return_artifacts WHERE tenant_id=%s AND request_id=%s "
        "ORDER BY version DESC LIMIT 1",
        (request["tenant_id"], request["request_id"]),
    )
    artifact = cur.fetchone()
    if artifact is None or artifact["artifact_ref"] != reference:
        raise GovernanceConflict(
            "only the latest server-generated return artifact can be acknowledged"
        )
    download_return_artifact(cur, request, str(artifact["artifact_id"]), storage=storage)
    return artifact_metadata(artifact)
