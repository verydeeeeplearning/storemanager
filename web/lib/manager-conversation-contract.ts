/** PLAN68 U01: pure wire-to-UI contract; no API registration or feature activation. */

export type MessageProcessingStatus = 'pending' | 'processing' | 'completed' | 'failed';

export type ManagerMessageReceipt = {
  message_id: string;
  client_message_id: string;
  conversation_id: string;
  sequence: number;
  conversation_version: number;
  accepted_at: string;
  processing: {
    status: MessageProcessingStatus;
    result_message_id: string | null;
    error_code: string | null;
  };
};

export type ManagerMessageProjection =
  | { state: 'not_received'; label: string; receipt: null }
  | { state: MessageProcessingStatus; label: string; receipt: ManagerMessageReceipt };

/** Future projection only: confirming an intent requires a separate command receipt. */
export type ManagerIntentWorkWire =
  | { intent_state: 'draft'; intent_id: string; draft_version: number }
  | {
    intent_state: 'accepted';
    intent_id: string;
    draft_version: number;
    command_receipt_id: string;
    accepted_at: string;
    case_ids: string[];
    responsibility_ids: string[];
  };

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

/** Future projection only: an unregistered candidate is not a scheduled promise. */
export type ManagerNextCheckWire =
  | { registration_state: 'unregistered' | 'failed'; commitment_id?: string | null; due_at?: string | null }
  | { registration_state: 'registered'; commitment_id: string; due_at: string };

export type ManagerNextCheckProjection =
  | { state: 'candidate' | 'registration_failed' | 'unavailable'; label: string }
  | { state: 'scheduled'; label: string; commitmentId: string; dueAt: string };

/** Future projection only: the server, not this module, verifies completion. */
export type ManagerCompletionWire = {
  completion_state: 'unverified' | 'verified';
  evidence_refs: string[];
};

export type ManagerCompletionProjection =
  | { state: 'unverified'; label: string }
  | { state: 'verified'; label: string; evidenceRefs: string[] };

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

function nullableText(value: unknown): value is string | null {
  return value === null || nonempty(value);
}

function textList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(nonempty);
}

function messageStatus(value: unknown): value is MessageProcessingStatus {
  return value === 'pending' || value === 'processing' || value === 'completed' || value === 'failed';
}

export const MESSAGE_PROCESSING_LABELS: Record<MessageProcessingStatus, string> = {
  pending: '메시지가 접수됐어요.',
  processing: '메시지를 확인하고 있어요.',
  completed: '메시지 처리가 끝났어요.',
  failed: '메시지를 처리하지 못했어요.',
};

export function projectManagerMessageReceipt(payload: unknown): ManagerMessageProjection {
  const missing: ManagerMessageProjection = {
    state: 'not_received', label: '서버 접수를 확인하지 못했어요.', receipt: null,
  };
  if (!record(payload)
    || !nonempty(payload.message_id)
    || !nonempty(payload.client_message_id)
    || !nonempty(payload.conversation_id)
    || !positiveInteger(payload.sequence)
    || !positiveInteger(payload.conversation_version)
    || !timestamp(payload.accepted_at)
    || !record(payload.processing)) return missing;

  const processing = payload.processing;
  if (!messageStatus(processing.status)
    || !nullableText(processing.result_message_id)
    || !nullableText(processing.error_code)) return missing;

  // Completed here means message processing only. Work acceptance has a separate receipt.
  return {
    state: processing.status,
    label: MESSAGE_PROCESSING_LABELS[processing.status],
    receipt: {
      message_id: payload.message_id,
      client_message_id: payload.client_message_id,
      conversation_id: payload.conversation_id,
      sequence: payload.sequence,
      conversation_version: payload.conversation_version,
      accepted_at: payload.accepted_at,
      processing: {
        status: processing.status,
        result_message_id: processing.result_message_id,
        error_code: processing.error_code,
      },
    },
  };
}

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

export function projectManagerNextCheck(payload: unknown): ManagerNextCheckProjection {
  if (record(payload)) {
    if (payload.registration_state === 'unregistered') {
      return { state: 'candidate', label: '다음 확인 후보예요. 아직 등록되지 않았어요.' };
    }
    if (payload.registration_state === 'failed') {
      return { state: 'registration_failed', label: '다음 확인을 등록하지 못했어요.' };
    }
    if (payload.registration_state === 'registered'
      && nonempty(payload.commitment_id) && timestamp(payload.due_at)) {
      return {
        state: 'scheduled', label: '다시 확인할 일정이 등록됐어요.',
        commitmentId: payload.commitment_id, dueAt: payload.due_at,
      };
    }
  }
  return { state: 'unavailable', label: '다음 확인 등록을 확인하지 못했어요.' };
}

export function projectManagerCompletion(payload: unknown): ManagerCompletionProjection {
  if (record(payload) && payload.completion_state === 'verified'
    && textList(payload.evidence_refs) && payload.evidence_refs.length > 0) {
    return {
      state: 'verified', label: '업무 완료가 확인됐어요.', evidenceRefs: [...payload.evidence_refs],
    };
  }
  return { state: 'unverified', label: '업무 완료를 확인하지 못했어요.' };
}
