/** Fixed activity view model. No source free text or actor/trace payload reaches the screen. */
import type { components } from '@/lib/api/generated';
type ActivityDTO = components['schemas']['ManagerActivityEntryDTO'];
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const CURSOR = /^[A-Za-z0-9_-]+\.[0-9a-f]{64}$/;
export const ACTIVITY_LABELS: Record<string, Record<string, string>> = {
  audit: { recorded: '매니저 활동을 기록했어요.' },
  case_active: {
    detected: '확인할 업무가 있어요.', assessing: '업무의 근거를 확인하고 있어요.',
    planned: '업무를 준비하고 있어요.', awaiting_approval: '업무 승인을 기다리고 있어요.',
    executing: '업무를 처리하고 있어요.', monitoring: '업무를 살피고 있어요.',
    needs_takeover: '사람이 맡아야 할 업무가 있어요.',
  },
  run_finished: {
    completed: '매니저 실행이 끝났어요.', failed: '매니저 실행을 마치지 못했어요.',
    timed_out: '매니저 실행 시간이 끝났어요.', budget_exhausted: '매니저 실행 한도에 도달했어요.',
    cancelled: '매니저 실행을 중지했어요.', approval_rejected: '승인이 반려되어 실행을 멈췄어요.',
    policy_denied: '현재 권한으로 실행할 수 없어요.', model_blocked: '매니저 실행이 차단됐어요.',
    policy_drift: '권한이 바뀌어 실행을 멈췄어요.',
  },
  followup_scheduled: { active: '다음 확인을 예약했어요.' },
  approval_pending: { pending: '승인을 기다리고 있어요.' },
  owner_question: { pending: '점주님의 확인을 기다리고 있어요.' },
};
/**
 * 승인 검토함의 실제 경로입니다. `/approvals` 가 아닌 이유는 `app/notifications/approvals/page.tsx` 머리 주석에 있습니다.
 * 승인함은 쿼리나 해시로 항목을 선택하는 기능이 없어서 특정 승인 요청으로 바로 이동하지 않고 목록 화면으로 보냅니다.
 */
export const APPROVAL_QUEUE_HREF = '/notifications/approvals';
const ENTRY_KEYS = new Set(['entry_id', 'kind', 'store_id', 'occurred_at', 'label', 'status', 'scheduled_for', 'case_id', 'approval_id']);
export const ACTIVITY_DETAILS = new Set(['activity_not_configured', 'activity_unavailable', 'invalid_activity']);

export type ActivityRow = Pick<ActivityDTO, 'label' | 'kind'> & {
  key: string;
  occurredAt: string;
  scheduledFor: string | null;
  href: string | null;
};
export type ActivityViewPage = { rows: ActivityRow[]; nextCursor: string | null; asOf: string };

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
function date(value: unknown): value is string {
  return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/.test(value)
    && Number.isFinite(new Date(value).valueOf());
}
function cursor(value: unknown): value is string {
  return typeof value === 'string' && value.length <= 2048 && CURSOR.test(value);
}

export function activityListQuery(params: URLSearchParams): Record<string, string> | null {
  const allowed = new Set(['store_id', 'limit', 'cursor']);
  for (const key of params.keys()) if (!allowed.has(key) || params.getAll(key).length !== 1) return null;
  const store = params.get('store_id');
  const limit = params.get('limit') ?? '50';
  const after = params.get('cursor');
  if (!store || !UUID.test(store) || !/^[1-9]\d{0,2}$/.test(limit) || Number(limit) > 100
    || (after !== null && !cursor(after))) return null;
  return { store_id: store.toLowerCase(), limit, ...(after ? { cursor: after } : {}) };
}

export function parseActivityPage(payload: unknown, storeId: string): ActivityViewPage | null {
  if (!UUID.test(storeId) || !record(payload) || !Array.isArray(payload.items) || payload.items.length > 100
    || !date(payload.as_of) || (payload.next_cursor !== null && !cursor(payload.next_cursor))) return null;
  const rows: ActivityRow[] = [];
  const keys = new Set<string>();
  for (const item of payload.items) {
    if (!record(item) || Object.keys(item).some((key) => !ENTRY_KEYS.has(key))
      || typeof item.kind !== 'string' || !Object.hasOwn(ACTIVITY_LABELS, item.kind)
      || typeof item.status !== 'string' || ACTIVITY_LABELS[item.kind][item.status] !== item.label
      || typeof item.store_id !== 'string' || item.store_id.toLowerCase() !== storeId.toLowerCase()
      || !date(item.occurred_at) || new Date(item.occurred_at).valueOf() > new Date(payload.as_of).valueOf()
      || typeof item.entry_id !== 'string' || keys.has(item.entry_id)
      || !UUID.test(item.entry_id.split(':').at(-1) ?? '')) return null;
    const prefix = item.entry_id.split(':')[0];
    if (item.kind === 'audit' ? prefix !== 'audit_case' && prefix !== 'audit_log' : prefix !== item.kind) return null;
    if (item.case_id !== null && (typeof item.case_id !== 'string' || !UUID.test(item.case_id))) return null;
    if (['case_active', 'followup_scheduled', 'owner_question'].includes(item.kind) && item.case_id === null) return null;
    if (item.kind === 'followup_scheduled') {
      if (!date(item.scheduled_for) || new Date(item.scheduled_for) <= new Date(item.occurred_at)) return null;
    } else if (item.scheduled_for !== null) return null;
    let href: string | null = item.case_id ? `/cases/${encodeURIComponent(String(item.case_id))}` : null;
    if (item.kind === 'approval_pending') {
      if (typeof item.approval_id !== 'string' || !/^(?:proposal|approval):/.test(item.approval_id)
        || !UUID.test(item.approval_id.split(':')[1] ?? '') || item.entry_id !== `approval_pending:${item.approval_id}`) return null;
      href = APPROVAL_QUEUE_HREF;
    } else if (item.approval_id !== null) return null;
    keys.add(item.entry_id);
    rows.push({ key: item.entry_id, kind: item.kind as ActivityDTO['kind'], label: String(item.label), occurredAt: item.occurred_at,
      scheduledFor: item.scheduled_for as string | null, href });
  }
  return { rows, nextCursor: payload.next_cursor as string | null, asOf: payload.as_of };
}
