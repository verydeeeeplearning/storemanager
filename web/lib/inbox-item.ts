/**
 * 알림함 항목의 표시 모델 (PLAN_56 Phase 6).
 *
 * ## 🔴 세 줄짜리 알림함
 *
 * 알림함은 항목마다 제목 · 매장 · 기능 **세 가지**만 그렸다. 같은 항목을 `/today` 는
 * 근거 건수 · 갱신 시각 · 분류 · 실행 상태까지 그린다 — 두 화면이 같은 사건에 대해
 * 다른 두께로 말하면 대표는 둘을 비교하다가 *"알림함은 왜 비어 보이나"* 를 묻는다.
 *
 * ## 🔒 이 모듈은 **문장을 만들지 값을 만들지 않는다**
 *
 * 시각 포맷은 컴포넌트가 한다(`Intl` 은 렌더 시점의 일). 여기서는 *"무엇을 말할 것인가"*
 * 와 *"말하지 않을 것은 무엇인가"* 만 정한다 — 그 판단이 테스트되어야 하는 부분이다.
 *
 * ## 🔒 없는 것을 0 으로 그리지 않는다
 *
 * `confidence` 가 없을 때 `0%` 로 그리면 *"신뢰도 0"* 이라는 **없는 사실**을 말한다.
 * 없으면 `null` 을 돌려주고 화면이 그 줄을 만들지 않는다.
 */

import {
  ATTENTION_LABEL,
  BASIS_LABEL,
  CANCEL_LABEL,
  CONFIDENCE_BASIS_LABEL,
  DATA_SOURCE_LABEL,
  DELIVERY_STAGE_LABEL,
  EFFECT_LABEL,
  EXECUTION_LABEL,
  RETRY_LABEL,
  SEVERITY_LABEL,
  SEVERITY_TONE,
  dropInternalText,
  humanizeImpact,
  label,
} from '@/lib/case-labels';
import { featureLabel } from '@/lib/entitlements';
import type { ManagerBriefingItem, ManagerCaseNotification } from '@/lib/manager-types';

/** 기한이 지났나 · 임박했나 · 아직 여유가 있나. */
export type InboxDueState = 'overdue' | 'soon' | 'later';

export type InboxDue = {
  /** ISO. 🔒 포맷은 화면이 한다 — 시간대는 렌더 시점의 일이다. */
  readonly at: string;
  readonly state: InboxDueState;
  readonly label: string;
};

/** 배지로 그릴 중요도. 🔒 `보통` 은 배지를 만들지 않는다 — 전부 배지면 순위가 없다. */
export type InboxSeverity = { readonly label: string; readonly tone: string };

export type InboxItemView = {
  readonly notification?: ManagerCaseNotification | null;
  readonly id: string;
  readonly caseId: string;
  readonly title: string;
  /** 🔒 제목과 같은 말이면 `null` — 같은 문장을 두 번 그리지 않는다. */
  readonly impact: string | null;
  readonly work: string | null;
  readonly store: string;
  readonly feature: string;
  readonly attention: string;
  readonly execution: string;
  readonly evidence: string;
  readonly updatedAt: string;
  readonly observedAt: string | null;
  readonly confidence: string | null;
  readonly due: InboxDue | null;
  /*
    아래 일곱은 **계약이 이미 보내던 것**이다 (PLAN_56 Phase 6). 소비 센서로 세어 보니
    `BriefingItemDTO` 32필드 중 14개가 화면에 없었고, 그중 이것들은 대표가 결정할 때
    쓰는 사실이었다 — *무엇부터 볼지* · *무엇을 근거로 한 숫자인지* · *지금 어디까지
    할 수 있는지*.
  */
  readonly severity: InboxSeverity | null;
  /** 이 판단이 선 자료의 출처. 🔒 `예시 값` 이면 시연에서 그 사실이 보여야 한다. */
  readonly dataSource: string;
  /** 그 상태를 **무엇을 근거로** 말하는가. */
  readonly basis: string;
  /** 이 항목이 어디까지 할 수 있는가 — 제품의 안전 주장이다. */
  readonly scope: string;
  /** 재시도 중일 때만. `없음` 을 그리면 실패한 것처럼 읽힌다. */
  readonly retry: string | null;
  /** 취소 요청이 있었을 때만. */
  readonly cancel: string | null;
  /** 에이전트 알림이 카드에 올랐을 때만. 그 알림이 어디까지 전달됐는지 말한다. */
  readonly delivery: string | null;
  /** 다음에 다시 볼 시각. 실행 쪽 예정이 있으면 그것이 우선한다. */
  readonly nextCheckAt: string | null;
  /** 마지막으로 바깥에서 무언가를 받은 시각. */
  readonly lastReceiptAt: string | null;
  readonly action: { readonly label: string; readonly href: string };
};

