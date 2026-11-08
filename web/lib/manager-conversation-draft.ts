import { conversationMessageMutation, type KeyedMutation } from './manager-conversation-bff';
import type { PendingMessage } from './manager-conversation-view';
import { interactionId, interactionMode, type InteractionMode } from './manager-interaction';

export const DRAFT_DETAILS = new Set(['draft_not_configured', 'draft_changed', 'invalid_draft',
  'draft_unavailable', 'conversation_not_found']);
type Envelope = { client_message_id: string; idempotency_key: string; message: string;
  expected_version: number; selected_store_id?: string; interaction_mode?: InteractionMode; interaction_choice_required?: boolean; target_case_id?: string;
  selected_workflow_id?: string; expected_workflow_revision?: number };
export type DraftContent = { text: string; pending: PendingMessage[]; selectedStoreId: string;
  interactionMode: InteractionMode | ''; replyTarget: ReplyTarget | null; pendingReply: PendingReply | null; targetCaseId?: string;
  selectedWorkflowId?: string; expectedWorkflowRevision?: number };
type ReplyScope = { note_id: string; case_id: string; store_id: string };
export type ReplyTarget = ReplyScope & ({ kind: 'facts'; artifact_ref: null; interaction_version: null }
  | { kind: 'feedback'; artifact_ref: string; interaction_version: number });
export type PendingReply = { target: ReplyTarget; body: string; idempotency_key: string };
export type DraftWire = { text: string; pending: Envelope[]; selected_store_id: string | null;
  interaction_mode: InteractionMode | null; reply_target: ReplyTarget | null; pending_reply: PendingReply | null; target_case_id?: string;
  selected_workflow_id?: string; expected_workflow_revision?: number };
