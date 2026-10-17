/**
 * 점주 Agent-first 셸 진입 판정 (PLAN68 U02 · ADR-68-UI-01).
 *
 * 🔒 **열림 여부는 서버가 정한다.** 브라우저 query·localStorage 로 셸을 열지 않는다. 화면은
 *    상류 대화 목록 조회 결과(상태 번호와 오류 코드)만 보고 판정한다.
 * 🔒 **기능 꺼짐과 서버 장애를 다르게 다룬다.** 꺼진 기능은 다시 불러와도 열리지 않으므로
 *    기존 첫 화면으로 안내한다. 반면 서버 장애는 셸을 유지하고 장애 사실을 표시한다.
 * 🔒 `/today` 와 기존 내비는 그대로 둔다. 이 모듈은 새 셸의 진입만 판정한다.
 */

import { OWNER_ROLES } from '@/lib/entry-routing';
import {
  managerSurfaceError,
  type ManagerConversationsLoad,
} from '@/lib/manager-conversation-view';

export type ManagerAvailability =
  | 'available'
  | 'disabled'
  | 'not_configured'
  | 'forbidden'
  | 'session'
  | 'unavailable';

export function managerAvailability(load: ManagerConversationsLoad): ManagerAvailability {
  if (load.ok) return 'available';
  const { kind } = managerSurfaceError(load.status, load.payload);
  if (kind === 'disabled' || kind === 'not_configured' || kind === 'forbidden' || kind === 'session') {
    return kind;
  }
  return 'unavailable';
}

export type ManagerClosedReason = 'disabled' | 'not_configured' | 'forbidden';

export type ManagerShellDecision =
  | { kind: 'redirect'; to: '/login' | '/work' }
  | { kind: 'closed'; reason: ManagerClosedReason }
  | { kind: 'shell'; degraded: boolean };

export function managerShellDecision(
  role: string | null | undefined,
  availability: ManagerAvailability,
): ManagerShellDecision {
  if (!role || availability === 'session') return { kind: 'redirect', to: '/login' };
  // 직원은 기존 직원 표면을 쓴다. 새 셸의 '맡긴 일' 과 직원 `/work` 는 다른 화면이다.
  if (role === 'staff') return { kind: 'redirect', to: '/work' };
  // 모르는 역할을 점주로 처리하지 않는다(`entry-routing.ts` 와 같은 규칙).
  if (!OWNER_ROLES.has(role)) return { kind: 'redirect', to: '/login' };
  if (availability === 'available') return { kind: 'shell', degraded: false };
  if (availability === 'unavailable') return { kind: 'shell', degraded: true };
  return { kind: 'closed', reason: availability };
}

/** `/today` 의 진입 링크. 서버가 열림을 확인한 점주 역할에게만 보인다. */
export function showManagerEntry(
  role: string | null | undefined,
  availability: ManagerAvailability,
): boolean {
  // 셸 판정을 그대로 쓴다. 링크가 보이면 셸도 장애 없이 열린다.
  const decision = managerShellDecision(role, availability);
  return decision.kind === 'shell' && !decision.degraded;
}

/**
 * 모든 점주 화면 우하단의 '매니저에게 물어보기' 입구를 보일 역할인가 (PLAN70 Phase 8 8.7).
 *
 * 🔒 매니저 대화를 쓸 수 있는 역할(`OWNER_ROLES`: owner, hq_admin, store_manager)에게만 보인다.
 *    열림 여부는 여기서 묻지 않는다. 모든 화면이 대화 목록을 읽게 되므로, 닫힘 안내는 `/manager`
 *    진입 판정(`managerShellGate`)이 맡는다. staff 의 매장 조회는 없앴고 대체 경로를 만들지 않는다
 *    (사용자 결정 2026-10-12).
 */
export function showManagerAskEntry(role: string | null | undefined): boolean {
  return !!role && OWNER_ROLES.has(role);
}

/**
 * 셸 상단의 매장 범위 문구.
 * 🔒 매장 목록을 못 읽은 경우와 등록 매장이 없는 경우를 '선택하지 않음' 으로 접지 않는다.
 *    그 상태에서는 매장 선택기에 고를 매장이 없기 때문이다.
 */
export function managerScopeLabel(
  storesLoaded: boolean,
  storeCount: number,
  selected: { name: string } | null,
): string {
  if (selected) return selected.name;
  if (!storesLoaded) return '매장 정보를 불러오지 못했어요';
  return storeCount === 0 ? '등록된 매장이 없어요' : '매장을 선택하지 않았어요';
}

export type ManagerDestinationKey = 'manager' | 'work' | 'context';

export type ManagerDestination = {
  readonly key: ManagerDestinationKey;
  readonly label: string;
  readonly href: '/manager' | '/manager/work' | '/manager/context';
  readonly icon: 'home' | 'check' | 'store';
};

/** `docs/design/autonomous-manager-v1.md` §6 의 기본 목적지 3개. 순서도 설계를 따른다. */
export const MANAGER_DESTINATIONS: readonly ManagerDestination[] = [
  { key: 'manager', label: '매니저', href: '/manager', icon: 'home' },
  { key: 'work', label: '맡긴 일', href: '/manager/work', icon: 'check' },
  { key: 'context', label: '우리 가게', href: '/manager/context', icon: 'store' },
];

/**
 * 셸이 닫힌 이유별 안내. 🔒 '다시 시도' 를 말하지 않는다. 닫힌 기능은 새로고침으로 열리지
 * 않으므로, 기존 첫 화면으로 가는 길만 함께 준다(`feature-flags.ts` 와 같은 원칙).
 */
export const MANAGER_CLOSED_MESSAGES: Record<ManagerClosedReason, string> = {
  disabled: '매니저 대화는 아직 이 계정에 열리지 않았어요. 오늘 화면에서 업무를 확인할 수 있어요.',
  not_configured: '매니저 대화 저장소가 아직 연결되지 않았어요. 오늘 화면에서 업무를 확인할 수 있어요.',
  forbidden: '이 역할이나 매장으로는 매니저 대화를 쓸 수 없어요. 오늘 화면에서 업무를 확인할 수 있어요.',
};
