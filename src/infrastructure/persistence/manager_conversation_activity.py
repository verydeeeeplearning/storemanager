"""Join retained original records through the current private conversation."""

from datetime import datetime
from hashlib import sha256
from typing import Any

from src.domain.entities.manager_conversation import ConversationAccess, ManagerConversation
from src.domain.entities.manager_conversation_activity import ConversationActivity
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.conversation_cursor import ConversationActivityCursor
from src.domain.value_objects.manager import CaseLifecycle


def read_conversation_activity(
    cur: Any,
    conversation: ManagerConversation,
    access: ConversationAccess,
    *,
    as_of: datetime,
    before: ConversationActivityCursor | None,
    limit: int,
    now: datetime,
) -> tuple[ConversationActivity, ...]:
    if type(limit) is not int or not 1 <= limit <= 101 or as_of > now:
        raise InvalidValue("invalid activity page bounds")
    cur.execute(
        "WITH RECURSIVE origins AS ("
        "SELECT s.case_id,m.message_id AS source_message_id,s.store_id,s.expires_at "
        "FROM agent_accepted_intent_snapshots s "
        "JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id "
        "AND l.snapshot_id=s.snapshot_id "
        "AND l.case_id=s.case_id AND l.command_receipt_id=s.command_receipt_id "
        "AND l.producer_run_id=s.producer_run_id "
        "JOIN agent_conversation_messages m ON m.tenant_id=s.tenant_id "
        "AND m.message_id=s.source_message_tombstone_id AND m.role='user' "
        "WHERE s.tenant_id=%(tenant)s AND s.accepted_by=%(actor)s "
        "AND s.store_id=ANY(%(stores)s::uuid[]) "
        "AND s.expires_at>%(now)s AND m.conversation_id=%(conversation)s), "
        "lineage AS (SELECT o.*,ARRAY[o.case_id] AS path FROM origins o UNION ALL "
        "SELECT c.case_id,l.source_message_id,c.store_id,LEAST(l.expires_at,e.expires_at),"
        "l.path||c.case_id FROM lineage l JOIN LATERAL ("
        "SELECT r.child_case_id AS case_id,r.store_id,"
        "LEAST(p.expires_at,r.expires_at) AS expires_at,"
        "'manager_native_round' AS source_type,'native-responsibility-round:'"
        "||r.snapshot_id::text||':e'||r.stop_epoch::text||':r'||r.ordinal::text AS source_ref "
        "FROM agent_manager_native_responsibilities p JOIN agent_manager_native_rounds r "
        "ON r.tenant_id=p.tenant_id AND r.responsibility_id=p.responsibility_id "
        "WHERE p.tenant_id=%(tenant)s AND p.origin_case_id=l.case_id AND p.store_id=l.store_id "
        "AND r.store_id=l.store_id AND p.accepted_by=%(actor)s AND r.acting_for_actor_id=%(actor)s "
        "AND p.acting_for_role=%(role)s AND r.acting_for_role=%(role)s "
        "UNION ALL SELECT d.child_case_id,d.store_id,d.expires_at,"
        "'manager_derived_task','derived-task:'||d.task_id::text "
        "FROM agent_manager_derived_tasks d "
        "WHERE d.tenant_id=%(tenant)s AND d.parent_case_id=l.case_id AND d.store_id=l.store_id "
        "AND d.acting_for_actor_id=%(actor)s AND d.acting_for_role=%(role)s) e ON true "
        "JOIN manager_cases c ON c.tenant_id=%(tenant)s AND c.case_id=e.case_id "
        "AND c.store_id=e.store_id AND c.source_type=e.source_type AND c.source_ref=e.source_ref "
        "WHERE e.expires_at>%(now)s AND NOT c.case_id=ANY(l.path)), "
        "associated AS (SELECT case_id,source_message_id,expires_at FROM lineage "
        "UNION ALL SELECT q.case_id,NULL::uuid,"
        "LEAST(q.expires_at,(l.value->>'expires_at')::timestamptz) FROM agent_store l "
        "JOIN agent_manager_question_replies q ON q.tenant_id=l.tenant_id "
        "AND q.note_id::text=l.key "
        "AND 'manager-owner-reply:'||q.reply_id::text=l.value->>'response_ref' "
        "WHERE l.tenant_id=%(tenant)s "
        "AND l.namespace=ARRAY['manager_conversation_reply_links',%(actor)s::text] "
        "AND l.value->>'conversation_id'=%(conversation_text)s "
        "AND l.value->>'owner_actor_id'=%(actor)s::text "
        "AND (l.value->>'expires_at')::timestamptz>%(now)s "
        "AND q.owner_actor_id=%(actor)s AND q.expires_at>%(now)s), "
        "scoped AS (SELECT DISTINCT ON(case_id) case_id,source_message_id,expires_at "
        "FROM associated "
        "ORDER BY case_id,source_message_id NULLS LAST), "
        "notes AS (SELECT n.*,s.source_message_id,c.version AS case_version,"
        "c.lifecycle AS case_state,"
        "LEAST(n.expires_at,t.expires_at,s.expires_at) AS activity_expires_at FROM scoped s "
        "JOIN agent_manager_case_notes n ON n.tenant_id=%(tenant)s AND n.case_id=s.case_id "
        "JOIN agent_manager_case_tool_receipts t ON t.tenant_id=n.tenant_id "
        "AND t.receipt_id=n.receipt_id AND t.case_id=n.case_id AND t.store_id=n.store_id "
        "AND t.acting_for_actor_id=n.owner_actor_id "
        "JOIN manager_cases c ON c.tenant_id=n.tenant_id "
        "AND c.case_id=n.case_id AND c.store_id=n.store_id "
        "WHERE n.owner_actor_id=%(actor)s AND t.acting_for_role=%(role)s "
        "AND n.store_id=ANY(%(stores)s::uuid[]) AND n.expires_at>%(now)s AND t.expires_at>%(now)s "
        "AND t.result_ref='manager-agent-case-'||n.kind||':'||n.note_id::text), "
        "activity AS (SELECT 'note:'||note_id::text AS activity_id, "
        "CASE WHEN kind='result' THEN 'artifact' WHEN question_purpose='feedback' THEN 'feedback' "
        "ELSE 'question' END AS kind,note_id,case_id,store_id,body,content_sha256,created_at,"
        "source_message_id,case_version,case_state,activity_expires_at AS expires_at,"
        "NULL::text AS reply_idempotency_key "
        "FROM notes UNION ALL "
        "SELECT 'reply:'||q.reply_id::text,'reply',q.note_id,q.case_id,q.store_id,q.body,"
        "q.content_sha256,q.created_at,n.source_message_id,n.case_version,n.case_state,"
        "LEAST(n.activity_expires_at,q.expires_at),q.idempotency_key "
        "FROM notes n JOIN agent_manager_question_replies q "
        "ON q.tenant_id=n.tenant_id AND q.note_id=n.note_id AND q.case_id=n.case_id "
        "AND q.store_id=n.store_id AND q.owner_actor_id=n.owner_actor_id "
        "WHERE q.owner_role=%(role)s AND q.expires_at>%(now)s) "
        "SELECT * FROM activity WHERE created_at<=%(as_of)s "
        "AND (%(before_time)s::timestamptz IS NULL OR "
        "(created_at,activity_id)<(%(before_time)s,%(before_key)s)) "
        "ORDER BY created_at DESC,activity_id DESC LIMIT %(limit)s",
        {
            "tenant": access.tenant_id,
            "actor": access.actor_id,
            "role": access.role,
            "stores": list(conversation.store_ids),
            "conversation": conversation.conversation_id,
            "conversation_text": conversation.conversation_id,
            "now": now,
            "as_of": as_of,
            "before_time": before.before_created_at if before else None,
            "before_key": before.before_key if before else None,
            "limit": limit,
        },
    )
    result = []
    for row in cur.fetchall():
        if sha256(row["body"].encode()).hexdigest() != row["content_sha256"]:
            raise PermissionDenied("activity original content has changed")
        result.append(
            ConversationActivity(
                row["activity_id"],
                row["kind"],
                str(row["note_id"]),
                str(row["case_id"]),
                str(row["store_id"]),
                row["body"],
                row["created_at"],
                str(row["source_message_id"]) if row["source_message_id"] else None,
                row["case_version"],
                CaseLifecycle(row["case_state"]),
                row["expires_at"],
                now,
                row["reply_idempotency_key"],
            )
        )
    return tuple(result)
