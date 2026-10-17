/**
 * 설정 허브 레지스트리 (PLAN_49 M3 · 데모 `W-SET` · `_설계브리프` §4.1 E5).
 *
 * 🔒 **막힌 항목을 숨기지 않는다.** `/store` 게이트 허브가 이미 정한 규칙이다 — 숨기면
 *    점주는 "없는 기능"으로 이해하고 해제 조건을 볼 기회가 없다. 그래서 상태는 2상태가
 *    아니라 **사유·해제조건을 실은 blocked** 를 포함한다.
 *
 * 🔒 **상류 경로를 항목에 적는다.** 화면만 만들고 부를 데가 없는 것을 막기 위해서다 —
 *    `/store` 가 정확히 그렇게 됐다(잠금 목록만 그리고 진입 링크 0개, §7.5 D-2).
 *
 * 🔴 **2026-08-26: 묶음과 아이콘이 여기로 들어왔다.** 여덟 항목이 똑같이 생긴 한 줄로
 *    늘어서 있어서 화면을 열어도 어디를 볼지가 없었다. 화면에서 `if (id === 'billing')`
 *    같은 분기로 묶으면 항목을 더할 때 화면과 레지스트리가 갈라지므로, **분류도
 *    레지스트리가 소유한다** — 화면은 그대로 그린다(위 규칙과 같은 이유).
 */

import type { IconName } from '@/lib/icons';

export type SettingsEntryState =
  | { kind: 'ready' }
  | { kind: 'blocked'; reason: string; unblock: string };

/**
 * 묶음 — **점주가 하려는 일** 기준이다. 내부 모듈 경계가 아니다.
 *
 * 🔒 순서가 화면 순서다. `SETTINGS_GROUPS` 가 정본이고 항목은 여기에 속하기만 한다 —
 *    양쪽에 순서를 적으면 하나만 바뀌는 날이 온다.
 */
export const SETTINGS_GROUPS = [
  { id: 'place', label: '매장과 사람' },
  { id: 'autonomy', label: '자동화와 알림' },
  { id: 'account', label: '계약과 계정' },
] as const;

export type SettingsGroupId = (typeof SETTINGS_GROUPS)[number]['id'];

export type SettingsEntry = {
  id: string;
  /** 데모 화면 ID — 설계 정본과의 대조점. 테스트가 화면 파일에서 이 문자열을 찾는다. */
  screen: string;
  href: string;
  label: string;
  description: string;
  /** 허브 카드의 아이콘. 레일과 같은 24px 단색 스트로크 계통(`lib/icons`). */
  icon: IconName;
  /** 어느 묶음에 서는가. `SETTINGS_GROUPS` 의 id 중 하나. */
  group: SettingsGroupId;
  /** 이 화면이 실제로 부르는 BFF 경로. `blocked` 면 `null`. */
  upstream: string | null;
  state: SettingsEntryState;
};

