import { interactionId } from './manager-interaction';

export type ManagerReturnContext = { conversation_id: string; message_id: string; store_id: string };
export type ManagerConversationLocation = Omit<ManagerReturnContext, 'message_id'> & { message_id?: string; target_case_id?: string };
export function managerConversationLocation(raw: unknown): ManagerConversationLocation | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const value = raw as Record<string, unknown>;
  if (!interactionId(value.conversation_id) || !interactionId(value.store_id)
    || value.message_id !== undefined && !interactionId(value.message_id)
    || value.target_case_id !== undefined && !interactionId(value.target_case_id)) return null;
  return { conversation_id: value.conversation_id.toLowerCase(), store_id: value.store_id.toLowerCase(),
    ...(interactionId(value.message_id) ? { message_id: value.message_id.toLowerCase() } : {}),
    ...(interactionId(value.target_case_id) ? { target_case_id: value.target_case_id.toLowerCase() } : {}) };
}
export function managerReturnContext(raw: unknown): ManagerReturnContext | null {
  const context = managerConversationLocation(raw);
  return context?.message_id ? { ...context, message_id: context.message_id } : null;
}
export function managerReturnHref(context: ManagerConversationLocation | null): string {
  if (!context) return '/manager';
  const query = new URLSearchParams({ conversation_id: context.conversation_id, store_id: context.store_id });
  if (context.message_id) query.set('message_id', context.message_id);
  if (context.target_case_id) query.set('target_case_id', context.target_case_id);
  return `/manager?${query}`;
}

export function readConversationTask(raw: unknown, caseId: string, conversationId: string,
  storeIds: readonly string[]): { title: string; storeId: string } | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const detail = raw as Record<string, unknown>;
  if (typeof detail.case !== 'object' || detail.case === null) return null;
  const task = detail.case as Record<string, unknown>;
  const context = managerReturnContext(detail.conversation_context);
  return task.case_id === caseId && task.kind === 'task' && typeof task.title === 'string'
    && task.title.trim() && context?.conversation_id === conversationId
    && context.store_id === task.store_id && storeIds.includes(context.store_id)
    ? { title: task.title, storeId: context.store_id } : null;
}