function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
export function draftWire(content: DraftContent): DraftWire {
  return { text: content.text, selected_store_id: content.selectedStoreId || null,
    interaction_mode: content.interactionMode || null,
    reply_target: content.replyTarget ?? null, pending_reply: content.pendingReply ?? null,
    ...(content.targetCaseId ? { target_case_id: content.targetCaseId } : {}),
    ...(content.selectedWorkflowId ? { selected_workflow_id: content.selectedWorkflowId, expected_workflow_revision: content.expectedWorkflowRevision } : {}),
    pending: content.pending.map((item) => ({ client_message_id: item.clientMessageId,
      idempotency_key: item.idempotencyKey, message: item.text, expected_version: item.expectedVersion,
      ...(item.selectedStoreId ? { selected_store_id: item.selectedStoreId } : {}),
      ...(item.interactionMode ? { interaction_mode: item.interactionMode } : {}),
      ...(item.interactionChoiceRequired ? { interaction_choice_required: true } : {}),
      ...(item.targetCaseId ? { target_case_id: item.targetCaseId } : {}),
      ...(item.selectedWorkflowId ? { selected_workflow_id: item.selectedWorkflowId, expected_workflow_revision: item.expectedWorkflowRevision } : {}) })) };
}
export function parseReplyTarget(raw: unknown): ReplyTarget | null {
  if (!record(raw) || Object.keys(raw).some((key) => !['kind', 'note_id', 'case_id', 'store_id',
    'artifact_ref', 'interaction_version'].includes(key)) || !interactionId(raw.note_id)
    || !interactionId(raw.case_id) || !interactionId(raw.store_id)) return null;
  if (raw.kind === 'facts' && raw.artifact_ref == null && raw.interaction_version == null) {
    return { kind: 'facts', note_id: raw.note_id, case_id: raw.case_id, store_id: raw.store_id,
      artifact_ref: null, interaction_version: null };
  }
  if (raw.kind === 'feedback' && typeof raw.artifact_ref === 'string'
    && raw.artifact_ref.startsWith('manager-agent-case-result:')
    && interactionId(raw.artifact_ref.slice('manager-agent-case-result:'.length))
    && typeof raw.interaction_version === 'number' && Number.isInteger(raw.interaction_version)
    && raw.interaction_version > 0 && raw.interaction_version <= 2147483647) {
    return { kind: 'feedback', note_id: raw.note_id, case_id: raw.case_id, store_id: raw.store_id,
      artifact_ref: raw.artifact_ref, interaction_version: raw.interaction_version };
  }
  return null;
}
export function draftMutation(raw: unknown): KeyedMutation<DraftWire & { expected_version: number }> | null {
  const required = ['expected_version', 'idempotency_key', 'interaction_mode', 'pending', 'selected_store_id', 'text'];
  if (!record(raw) || !required.every((key) => Object.hasOwn(raw, key))
    || Object.keys(raw).some((key) => ![...required, 'reply_target', 'pending_reply', 'target_case_id', 'selected_workflow_id', 'expected_workflow_revision'].includes(key))
    || typeof raw.text !== 'string' || new TextEncoder().encode(raw.text).length > 2000
    || !Array.isArray(raw.pending) || raw.pending.length > 10
    || (raw.selected_store_id !== null && !interactionId(raw.selected_store_id))
    || (raw.interaction_mode !== null && !interactionMode(raw.interaction_mode))
    || (raw.target_case_id != null && !interactionId(raw.target_case_id))
    || typeof raw.expected_version !== 'number' || !Number.isInteger(raw.expected_version)
    || raw.expected_version < 0 || raw.expected_version > 2147483647
    || typeof raw.idempotency_key !== 'string' || !/^[\x21-\x7e]{8,200}$/.test(raw.idempotency_key)) return null;
  const workflow = raw.selected_workflow_id != null || raw.expected_workflow_revision != null;
  if (workflow && (!interactionId(raw.selected_workflow_id) || !interactionId(raw.selected_store_id)
    || typeof raw.expected_workflow_revision !== 'number' || !Number.isInteger(raw.expected_workflow_revision)
    || raw.expected_workflow_revision < 1 || raw.expected_workflow_revision > 2147483647
    || raw.target_case_id != null || raw.reply_target != null || raw.pending_reply != null || raw.interaction_mode != null)) return null;
  const pending: Envelope[] = [];
  const replyTarget = raw.reply_target == null ? null : parseReplyTarget(raw.reply_target);
  if (raw.reply_target != null && !replyTarget) return null;
  if (raw.target_case_id != null && (replyTarget || raw.pending_reply != null)) return null;
  let pendingReply: PendingReply | null = null;
  if (raw.pending_reply != null) {
    const reply = raw.pending_reply;
    if (!record(reply) || Object.keys(reply).sort().join(',') !== 'body,idempotency_key,target') return null;
    const target = parseReplyTarget(reply.target);
    if (!target || JSON.stringify(target) !== JSON.stringify(replyTarget)
      || typeof reply.body !== 'string' || !reply.body.trim() || reply.body !== reply.body.trim()
      || new TextEncoder().encode(reply.body).length > 2000 || typeof reply.idempotency_key !== 'string'
      || !/^[\x21-\x7e]{8,200}$/.test(reply.idempotency_key)) return null;
    pendingReply = { target, body: reply.body, idempotency_key: reply.idempotency_key };
  }
  for (const item of raw.pending) {
    if (!record(item) || Object.keys(item).some((key) => !['client_message_id', 'idempotency_key', 'message',
      'expected_version', 'selected_store_id', 'interaction_mode', 'interaction_choice_required', 'target_case_id', 'selected_workflow_id', 'expected_workflow_revision'].includes(key))) return null;
    const checked = conversationMessageMutation({ client_message_id: item.client_message_id,
      idempotency_key: item.idempotency_key, message: item.message, expected_version: item.expected_version,
      ...(item.selected_store_id == null ? {} : { selected_store_id: item.selected_store_id }),
      ...(item.interaction_mode == null ? {} : { interaction_mode: item.interaction_mode }),
      ...(item.interaction_choice_required == null ? {} : { interaction_choice_required: item.interaction_choice_required }),
      ...(item.target_case_id == null ? {} : { target_case_id: item.target_case_id }),
      ...(item.selected_workflow_id == null ? {} : { selected_workflow_id: item.selected_workflow_id }),
      ...(item.expected_workflow_revision == null ? {} : { expected_workflow_revision: item.expected_workflow_revision }) });
    if (!checked) return null;
    pending.push({ ...checked.body, idempotency_key: checked.idempotencyKey });
  }
  if (new Set(pending.map((item) => item.client_message_id)).size !== pending.length
    || new Set(pending.map((item) => item.idempotency_key)).size !== pending.length) return null;
  return { body: { text: raw.text, pending, selected_store_id: raw.selected_store_id as string | null,
    interaction_mode: raw.interaction_mode as InteractionMode | null, expected_version: raw.expected_version,
    reply_target: replyTarget, pending_reply: pendingReply,
    ...(typeof raw.target_case_id === 'string' ? { target_case_id: raw.target_case_id.toLowerCase() } : {}),
    ...(workflow ? { selected_workflow_id: String(raw.selected_workflow_id).toLowerCase(), expected_workflow_revision: raw.expected_workflow_revision as number } : {}) },
    idempotencyKey: raw.idempotency_key };
}
export function readDraft(raw: unknown, conversationId: string): { content: DraftContent; version: number; expiresAt: string } | null | undefined {
  if (!record(raw)) return undefined;
  if (raw.draft === null) return null;
  const value = raw.draft;
  if (!record(value) || value.conversation_id !== conversationId || typeof value.version !== 'number'
    || value.version < 1 || typeof value.expires_at !== 'string' || !Number.isFinite(Date.parse(value.expires_at))
    || Date.parse(value.expires_at) <= Date.now()) return undefined;
  const checked = draftMutation({ text: value.text, pending: value.pending, selected_store_id: value.selected_store_id,
    interaction_mode: value.interaction_mode, expected_version: value.version, idempotency_key: 'read-draft-only',
    reply_target: value.reply_target ?? null, pending_reply: value.pending_reply ?? null,
    ...(value.target_case_id == null ? {} : { target_case_id: value.target_case_id }),
    ...(value.selected_workflow_id == null ? {} : { selected_workflow_id: value.selected_workflow_id }),
    ...(value.expected_workflow_revision == null ? {} : { expected_workflow_revision: value.expected_workflow_revision }) });
  if (!checked) return undefined;
  return { version: value.version, expiresAt: value.expires_at,
    content: { text: checked.body.text, selectedStoreId: checked.body.selected_store_id ?? '',
      interactionMode: checked.body.interaction_mode ?? '', replyTarget: checked.body.reply_target,
      ...(checked.body.target_case_id ? { targetCaseId: checked.body.target_case_id } : {}),
      ...(checked.body.selected_workflow_id ? { selectedWorkflowId: checked.body.selected_workflow_id, expectedWorkflowRevision: checked.body.expected_workflow_revision } : {}),
      pendingReply: checked.body.pending_reply, pending: checked.body.pending.map((item) => ({
        clientMessageId: item.client_message_id, idempotencyKey: item.idempotency_key, text: item.message,
        expectedVersion: item.expected_version, selectedStoreId: item.selected_store_id,
        interactionMode: item.interaction_mode, interactionChoiceRequired: item.interaction_choice_required,
        ...(item.target_case_id ? { targetCaseId: item.target_case_id } : {}),
        ...(item.selected_workflow_id ? { selectedWorkflowId: item.selected_workflow_id, expectedWorkflowRevision: item.expected_workflow_revision } : {}), state: 'unknown' })) } };
}
