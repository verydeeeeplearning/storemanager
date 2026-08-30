/**
 * 승인 검토함의 **결정 근거** (PLAN_56 Phase 5 — 피드백 P6).
 *
 * ## 🔴 결정 화면에 결정 근거가 없었다
 *
 * 검토함은 항목마다 **7가지**만 그렸다. 백엔드는 줄마다 **14가지**를 보낸다. 버려진
 * 것 중에 대표가 *지금 결정할 때* 쓰는 사실이 있었다 — 언제부터 기다렸는지, 누가
 * 결정해야 하는지, 사람이 올린 것인지 에이전트가 올린 것인지.
 *
 * 그리고 계약에 아예 없는 질문이 하나 더 있다: ***"결정 안 하면 어떻게 되나?"***
 * 그 답은 `kind` 에서 나온다 — 그리고 제안과 실행 승인은 **답이 다르다.**
 *
 * ## 🔒 짐작하지 않는다
 *
 * 사람/에이전트는 `requester_actor_id`(UUID)의 **모양을 추측**해서 가르지 않는다.
 * 계약이 `source` 로 정확히 말해 준다. 추측으로 만든 사실은 화면에서 사실과 구별되지
 * 않고, 틀렸을 때 아무도 못 알아챈다.
 */

import { ROLE_LABEL } from './role-label';
import type { ApprovalKind } from '@/lib/approval-queue';

/**
 * 대기 강조 임계값.
 *
 * ⚠️ **이 숫자는 API 한계가 아니라 우리가 고른 표시 기준이다**(`[[whose-limit-is-this]]`).
 *    `4시간` = 한 근무 교대 안 · `24시간` = 하루가 통째로 지났다.
 *
 * 🔒 **언젠가 이 값의 임자는 테넌트 정책이다.** `tenant_policies` 의 `response_hours`
 *    한도가 같은 질문에 답한다(`web/lib/feature-vocab.ts` `POLICY_LIMIT`). 다만 승인
 *    목록 API 가 그 값을 싣지 않으므로 지금은 화면 기본값이다 — 옮길 때 **여기 한 곳**만
 *    고치면 되도록 상수로 둔다.
 */
export const AGING_HOURS = 4;
export const STALE_HOURS = 24;

export type WaitState = 'fresh' | 'aging' | 'stale';

export type Waited = {
  /** 경과 시간(시). 소수점을 남긴다 — 반올림은 문장을 만들 때 한다. */
  readonly hours: number;
  readonly label: string;
  readonly state: WaitState;
};

const HOUR_MS = 3_600_000;
const DAY_MS = 24 * HOUR_MS;

/**
 * 얼마나 기다렸나.
 *
 * 🔒 **경과 시간은 달력을 지나지 않는다.** 이 레포는 KST 경계 결함을 여덟 번 겪었고
 *    전부 *달력 날짜*를 다뤘기 때문이다(`[[timezone-boundary-defects]]`). 두 순간의
 *    차이로 계산하면 시간대와 무관하다 — 테스트가 그 사실을 못박는다.
 *
 * ⚠️ **읽을 수 없는 시각은 `null`.** `new Date('언제')` 는 예외를 던지지 않고
 *    `Invalid Date` 를 돌려주며, 그대로 그리면 `NaN분째 대기` 가 화면에 뜬다.
 *
 * 🔒 **음수는 0 으로 접는다.** 서버 시계가 앞서면 `-3시간째 대기` 가 뜨는데, 그것은
 *    사실이 아니라 잡음이다.
 */
export function waitedFor(createdAt: string, nowIso: string): Waited | null {
  const from = Date.parse(createdAt);
  const to = Date.parse(nowIso);
  if (!Number.isFinite(from) || !Number.isFinite(to)) return null;

  const elapsed = Math.max(0, to - from);
  const hours = elapsed / HOUR_MS;
  return { hours, label: waitLabel(elapsed), state: waitState(hours) };
}

function waitLabel(elapsed: number): string {
  if (elapsed >= DAY_MS) return `${Math.floor(elapsed / DAY_MS)}일째 대기`;
  if (elapsed >= HOUR_MS) return `${Math.floor(elapsed / HOUR_MS)}시간째 대기`;
  return `${Math.floor(elapsed / 60_000)}분째 대기`;
}

function waitState(hours: number): WaitState {
  if (hours >= STALE_HOURS) return 'stale';
  if (hours >= AGING_HOURS) return 'aging';
  return 'fresh';
}

