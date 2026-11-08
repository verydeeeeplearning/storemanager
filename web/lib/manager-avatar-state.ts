import type { ManagerCaseDetail } from './manager-types';
import { workStatus } from './manager-work-state';

export type AvatarState = 'idle' | 'acknowledge' | 'working' | 'attention' | 'completed' | 'interrupted';
export type ConversationMotion = 'rest' | 'sending' | 'waiting' | 'reply';
export type AvatarMessage = { message_id: string; role: string; agent_running?: boolean; processing?: { status: string; result_message_id?: string | null } | null };
export type AvatarReading = { messages: readonly AvatarMessage[]; pending: readonly { state: string; clientMessageId?: string }[];
  questions: number; observedAt: number; now: number; unavailable?: boolean; detail?: ManagerCaseDetail | null;
  questionIds?: readonly string[]; questionsObservedAt?: number;
  questionEvents?: readonly {id:string;observedAt:number;expiresAt?:number}[];
  detailObservedAt?: number;
  accepted?: { commandReceiptId: string } };
export const avatarReadingFresh=(at:number,now:number)=>Number.isFinite(at)&&at>0&&now>=at&&now-at<30_000;
const currentQuestionIds=(input:AvatarReading)=>input.questionEvents?.filter(q=>avatarReadingFresh(q.observedAt,input.now)&&(q.expiresAt===undefined||q.expiresAt>input.now)).map(q=>q.id);
const hasQuestions=(input:AvatarReading)=>input.questionEvents?Boolean(currentQuestionIds(input)?.length):input.questions>0&&avatarReadingFresh(input.questionsObservedAt??input.observedAt,input.now);

export function conversationMotion(input: AvatarReading): { motion: ConversationMotion; event: string } {
  const rest = { motion: 'rest' as const, event: '' };
  if (input.pending.some(item => item.state === 'unknown')) return rest;
  const sending = input.pending.find(item => item.state === 'sending');
  if (sending) return { motion: 'sending', event: sending.clientMessageId ?? 'sending' };
  if (input.pending.length || input.unavailable || !avatarReadingFresh(input.observedAt,input.now) || hasQuestions(input)) return rest;
  const latest = input.messages.filter(item => item.role === 'user').at(-1);
  if (!latest || latest.processing?.status === 'failed') return rest;
  if (input.messages.some(item => item.agent_running === true) || ['pending','processing'].includes(latest.processing?.status ?? ''))
    return { motion: 'waiting', event: latest.message_id };
  const answer = input.messages.find(item => item.role === 'assistant' && item.message_id === latest.processing?.result_message_id);
  return latest.processing?.status === 'completed' && answer ? { motion: 'reply', event: answer.message_id } : rest;
}
export function avatarState(input: AvatarReading): { state: AvatarState; label: string; event: string } {
  const state = (value: AvatarState, label: string, event = '') => ({ state: value, label, event });
  if (input.unavailable) return state('idle', '최신 상태를 확인하지 못했어요');
  const messagesFresh = avatarReadingFresh(input.observedAt,input.now);
  const detailAt = input.detailObservedAt ?? input.observedAt;
  const detail = avatarReadingFresh(detailAt,input.now) ? input.detail : undefined;
  if (!input.observedAt && !detail) return state('idle', '대화를 불러오고 있어요');
  if (!messagesFresh && !detail && !hasQuestions(input)) return state('idle', '최근 조회한 상태 · 새로 확인해 주세요');
  if (input.pending.some(item => item.state === 'unknown')) return state('idle', '메시지 접수 여부를 확인해 주세요');
  if (input.pending.some(item => item.state === 'sending')) return state('idle', '메시지를 보내고 있어요');
  if (hasQuestions(input)) return state('attention', '답변이 필요한 일이 있어요', `questions:${input.questionEvents?currentQuestionIds(input)!.sort().join(','):input.questionIds?[...input.questionIds].sort().join(','):input.questions}`);
  const latest = messagesFresh ? input.messages.filter(item => item.role === 'user').at(-1) : undefined;
  if (latest?.processing?.status === 'failed') return state('interrupted', '메시지를 처리하지 못했어요', latest.message_id);
  if (messagesFresh && input.messages.some(item => item.agent_running === true)) return state('working', '답변을 준비하고 있어요', latest?.message_id);
  if (latest?.processing?.status === 'processing') return state('acknowledge', '답변을 기다리고 있어요', latest.message_id);
  if (latest?.processing?.status === 'pending') return state('acknowledge', '메시지를 받았어요', latest.message_id);
  if (detail) {
    const event = `${detail.case.case_id}:${detail.case.version}`;
    if (['failed', 'cancelled'].includes(detail.state) || ['failed_takeover', 'cancel_confirmed', 'expired_unexecuted'].includes(detail.execution_status))
      return state('interrupted', detail.state === 'cancelled' ? '선택한 업무가 취소됐어요' : '선택한 업무의 중단 사유를 확인해 주세요', event);
    const fresh = detail.case.freshness;
    if (fresh && !fresh.is_stale && Date.parse(fresh.stale_after) > input.now && fresh.source_mode !== 'FIXTURE'
      && detail.completion_status === 'satisfied' && detail.execution_status === 'business_completed'
      && detail.status_basis === 'COMPLETION_PREDICATE'
      && detail.forbidden_claims.every(claim => claim === 'provider_delivery_without_normalized_receipt' || claim === 'business_completion_without_completion_predicate'))
      return state('completed', `완료 확인 · ${detail.case.title}`, event);
    return state('idle', detail.state === 'resolved' ? '완료 근거를 다시 확인해 주세요' : `업무 상태 · ${workStatus(detail).state}`, event);
  }
  if (input.accepted) return state('acknowledge', '업무를 접수했어요', input.accepted.commandReceiptId);
  return state('idle', '현재 대화 · 맡긴 일을 함께 이어가요', latest?.message_id);
}
