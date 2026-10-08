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
 *    읽는다 — 그 판단이 맞다. 만든 화면만 이 목록에 있고, 아직 없는 기능을 "준비 중" 이라고
 *    적는 목록은 두지 않는다(2026-10-08 PLAN_70 D-36: 공석 지원·철회가 이미 열려 있는데
 *    그 목록이 "준비 중" 이라고 말하고 있었다).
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
    // 🔒 직원 문의는 **매장 관리자**에게 간다(`inquiry_target_for`). 설명이 "점주에게"라고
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
    // 🔒 설명은 이 화면이 하는 일(내 근무와 관련 공석 보기)에 맞춘다. 공석 지원·철회는
    //    여기서 공석을 눌러 들어가는 `/work/vacancies/[vacancyId]` 화면이 한다.
    description: '이번 주 내 근무와 관련 공석',
    screen: 'F3 · A-SSCHED',
  },
];
