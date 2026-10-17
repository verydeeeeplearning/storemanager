import { parseManagerContactReview, type ManagerContactReview } from './manager-contact-review';

/**
 * 승인 검토함의 판정 규칙 (PLAN_49 M4 잔여 — 새 셸 승인 표면).
 *
 * 구 셸 `/approvals`(`SurfaceClient`)의 승인 로직을 새 셸로 옮기며 **한 가지를 고쳤다**:
 * 결정이 불가능한 항목에 결정 버튼을 주지 않는다.
 *
 * 🔒 **무엇이 있었나** — `pending_writes.preview_hash` 는 `NULL` 허용인데
 *    (`0015_phase2_platform.sql:321`) 제안 목록 질의는 NULL 을 걸러내지 않는다. 런타임
 *    승인 쪽만 `preview_ref IS NOT NULL` 등 다섯 조건을 건다
 *    (`product_approvals.py` `list_pending`). 그래서 해시 없는 제안이 검토함에 뜨는데
 *    결정 POST 는 `^[0-9a-f]{64}$` 를 요구하므로 **누르면 반드시 422** 다. 게다가 그
 *    422 문구가 "제안 결정 요청 형식이 올바르지 않습니다" 라, 사용자가 입력한 것이
 *    아무것도 없는데 사용자 입력을 탓한다. 구 표면도 같은 상태다.
 *
 * 🔒 **왜 버리지 않고 막는가** — 항목을 감추면 점주는 그 제안이 존재하는 줄도 모른다.
 *    보이되 이유를 붙여 결정만 막는 것이 정직하다.
 */

/** 백엔드 `ApprovalDecisionBody.expected_preview_hash` 와 같은 정규식이다. */
const PREVIEW_HASH = /^[0-9a-f]{64}$/;

