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

/**
 * 시연 직원·근무표·근태가 붙어 있는 매장 (PLAN_56 Phase 7).
 *
 * 🔒 시드의 `DEMO_STORE_ID` 와 **같은 값**이어야 한다(`seed_cheongsolro9_demo.py`).
 *    수성점만 첫 매장이라 `DEV_STORE_ID` 를 재사용한다 — 이름에서 uuid 를 유도하면
 *    **다른 값**이 나온다(시드의 `verify()` 가 그 오답으로 한 번 빨개졌다).
 * ⚠️ 다른 매장이 선택된 채로 허브를 열면 카드가 비는데, 그 빈 화면은 결함처럼 보이지
 *    않는다 — 그래서 이 값을 상수로 두고 매 테스트가 먼저 매장을 고정한다.
 */
export const DEMO_STORE_ID = '22222222-2222-4222-8222-222222222222';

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
/**
 * 시연 DB 접속 정보 — 🔒 **여기가 정본이다.**
 *
 * 설정 파일과 리셋 setup 이 각자 문자열을 들고 있으면, 한쪽만 바뀌었을 때 리셋이
 * **엉뚱한 DB 에서 0건을 닫고 조용히 성공**한다. 지울 게 없는 것과 못 찾는 것이 같은
 * 모양이라 그 실패는 아무 신호도 내지 않는다.
 *
 * ⚠️ pytest 공유 DB(`storeos`)가 아니라 `storeos_dev` 다 — 다른 세션의 `pg_migrated` 가
 *    `DROP SCHEMA public CASCADE` 를 실행할 수 있다.
 */
export const DEMO_APP_DSN = 'postgresql://app:app@127.0.0.1:5433/storeos_dev';
export const DEMO_ADMIN_DSN = 'postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev';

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

/**
 * 선택 매장을 **시연 매장으로 고정**한다.
 *
 * 🔴 기능 화면은 선택 매장 쿠키로 대상을 정하고, 그 쿠키는 `POST /api/stores/select` 로만
 *    바뀐다. 주소만 바꾸면 **다른 매장의 숫자**를 보게 된다(2026-08-21 실측: 마진 링크가
 *    광안점을 열었다).
 * ⚠️ 직원·근무표·근태 시드는 이 매장 한 곳에 붙어 있다. 다른 매장이 선택된 채로 열면
 *    화면이 비는데, 그 빈 화면은 **결함처럼 보이지 않는다.**
 * 🔒 실패를 삼키지 않는다 — 전환이 안 됐는데 이어 가면 뒤의 단언이 전부 다른 매장에
 *    대한 진술이 된다.
 */
export async function selectDemoStore(page: import('@playwright/test').Page): Promise<void> {
  const status = await page.evaluate(async (storeId) => {
    const response = await fetch('/api/stores/select', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ storeId }),
    });
    return response.status;
  }, DEMO_STORE_ID);
  if (status !== 200) {
    throw new Error(`매장 전환 실패(${status}) — 이후 단언은 다른 매장을 보게 된다`);
  }
}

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
  // 🆕 PLAN_56 Phase 7 — 피드백 P5 가 지목한 화면이다(근무표 캘린더). 업무 흐름에
  //    들어왔으므로 은어·가독성 검사와 스크린샷 대상이 된다.
  schedule: '/ops/schedule',
  // 🔴 **캡처는 하는데 검사는 안 받던 화면이다** (실측 2026-08-25). 시연 문서의
  //    `11_점검_현황_목록.png` 이 이 화면인데 `ROUTES` 에 없어서 은어·가독성·도달성
  //    검사가 전부 비껴갔다. 그 사이 `담당` 열에 **UUID 원문**이, `상태` 열에 영문
  //    `todo` 가 23줄씩 떠 있었다 — 아무 스위트도 말하지 않았다
  //    (`[[register-gaps-as-sensors]]`: 등재되지 않은 화면은 검사되지 않는다).
  checklist: '/ops/checklist-status',
  // 🔴 같은 이유로 등재한다 — 캡처 `09_재고_발주` 인데 검사 밖이었고, 그 사이
  //    수요 예측이 `보는 기간 7d` 라고 쓰고 있었다(상류 토큰을 그대로 찍었다).
  inventory: '/store/inventory',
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
  // 🔒 **초안이 있어야만 뜨는 문구**를 고른다. `근무표 확정` 은 AppShell 제목이라
  //    상류가 죽어도 뜨고, 그러면 검사가 렌더 실패를 통과시킨다.
  schedule: '예상 인건비',
  // 🔒 셸 제목(`체크리스트 현황`)이 아니라 **본문**을 고른다 — 상류가 죽어도 제목은 뜬다.
  checklist: '업무 이행률',
  // 🔒 셸 제목(`재고 · 발주`)이 아니라 **본문**이다 — 상류가 죽어도 제목은 뜬다.
  inventory: '발주 후보',
};