/** `source` → 누가 올렸나. 🔒 모르는 값은 원문을 남긴다. */
const RAISED_BY: Record<string, string> = {
  product_proposal: '사람이 화면에서 올림',
  runtime_approval: '에이전트가 실행 중 올림',
};

export function raisedByLabel(source: string): string {
  if (!source) return '출처 미기재';
  return RAISED_BY[source] ?? source;
}

/**
 * `required_role` → 누가 결정해야 하나.
 *
 * 🔴 **모르는 역할을 빈칸으로 두면 안 된다.** 빈칸은 *"아무나 결정해도 된다"* 로 읽힌다 —
 *    이 화면에서 그 오독은 4-eyes 를 무력화한다.
 */
/**
 * 🔴 **이 레포에는 역할 어휘가 둘이다.**
 *
 * · 제품 어휘 — `ProductRole`(`store_manager`): 멤버십·초대가 쓴다
 * · 커널 어휘 — RBAC(SPEC §5.4, `store_mgr`): 승인 요청의 `required_role` 이 쓴다
 *
 * 이 맵은 앞엣것만 알고 있었다. 그래서 에이전트가 만든 실행 승인이 `store_mgr` 을
 * **그대로** 찍었다(시연 캡처 실측 2026-08-26). `store_manager` 항목이 있어서 화면을
 * 봐도 *"번역은 되고 있다"* 로 읽혔다 — 있는데 **한 번도 맞지 않는 열쇠**였다
 * ([[existence-check-is-not-correctness]]).
 */
/*
  🔴 **여기에 표가 한 벌 더 있었다** (리뷰 F-04). `owner: '점주'` 라 셸 배지·명부와 다른
     이름을 썼다 — 같은 사람이 화면을 옮길 때마다 다르게 불렸다.
  🔒 커널 철자(`store_mgr`)와 결정 전용 역할(`proposal_reviewer`)도 이제 단일 출처가
     안다. 여기에 남겨 두면 그 표가 두 번째 정본이 되고, 실제로 그렇게 됐었다.
*/

export function decisionRoleLabel(role: string): string {
  if (!role) return '담당자 미지정';
  return ROLE_LABEL[role] ?? role;
}

/**
 * 결정하지 않으면 어떻게 되나.
 *
 * 🔴 **제안과 실행 승인은 결과가 다르다.** 제안은 방치해도 아무 일이 없지만 실행 승인은
 *    **실행이 멈춘 채 기다린다.** 둘을 같은 말로 적으면 *"승인 안 하면 알아서 되겠지"* 가
 *    된다 — 이 제품이 정확히 반대로 설계된 지점이다.
 */
export function consequenceOfWaiting(kind: ApprovalKind): string {
  // 🔒 **결과절만 남긴다.** 화면이 `안 하면` 이라는 이름표를 붙이므로 문장이
  //    *"결정하지 않으면 …"* 으로 시작하면 같은 말을 두 번 한다(라이브 캡처 실측).
  if (kind === 'run') return '실행이 대기 상태로 남습니다 — 그동안 외부로 나가는 것은 없습니다';
  return '아무 일도 일어나지 않습니다 — 제안은 그대로 남습니다';
}

/** 제목과 근거를 가르는 구분선. 시드가 이 모양으로 문장을 만든다. */
const PREVIEW_SEPARATOR = ' — ';

export type PreviewParts = { readonly title: string; readonly basis: string | null };

/**
 * `action_preview` 한 줄을 **제목 + 근거**로 가른다.
 *
 * 🔴 **제안이 실을 수 있는 자유 문장은 이것 하나뿐이다.** `pending_writes.diff` 는
 *    `action` 만 담고(`stage_product_action`), 근거를 넣을 별도 칸이 없다. 그래서
 *    시드가 `제목 — 근거` 형태로 한 줄에 싣고 화면이 여기서 가른다.
 *
 * 🔒 **구분선이 없으면 통째로 제목이다.** 없는 근거를 지어내지 않는다 — 옛 데이터와
 *    다른 경로로 만들어진 제안이 그냥 제목만 있는 채로 정상 동작한다.
 *
 * ⚠️ 첫 구분선에서만 가른다. 근거 문장 안에 다시 `—` 가 들어와도 근거가 잘리면 안 된다.
 */
export function splitPreview(preview: string): PreviewParts {
  const at = preview.indexOf(PREVIEW_SEPARATOR);
  if (at < 0) return { title: preview, basis: null };
  return {
    title: preview.slice(0, at).trim(),
    basis: preview.slice(at + PREVIEW_SEPARATOR.length).trim() || null,
  };
}
