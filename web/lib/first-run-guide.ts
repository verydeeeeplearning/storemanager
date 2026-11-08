import { featureLabel, featureSummary, isUnlocked, unlockHint, type Entitlement } from './entitlements';
import {
  mapSearchInProgress,
  needsAttention,
  type OnboardingStatus,
  type OnboardingStore,
} from './onboarding-status';
import { commitLocationReady } from './store-detail';

/**
 * 첫 진입 단계형 안내의 판단 (PLAN_74).
 *
 * 🔒 **단계는 서버 상태에서 계산한다.** 다시 들어온 점주는 기기와 무관하게 같은 자리에서
 *    이어 가야 한다. 브라우저에 진행 기록을 따로 두면 서버와 다른 말을 하는 날이 온다.
 *    화면 안에서만 진행하는 것은 매장을 만들기 전의 질문(이름·주소) 둘뿐이다.
 *
 * 🔒 **여기서 기능을 열고 닫지 않는다.** 기능 상태는 `/v1/me/entitlements` 가 준 값을
 *    옮길 뿐이다(`entitlements.ts`). 위치 판정은 등록 진행·업장 상세와 같은 서버 확정 조건
 *    (`commitLocationReady`, webapp-upgrade R16)이며, 실제 확정은 서버가 다시 판정한다.
 */

export type GuideStep =
  | 'unavailable'
  | 'welcome'
  | 'store-name'
  | 'store-address'
  | 'location'
  | 'unlock'
  | 'done';

export type GuideStart = { readonly step: GuideStep; readonly store: OnboardingStore | null };

export function guideStart(status: OnboardingStatus | null): GuideStart {
  // 🔒 상태를 못 읽으면 등록 질문을 열지 않는다 — 이미 등록한 매장을 모른 채 다시 등록하면
  //    과금이 매장 단위라 그대로 이중 청구가 된다(`/onboarding` 보드와 같은 원칙).
  if (!status) return { step: 'unavailable', store: null };
  if (status.stores.length === 0) return { step: 'welcome', store: null };
  const [store] = needsAttention(status.stores);
  if (!store) return { step: 'done', store: null };
  return { step: commitLocationReady(store) ? 'unlock' : 'location', store };
}

export type LocationView = 'searching' | 'slow' | 'candidates' | 'review' | 'not-found' | 'confirmed';

export function locationView(
  store: OnboardingStore,
  options: { readonly pollExhausted?: boolean } = {},
): LocationView {
  if (commitLocationReady(store)) return 'confirmed';
  // 🔒 후보가 하나여도 고르는 것은 점주다(ADR-05). 여기서는 "고를 것이 있다"까지만 말한다.
  if (store.candidates.length > 0) return 'candidates';
  if (store.mapState === 'MATCH_MANUAL_REVIEW') return 'review';
  if (mapSearchInProgress(store)) return options.pollExhausted ? 'slow' : 'searching';
  return 'not-found';
}

const MISSING: Record<'name' | 'address', string> = {
  name: '가게 이름을 적어 주세요.',
  address: '주소를 적어 주세요.',
};

export function missingAnswer(kind: 'name' | 'address', value: string): string | null {
  return value.trim() ? null : MISSING[kind];
}

export type FeatureRow = {
  readonly feature: string;
  readonly label: string;
  readonly summary: string | null;
  readonly open: boolean;
  /** 잠긴 기능을 여는 조건. 열린 기능은 `null`. */
  readonly hint: string | null;
};

/**
 * 🔒 응답이 없으면 `null` 이다. 빈 배열로 떨어뜨리면 "잠긴 기능이 하나도 없다"로 읽히고,
 *    기본 목록을 지어내면 서버가 말하지 않은 상태를 화면이 말하게 된다.
 */
export function featureRows(entitlements: readonly Entitlement[] | null): FeatureRow[] | null {
  if (!entitlements) return null;
  const rows = entitlements.map((item) => ({
    feature: item.feature,
    label: featureLabel(item.feature),
    summary: featureSummary(item.feature),
    open: isUnlocked(item.state),
    hint: unlockHint(item.state),
  }));
  return [...rows.filter((row) => row.open), ...rows.filter((row) => !row.open)];
}

export type CommitReadiness = {
  readonly ready: boolean;
  readonly missing: readonly ('location' | 'payment')[];
};

/** 등록 진행·업장 상세의 `등록 확정` 버튼 조건(위치 확정과 결제)과 같은 식이다(`canCommit`). */
export function commitReadiness(store: OnboardingStore, billingState: string): CommitReadiness {
  const missing: ('location' | 'payment')[] = [
    ...(commitLocationReady(store) ? [] : ['location' as const]),
    ...(billingState === 'PAYMENT_ACTIVE' ? [] : ['payment' as const]),
  ];
  return { ready: missing.length === 0, missing };
}

const ORDER: readonly GuideStep[] = ['welcome', 'store-name', 'store-address', 'location', 'unlock'];

export function stepProgress(step: GuideStep): { index: number; total: number } | null {
  const index = ORDER.indexOf(step);
  return index < 0 ? null : { index: index + 1, total: ORDER.length };
}

/** 기존 정지 그림(`/manager-avatar/<pose>-v7.png`)의 이름. */
export type ManagerPose = 'poster' | 'working' | 'attention' | 'acknowledge' | 'completed';

export function managerPose(input: {
  readonly step: GuideStep;
  readonly busy: boolean;
  readonly failed: boolean;
}): ManagerPose {
  // 🔒 오류가 먼저다 — 실패를 일하는 모습으로 덮으면 점주는 기다리면 될 줄 안다.
  if (input.failed) return 'attention';
  if (input.busy) return 'working';
  if (input.step === 'done') return 'completed';
  if (input.step === 'unlock') return 'acknowledge';
  return 'poster';
}
