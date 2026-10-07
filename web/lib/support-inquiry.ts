/**
 * `G3` 고객지원·문의 — 순수 판정 (`SPEC_화면_배선` §3 G그룹 · `PLAN_37` §2).
 *
 * ## 🔴 이 화면이 왜 중요한가
 *
 * `CONFLICT_HOLD`·지도 매칭 실패·기능 잠금에 걸린 사용자의 **유일한 출구**다. 이것이
 * 없으면 막힌 사용자는 앱 안에서 할 수 있는 일이 없고, 그 상태를 우리는 알 수도 없다.
 *
 * ## 🔒 문의는 역할을 따라 올라간다 — 화면이 수신자를 고르지 않는다
 *
 * 백엔드 `inquiry_target_for` 가 `staff→store_manager`, `store_manager→hq_admin`,
 * `owner→hq_admin` 으로 **서버에서** 정한다. 화면이 수신자 선택 UI 를 만들면 서버가
 * 무시하는 값을 사용자에게 고르게 하는 셈이다 — 고른 적 없는 곳으로 갔다고 느끼게 된다.
 * 대신 **어디로 가는지 알려만 준다.**
 *
 * ## 🔒 목록은 "내가 보낸 것 + 내 역할 앞으로 온 것" 이다
 *
 * `list_inquiries` 가 `actor_id=나 OR to_role=내 역할` 로 준다. 즉 점주 화면에는 직원이
 * 올린 문의도 섞여 들어온다 — 그래서 각 행이 **내가 보낸 것인지 받은 것인지**를 말해야
 * 한다. 안 그러면 점주가 자기가 쓴 적 없는 문의를 보고 혼란스러워한다.
 */

import { ROLE_LABEL } from './role-label';
import { isUuid } from '@/lib/bff-input';

/** 백엔드 `inquiry_target_for` 와 **같은 표**다. 어긋나면 안내가 거짓말이 된다. */
const INQUIRY_TARGET: Readonly<Record<string, string>> = {
  staff: 'store_manager',
  store_manager: 'hq_admin',
  owner: 'hq_admin',
  hq_admin: 'platform',
};

/**
 * 🔴 **여기에 표가 한 벌 더 있었다** (리뷰 F-04). `owner: '점주'` ·
 *    `hq_admin: '본사 · 고객지원'` 이라 셸 배지·명부와 다른 이름을 썼다 —
 *    같은 사람이 화면을 옮길 때마다 다르게 불렸다.
 * 🔒 이제 단일 출처를 그대로 쓴다. 이 화면만의 맥락(*고객지원*)은 역할 **이름**이
 *    아니라 화면 문구가 말할 일이다.
 */
export function roleLabel(role: string): string {
  if (role === 'platform') return '플랫폼 지원 (담당자 미연결)';
  return ROLE_LABEL[role] ?? role;
}

/**
 * 이 역할의 문의가 **어디로 가는지**.
 *
 * 🔒 모르는 역할은 `null` 이다 — 지어내면 "본사로 갑니다" 라고 말해 놓고 서버는 다른 곳에
 *    보내는 상태가 만들어진다. 모를 때는 목적지를 말하지 않는 편이 정확하다.
 */
export function inquiryDestination(role: string): string | null {
  const target = INQUIRY_TARGET[role];
  return target ? roleLabel(target) : null;
}

export const SUBJECT_MAX = 120;
export const MESSAGE_MAX = 2000;
const SUPPORT_CASE_NUMBER = /^SUP-[A-Z0-9]{12}$/i;

/** UUID is retained for legacy links; new support links expose the incident number. */
export function supportCaseId(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  const candidate = value.trim();
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(candidate)
    ? candidate
    : SUPPORT_CASE_NUMBER.test(candidate)
      ? candidate.toUpperCase()
      : null;
}

export type InquiryDraft = {
  readonly subject: string;
  readonly message: string;
};

