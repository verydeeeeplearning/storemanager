/**
 * 마이파이소 웹 IA — 1차 내비 (PLAN_49 M1.2).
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
 * 🔒 **아이콘을 억지로 맞추지 않는다.** J 서비스 아이콘은 dashboard·inventory·schedule·
 *    payroll·insight·support 6종뿐이라 알림함·등록 진행·설정에 대응이 없다. 데모가 그
 *    셋만 이모지로 남긴 판단을 그대로 승계한다 — 없는 자리에 J 를 끼우면 아이콘이
 *    "그 기능"이 아니라 "아무 기능"을 뜻하게 된다.
 */

import type { ComponentProps } from 'react';
import type { BrandMark } from '@/components/BrandMark';

export type NavKey = 'today' | 'notifications' | 'ops' | 'store' | 'onboarding' | 'settings';

type BrandSymbol = NonNullable<ComponentProps<typeof BrandMark>['symbol']>;

export type NavItem = {
  readonly key: NavKey;
  readonly label: string;
  readonly href: `/${NavKey}`;
  /** 데모 화면 ID — 디자인 정본과의 대응을 코드에 남긴다. */
  readonly screen: string;
  /** J 서비스 아이콘이 있으면 심볼, 없으면 이모지. 둘 다인 경우는 없다. */
  readonly symbol?: BrandSymbol;
  readonly emoji?: string;
};

export const primaryNav: readonly NavItem[] = [
  { key: 'today', label: '오늘', href: '/today', screen: 'W-TODAY', symbol: 'today' },
  { key: 'notifications', label: '알림함', href: '/notifications', screen: 'W-NOTIF', emoji: '🔔' },
  { key: 'ops', label: '운영', href: '/ops', screen: 'W-OPS', symbol: 'ops' },
  { key: 'store', label: '매장', href: '/store', screen: 'W-STORE', symbol: 'store' },
  { key: 'onboarding', label: '등록 진행', href: '/onboarding', screen: 'W-ONB4', emoji: '🧾' },
  { key: 'settings', label: '설정', href: '/settings', screen: 'W-SET', emoji: '⚙️' },
];

/** 데모 `NAVITEMS` 순서 — 센서가 이 배열과 대조한다. */
export const NAV_ORDER: readonly NavKey[] = [
  'today',
  'notifications',
  'ops',
  'store',
  'onboarding',
  'settings',
];