export const SETTINGS_ENTRIES: readonly SettingsEntry[] = [
  {
    id: 'settlement', screen: 'P71-F024', href: '/settings/settlement', label: '정산·입금 확인',
    description: '입력한 정산서와 은행 입금 차이, 영업일 마감 시각',
  icon: 'settlement', group: 'account', upstream: '/api/finance/settlement-reconciliation', state: { kind: 'ready' },
  },
  {
    id: 'data-return', screen: 'W-DATA-RETURN', href: '/settings/data-return',
    label: '이용 종료·자료 반환', description: '매장 이용 종료와 검증한 자료 반환 파일',
    icon: 'store', group: 'account', upstream: '/api/data-return', state: { kind: 'ready' },
  },
  {
    id: 'sales-import',
    screen: 'W-SALES-IMPORT',
    href: '/settings/sales-import',
    label: '매출 파일 가져오기',
    // 🔒 가져올 수 있는 것은 판매 기준 CSV뿐이다. 정산 지급 파일과 공급자별 내보내기 형식은
    //    대표 파일을 받은 뒤 지원하므로 설명에 약속하지 않는다.
    description: '매출 CSV 파일을 미리보고 가져오며, POS·직접 입력과 비교합니다',
    icon: 'sync',
    group: 'place',
    upstream: '/api/finance/sales-imports',
    state: { kind: 'ready' },
  },
  {
    id: 'tax-handoff',
    screen: 'W-TAX-HANDOFF',
    href: '/settings/tax-handoff',
    label: '세무 전달 파일',
    // 🔒 참고 자료이며 신고서가 아니다. 전문가 검토와 전달은 점주가 하므로 설명에 약속하지 않는다.
    description: '기간의 매출·매입·비용 자료를 세무 담당자에게 넘길 CSV로 만듭니다',
    icon: 'search',
    group: 'account',
    upstream: '/api/finance/tax-handoff',
    state: { kind: 'ready' },
  },
  {
    id: 'stores',
    screen: 'W-STORES',
    href: '/settings/stores',
    label: '업장 관리',
    description: '등록한 매장과 지도 확인 상태',
    icon: 'store',
    group: 'place',
    upstream: '/api/onboarding/stores',
    state: { kind: 'ready' },
  },
  {
    id: 'members',
    screen: 'W-MEMBERS',
    href: '/settings/members',
    label: '구성원 · 초대',
    // 🔴 2026-08-23 (C4 Phase 6): **명부가 생겼다.** 그 전까지 이 설명은 "초대" 만 말했고,
    //    그것이 정확했다 — `/v1/control/memberships` 는 자기 것만 주므로 명부를 그릴 수
    //    없었다. 이제 `/v1/control/members` 가 있으므로 설명이 능력을 따라간다.
    //    🔒 반대 방향(능력보다 넓은 설명)이 위험한 쪽이다 — 눌러 들어간 사람이 없는 것을
    //       찾게 된다. 그래서 **내보내기는 여전히 쓰지 않는다**(그 경로는 아직 없다).
    description: '합류한 구성원을 보고, 직원·매니저를 초대합니다',
    icon: 'people',
    group: 'place',
    upstream: '/api/invitations',
    // 🔴 2026-08-17: `blocked` → `ready`. **초대 백엔드가 생겼다**(`F0`).
    //    [R3] 은 더 이상 막지 않는다 — **수락만** 만들기로 확정됐다(D-D).
    state: { kind: 'ready' },
  },
  {
    id: 'connections',
    screen: 'W-CONNECTIONS',
    href: '/settings/connections',
    label: '외부 서비스 연결',
    // 🔒 서버가 증명하는 사실만 말한다: 저장된 연결 기록과 마지막 수신. '연결됨' 이나 '지원' 을
    //    약속하지 않는다. 추가한 연결은 공급자 확인 전까지 '연결 대기' 이고 자료를 받지 않는다.
    description: '매장별 POS와 리뷰 연결의 추가, 해제와 마지막 수신 현황',
    icon: 'link',
    group: 'place',
    upstream: '/api/manager/connections',
    state: { kind: 'ready' },
  },
  {
    id: 'consents',
    screen: 'W-CONSENT',
    href: '/settings/consents',
    // 🔴 `동의 관리` / `수집 목적별 동의와 철회` 였다 (리뷰 A-01 · DC-03 ①).
    //    본사는 고객 동의를 **하나도** 철회할 수 없다(백엔드가 주체 일치를
    //    요구한다). 카드가 못 지킬 동사를 약속하고 있었다.
    label: '고객 동의 기록',
    description: '목적별 동의 이력과 상태',
    icon: 'consent',
    group: 'place',
    upstream: '/api/consents',
    state: { kind: 'ready' },
  },
  {
    id: 'policy',
    screen: 'W-POLICY',
    href: '/settings/policy',
    // 🔒 화면 제목·네비 라벨·구 셸 표면이 **같은 이름**이어야 한다. `위임`(delegation)은
    //    내부 도메인 어휘라 점주·본사가 쓰는 말이 아니다.
    label: '자동 처리 권한',
    description: '기능별로 어디까지 자동으로 할지 정합니다',
    icon: 'shield',
    group: 'autonomy',
    upstream: '/api/manager/policies',
    state: { kind: 'ready' },
  },
  {
    id: 'morning-check',
    screen: 'W-MORNING-CHECK',
    href: '/settings/morning-check',
    label: '아침 점검',
    // 🔒 켜기, 점검 시각, 매장 월 비용 한도는 점주가 정한다(사용자 결정 D2-10). 이 카드는 기본이
    //    꺼짐이라는 사실과 정하는 것을 말하고, 점검이 해 준다는 결과를 약속하지 않는다.
    description: '하루 한 번 하는 점검의 켜기, 시각, 월 비용 한도를 직접 정합니다',
    icon: 'schedule',
    group: 'autonomy',
    upstream: '/api/manager/morning-check',
    state: { kind: 'ready' },
  },
  {
    id: 'billing',
    screen: 'W-BILLING',
    href: '/settings/billing',
    label: '결제 · 구독',
    // 🔴 `이용 요금과 과금 대상 매장` 이었다 (리뷰 A-08). 화면에 요금 문자열이
    //    **0건**이고 조작 요소도 0개다 — 결제사 선정 전이라 요금을 보여 줄 수 없다.
    //    카드는 지금 화면이 하는 일만 말한다.
    description: '과금 대상 매장과 결제 상태',
    // 🔴 `ic-key` 였다 — 그 글리프의 뜻은 `로그인 · 인증` 이다(리뷰 F-11). 결제 어휘가
    //    28종에 없던 것이 근인이라 `card` 를 새로 그려 넣었다.
    icon: 'card',
    group: 'account',
    upstream: '/api/billing',
    state: { kind: 'ready' },
  },
  {
    id: 'notifications',
    screen: 'E5e',
    href: '/settings/notifications',
    label: '알림 설정',
    description: '무엇을 어떤 방법으로 받을지',
    icon: 'bell',
    group: 'autonomy',
    upstream: '/api/notification-preferences',
    state: { kind: 'ready' },
  },
  {
    id: 'support',
    screen: 'G3',
    href: '/support',
    label: '고객지원 · 문의',
    // 🔒 `CONFLICT_HOLD`·지도 매칭 실패·기능 잠금에 걸린 사용자의 **유일한 출구**다.
    //    그래서 설정 안쪽이지만 항상 열려 있어야 한다.
    description: '문의를 보내고 진행 상황을 확인합니다',
    icon: 'help',
    group: 'account',
    upstream: '/api/inquiries',
    state: { kind: 'ready' },
  },
  {
    id: 'account',
    screen: 'E5f',
    href: '/settings/account',
    label: '계정',
    // 🔒 "역할 전환" 을 설명에 쓰지 않는다 — 그 기능은 없다. 여기에 적으면 눌러 들어간
    //    사용자가 찾다가 못 찾고, 그건 없는 기능을 광고한 것이다.
    description: '내 역할과 소속, 로그아웃',
    // 🔴 부모 내비 `설정` 과 **같은 글리프**(`ic-settings`)였다(리뷰 F-11) — 목록에서
    //    자기 자신과 구별되지 않았다.
    icon: 'account',
    group: 'account',
    upstream: '/api/memberships',
    state: { kind: 'ready' },
  },
];

/**
 * 묶음 순서대로, 각 묶음의 항목과 함께.
 *
 * 🔒 **빈 묶음은 내보내지 않는다.** 항목이 하나도 없는 제목만 남으면 그 자리는
 *    "여기 뭔가 있었는데 사라졌다" 로 읽힌다.
 * 🔒 **어느 묶음에도 속하지 않은 항목은 조용히 사라진다** — 그것을 막는 것은 타입
 *    (`SettingsGroupId`)과 `settings-nav.test.ts` 의 전수 검사다. 여기서 남는 것을
 *    주워 담으면 분류를 빠뜨려도 화면이 멀쩡해 보인다.
 */
export function groupedEntries(): { id: SettingsGroupId; label: string; entries: SettingsEntry[] }[] {
  return SETTINGS_GROUPS.map((group) => ({
    id: group.id,
    label: group.label,
    entries: SETTINGS_ENTRIES.filter((entry) => entry.group === group.id),
  })).filter((group) => group.entries.length > 0);
}