/** 임박의 경계. 하루 안에 정해야 하는 것과 그렇지 않은 것을 가른다. */
const SOON_MS = 24 * 60 * 60 * 1000;

const DUE_LABEL: Record<InboxDueState, string> = {
  overdue: '기한 지남',
  soon: '기한 임박',
  later: '기한',
};

export function inboxItemView(item: ManagerBriefingItem, nowIso: string): InboxItemView {
  const impact = humanizeImpact(item.one_line_impact ?? '').trim();
  return {
    id: item.id,
    caseId: item.case_id,
    title: item.title,
    // 🔴 실 백엔드가 `one_line_impact` 를 제목과 동일하게 내려보내는 케이스가 있었다.
    impact: impact && impact !== item.title ? impact : null,
    work: dropInternalText(item.agent_work_summary),
    // 🔒 매장이 없을 때 지어내지 않는다 — 틀린 매장을 말하는 것이 모르는 것보다 나쁘다.
    store: storeDisplayName(item),
    feature: featureLabel(item.feature_id),
    attention: label(ATTENTION_LABEL, item.user_attention),
    /*
      🔒 **실행 상태는 이 제품의 안전 주장이다** — *"에이전트가 아직 아무것도 실행하지
         않았다"*. `/today` 에서 이 줄이 한 번 사라진 적이 있고, 없어지면 점주는 목록에
         뜬 항목을 **이미 나간 것**으로 읽는다.
    */
    execution: label(EXECUTION_LABEL, item.execution_status),
    // 🔒 이름표가 `근거` 라고 말하므로 값은 수만 말한다. `/today` 의 근거 칸과 **같은
    //    문자열**이 되어, 두 화면을 나란히 놓고 비교하기도 쉬워진다.
    evidence: `${item.evidence_count}건`,
    updatedAt: item.updated_at,
    observedAt: item.freshness?.observed_at ?? null,
    confidence: confidenceText(item),
    due: due(item.due_at, nowIso),
    severity: severity(item.severity),
    dataSource: label(DATA_SOURCE_LABEL, item.data_source_mode),
    basis: label(BASIS_LABEL, item.status_basis),
    scope: label(EFFECT_LABEL, item.effect_capability),
    // 🔒 **`없음` 은 줄을 만들지 않는다.** 모든 항목에 `재시도: 없음` 이 붙으면
    //    실제로 재시도 중인 한 건이 그 소음에 묻힌다.
    retry: optional(RETRY_LABEL, item.retry_state),
    cancel: optional(CANCEL_LABEL, item.cancel_outcome),
    delivery: optional(DELIVERY_STAGE_LABEL, item.agent_note_delivery_stage),
    notification: item.notification ?? null,
    // 🔒 실행 쪽 예정이 더 구체적이다 — 있으면 그것을 쓴다.
    nextCheckAt: item.next_check_state === 'scheduled' || item.next_check_state === 'overdue'
      ? item.execution_next_check_at ?? item.next_check_at ?? null
      : null,
    lastReceiptAt: item.last_receipt_at ?? null,
    action: action(item),
  };
}

/**
 * 🔒 **`보통` 은 배지가 아니다.** 모든 항목에 배지를 달면 순위가 사라진다 —
 *    배지는 *"이건 다르다"* 는 신호일 때만 신호다.
 */
function severity(value: string | null | undefined): InboxSeverity | null {
  if (!value || value === 'normal') return null;
  return { label: label(SEVERITY_LABEL, value), tone: SEVERITY_TONE[value] ?? 'sys' };
}

/** `NONE`·빈 값이면 줄을 만들지 않는다. 🔒 모르는 값은 **원문을 남긴다.** */
function optional(map: Record<string, string>, value: string | null | undefined): string | null {
  if (!value || value === 'NONE') return null;
  return map[value] ?? value;
}

/** 지났거나 임박한 건 수. 🔒 지난 것을 빼면 가장 급한 것이 세어지지 않는다. */
export function dueSoonCount(items: readonly ManagerBriefingItem[], nowIso: string): number {
  return items.filter((item) => {
    const state = due(item.due_at, nowIso)?.state;
    return state === 'overdue' || state === 'soon';
  }).length;
}

/**
 * 🔒 **`confidence` 가 숫자가 아니면 줄이 없다.** `0%` 는 *"신뢰도 0"* 이라는 없는
 *    사실이고, 그 문장은 항목을 실제보다 못 믿게 만든다.
 * 🔒 근거는 사전에 없으면 **원문을 남긴다** — 조용히 지우면 무엇을 근거로 삼았는지가
 *    사라지고, 근거가 없는 항목과 구별되지 않는다.
 */