/** 결정 POST 의 경로를 정하는 것은 **id 접두사**다(`/api/approvals` route). */
const ITEM_ID = /^(proposal|approval):[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

const KIND_OF_PREFIX = { proposal: 'proposal', approval: 'run' } as const;

export type ApprovalKind = 'proposal' | 'run';

export type ApprovalItem = {
  readonly id: string;
  readonly kind: ApprovalKind;
  readonly storeName: string;
  readonly targetKind: string;
  readonly actionPreview: string;
  readonly riskTier: string;
  /** 64-hex 가 아니면 `null` — 결정 요청이 반드시 422 가 되는 항목이다. */
  readonly previewHash: string | null;
  /*
    🔴 **아래 넷은 백엔드가 계속 보내던 것**인데 이 타입이 빼고 있었다
       (PLAN_56 Phase 5). 타입을 좁히는 것은 파싱이 아니라 **버리는 것**이다 —
       화면은 그 값이 있는 줄조차 몰랐다. 그래서 결정 화면에 *"언제부터 기다렸나"* ·
       *"내가 결정할 일이 맞나"* 에 답하는 것이 하나도 없었다.

    🔒 **일부러 안 읽는 셋**: `store_id`·`target_id`·`requester_actor_id`.
       셋 다 내부 식별자라 점주에게 뜻이 없고, 화면은 각각 매장 이름 · 대상 종류 ·
       `source`(사람/에이전트)로 **사람 말** 답을 이미 갖는다.
  */
  /** `product_proposal` | `runtime_approval` — 사람이 올렸나 에이전트가 올렸나. */
  readonly source: string;
  /** 이 결정을 할 수 있는 역할. ⚠️ 빈칸으로 두면 "아무나" 로 읽힌다. */
  readonly requiredRole: string;
  /** 접수 시각(ISO). 읽을 수 없으면 `null` — 화면은 대기 시간을 그리지 않는다. */
  readonly createdAt: string | null;
  /** 근거 원문 참조. 런타임 승인만 싣는다. */
  readonly previewRef: string | null;
  readonly managerContact?: ManagerContactReview | null;
  readonly contactUnavailable?: boolean;
};

export type ApprovalQueue = {
  readonly items: ApprovalItem[];
  /** 계약을 벗어나 표시할 수 없던 항목 수. 조용히 줄이지 않는다. */
  readonly dropped: number;
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown, fallback: string): string {
  return typeof value === 'string' && value.trim().length > 0 ? value : fallback;
}

function item(value: unknown): ApprovalItem | null {
  const raw = record(value);
  if (!raw) return null;

  const id = typeof raw.id === 'string' ? raw.id : '';
  const match = ITEM_ID.exec(id);
  if (!match) return null;

  // 🔒 접두사가 정본이다. `kind` 가 어긋나면 라벨이 버튼의 실제 동작과 달라지므로 버린다 —
  //    "실행 없음"이라 적힌 버튼이 실행 승인을 보내는 것보다 안 보이는 편이 낫다.
  const kind = KIND_OF_PREFIX[match[1] as keyof typeof KIND_OF_PREFIX];
  if (raw.kind !== kind) return null;

  const hash = typeof raw.preview_hash === 'string' && PREVIEW_HASH.test(raw.preview_hash)
    ? raw.preview_hash
    : null;

  const contactRow = Object.hasOwn(raw, 'manager_contact_preview') || Object.hasOwn(raw, 'manager_contact_semantic_hash')
    || Object.hasOwn(raw, 'review_state')
    || (typeof raw.preview_ref === 'string' && raw.preview_ref.startsWith('manager-contact:'));
  const candidate = contactRow ? parseManagerContactReview(raw.manager_contact_preview) : null;
  const contact = candidate && kind === 'run' && raw.source === 'runtime_approval' && raw.review_state === 'ready'
    && typeof raw.manager_contact_semantic_hash === 'string' && PREVIEW_HASH.test(raw.manager_contact_semantic_hash)
    && raw.preview_ref === `manager-contact:v${candidate.schemaVersion}:sha256:${raw.manager_contact_semantic_hash}`
    && raw.store_id === candidate.storeId && raw.execute_before === candidate.reviewExpiresAt ? candidate : null;

  return {
    id,
    kind,
    storeName: text(raw.store_name, '매장 미지정'),
    targetKind: text(raw.target_kind, '대상 미기재'),
    actionPreview: contactRow ? '직원 연락 요청 검토' : text(raw.action_preview, '내용 미기재'),
    riskTier: text(raw.action_risk_tier, '등급 미기재'),
    previewHash: hash,
    // 🔒 빈 문자열은 `''` 로 둔다 — 라벨 함수가 "미기재" 를 말하는 임자다.
    //    여기서 문구를 지어내면 같은 사실에 두 가지 표현이 생긴다.
    source: text(raw.source, ''),
    requiredRole: text(raw.required_role, ''),
    createdAt: typeof raw.created_at === 'string' && raw.created_at ? raw.created_at : null,
    previewRef: typeof raw.preview_ref === 'string' && raw.preview_ref
      && (!contactRow || /^manager-contact:v[123]:sha256:[0-9a-f]{64}$/.test(raw.preview_ref)) ? raw.preview_ref : null,
    ...(contactRow ? { managerContact: contact, contactUnavailable: contact === null } : {}),
  };
}

/**
 * `/api/approvals` 응답을 읽는다.
 *
 * 🔒 봉투가 아니면 `null` 이다. 빈 배열로 뭉개면 "검토할 게 없음"으로 보이는데, 그 둘은
 *    점주에게 정반대의 뜻이다.
 */
export function parseApprovalQueue(value: unknown): ApprovalQueue | null {
  const envelope = record(value);
  if (!envelope || !Array.isArray(envelope.items)) return null;

  const items: ApprovalItem[] = [];
  let dropped = 0;
  for (const entry of envelope.items) {
    const parsed = item(entry);
    if (parsed) items.push(parsed);
    else dropped += 1;
  }
  return { items, dropped };
}

export type Decidability = { ok: true } | { ok: false; reason: string };

export function decidability(entry: ApprovalItem, decision: 'approve' | 'reject' = 'approve'): Decidability {
  if (entry.previewHash === null) {
    // 🔒 사용자 입력 탓으로 읽히는 문구를 쓰지 않는다 — 사용자가 입력한 것이 없다.
    return {
      ok: false,
      reason: '서버가 이 항목의 근거를 아직 확정하지 않아 지금은 결정할 수 없습니다.',
    };
  }
  if (decision === 'approve' && (entry.contactUnavailable
    || (entry.managerContact && Date.now() >= Date.parse(entry.managerContact.reviewExpiresAt)))) {
    return { ok: false, reason: '연락 요청의 현재 근거나 검토 기한을 확인하지 못했습니다. 새 내용을 확인해야 승인할 수 있습니다.' };
  }
  return { ok: true };
}

export type DecisionLabels = { approve: string; reject: string; note: string };

/** 문구는 구 표면(`SurfaceClient`)에서 그대로 가져왔다 — 여기서 새로 짓지 않는다. */
export function decisionLabels(kind: ApprovalKind): DecisionLabels {
  if (kind === 'run') {
    return {
      approve: '실행 승인 (재개 대기)',
      reject: '실행 반려',
      note: '승인하면 실행이 재개되지만, 완료 전에는 외부 작업이 전송되지 않습니다.',
    };
  }
  return {
    approve: '제안 채택 (실행 없음)',
    reject: '제안 반려 (실행 없음)',
    note: '채택과 반려는 제안 상태만 바꾸며 실제 실행은 하지 않습니다.',
  };
}
