/**
 * 제품 셸에 **동등 라우트가 없는** 라이브 화면들의 집 (PLAN_60 P6.1 · A8).
 *
 * ## 🔴 무엇이 문제였나
 *
 * `[surface]/page.tsx` 하나가 22개 URL 을 렌더하고, 그중 11개는 **실제 백엔드로
 * fetch** 한다(`LiveSurfaceKey`). 그런데 그 11개 중 6개는 제품 내비 어디에서도
 * 닿을 수 없었다 — 백엔드도 BFF 도 화면도 다 있는데 **들어가는 문이 없었다.**
 *
 * ⚠️ 증상이 오류가 아니라 **부재**다. URL 을 직접 치면 멀쩡히 뜨므로 어떤 스위트도
 *    말하지 않는다. 실제로 `labor`(S11)는 `e2e/live` 가 `page.goto('/labor')` 로
 *    **실 Postgres 완주까지 실증**하고 있었는데 점주는 그 화면에 갈 수 없었다.
 *
 * ## 🔒 어느 허브에 두는가는 **취향이 아니라 백엔드 네임스페이스**로 정한다
 *
 * 화면 성격으로 나누면 사람마다 답이 달라지고, 다음 사람이 옮길 근거도 없다. 대신
 * BFF 경로가 이미 소유자를 말하고 있다:
 *
 * | BFF 경로 | 허브 | 근거 |
 * |---|---|---|
 * | `/api/ops/*` · `/api/labor/*` | `/ops` | 운영 허브가 이미 근무표·근태를 갖는다 |
 * | `/api/growth/*` | `/store` | 성장 화면(`/store/campaigns`)이 이미 거기 있다 |
 *
 * 🥇 이 규칙은 **테스트가 강제한다**(`deep-surfaces.test.ts`) — 규칙을 어기려면
 *    규칙을 먼저 고쳐야 하고, 그때 이유를 적게 된다.
 *
 * ## 🔒 정적 라우트를 만들지 않는다
 *
 * 링크만 건다. `web/app/<key>/page.tsx` 를 새로 만들면 동적 `[surface]` 를 가려
 * 기존 표면이 **조용히 도달 불가**가 된다 — 이 레포가 이미 한 번 겪었다
 * (`surfaces.test.ts` 의 섀도잉 센서). 아래 테스트가 그 부재도 함께 지킨다.
 */

import type { LiveSurfaceKey } from '@/lib/live-feature-types';

/** 이 화면들이 걸리는 허브. `NavKey` 의 부분집합이다. */
export type DeepSurfaceHub = 'ops' | 'store';

export type DeepSurface = {
  readonly key: LiveSurfaceKey;
  readonly hub: DeepSurfaceHub;
  /**
   * 링크 문구.
   *
   * 🔒 **도착 화면 제목과 어긋나면 안 된다.** `OPS_AREAS` 에서 *보기* 를 약속하고
   *    *확정* 화면을 연 적이 있다(리뷰 A-09). 테스트가 `surfaces.ts` 의 제목과 대조한다.
   */
  readonly label: string;
  /** 점주가 이 링크를 왜 누르는지 한 줄. 카드 부제로 쓴다. */
  readonly summary: string;
};

/**
 * 승격 대상 6장 (진단 §13.2 P13).
 *
 * ⚠️ `tax`·`reports` 는 여기 없다 — openapi 에 대응 경로가 **0건**인 정적 껍데기라
 *    링크를 걸면 빈 화면으로 데려간다.
 */
export const DEEP_SURFACES: readonly DeepSurface[] = [
  {
    key: 'labor',
    hub: 'ops',
    label: '인건비·노무 요약',
    summary: '월 급여 마감과 노무 리스크를 한 화면에서 봅니다.',
  },
  {
    key: 'monitoring',
    hub: 'ops',
    label: '매장 모니터링',
    summary: '매장별 운영 건강도와 매출 흐름을 같은 기준으로 비교합니다.',
  },
  {
    key: 'forecast',
    hub: 'ops',
    label: '수요·인력 예측',
    summary: '예상 수요에 맞춰 필요한 인력을 미리 가늠합니다.',
  },
  {
    key: 'franchise',
    hub: 'ops',
    label: '프랜차이즈 로드맵',
    summary: '다점포 확장 준비 상태와 다음 단계를 확인합니다.',
  },
  {
    key: 'social',
    hub: 'store',
    label: 'SNS 콘텐츠',
    summary: '매장 소식으로 만들 수 있는 게시물 초안을 봅니다.',
  },
  {
    key: 'location',
    hub: 'store',
    label: '상권·입지 브리프',
    summary: '주변 상권 변화와 입지 조건을 요약해서 봅니다.',
  },
];

/** 허브 하나에 걸리는 화면들. 선언 순서를 유지한다. */
export function deepSurfacesFor(hub: DeepSurfaceHub): readonly DeepSurface[] {
  return DEEP_SURFACES.filter((surface) => surface.hub === hub);
}

/**
 * BFF 네임스페이스 → 허브. 🔒 배치 규칙의 **코드 표현**이다.
 *
 * 테스트가 `LiveFeatureSurface` 의 실제 endpoint 문자열과 대조하므로, 경로가 바뀌면
 * 배치도 함께 재검토된다.
 */
export const HUB_BY_API_NAMESPACE: Readonly<Record<string, DeepSurfaceHub>> = {
  ops: 'ops',
  labor: 'ops',
  growth: 'store',
};
