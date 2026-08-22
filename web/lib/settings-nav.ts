/**
 * 설정 허브 레지스트리 (PLAN_49 M3 · 데모 `W-SET` · `_설계브리프` §4.1 E5).
 *
 * 🔒 **막힌 항목을 숨기지 않는다.** `/store` 게이트 허브가 이미 정한 규칙이다 — 숨기면
 *    점주는 "없는 기능"으로 이해하고 해제 조건을 볼 기회가 없다. 그래서 상태는 2상태가
 *    아니라 **사유·해제조건을 실은 blocked** 를 포함한다.
 *
 * 🔒 **상류 경로를 항목에 적는다.** 화면만 만들고 부를 데가 없는 것을 막기 위해서다 —
 *    `/store` 가 정확히 그렇게 됐다(잠금 목록만 그리고 진입 링크 0개, §7.5 D-2).
 */

export type SettingsEntryState =
  | { kind: 'ready' }
  | { kind: 'blocked'; reason: string; unblock: string };

export type SettingsEntry = {
  id: string;
  /** 데모 화면 ID — 설계 정본과의 대조점. 테스트가 화면 파일에서 이 문자열을 찾는다. */
  screen: string;
  href: string;
  label: string;
  description: string;
  /** 이 화면이 실제로 부르는 BFF 경로. `blocked` 면 `null`. */
  upstream: string | null;
  state: SettingsEntryState;
};

export const SETTINGS_ENTRIES: readonly SettingsEntry[] = [
  {
    id: 'stores',
    screen: 'W-STORES',
    href: '/settings/stores',
    label: '업장 관리',
    description: '등록한 매장과 지도 확인 상태',
    upstream: '/api/onboarding',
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
    upstream: '/api/invitations',
    // 🔴 2026-08-17: `blocked` → `ready`. **초대 백엔드가 생겼다**(`F0`).
    //    [R3] 은 더 이상 막지 않는다 — **수락만** 만들기로 확정됐다(D-D).
    state: { kind: 'ready' },
  },
  {
    id: 'consents',
    screen: 'W-CONSENT',
    href: '/settings/consents',
    label: '동의 관리',
    description: '수집 목적별 동의와 철회',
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
    upstream: '/api/manager/policies',
    state: { kind: 'ready' },
  },
  {
    id: 'billing',
    screen: 'W-BILLING',
    href: '/settings/billing',
    label: '결제 · 구독',
    description: '이용 요금과 과금 대상 매장',
    upstream: '/api/billing',
    state: { kind: 'ready' },
  },
  {
    id: 'notifications',
    screen: 'E5e',
    href: '/settings/notifications',
    label: '알림 설정',
    description: '무엇을 어떤 방법으로 받을지',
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
    upstream: '/api/memberships',
    state: { kind: 'ready' },
  },
];

export function readyEntries(): SettingsEntry[] {
  return SETTINGS_ENTRIES.filter((entry) => entry.state.kind === 'ready');
}

export function blockedEntries(): SettingsEntry[] {
  return SETTINGS_ENTRIES.filter((entry) => entry.state.kind === 'blocked');
}
