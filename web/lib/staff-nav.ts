/**
 * 직원 셸 항해 `F3a` (`SPEC_화면_배선` §7.2).
 *
 * 🔒 **점주 표면으로 가는 링크를 두지 않는다** (`_설계브리프` §6-1). 셸을 나눈 이유가
 *    그것이다 — 같은 셸에서 역할로만 가르면 경계가 조건문 하나에 달리고, 조건문은
 *    언젠가 뒤집힌다. 여기 목록에 점주 라우트가 들어오면 그 순간 경계가 사라진다.
 *
 * ⚠️ **웹 설계 정본이 없다.** `_설계브리프` §4.1 이 직원을 웹에서 제외해 웹 데모 26장이
 *    전부 점주다. 그래서 `screen` 은 **웹 데모 ID 가 아니라 스토리보드 F/A 그룹 ID** 를
 *    적는다 — 없는 대응을 지어내지 않기 위해서다.
 */

export type StaffNavKey = 'today' | 'attendance' | 'more';

export type StaffNavItem = {
  readonly key: StaffNavKey;
  readonly label: string;
  readonly href: string;
  /** 스토리보드 화면 ID. 앱 폼팩터 ID 가 따로 있으면 함께 적는다. */
  readonly screen: string;
};

export const staffNav: readonly StaffNavItem[] = [
  { key: 'today', label: '오늘', href: '/work', screen: 'F1 · A-SHOME' },
  { key: 'attendance', label: '근태', href: '/work/attendance', screen: 'F3b · A-SATT' },
  { key: 'more', label: '더보기', href: '/work/more', screen: 'F3a · A-SMORE' },
];

export type StaffMoreLink = {
  readonly href: string;
  readonly label: string;
  readonly description: string;
  readonly screen: string;
};

/**
 * 더보기 화면이 나열하는 항목.
 *
 * 🔒 **아직 못 만든 화면을 링크로 두지 않는다.** 눌러서 404 가 나면 직원은 앱이 고장났다고
 *    읽는다 — 그 판단이 맞다. 근무표(`F3`)는 직원이 읽을 수 있는 백엔드가 아예 없으므로
 *    (`SPEC` §0.1) 링크가 아니라 **아래 `staffPending` 의 안내**로 그린다.
 */
export const staffMoreLinks: readonly StaffMoreLink[] = [
  {
    href: '/work/standards',
    label: '본사 기준 수신함',
    description: '배포된 기준을 읽고 내 수신 확인을 기록합니다',
    screen: 'HQ-02',
  },
  {
    href: '/work/account',
    label: '내 계정 · 소속',
    description: '이름과 역할, 소속된 매장',
    screen: 'F3c',
  },
  {
    href: '/work/support',
    label: '문의하기',
    // 🔒 직원 문의는 **매장 관리자**에게 간다(`_inquiry_target`). 설명이 "점주에게"라고
    //    적으면 서버 라우팅과 어긋나고, 답이 다른 곳에서 오면 사용자는 잘못 보냈다고 읽는다.
    description: '매장 관리자에게 궁금한 점·문제를 알립니다',
    screen: 'G3',
  },
  {
    href: '/work/incident',
    label: '사고 접수',
    description: '다치거나 고장난 일을 바로 알립니다',
    screen: 'F4 · A-INCIDENT',
  },
  {
    href: '/work/schedule',
    label: '근무표',
    // 🔒 "공석 지원" 이라고 쓰지 않는다 — 지원 버튼은 아직 없다. 설명이 능력보다 넓으면
    //    눌러 들어간 사람이 없는 것을 찾는다.
    description: '이번 주 내 근무와 관련 공석',
    screen: 'F3 · A-SSCHED',
  },
];

export type StaffPendingItem = {
  readonly label: string;
  /** 왜 아직 없는가 — 사용자에게 그대로 보여 준다. */
  readonly reason: string;
};

/**
 * 있어야 하는데 아직 없는 것들. **숨기지 않는다.**
 *
 * 숨기면 직원은 "이 앱에는 없는 기능"으로 이해하고, 근무표를 종이나 단톡방에서 계속
 * 찾는다. 사유를 적어 두면 적어도 점주에게 무엇을 물을지 안다.
 */
export const staffPending: readonly StaffPendingItem[] = [
  {
    label: '공석 지원 · 철회',
    // 🔒 근무표 화면에서 **관련 공석은 보이지만** 지원·철회 버튼은 없다. 그 엔드포인트는
    //    있으나(`/v1/vacancies/{id}/responses/me`) 응답 가능 여부·질문 갈래가 별도 계약이라
    //    반쪽으로 열면 누를 때마다 실패하는 버튼이 된다.
    reason: '지원·철회 기능은 준비 중입니다. 지금은 점주나 매장 관리자에게 알려 주세요.',
  },
  // ✅ **2026-08-17 에 둘이 링크로 승격됐다.**
  //    - 사고 접수(`F4`): 막고 있던 것은 화면이 아니라 **저장소**였다(`PLAN_50` Phase 1·2).
  //    - 근무표(`F3`): 막고 있던 것은 권한이 아니라 **엔드포인트**였다 — 게이트를 넓히는
  //      대신 `GET /v1/schedules/me` 라는 좁은 창을 냈다.
];

/** 현재 경로에 해당하는 탭. 하위 경로(`/work/attendance`)도 자기 탭으로 잡는다. */
export function activeStaffTab(pathname: string): StaffNavKey {
  if (pathname.startsWith('/work/attendance')) return 'attendance';
  if (pathname === '/work'||pathname.startsWith('/work/inspections/')) return 'today';
  return 'more';
}
