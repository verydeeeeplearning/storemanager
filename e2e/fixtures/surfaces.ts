/**
 * 제품 표면 목록 — **한 곳이 소유한다** (PLAN_59 Phase 3).
 *
 * 🔴 이 목록은 `readable-surfaces.spec.ts` 안에만 있었다. 같은 목록을 필요로 하는 spec 이
 *    늘면 손으로 베끼게 되고, 그러면 **새 화면이 절반의 스위트에만 등재된다** — 그 절반은
 *    조용하다(`sync-list-cannot-count-itself`).
 *
 * ⚠️ **여기 없는 화면은 아무도 검사하지 않는다.** 새 표면을 만들면 이 목록에 한 줄 더한다.
 */
export const PRODUCT_SURFACES = [
  '/login', '/consent',
  '/today', '/ops', '/margin', '/labor', '/schedule', '/staff', '/orders',
  '/ops/schedule', '/ops/attendance', '/ops/tasks', '/ops/checklist-status',
  '/grants', '/inquiries', '/approvals', '/notifications', '/settings',
  '/hq', '/owner', '/agent-ops', '/store-onboarding',
  '/work', '/work/attendance',
  '/store', '/store/margin', '/store/inventory', '/store/grants',
  '/notifications/approvals', '/settings/members', '/settings/policy', '/settings/stores',
] as const;

/**
 * 등록 흐름은 위 목록에 없다 — 셸이 다르고(`/onboarding` 은 `AppShell` 밖) 진입 조건도
 * 다르다. 그런데 좁은 폭 결함의 **가장 심한 사례**가 거기 있었다(C-01: 입력칸 460px 가
 * 375px 화면에서 194px 잘림). 그래서 폭 검사에는 함께 넣는다.
 */
export const NARROW_EXTRA_SURFACES = ['/onboarding'] as const;

/** 좁은 폭 기준선. 320 은 WCAG 1.4.10 Reflow 의 기준 폭이다. */
export const NARROW_WIDTHS = [320, 375, 768] as const;