/**
 * 제출 가능한가 — 아니면 **무엇 때문인지**.
 *
 * 🔒 백엔드는 `subject.strip()`·`message.strip()` 이 비면 422 다. 공백만 넣은 사용자가
 *    서버까지 갔다가 "요청 형식이 올바르지 않습니다" 를 받으면 무엇을 고쳐야 할지 모른다.
 */
export function inquiryDraftIssues(draft: InquiryDraft): readonly string[] {
  const issues: string[] = [];
  if (!draft.subject.trim()) issues.push('제목을 입력해 주세요.');
  else if (draft.subject.trim().length > SUBJECT_MAX)
    issues.push(`제목은 ${SUBJECT_MAX}자까지 쓸 수 있습니다.`);
  if (!draft.message.trim()) issues.push('문의 내용을 입력해 주세요.');
  else if (draft.message.trim().length > MESSAGE_MAX)
    issues.push(`문의 내용은 ${MESSAGE_MAX}자까지 쓸 수 있습니다.`);
  return issues;
}

export type InquiryThread = {
  readonly id: string;
  readonly caseNumber: string | null;
  readonly subject: string;
  /** 내가 보낸 것인가. 🔒 목록에 남의 문의도 섞여 오므로 이 구분이 필요하다. */
  readonly mine: boolean;
  readonly fromRole: string;
  readonly toRole: string;
  readonly status: string;
  readonly version: number | null;
  readonly assignedActorId: string | null;
  readonly createdAt: string | null;
};

export type InquiryMessage = {
  readonly id: string;
  readonly actorId: string;
  readonly actorRole: string;
  readonly body: string;
  readonly createdAt: string | null;
};

export type InquiryDetail = {
  readonly thread: InquiryThread;
  readonly messages: readonly InquiryMessage[];
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value : null;
}

/**
 * 목록 응답 → 스레드.
 *
 * 🔒 **모르는 모양은 `null`** 이다(빈 배열이 아니다). 빈 배열로 접으면 파싱 실패가
 *    "문의가 없습니다" 로 보이고, 사용자는 자기가 보낸 문의가 사라졌다고 생각한다.
 */
export function parseInquiryList(payload: unknown, actorId: string | null): InquiryThread[] | null {
  const envelope = record(payload);
  if (!envelope || !Array.isArray(envelope.items)) return null;
  const threads: InquiryThread[] = [];
  for (const raw of envelope.items) {
    const item = record(raw);
    if (!item) continue;
    const id = text(item.id);
    const subject = text(item.subject);
    if (!id || !subject) continue;
    threads.push({
      id,
      caseNumber: text(item.case_number),
      subject,
      // 🔒 `actorId` 를 모르면 `false` 다 — "내 것" 이라고 잘못 말하는 쪽이 더 나쁘다.
      mine: Boolean(actorId) && text(item.actor_id) === actorId,
      fromRole: text(item.from_role) ?? '',
      toRole: text(item.to_role) ?? '',
      status: text(item.status) ?? 'received',
      version: typeof item.version === 'number' ? item.version : null,
      assignedActorId: text(item.assigned_actor_id),
      createdAt: text(item.created_at),
    });
  }
  return threads;
}

/** Detail parser keeps malformed history visible as a load failure. */
export function parseInquiryDetail(payload: unknown, actorId: string | null): InquiryDetail | null {
  const envelope = record(payload);
  const item = record(envelope?.item);
  if (!item) return null;
  const list = parseInquiryList({ items: [item] }, actorId);
  if (!list || list.length !== 1 || !Array.isArray(item.messages)) return null;
  const messages: InquiryMessage[] = [];
  for (const raw of item.messages) {
    const message = record(raw);
    const id = text(message?.id);
    const actorIdValue = text(message?.actor_id);
    const body = text(message?.body);
    if (!id || !actorIdValue || !body) return null;
    messages.push({
      id,
      actorId: actorIdValue,
      actorRole: text(message?.actor_role) ?? '',
      body,
      createdAt: text(message?.created_at),
    });
  }
  return { thread: list[0], messages };
}

type InquiryReceipt = { readonly id: string; readonly caseNumber: string; readonly toRole: string };

