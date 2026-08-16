/**
 * 기능 5+ 상세 화면 레지스트리 (PLAN_49 M4 · 데모 `W-MARGIN`~`W-CAMP`).
 *
 * 🔴 왜 필요한가: `/store` 게이트 허브가 **잠금 목록만 그리고 진입 `<Link>` 가 0개**였다
 *    (§7.5 D-2). 그래서 M2 Exit *"가입 → 등록 → 마진 열람 완주"* 가 도달 불가였다 —
 *    게이트는 해제되는데 눌러서 갈 곳이 없었다.
 *
 * 🔒 **`storeParam` 을 항목마다 들고 있다.** 백엔드가 `store_id` 와 `storeId` 를 **섞어
 *    쓴다**(2026-08-17 실측: margins·grants·inventory·campaigns 는 `store_id`,
 *    customer-cases·incidents 는 `storeId`). 화면마다 손으로 적으면 한 곳은 반드시 틀리고,
 *    증상은 422 다. 한 곳에 모아 두고 **OpenAPI 와 대조하는 센서**를 백엔드 쪽에 세웠다
 *    (`test/harness/test_feature_screen_param_parity.py`).
 *
 * 🔒 `flag` 가 `null` 인 항목이 있다 — `/v1/grants/matches` 는 PLAN_40 게이트 대상이 아니다.
 *    "전부 게이트가 있다"고 가정하면 없는 플래그를 문서·배포에 지어내게 된다.
 */

export type FeatureId = 'F05' | 'F06' | 'F07' | 'F08' | 'F09' | 'F10';

export type FeatureScreen = {
  feature: FeatureId;
  /** 데모 화면 ID — 설계 정본과의 대조점. 테스트가 화면 파일에서 이 문자열을 찾는다. */
  screen: string;
  href: string;
  /** 서버 컴포넌트가 직접 부르는 FastAPI 경로. */
  upstream: string;
  /** 🔒 백엔드가 두 표기를 섞어 쓴다. 틀리면 422. */
  storeParam: 'store_id' | 'storeId';
  /** 영업일(`date`)이 필수인가. */
  needsDate: boolean;
  /** 이 경로를 막는 PLAN_40 플래그. 없으면 `null`. */
  flag: string | null;
};

export const FEATURE_SCREENS: readonly FeatureScreen[] = [
  {
    feature: 'F05',
    screen: 'W-MARGIN',
    href: '/store/margin',
    upstream: '/v1/finance/margins',
    storeParam: 'store_id',
    needsDate: true,
    flag: 'F05_MARGIN_GUARD',
  },
  {
    feature: 'F06',
    screen: 'W-GRANT',
    href: '/store/grants',
    upstream: '/v1/grants/matches',
    storeParam: 'store_id',
    needsDate: false,
    flag: null,
  },
  {
    feature: 'F07',
    screen: 'W-INV',
    href: '/store/inventory',
    upstream: '/v1/inventory/status',
    storeParam: 'store_id',
    needsDate: false,
    flag: 'F07_ORDER_PROPOSALS',
  },
  {
    feature: 'F08',
    screen: 'W-INQ',
    href: '/store/inquiries',
    upstream: '/v1/customer-cases',
    storeParam: 'storeId',
    needsDate: false,
    flag: 'F08_CUSTOMER_CASES',
  },
  {
    // ⚠️ 데모 웹 26장에 F09 대응 ID 가 **없다**(앱 `A-INCIDENT` 뿐). 그런데 entitlements 는
    //    F09 를 반환하므로, 화면이 없으면 `/store` 에 링크 없는 항목이 남는다. 웹 정본이
    //    생기면 ID 를 그것으로 교체한다.
    feature: 'F09',
    screen: 'W-INCIDENT',
    href: '/store/incidents',
    upstream: '/v1/incidents',
    storeParam: 'storeId',
    needsDate: false,
    flag: 'F09_INCIDENTS',
  },
  {
    feature: 'F10',
    screen: 'W-CAMP',
    href: '/store/campaigns',
    upstream: '/v1/growth/campaign-opportunities',
    storeParam: 'store_id',
    needsDate: true,
    flag: 'F10_CAMPAIGN_OPPORTUNITIES',
  },
];

export function featureScreenOf(feature: string): FeatureScreen | null {
  return FEATURE_SCREENS.find((item) => item.feature === feature) ?? null;
}

/** 상류 질의문자열 — `storeParam` 표기 차이를 여기 한 곳에서 흡수한다. */
export function featureQuery(
  screen: FeatureScreen,
  storeId: string,
  businessDate: string,
): Record<string, string> {
  return screen.needsDate
    ? { [screen.storeParam]: storeId, date: businessDate }
    : { [screen.storeParam]: storeId };
}
