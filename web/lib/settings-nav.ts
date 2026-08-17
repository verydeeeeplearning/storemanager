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
    description: '함께 일하는 사람과 역할',
    upstream: null,
    state: {
      kind: 'blocked',
      // 🔒 실측(2026-08-17): `/v1/control/memberships` 는 `user_id=본인 AND role=본인역할`
      //    로 걸러 **자기 자신의 멤버십만** 돌려준다. 명부가 아니다.
      reason: '구성원 명부를 읽을 백엔드가 아직 없습니다 — 지금 조회할 수 있는 것은 본인의 권한뿐입니다.',
      unblock: '테넌트 명부 조회와 초대 거부 정책([R3])이 정해지면 열립니다.',
    },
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
    label: '정책 · 위임',
    description: '기능별 자동화 범위와 버전',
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
