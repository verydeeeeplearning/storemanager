/**
 * 근무표 **확정 승인 요청**의 순수 판정 (PLAN_54 C6 Phase 5 · `F03`).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * `POST /v1/schedules/drafts/{draft_id}/approval-request` 는 초안을 승인 검토함으로
 * 올리는 **유일한** 문이다. 웹 소비자가 0건이라 만든 초안이 어디로도 가지 못했다 —
 * 확정 보드는 *"확정 가능"* 이라고 그려 놓고 그 다음 걸음이 없었다.
 *
 * ## 🔒 이 요청은 확정이 아니다
 *
 * 요청은 **승인 대기열에 올리는 것**이고, 실제 확정·공유는 사람이 검토함에서 결정한 뒤
 * Outbox 가 집행한다. 화면이 *"확정했습니다"* 라고 쓰면 그 순간부터 점주는 직원에게
 * 근무표가 나갔다고 믿는다.
 */

import { linkageReasonInKorean } from '@/lib/schedule-linkage-reason';

export type RuntimeLinkageStatus =
  | 'unavailable'
  | 'blocked'
  | 'queued'
  | 'awaiting_approval'
  | 'approved'
  | 'executing'
  | 'completed'
  | 'cancelled'
  | 'failed'
  | 'stale';

/**
 * 상류 `ScheduleApprovalPreparationDTO.runtime_linkage_status` 어휘.
 *
 * 🔴 이 값을 번역하지 않으면 점주가 `awaiting_approval` 같은 영문 은어를 본다 —
 *    C6 Phase 1 이 근무표 위반 코드에서 고친 것과 같은 병이다.
 */
export const RUNTIME_LINKAGE_LABEL: Record<RuntimeLinkageStatus, string> = {
  unavailable: '실행 연결 없음',
  blocked: '실행이 막혀 있음',
  queued: '대기열에 올랐음',
  awaiting_approval: '승인 기다리는 중',
  approved: '승인됨',
  executing: '집행 중',
  completed: '집행 끝남',
  cancelled: '취소됨',
  failed: '집행 실패',
  stale: '내용이 바뀌어 무효',
};

const LINKAGE = new Set<string>(Object.keys(RUNTIME_LINKAGE_LABEL));
const HASH = /^[0-9a-f]{64}$/;

/**
 * 상류 사유를 괄호에 담아 덧붙인다 — **한글로 옮겨진 것만.**
 *
 * 🔴 종전에는 `linkageReason` 을 **그대로** 끼워 넣었고, 그래서 점주 화면에
 *    *"(frozen LangGraph run is queued; approval and outbox do not exist yet)"* 가 떴다
 *    (2026-08-27 실측). 상태 라벨은 번역해 놓고 그 옆의 사유는 원문이었다.
 *
 * 🔒 모르는 사유면 **아무 말도 하지 않는다.** 감싸는 한글 문장이 이미 무엇을 하면 되는지
 *    말하고 있으므로, 영문을 보여주느니 한 겹 덜 말하는 편이 낫다.
 */
function koreanReason(raw: string): string {
  const korean = linkageReasonInKorean(raw);
  return korean ? ` (${korean})` : '';
}

export type ApprovalPreparation = {
  readonly id: string;
  readonly draftId: string;
  readonly draftVersion: number;
  readonly linkageStatus: RuntimeLinkageStatus;
  readonly linkageReason: string;
  /** 상류가 "이 준비가 쓸 만한가" 를 직접 말한다 — 화면이 다시 판단하지 않는다. */
  readonly usable: boolean;
  readonly approvalRequestId: string | null;
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value ? value : null;
}

/**
 * 응답 → 준비 상태.
 *
 * 🔒 **모르는 모양은 `null`** 이다. 여기서 기본값으로 접으면 화면이 "요청됐다" 를
 *    근거 없이 말하게 된다 — 승인 경계에서 가장 비싼 거짓말이다.
 */
export function parseApprovalPreparation(payload: unknown): ApprovalPreparation | null {
  const data = record(payload);
  if (!data) return null;
  const id = text(data.id);
  const draftId = text(data.draft_id);
  const linkage = text(data.runtime_linkage_status);
  const hash = text(data.aggregate_payload_hash);
  if (!id || !draftId || !linkage || !LINKAGE.has(linkage)) return null;
  // 🔒 해시가 계약 모양이 아니면 그 준비는 승인 화면에서 누를 수 없다(결정 POST 가
  //    64-hex 를 요구한다). 그런 것을 "요청 완료" 로 그리면 점주는 검토함에서 아무것도
  //    할 수 없는 항목 앞에 서게 된다.
  if (!hash || !HASH.test(hash)) return null;
  if (typeof data.usable !== 'boolean') return null;
  if (typeof data.draft_version !== 'number' || !Number.isInteger(data.draft_version)) return null;
  return {
    id,
    draftId,
    draftVersion: data.draft_version,
    linkageStatus: linkage as RuntimeLinkageStatus,
    linkageReason: text(data.runtime_linkage_reason) ?? '',
    usable: data.usable,
    approvalRequestId: text(data.approval_request_id),
  };
}

export type ApprovalRequestBody = {
  readonly execute_before: string;
  readonly idempotency_key: string;
};

