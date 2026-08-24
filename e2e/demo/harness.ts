/**
 * 시연 시나리오 스위트의 공용 상수 (`docs/biz/청솔로9_미팅_20260822/11_시연_시나리오.md`).
 *
 * ## `e2e/live/` 와 무엇이 다른가
 *
 * `e2e/live/` 는 **매장 등록 flow** 를 실 백엔드로 관통시키고, 시작할 때 자기 흔적을
 * 지운다(`reset.setup.ts`). 이 스위트는 정반대다 — **시연용 시드가 이미 있는 상태**를
 * 전제하고, 그 위에서 *대표에게 무엇이 보이는가* 를 확인한다. 그래서 리셋하지 않는다.
 *
 * 🔒 **대신 전제를 단언한다.** `00-preflight.spec.ts` 가 데이터 부재를 "0건 통과" 가
 *    아니라 **실패 + 다음 단계 안내**로 만든다. 전제를 세우지 않는 스위트의 초록은
 *    코드가 아니라 기계에 대한 진술이다.
 *
 * 🔒 **fixture 가 하나라도 끼면 이 스위트는 검증하려던 것을 잃는다.** 가장 위험한
 *    실패는 빨간 게 아니라 초록이다 — 손으로 띄운 `pnpm dev`(fixture 켜짐)를 재사용하면
 *    화면은 정상으로 보이고 스위트는 통과하는데, 그 초록은 배선이 아니라 fixture 에
 *    대한 진술이 된다. 포트 분리 + `reuseExistingServer: false` + 아래 양성 대조가
 *    그 사고를 세 겹으로 막는다.
 */

/**
 * 🔒 **fixture 에만 있고 시드에는 없는 이름.** 이게 화면에 보이면 fixture 가 켜진 것이고
 *    이 스위트의 모든 단언이 무의미하다. (`web/lib/manager-briefing-e2e.ts` 의 고정 문구.)
 */
export const NEVER_REAL = '성수점 우유 발주 단가 조정 승인';

/** 시연 시드가 만드는 매장들 — 실 DB 를 보고 있다는 반대편 증거. */
export const DEMO_STORES = ['칠곡점', '해운대점', '수성점'] as const;

/** 시연 시드가 만드는 케이스 3건. S1 의 카드 목록이 이것과 일치해야 한다. */
export const DEMO_CASES = [
  { store: '칠곡점', title: '마진이 표준 대비 4.2%p 낮습니다', feature: '마진 분석' },
  { store: '해운대점', title: '오픈 체크 제출이 계속 늦어지고 있습니다', feature: '체크리스트' },
  { store: '수성점', title: '마감 체크리스트 사진이 사흘째 제출되지 않았습니다', feature: '체크리스트' },
] as const;

/** 시연 시드가 만드는 제안 2건 (S3). */
export const DEMO_PROPOSALS = ['우유 발주 단가 조정 제안', '재방문 쿠폰 발송 제안'] as const;

/** 시드가 만드는 매장 수. S1 의 "12곳 중 3곳" 문장이 여기서 나온다. */
export const DEMO_STORE_COUNT = 12;
export const DEMO_ATTENTION_STORE_COUNT = 3;

/**
 * 포트를 3000/8080 에서, 그리고 라이브 스위트(3100/8100)에서도 떨어뜨린다.
 *
 * ⚠️ **동시 실행이 되는 것은 아니다.** Next 16 은 같은 디렉터리에 dev 서버 두 개를
 *    거부한다 — 포트가 달라도 `Another next dev server is already running` 으로 죽는다.
 *    포트 분리의 이득은 *동시 실행* 이 아니라 **잘못된 재사용의 구조적 차단** 이다.
 */
export const DEMO_WEB_PORT = 3200;
export const DEMO_API_PORT = 8200;

/**
 * 🔴 **`127.0.0.1` 이 아니라 `localhost` 여야 한다.**
 *
 * Next 16 dev 는 `/_next/*` 에 대한 교차 출처 요청을 기본 차단하는데, 그 결과는 오류가
 * 아니라 **조용한 미하이드레이션**이다 — 서버 HTML 은 정상으로 그려지고 클릭만 안 먹는다.
 * 증상이 원인을 전혀 가리키지 않으므로 여기서 호스트를 고정한다.
 * (`e2e/live/harness.ts` 가 같은 이유로 같은 선택을 했다.)
 */
export const DEMO_BASE_URL = `http://localhost:${DEMO_WEB_PORT}`;

/** 시연 문서에 적힌 경로 — 문서와 스위트가 같은 화면을 가리키게 묶어 둔다. */
export const ROUTES = {
  login: '/login',
  today: '/today',
  notifications: '/notifications',
  approvals: '/notifications/approvals',
  ops: '/ops',
  store: '/store',
  onboarding: '/onboarding',
  settings: '/settings',
  // 🔴 **`/policies` 가 아니다.** 그쪽은 구 `[surface]` 셸이라 좌측 네비가 통째로
  //    다른 화면(20개 항목)이 된다 — 시연에서 S3→S4 로 넘어가면 다른 제품처럼 보인다.
  //    새 셸 안의 같은 화면이 **이미 있었다**(`app/settings/policy/page.tsx` 가 같은
  //    `DelegationPolicySurface` 를 그린다). 없다고 새로 만들 뻔했다.
  policies: '/settings/policy',
  // 시연 동선은 아니지만 **화면끼리 모순이 났던 자리**다(`12_기능_전체목록` §3).
  // 여기 등재하면 은어 검사도 함께 돈다.
  stores: '/settings/stores',
  billing: '/settings/billing',
  // 🆕 시연 ③단계 — 케이스 상세에서 "자세히 보기" 로 도달하는 화면(`11` §1 ③).
  //    업무 흐름에 들어왔으므로 은어 검사·스크린샷 대상이 된다.
  margin: '/store/margin',
} as const;

/**
 * 각 화면이 **실제로 그려졌음**을 증명하는 문구.
 *
 * 🔴 **부재만 묻는 검사는 빈 화면에서도 통과한다.** 뮤테이션으로 확인했다(2026-08-21):
 *    `STOREOS_API_URL` 을 죽은 포트로 돌리자 preflight 3건은 제대로 빨개졌는데
 *    "내부 코드가 없다" 4건은 **그대로 초록**이었다 — 셸(네비·헤더)만으로도 본문
 *    길이 하한을 넘겼기 때문이다. 길이가 아니라 **내용**을 물어야 한다.
 */
export const ROUTE_CONTENT_MARKER: Record<keyof typeof ROUTES, string> = {
  login: '가게 운영 시스템',
  today: '오늘 확인할 운영',
  notifications: '알림함',
  approvals: '검토 대기',
  ops: '체크리스트',
  store: '매장',
  onboarding: '매장별 등록 상태',
  settings: '업장 관리',
  policies: '지금 적용 중인 정책',
  // 🔒 셸이 아니라 **본문**에만 있는 문구를 고른다. `/settings/stores` 의 "업장 관리" 는
  //    AppShell 제목이라 백엔드가 죽어도 뜬다 — 그러면 검사가 렌더 실패를 통과시킨다.
  stores: '운영 중',
  billing: '과금 대상 매장',
  // 🔒 **`메뉴별 마진` 은 계산이 성립해야만 뜬다.** 일부러 그 문구를 골랐다 —
  //    이 화면은 `calculation_status` 비교가 틀려서 **영원히 렌더 불가**였던 전력이 있다
  //    (2026-08-21, `feature-views.ts`). 렌더만 확인하는 문구를 쓰면 그 회귀를 못 잡는다.
  margin: '메뉴별 마진',
};
