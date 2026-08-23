/**
 * 점검 세션 어휘·파싱 (PLAN_54 C5 Phase 3).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * F02 백엔드는 완비돼 있고 BFF 도 7경로를 연결해 두었는데, **그것을 쓰는 화면이 0장**이었다.
 * `/ops/checklist-status` 가 있긴 하지만 그것은 다른 서비스(`/v1/operations/daily-status`)를
 * 읽는 **읽기 전용** 보드다 — 화면에 *"예외 판정과 면제는 점주가 승인해야 반영됩니다"* 라고
 * 적어 두고도 면제할 자리가 없었다.
 *
 * 즉 세션을 만들 수도(Phase 1), 찾을 수도(Phase 2) 있게 됐지만 **손댈 자리**가 없었다.
 *
 * 🔒 **상태 어휘를 여기서 처음 만든다.** 웹에 `OperationItemStatus`·`OperationSessionState`
 *    를 번역하는 표가 하나도 없었다 — 그래서 화면에 영문 코드가 그대로 나갈 자리였다.
 *    두 표 모두 `test/harness/test_contract_enum_label_parity.py` 가 계약과 대조한다.
 */

/** `OperationItemStatus` — 항목 하나의 판정. */
export const ITEM_STATUS_LABEL: Record<string, string> = {
  done: '완료',
  // 🔒 "미완료" 가 아니다. 하지 않은 것과 **증빙이 오지 않은 것**은 다르고, 점검은 후자를
  //    센다 — 했는데 사진을 안 올린 경우가 실제로 가장 흔하다.
  missing: '증빙 없음',
  uncertain: '판정 불가',
  rejected: '반려됨',
  waived: '면제됨',
};

/** `OperationSessionState` — 세션 전체의 단계. */
export const SESSION_LIFECYCLE_LABEL: Record<string, string> = {
  scheduled: '예정',
  open: '진행 중',
  collecting: '증빙 수집 중',
  assessing: '판정 중',
  exception: '확인 필요',
  closed: '마감됨',
  cancelled: '취소됨',
};

export type OperationItem = {
  readonly itemId: string;
  readonly label: string;
  readonly status: string;
  readonly assigneeId: string | null;
};

export type OperationSession = {
  readonly sessionId: string;
  readonly storeId: string;
  readonly lifecycle: string;
  readonly businessDate: string;
  readonly version: number;
  readonly items: readonly OperationItem[];
  readonly attentionRequired: boolean;
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null;
}

export function parseSession(payload: unknown): OperationSession | null {
  const data = record(record(payload)?.data);
  if (!data) return null;
  const sessionId = text(data.sessionId);
  const storeId = text(data.storeId);
  const lifecycle = text(data.lifecycle);
  if (!sessionId || !storeId || !lifecycle) return null;

  const items: OperationItem[] = [];
  for (const raw of Array.isArray(data.items) ? data.items : []) {
    const item = record(raw);
    const itemId = item ? text(item.itemId) : null;
    if (!item || !itemId) continue;
    items.push({
      itemId,
      label: text(item.label) ?? itemId,
      status: text(item.status) ?? 'unknown',
      assigneeId: text(item.assigneeId),
    });
  }
  return {
    sessionId,
    storeId,
    lifecycle,
    businessDate: text(data.businessDate) ?? '',
    // 🔒 `version` 은 **CAS 키**다. 못 읽으면 0 으로 두어 쓰기가 거부되게 한다 — 지어낸
    //    버전으로 쓰면 남의 변경을 덮는다.
    version: typeof data.version === 'number' && Number.isFinite(data.version) ? data.version : 0,
    items,
    attentionRequired: data.attentionRequired === true,
  };
}

export function itemStatusLabel(status: string): string {
  // 🔒 모르는 상태를 "완료" 로도 "미완료" 로도 접지 않는다 — 원문을 보여 준다.
  return ITEM_STATUS_LABEL[status] ?? status;
}

export function sessionLifecycleLabel(lifecycle: string): string {
  return SESSION_LIFECYCLE_LABEL[lifecycle] ?? lifecycle;
}

/**
 * 이 항목을 **면제할 수 있는가**.
 *
 * 🔒 이미 끝난 것(`done`)과 이미 면제된 것(`waived`)에는 버튼을 주지 않는다. 백엔드가
 *    거부할 행동에 버튼을 달면 누른 사람이 100% 실패한다
 *    ([[ui-capability-vs-backend-authority]]).
 */
export function canWaive(item: OperationItem): boolean {
  return item.status !== 'done' && item.status !== 'waived';
}

/**
 * 이 세션을 **지금 손댈 수 있는가**.
 *
 * 마감·취소된 세션은 기록이다. 거기에 조작 버튼을 남기면 점주는 지난 점검을 고칠 수 있다고
 * 믿는다 — 그리고 백엔드는 거부한다.
 */
export function isSessionMutable(session: OperationSession): boolean {
  return session.lifecycle !== 'closed' && session.lifecycle !== 'cancelled';
}