export type InquiryOutcome =
  | ({ readonly kind: 'sent' } & InquiryReceipt)
  | ({ readonly kind: 'unassigned' } & InquiryReceipt)
  | { readonly kind: 'unconfirmed' }
  | { readonly kind: 'storage_unavailable' }
  | { readonly kind: 'invalid'; readonly detail: string }
  | { readonly kind: 'denied' }
  | { readonly kind: 'signed_out' }
  | { readonly kind: 'gated'; readonly detail: string }
  | { readonly kind: 'failed' };

/**
 * 제출 응답 → 결과.
 *
 * 🔒 **영구 차단과 일시 장애를 가른다**(`SPEC` §5.6). 특히 `403` 은 재시도로 낫지 않는다 —
 *    이 화면은 막힌 사용자의 출구인데 그 출구에서 "잠시 후 다시" 를 말하면 갈 곳이 없다.
 */
export function inquiryOutcome(status: number, payload: unknown): InquiryOutcome {
  const body = record(payload);
  if (status === 201 || status === 200) {
    const item = record(body?.item);
    const caseNumber = text(item?.case_number);
    const toRole = text(item?.to_role);
    if (!item || !isUuid(item.id) || !caseNumber || !SUPPORT_CASE_NUMBER.test(caseNumber)
      || !toRole || !['store_manager', 'hq_admin', 'platform'].includes(toRole)) return { kind: 'unconfirmed' };
    return { kind: toRole === 'platform' ? 'unassigned' : 'sent', id: item.id, caseNumber, toRole };
  }
  if (status === 401) return { kind: 'signed_out' };
  if (status === 403) return { kind: 'denied' };
  if (status === 422) {
    return { kind: 'invalid', detail: text(body?.detail) ?? '입력한 내용을 다시 확인해 주세요.' };
  }
  // 🔒 503 + `featureFlag` 는 **영구 차단**이지 장애가 아니다.
  if (status === 503 && text(body?.featureFlag)) {
    return { kind: 'gated', detail: '문의 기능이 아직 열리지 않았습니다.' };
  }
  return { kind: 'failed' };
}

/** 결과별 문구. 🔒 `retryable` 과 본문이 서로 반대를 가리키지 않게 한 곳에서 만든다. */
export function inquiryOutcomeCopy(outcome: InquiryOutcome): {
  readonly tone: 'good' | 'warn' | 'risk';
  readonly text: string;
  readonly retryable: boolean;
} {
  switch (outcome.kind) {
    case 'sent':
      return { tone: 'good', text: `${outcome.caseNumber} 문의를 접수했습니다. 문의 내역에서 접수 기록과 처리 상태를 확인할 수 있습니다.`, retryable: false };
    case 'unassigned':
      return {
        tone: 'warn',
        text: `${outcome.caseNumber} 문의는 저장됐지만 플랫폼 지원 담당자가 아직 연결되지 않아 답변 일정은 확정되지 않았습니다.`,
        retryable: false,
      };
    case 'unconfirmed':
      return { tone: 'warn', text: '접수 결과를 확인하지 못했습니다. 원래 문의의 접수 결과를 다시 확인해 주세요.', retryable: true };
    case 'storage_unavailable':
      return { tone: 'risk', text: '임시 문의 기록을 보관하거나 읽을 수 없어 새 요청을 보내지 않았습니다. 브라우저 저장공간과 문의 내역을 확인해 주세요.', retryable: false };
    case 'invalid':
      return { tone: 'warn', text: outcome.detail, retryable: false };
    case 'denied':
      return {
        tone: 'risk',
        text: '이 매장에 문의를 보낼 권한이 없습니다. 선택한 매장을 확인해 주세요.',
        retryable: false,
      };
    case 'signed_out':
      return { tone: 'risk', text: '로그인이 풀렸습니다. 다시 로그인한 뒤 보내 주세요.', retryable: false };
    case 'gated':
      return { tone: 'warn', text: outcome.detail, retryable: false };
    default:
      return { tone: 'warn', text: '문의를 보내지 못했습니다. 잠시 후 다시 시도해 주세요.', retryable: true };
  }
}
