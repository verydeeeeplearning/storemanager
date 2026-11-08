/**
 * 전수 스모크가 여는 **실 화면 목록의 정본**.
 *
 * ## 왜 목록을 파일로 두는가
 *
 * 라우트를 런타임에 훑어 만들면(`app/` 글롭) 그 스위트는 **자기 대상을 스스로 정의**한다.
 * 화면이 하나 사라져도 목록이 같이 줄어들어 아무 말도 하지 않는다. 목록은 바깥에서
 * 선언하고, 실제 라우트와의 일치는 별도 센서
 * (`test/unit/test_qa_screen_manifest.py`)가 확인한다.
 *
 * ## 프로토타입 컨테이너는 제외한다
 *
 * `/[surface]` 는 프로토타입 24종의
 * 컨테이너이고 **사용자 결정으로 이번 범위에서 제외**됐다(2026-08-24). 그 24종은
 * `docs/qa/surface-coverage.json` 이 별도로 센다.
 *
 * ## 무엇을 단언하는가
 *
 * `title` 은 각 화면이 스스로 선언한 `metadata.title` 이다(루트 레이아웃 템플릿
 * `'%s · 마이파이소'`). 이것이 **화면의 신원**이다 — "무언가 렌더됐다" 와
 * "이 화면이 렌더됐다" 를 가른다. 링크가 엉뚱한 화면을 가리켜도 두 화면 다 정상
 * 렌더되므로 눌러 봐서는 드러나지 않는다는 전례가 이 레포에 있다
 * (`existence-check-is-not-correctness`).
 *
 * 🔒 **막힌 화면은 `blockedBy` 로 적고 통과시키지 않는다.** 예: `/cases/[caseId]` 는
 *    `graph_runs` 가 0행이라(BUG-QA-001) 실 케이스 ID 를 만들 수 없다. 아무 UUID 나
 *    넣으면 "케이스를 불러오지 못했습니다" 가 **렌더에 성공**해서 스모크는 초록이 되고
 *    커버리지는 0 이 된다. 그 상태를 초록으로 두지 않는다 — 폴백이 뜨는 것까지만
 *    단언하고 리포트에 `약함` 으로 적는다.
 */

import { readFileSync } from 'node:fs';
import path from 'node:path';

export interface QaScreen {
  /** manifest 상의 라우트. 동적 세그먼트를 그대로 적는다 — 라우트 대조의 키다. */
  route: string;
  /** 기대하는 `<title>` 조각. `null` 이면 리다이렉트를 기대한다. */
  title: string | null;
  /** 제목을 선언하지 않는 화면만 루트 레이아웃의 기본 제목을 명시적으로 상속한다. */
  titleSource?: 'layout';
  /** 개발 도구도 실 라우트로 검사하되 제품 화면과 구분한다. */
  surface?: 'development';
  /** 공통 제목을 상속하는 화면의 실제 신원을 확인한다. */
  heading?: string;
  /** 리다이렉트 기대 — 도착지 URL 패턴. */
  redirectTo?: RegExp;
  /** 세션 없이 열어야 하는 화면(로그인 등). `session` 보다 우선한다. */
  anonymous?: boolean;
  /**
   * 이 화면을 열 역할. 기본은 `'owner'`(setup 이 발급하는 점주 세션).
   *
   * 🔴 **`/work/*` 는 2026-08-24까지 `'staff'` 세션이 없어서 전부 점주 세션으로 열렸다.**
   *    백엔드는 정확히 403 으로 거절했고 화면은 *"이 매장의 근무표를 볼 권한이 없습니다"*
   *    를 그렸다 — 그것은 결함이 아니라 정답이지만, **직원이 보는 화면은 한 번도 열린
   *    적이 없었다**는 뜻이었다. `scripts/seed/seed_qa_screens.py::seed_staff_membership` 이
   *    초대를 즉시 수락해 실 직원 멤버십을 만들고, `fixtures/auth.setup.ts` 가 그 신원으로
   *    두 번째 세션(`e2e/qa/.auth/staff.json`)을 발급한다. 이 필드가 그 세션을 고른다.
   *
   * ⚠️ **새 역할 전용 화면을 추가했는데 그 역할 세션이 아직 없으면 `blockedBy` 로 그
   *    공백을 적어라** — 초록으로 덮지 않는다. `/work/*` 가 그 상태였다.
   */
  session?: 'owner' | 'staff';
  /** 이 URL 이 필요로 하는 시드 키(`screen-ids.json`). */
  seedKey?: string;
  /** 검색 인자 -> 시드 키. 매장과 배포 범위를 쿠키/임의 첫 항목에 맡기지 않는다. */
  querySeed?: Readonly<Record<string, string>>;
  /**
   * 이 화면이 **콘텐츠 대신 폴백/게이트를 그릴 수밖에 없는 이유**.
   * 적혀 있으면 스모크는 "폴백이 정상 렌더된다"까지만 재고, 리포트가 그것을 약한
   * 진술로 표시한다. 비워 두면 콘텐츠를 기대한다.
   */
  blockedBy?: string;
  note?: string;
}

