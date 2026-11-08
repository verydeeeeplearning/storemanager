/**
 * 마이파이소 웹 IA — 1차 내비 (PLAN_49 M1.2 · 아이콘 체계는 PLAN_55 Phase A).
 *
 * 정본은 데모 웹버전의 `NAVITEMS` 이고, 라우트 이름은 `docs/application/40_기능_화면/42` §2
 * 화면 트리를 따른다. 여기서 새 메뉴를 발명하지 않는다.
 *
 * ⚠️ **직원(OPERATOR) 표면이 아직 여기 없다 — 소유권이 아니라 미구현이다.**
 *    `_설계브리프` §4.1 이 *"직원(F그룹)은 모바일 전용이므로 웹버전에서 제외한다"* 로
 *    정해 웹 설계 정본에 직원 화면이 없다. 한때 이 주석은 *"직원 표면은 `mobile/` 이
 *    계속 소유한다"* 라고 적혀 있었는데, **그 조항은 2026-08-17 에 삭제됐다** —
 *    `mobile/` 은 설계상 8장인 직원 화면 중 **라우트 2개**뿐이라 실물 없는 약속이었다.
 *    직원 표면도 `web/` 이 소유하며, 구현 전에 앱 디자인을 웹 폼팩터로 옮기는 판단이
 *    선행된다(AGENTS.md · PLAN_49 §0.2).
 *
 * 🔴 **2026-08-25 정정 — 종전 주석이 틀렸다.** 여기에는 *"J 서비스 아이콘은 6종뿐이라
 *    알림함·등록 진행·설정에 대응이 없다"* 며 그 셋을 이모지(`🔔`·`🧾`·`⚙️`)로 둔다고
 *    적혀 있었다. 그 문장은 **J 계열에 대해서만 참**이다 — 설계 정본에는 UI 아이콘 세트가
 *    따로 있고(`archive/prototypes/데모웹앱/아이콘/` 28종) `bell`·`grant`·`settings` 가 전부 있다.
 *    세는 대상이 틀리면 "없음"은 도구의 성질이지 사실이 아니다.
 *
 * 🔒 **레일은 한 계통으로만 그린다.** J 는 64px 라운드 사각 타일에 브랜드 틴트를 깐
 *    컬러 일러스트고, 여기 28종은 24px 단색 스트로크다. 한 줄에 섞으면 획 굵기와 색
 *    계통이 갈려 **전부 이모지였을 때보다 나쁘다**(PLAN_55 §0.1 B — 실제로 그 상태였다).
 *    J 는 브랜드가 말을 거는 자리(허브 카드·온보딩)가 제 자리다(`_설계브리프` §2 표).
 */

import type { IconName } from '@/lib/icons';

export type NavKey = 'today' | 'notifications' | 'ops' | 'store' | 'onboarding' | 'settings';

export type NavItem = {
  readonly key: NavKey;
  readonly label: string;
  readonly href: `/${NavKey}`;
  /** 데모 화면 ID — 디자인 정본과의 대응을 코드에 남긴다. */
  readonly screen: string;
  /** 정본 UI 아이콘 이름. 전 항목이 갖는다 — 이모지 폴백은 없다. */
  readonly icon: IconName;
};

export const primaryNav: readonly NavItem[] = [
  { key: 'today', label: '오늘', href: '/today', screen: 'W-TODAY', icon: 'today' },
  { key: 'notifications', label: '알림함', href: '/notifications', screen: 'W-NOTIF', icon: 'bell' },
  { key: 'ops', label: '운영', href: '/ops', screen: 'W-OPS', icon: 'ops' },
  { key: 'store', label: '매장', href: '/store', screen: 'W-STORE', icon: 'store' },
  { key: 'onboarding', label: '등록 진행', href: '/onboarding', screen: 'W-ONB4', icon: 'register' },
  { key: 'settings', label: '설정', href: '/settings', screen: 'W-SET', icon: 'settings' },
];

/** 공통 운영 메뉴에 추가된 매니저 목적지입니다. */
export const managerNav = [
  { key: 'manager', href: '/manager', label: '매니저', icon: 'home' },
  { key: 'work', href: '/manager/work', label: '맡긴 일', icon: 'check' },
] as const;

/** 데모 `NAVITEMS` 순서 — 센서가 이 배열과 대조한다. */
export const NAV_ORDER: readonly NavKey[] = [
  'today',
  'notifications',
  'ops',
  'store',
  'onboarding',
  'settings',
];