/**
 * 언제까지 집행할 수 있는가.
 *
 * 🔒 값을 사용자에게 묻지 않는다. 이 마감은 **집행 창**이지 근무표의 성질이 아니라,
 *    점주에게 물으면 무엇을 고르는지 모른 채 고르게 된다. 근무 주간이 시작하기 전까지가
 *    자연스러운 기한이므로 요청 시점 기준 7일로 둔다.
 * ⚠️ 오프셋을 **명시**한다 — 없으면 상류가 422 로 거절한다.
 */
export function executeBefore(now: Date, days = 7): string {
  return new Date(now.getTime() + days * 86_400_000).toISOString();
}

export function approvalRequestBody(input: {
  now: Date;
  idempotencyKey: string;
}): ApprovalRequestBody {
  return {
    execute_before: executeBefore(input.now),
    idempotency_key: input.idempotencyKey,
  };
}

export type ApprovalRequestOutcome =
  /** 검토함에 **실제로** 떠 있다 — 승인 행이 만들어졌다. */
  | { kind: 'awaiting'; message: string }
  /** 처리 대기열에만 올랐다 — 승인 행은 **아직 없다.** */
  | { kind: 'queued'; message: string }
  | { kind: 'blocked'; message: string }
  | { kind: 'stale'; message: string }
  | { kind: 'denied'; message: string }
  | { kind: 'failed'; message: string };

/**
 * 응답을 점주가 할 행동으로 번역한다.
 *
 * 🔴 **200 이라고 "승인 검토함에 올라갔다" 가 아니다.** 상류는 준비를 만들되 실행 연결이
 *    막히면 `runtime_linkage_status: 'blocked'` 로 돌려준다(카카오 커넥터 미결선 등).
 *    그때 "요청했습니다" 라고 쓰면 점주는 검토함에서 아무것도 못 찾고 기다린다.
 */
export function approvalRequestOutcome(
  status: number,
  preparation: ApprovalPreparation | null,
): ApprovalRequestOutcome {
  if (status === 409) {
    return {
      kind: 'stale',
      message: '그 사이 초안이 바뀌었습니다. 새로 고친 뒤 다시 요청해 주세요.',
    };
  }
  if (status === 403) {
    return { kind: 'denied', message: '근무표 확정을 요청할 권한이 없습니다.' };
  }
  if (status < 200 || status >= 300 || preparation === null) {
    return { kind: 'failed', message: '확정 요청을 보내지 못했습니다. 잠시 뒤 다시 시도해 주세요.' };
  }
  // 🔒 `unavailable` 도 **영구 차단**이다 — 이 배포에 그 capability 의 런타임 아티팩트가
  //    없다는 뜻이라 기다린다고 열리지 않는다. `queued` 로 접으면 "잠시 뒤 확인하세요" 가
  //    나가는데, 그 잠시 뒤는 오지 않는다.
  if (
    !preparation.usable
    || preparation.linkageStatus === 'blocked'
    || preparation.linkageStatus === 'unavailable'
  ) {
    return {
      kind: 'blocked',
      message:
        `요청은 만들어졌지만 집행 연결이 열리지 않았습니다 — `
        + `${RUNTIME_LINKAGE_LABEL[preparation.linkageStatus]}`
        + `${koreanReason(preparation.linkageReason)}. `
        + `승인 검토함에 나타나지 않을 수 있습니다.`,
    };
  }
  // 🔴 **`queued` 를 "검토함에 올라갔다" 로 쓰면 안 된다** (2026-08-23 정정). 상류의
  //    그 상태 문구가 직접 말한다: *"frozen LangGraph run is queued; **approval and
  //    outbox do not exist yet**"*. 즉 run 큐에는 올랐지만 **승인 행은 아직 없고**,
  //    검토함을 열면 아무것도 없다. 처음 이 화면을 쓸 때 이것을 성공으로 적었는데,
  //    그러면 점주가 빈 검토함 앞에서 기다린다.
  if (preparation.linkageStatus === 'awaiting_approval') {
    return {
      kind: 'awaiting',
      message:
        '확정 요청이 승인 검토함에 올라갔습니다. 확정과 직원 공유는 거기서 승인해야 일어납니다.',
    };
  }
  // 🔒 **"처리된 뒤에 나타납니다" 라고 쓰지 않는다.** 그 문장은 처리가 언젠가 일어난다는
  //    약속인데, F03 의 자동 처리 경로는 지금 끊겨 있다(`peo01` 은 구동되지 않는다 —
  //    `test/harness/test_prepared_decision_consumer.py` 가 그 사실을 들고 있다).
  //    끊긴 채로 두 시간을 기다리게 하느니, 무엇을 보고 판단하면 되는지 말하는 편이 낫다.
  //    배선이 열리면 이 문장은 그대로도 참이다 — 확인하라는 말은 어느 쪽에서도 옳다.
  return {
    kind: 'queued',
    message:
      `확정 요청을 접수했습니다 — ${RUNTIME_LINKAGE_LABEL[preparation.linkageStatus]}`
      + `${koreanReason(preparation.linkageReason)}. `
      + `아직 승인 검토함에는 올라가지 않았습니다. 잠시 뒤 검토함을 확인하고, `
      + `계속 보이지 않으면 자동 처리가 아직 열리지 않은 것입니다.`,
  };
}
