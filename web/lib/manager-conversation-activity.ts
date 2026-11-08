import type { components } from './api/generated';
import type { TimelineRow } from './manager-conversation-view';
import { interactionId } from './manager-interaction';

export type ConversationActivity = components['schemas']['ConversationActivity'];
export type ConversationActivityPage = { items: ConversationActivity[]; next_cursor: string | null; as_of: string };
const KINDS = new Set(['artifact', 'question', 'feedback', 'reply']);
function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
export function readConversationActivity(raw: unknown, stores: readonly string[], now = Date.now()): ConversationActivityPage | null {
  if (!record(raw) || !Array.isArray(raw.items) || raw.items.length > 100 || typeof raw.as_of !== 'string'
    || !Number.isFinite(Date.parse(raw.as_of)) || raw.next_cursor !== null && (typeof raw.next_cursor !== 'string' || raw.next_cursor.length > 2048)) return null;
  for (const item of raw.items) {
    if (!record(item) || typeof item.activity_id !== 'string' || !/^(note|reply):[0-9a-f-]{36}$/.test(item.activity_id)
      || !interactionId(item.activity_id.split(':')[1])
      || !interactionId(item.note_id) || !interactionId(item.case_id) || !interactionId(item.store_id)
      || !stores.includes(item.store_id) || typeof item.kind !== 'string' || !KINDS.has(item.kind)
      || (item.kind === 'reply') !== item.activity_id.startsWith('reply:')
      || item.kind !== 'reply' && item.activity_id !== `note:${item.note_id}`
      || typeof item.body !== 'string' || !item.body.trim() || typeof item.created_at !== 'string'
      || !Number.isFinite(Date.parse(item.created_at)) || typeof item.expires_at !== 'string' || !Number.isFinite(Date.parse(item.expires_at))
      || typeof item.case_version !== 'number' || !Number.isInteger(item.case_version) || item.case_version < 1
      || typeof item.case_state !== 'string' || item.source_message_id !== null && !interactionId(item.source_message_id)) return null;
    if (typeof item.observed_at !== 'string' || !Number.isFinite(Date.parse(item.observed_at))) return null;
    if (item.kind === 'reply' ? typeof item.reply_idempotency_key !== 'string' || !item.reply_idempotency_key.length || item.reply_idempotency_key.length > 200
      : item.reply_idempotency_key !== null) return null;
  }
  const items = (raw.items as ConversationActivity[]).filter((item) => Date.parse(item.expires_at) > now);
  if (new Set(items.map((item) => item.activity_id)).size !== items.length) return null;
  return { items, next_cursor: raw.next_cursor as string | null, as_of: raw.as_of };
}
export function mergeConversationActivity(current: readonly ConversationActivity[], fresh: readonly ConversationActivity[]): ConversationActivity[] {
  const items = new Map<string, ConversationActivity>();
  for (const item of [...current, ...fresh]) {
    if (Date.parse(item.expires_at) <= Date.now()) continue;
    const previous = items.get(item.activity_id);
    if (!previous || item.case_version >= previous.case_version) items.set(item.activity_id, item);
  }
  return [...items.values()];
}
export function conversationWithActivity(messages: TimelineRow[], activity: readonly ConversationActivity[]): (TimelineRow & { activity?: ConversationActivity })[] {
  return [...messages, ...[...activity].sort((a, b) => a.created_at.localeCompare(b.created_at) || a.activity_id.localeCompare(b.activity_id)).map((item) => ({ key: item.activity_id, role: item.kind === 'reply' ? 'user' as const : 'assistant' as const,
    text: item.body, at: item.created_at, status: null, label: null, reviewMessageId: null, pending: null, activity: item }))]
    .sort((a, b) => (a.at ? Date.parse(a.at) : Infinity) - (b.at ? Date.parse(b.at) : Infinity));
}