const SEED_PATH = path.join(__dirname, '.seed', 'screen-ids.json');

export interface QaSeedIds {
  tenantId: string;
  storeId: string;
  [key: string]: string;
}

/**
 * 시드를 읽는다. **없으면 크게 죽는다** — skip 하면 "동적 화면 9장을 안 열었다"가
 * 초록으로 보고된다. 없는 것은 조용히 넘어가는 것이 아니라 멈춰야 한다.
 */
export function loadSeedIds(): QaSeedIds {
  try {
    return JSON.parse(readFileSync(SEED_PATH, 'utf-8')) as QaSeedIds;
  } catch (cause) {
    throw new Error(
      `QA 시드가 없다: ${SEED_PATH}\n` +
        '먼저 시드를 돌려라 (storeos_qa API 가 8300 에 떠 있어야 한다):\n' +
        '  uv run python scripts/seed/seed_qa_screens.py\n' +
        `원인: ${String(cause)}`,
    );
  }
}

/** 순서는 사용자 여정 순이 아니라 **라우트 사전순** 이다 — 빠진 것을 눈으로 세기 쉽다. */
export const QA_SCREENS: readonly QaScreen[] = [
  {
    route: '/',
    title: null,
    // 루트는 언제나 분기한다(`app/page.tsx`): 미인증→로그인, 미동의→약관,
    // 그 외 역할·온보딩 상태별 목적지. 점주 세션이면 `/today` 나 `/onboarding` 계열이다.
    redirectTo: /\/(today|work|onboarding|consent-terms|login)/,
    note: '진입 분기 자체가 이 화면의 기능이다 — 도착지가 없으면 그것이 결함이다',
  },
  { route: '/cases/[caseId]', title: '운영 케이스', seedKey: 'customerCaseId', blockedBy: 'graph_runs 0행(BUG-QA-001) — 실 매니저 케이스를 만들 수 없다. 폴백만 확인한다' },
  { route: '/consent-terms', title: '약관 동의' },
  {
    route: '/dev/manager-motion', title: '마이파이소', titleSource: 'layout',
    surface: 'development', heading: '매니저 동작 확인',
    note: '개발 전용 동작 재생 화면이며 운영 빌드에서는 notFound로 닫힌다',
  },
  { route: '/invite/[token]', title: '초대 수락', seedKey: 'invitationToken', note: '점주 세션으로 연다 — 수락까지 하지 않는다(멤버십을 바꾸면 뒤 테스트의 출발 상태가 달라진다)' },
  { route: '/login', title: '로그인', anonymous: true, note: '세션이 있으면 분기할 수 있으므로 **비로그인**으로 연다' },
  { route: '/notifications', title: '알림함' },
  { route: '/notifications/approvals', title: '승인 검토함' },
  {
    route: '/notifications/standards', title: '본사 기준 수신함',
    querySeed: { storeId: 'storeId', distribution: 'operationDistributionId' },
    note: '점주가 같은 매장에 실제 배포된 본문을 읽는다. 수신 확인은 전용 고객 흐름에서 검증한다',
  },
  { route: '/onboarding', title: '등록 진행' },
  { route: '/onboarding/dday', title: '체험 기간 종료' },
  { route: '/onboarding/intro', title: '시작하기' },
  { route: '/onboarding/stores/[storeId]', title: '업장 상세', seedKey: 'storeId' },
  { route: '/ops', title: '운영' },
  { route: '/ops/attendance', title: '근태 정정' },
  { route: '/ops/checklist-status', title: '체크리스트 현황' },
  {
    route: '/ops/distributions', title: '본사 배포 목록',
    querySeed: { distribution: 'operationDistributionId' },
    note: '본사 조회 권한을 가진 점주로 배포 상세를 연다. 본사 목록에 storeId 인자는 허용되지 않는다',
  },
  { route: '/ops/schedule', title: '근무표 확정' },
  {
    route: '/ops/schedule/vacancies/[vacancyId]', title: '직원 근무 요청 검토',
    seedKey: 'staffVacancyId',
    blockedBy: '현재 QA 시드는 실제 공석 ID를 발급하지 않는다. staffVacancyId 없이는 resolver가 거절하며 임의 UUID나 가짜 검토 결과로 대체하지 않는다',
    note: 'PLAN68 U08 직원 요청→점주 검토→직원 결과의 실제 local BFF/API/PG 인수는 owner-review-20261005 별도 증거를 따른다. QA 전수 통과는 미주장',
  },
  { route: '/ops/sessions/[sessionId]', title: '점검 상세', seedKey: 'operationSessionId' },
  {
    route: '/ops/standards', title: '본사 점검 기준 작성',
    querySeed: { draft: 'operationDraftId' },
    note: 'API 로 저장·발행한 실제 초안을 읽는다. UI 작성·검토·발행 성공을 주장하지 않는다',
  },
  { route: '/ops/standards/rechecks', title: '문서 개정 재검토' },
  { route: '/ops/tasks', title: '업무 지시' },
  { route: '/settings', title: '설정' },
  { route: '/settings/data-return', title: '이용 종료·자료 반환' },
  { route: '/settings/account', title: '계정' },
  { route: '/settings/billing', title: '결제 · 구독' },
  {
    route: '/settings/billing/toss-return',
    title: '카드 등록 확인',
    blockedBy:
      '토스 결제창이 붙여 주는 customerKey·authKey 없이는 열 수 없다. 그 값은 실제 카드 등록 흐름에서만 생기므로, 여기서는 인자 없이 들어온 경우의 안내가 렌더되는 것까지만 잰다',
  },
  { route: '/settings/connections', title: '외부 서비스 연결' },
  { route: '/settings/consents', title: '동의 관리' },
  { route: '/settings/members', title: '구성원 · 초대' },
  { route: '/settings/morning-check', title: '아침 점검' },
  { route: '/settings/notifications', title: '알림 설정' },
  { route: '/settings/policy', title: '자동 처리 권한' },
  { route: '/settings/sales-import', title: '매출 파일 가져오기' },
  { route: '/settings/settlement', title: '정산·입금 확인' },
  { route: '/settings/stores', title: '업장 관리' },
  { route: '/settings/tax-handoff', title: '세무 전달 파일' },
  { route: '/store', title: '우리 가게' },
  { route: '/store/campaigns', title: '캠페인' },
  { route: '/store/grants', title: '지원사업' },
  { route: '/store/grants/[opportunityId]', title: '공고', seedKey: 'grantOpportunityId' },
  { route: '/store/grants/dossiers/[caseId]', title: '서류 준비', seedKey: 'grantDossierCaseId' },
  { route: '/store/incidents', title: '사고 현황' },
  { route: '/store/incidents/[incidentId]', title: '사고 상세', seedKey: 'incidentId' },
  { route: '/store/inquiries', title: '고객 문의' },
  { route: '/store/inquiries/[caseId]', title: '문의 상세', seedKey: 'customerCaseId' },
  // 🔒 화면이 선언한 제목 그대로다 — 가운뎃점 **양옆에 공백이 있다**. 허브 카드는
  //    `재고·발주`(붙임)라 눈으로는 같아 보이는데 `_declared_title` 은 글자로 대조한다.
  //    반대로 바꾸면(화면을 카드에 맞추면) 마스크가 제품 문구처럼 굳는다.
  { route: '/store/inventory', title: '재고 · 발주' },
  { route: '/store/margin', title: '마진 분석' },
  {
    route: '/store/orders/[proposalId]',
    title: '발주안',
    seedKey: 'orderProposalId',
    blockedBy: 'SQL 로 심은 행이다 — 제품(에이전트)이 만드는 행과 같다는 보장이 없다',
  },
  { route: '/store/workflows', title: '업무 방식' },
  // 🔒 PLAN_61 P6.13 — 임시로 심은 기준을 점주가 자기 것으로 만드는 자리. `/ops` 에서 눌린다.
  { route: '/standards', title: '기준 확인' },
  { route: '/promotions', title: '에이전트에게 맡기기' },
  { route: '/support', title: '고객지원' },
  // PLAN68 U03/U04 매니저 대화. 처리 준비가 닫힌 환경에서는 그 사실을 알리는 패널을 읽는다.
  { route: '/manager', title: '매니저 대화' },
  // PLAN68 U02 세 목적지 셸. 기능이 닫힌 환경에서는 오늘 화면으로 가는 안내를 읽는다.
  { route: '/manager/work', title: '맡긴 일' },
  { route: '/manager/context', title: '우리 가게' },
  // PLAN70 6.8 활동 기록. 기능이 닫힌 환경에서도 같은 셸과 제목을 읽는다.
  { route: '/manager/activity', title: '활동 기록' },
  // PLAN70 7.6 반복 책임. 기능이 닫힌 환경에서도 같은 셸과 제목을 읽는다.
  { route: '/manager/responsibilities', title: '반복 책임' },
  { route: '/today', title: '오늘' },
  { route: '/work', title: '오늘 근무', session: 'staff' },
  { route: '/work/account', title: '내 계정', session: 'staff' },
  { route: '/work/attendance', title: '근태 이력', session: 'staff' },
  { route: '/work/incident', title: '사고 접수', session: 'staff' },
  {
    route: '/work/inspections/[sessionId]', title: '내 점검 상세', session: 'staff',
    seedKey: 'staffOperationSessionId', querySeed: { storeId: 'storeId' },
    note: '수락한 실제 직원에게 배정하고 시작한 점검. 본문·배정·증빙 제출 UI 를 읽기만 한다',
  },
  { route: '/work/more', title: '더보기', session: 'staff' },
  { route: '/work/schedule', title: '근무표', session: 'staff' },
  {
    route: '/work/standards', title: '본사 기준 수신함', session: 'staff',
    querySeed: { storeId: 'storeId', distribution: 'operationDistributionId' },
    note: '실제 직원 세션으로 자기 매장의 배포 본문을 읽는다',
  },
  { route: '/work/support', title: '문의하기', session: 'staff' },
  {
    route: '/work/vacancies/[vacancyId]', title: '내 대체근무 응답', session: 'staff',
    seedKey: 'staffVacancyId',
    blockedBy: '현재 QA 시드는 이 직원에게 관련된 실제 공석 ID를 발급하지 않는다. staffVacancyId 없이는 resolver가 거절하며 임의 UUID나 가짜 응답으로 대체하지 않는다',
    note: 'PLAN68 U08 실제 요청·응답 인수는 별도 named synthetic DB standalone 흐름의 증거를 따른다',
  },
];

/** 동적 세그먼트를 시드 값으로 바꾼다. 바꿀 값이 없으면 **던진다** — 가짜 ID 를 넣지 않는다. */
export function resolveUrl(screen: QaScreen, seed: QaSeedIds): string {
  const requireSeed = (key: string): string => {
    const value = seed[key];
    if (!value) {
      throw new Error(
        `${screen.route}: 시드 키 '${key}' 가 screen-ids.json 에 없다. ` +
          'seed_qa_screens.py 를 다시 돌리거나 manifest 의 seedKey 를 고쳐라 — ' +
          '임의 UUID 를 넣으면 "없는 자원" 화면이 렌더에 성공해 스모크가 거짓 초록이 된다.',
      );
    }
    return value;
  };
  const pathname = screen.route.replace(/\[(\w+)\]/g, (_match, segment: string) =>
    encodeURIComponent(requireSeed(screen.seedKey ?? segment)),
  );
  const query = new URLSearchParams();
  for (const [name, key] of Object.entries(screen.querySeed ?? {})) {
    query.set(name, requireSeed(key));
  }
  return `${pathname}${query.size ? `?${query}` : ''}`;
}
