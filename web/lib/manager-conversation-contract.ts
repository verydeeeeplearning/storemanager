/** PLAN68 U01: pure wire-to-UI contract; no API registration or feature activation. */

export type MessageProcessingStatus = 'pending' | 'processing' | 'completed' | 'failed';

/** Confirming an intent requires a separate command receipt. */
export type ManagerIntentWorkProjection =
  | { state: 'unavailable'; label: string }
  | { state: 'draft'; label: string; intentId: string; draftVersion: number }
  | {
    state: 'accepted';
    label: string;
    intentId: string;
    draftVersion: number;
    commandReceiptId: string;
    acceptedAt: string;
    caseIds: string[];
    responsibilityIds: string[];
  };

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function nonempty(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0;
}

function timestamp(value: unknown): value is string {
  return typeof value === 'string'
    && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value)
    && Number.isFinite(Date.parse(value));
}

function positiveInteger(value: unknown): value is number {
  return Number.isSafeInteger(value) && Number(value) > 0;
}

function textList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(nonempty);
}

export const MESSAGE_PROCESSING_LABELS: Record<MessageProcessingStatus, string> = {
  pending: '메시지가 접수됐어요.',
  processing: '메시지를 확인하고 있어요.',
  completed: '메시지 처리가 끝났어요.',
  failed: '메시지를 처리하지 못했어요.',
};

export function projectManagerIntentWork(payload: unknown): ManagerIntentWorkProjection {
  if (record(payload) && nonempty(payload.intent_id) && positiveInteger(payload.draft_version)) {
    if (payload.intent_state === 'draft') {
      return {
        state: 'draft', label: '맡길 내용을 확인해 주세요.',
        intentId: payload.intent_id, draftVersion: payload.draft_version,
      };
    }
    if (payload.intent_state === 'accepted'
      && nonempty(payload.command_receipt_id)
      && timestamp(payload.accepted_at)
      && textList(payload.case_ids)
      && textList(payload.responsibility_ids)
      && payload.case_ids.length + payload.responsibility_ids.length > 0) {
      return {
        state: 'accepted', label: '업무가 접수됐어요.',
        intentId: payload.intent_id, draftVersion: payload.draft_version,
        commandReceiptId: payload.command_receipt_id, acceptedAt: payload.accepted_at,
        caseIds: [...payload.case_ids], responsibilityIds: [...payload.responsibility_ids],
      };
    }
  }
  return { state: 'unavailable', label: '업무 접수를 확인하지 못했어요.' };
}
