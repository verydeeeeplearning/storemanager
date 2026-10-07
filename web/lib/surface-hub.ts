import { DEEP_SURFACES } from '@/lib/deep-surfaces';
import type { NavKey } from '@/lib/nav';
import type { SurfaceKey } from '@/lib/surfaces';

/**
 * `[surface]` 화면이 **좌측 레일에서 어느 탭에 속하는가** (PLAN_60 P6.2 · A12).
 *
 * 🔒 **6장은 `DEEP_SURFACES` 가 소유한다 — 여기서 다시 적지 않는다.** 허브에서 링크를
 *    타고 들어왔는데 레일이 다른 탭을 밝히면 사용자는 자기가 어디 있는지 모른다.
 *    같은 값을 두 곳에 적으면 다음 재배치 때 **한쪽만 고쳐지고 둘 다 맞아 보인다**
 *    (`[[sync-list-cannot-count-itself]]`).
 *
 * 🔴 **탭을 키로 잡은 것은 취향이 아니다.** 처음엔 `{ owner: 'today', staff: 'today' }`
 *    처럼 화면을 키로 적었는데, `role-label.test.ts` 가 그것을 **역할 표**로 읽고
 *    빨개졌다 — 그 센서는 `owner:`·`staff:` 가 객체 키로 나타나는 파일을 *"자기 역할
 *    표를 들고 있다"* 로 판정한다. 여기서 `owner`·`staff` 는 역할이 아니라 **화면
 *    이름**이라 정면 충돌이다. 센서의 기대 목록에 이 파일을 더해 면제받을 수도 있었지만,
 *    그러면 진짜 역할 표가 하나 늘어날 자리를 내가 미리 넓혀 두는 셈이다. 표를 뒤집으면
 *    충돌 자체가 사라지고, 읽기에도 *"이 탭에 어떤 화면이 사는가"* 가 더 자연스럽다.
 *
 * ⚠️ **6장을 뺀 나머지는 아직 실측되지 않았다** (P6.5 가 소유). 여기 배치는 화면 성격에서
 *    고른 것이고, 틀려도 레일의 강조가 어긋날 뿐 도달성은 바뀌지 않는다.
 *
 * 🔒 표는 **전수여야 한다.** `AppShell` 이 스스로 경고하듯 *"27개 화면 중 하나는 반드시
 *    잊는다"* — 빠진 화면은 오류 없이 조용히 잘못된 탭을 밝힌다. `surface-hub.test.ts`
 *    가 `surfaces` 레지스트리 전 키에 대해 전수성을 강제한다.
 */
const SURFACES_BY_HUB: Record<NavKey, readonly string[]> = {
  today: ['owner', 'hq'],
  notifications: [],
  ops: ['schedule', 'incidents', 'reviews'],
  store: ['margin', 'grants', 'campaigns', 'orders'],
  // 🔴 `store-onboarding`·`agent-ops` 는 손으로 센 목록에서 빠졌었다 — 키에 하이픈이
  //    있어 내 열거 정규식이 놓쳤고, **전수성 센서가 그 자리에서 잡았다**
  //    (`[[grep-shaped-conclusions]]`).
  // ⚠️ 2026-10-07 (PLAN_70 Phase 2 GS): 구 표면 16개 키를 걷어내 `today`·`ops`·`store`·
  //    `settings` 의 일부 항목과 `notifications`·`onboarding` 전부가 사라졌다. 빈 배열은 실수가
  //    아니라 *이 탭에 사는 `[surface]` 화면이 없다* 는 뜻이다(`NavKey` 전수라 키는 남긴다).
  onboarding: [],
  settings: ['policies'],
};

const HUB_BY_SURFACE = new Map<string, NavKey>([
  ...Object.entries(SURFACES_BY_HUB).flatMap(([hub, keys]) =>
    keys.map((key) => [key, hub as NavKey] as const),
  ),
  // 🔒 **`DEEP_SURFACES` 를 마지막에 둔다.** `Map` 생성자는 뒤 항목이 이긴다 — 앞에 두면
  //    위 표에 같은 이름이 실수로 들어가는 순간 링크 소유자가 조용히 진다. 지금은 겹치지
  //    않지만, 순서로 보장할 수 있는 것을 "겹치지 않는다"는 관찰에 맡기지 않는다.
  ...DEEP_SURFACES.map((item) => [item.key, item.hub] as const),
]);

/** 이 화면이 속한 탭. 표에 없으면 `today` 로 떨어진다(센서가 그 상태를 막는다). */
export function surfaceHub(surface: SurfaceKey): NavKey {
  return HUB_BY_SURFACE.get(surface) ?? 'today';
}

/** 센서 전용 — 표에 명시된 키. `surfaceHub` 의 폴백과 구분하기 위해 따로 노출한다. */
export function declaredSurfaceHubs(): ReadonlySet<string> {
  return new Set(HUB_BY_SURFACE.keys());
}