function confidenceText(item: ManagerBriefingItem): string | null {
  if (typeof item.confidence !== 'number' || !Number.isFinite(item.confidence)) return null;
  const degree = item.confidence >= 0.9 ? '높음' : item.confidence >= 0.6 ? '보통' : '낮음';
  const basis = item.confidence_basis
    ? (CONFIDENCE_BASIS_LABEL[item.confidence_basis] ?? item.confidence_basis)
    : null;
  return basis ? `신뢰도 ${degree} · ${basis}` : `신뢰도 ${degree}`;
}

/**
 * ⚠️ **읽을 수 없는 값은 없는 것으로 친다.** `new Date('언제까지')` 는 예외를 던지지
 *    않고 `Invalid Date` 를 돌려주며, 그것을 그대로 그리면 화면에 `Invalid Date` 가 뜬다.
 */
function due(value: string | null | undefined, nowIso: string): InboxDue | null {
  if (!value) return null;
  const at = new Date(value).getTime();
  const now = new Date(nowIso).getTime();
  if (!Number.isFinite(at) || !Number.isFinite(now)) return null;
  const state: InboxDueState = at < now ? 'overdue' : at - now <= SOON_MS ? 'soon' : 'later';
  return { at: value, state, label: DUE_LABEL[state] };
}

/**
 * 🔴 **누를 것이 없는 항목을 만들지 않는다.** 실 데이터의 결정 항목은 대부분 `REVIEW`
 *    라, 승인일 때만 버튼을 그리면 확인할 방법이 하나도 없다(2026-08-21 실측 —
 *    3건 전부 버튼 없음). 승인은 검토함으로, 나머지는 상세로 보낸다.
 */
function action(item: ManagerBriefingItem): { label: string; href: string } {
  const next = item.next_user_action;
  if (next?.kind === 'APPROVE') {
    return { label: next.label, href: '/notifications/approvals' };
  }
  return { label: '자세히 보기', href: `/cases/${item.case_id}` };
}

/**
 * 케이스의 매장 표시 이름 — **한 곳이 소유한다.**
 *
 * 🔒 `/today`(표)와 `/notifications`(카드)가 각자 `item.store?.name ?? '매장 미지정'` 을
 *    적고 있었다. 접근 이름에도 같은 값이 들어가야 하므로 세 번째 사본이 생길 자리였다 —
 *    그런 목록은 한쪽만 고쳐지고 둘 다 맞아 보인다([[sync-list-cannot-count-itself]]).
 */
export function storeDisplayName(item: ManagerBriefingItem): string {
  return item.store?.name ?? '매장 미지정';
}

/**
 * 요소 목록에서 **이 건을 다른 건과 구별하는** 접근 이름.
 *
 * ## 🔴 제목만으로는 모자랐다 (실측 2026-08-30 · `e2e:demo`)
 *
 * 리뷰 A-21 의 처방은 *"보이는 글자는 그대로 두고 접근 이름에 **행의 주어**를 붙인다"* 였고,
 * 그 주어를 **케이스 제목**으로 잡았다. 그런데 제목은 케이스마다 유일하지 않다 —
 * `캠페인 기회 검토 필요` 는 매장마다 하나씩 생기는 **정상 자료**다. 매장 둘에서 생기자
 * `/today` · `/notifications` 에서 이름이 그대로 겹쳤다:
 *
 * ```
 * 캠페인 기회 검토 필요 ×2
 * 캠페인 기회 검토 필요 자세히 보기 ×2
 * ```
 *
 * ⚠️ **눈으로는 멀쩡하다.** 표에 매장 열이 있어 사람은 두 줄을 구별한다. 겹치는 것은
 *    **요소 목록만 훑는 사용법**(스크린리더의 링크 목록·키보드 탐색)이고, 그것이
 *    `13-distinct-labels.spec.ts` 가 보려던 자리다.
 *
 * 🔒 매장을 붙인다 — 이 레포는 케이스에 매장을 적는 것을 이미 계약으로 두고 있다
 *    (`12-store-scope.spec.ts` A-04: *"케이스 상세가 그 케이스의 매장을 적는다"*).
 * 🔒 **보이는 글자를 지우지 않고 붙이기만 한다** — WCAG 2.5.3(label in name)이 접근
 *    이름에 보이는 글자가 포함될 것을 요구한다.
 */
export function caseAccessibleName(title: string, store: string, action?: string): string {
  return [title, store, action]
    .map((part) => (part ?? '').trim())
    .filter(Boolean)
    .join(' — ');
}
