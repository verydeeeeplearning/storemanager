/**
 * 기능 → **그 기능을 실제로 쓰는 화면** (2026-08-26).
 *
 * ## 🔴 왜 필요한가
 *
 * `/store` 허브는 기능 열 개의 잠금 상태만 그리고, 그중 **여섯 개에만** 갈 곳이 있었다
 * (`featureScreenOf` 는 F05~F10 만 안다). 나머지 넷(F01~F04)은 이름과 배지만 있는 칸이라
 * *"사용 가능"* 이라고 말해 놓고 어디서 쓰는지는 말하지 않았다 — `§7.5 D-2` 가 지적한
 * *"게이트만 열리고 갈 곳이 없다"* 의 남은 절반이다.
 *
 * ## 🔒 새 표를 만들지 않는다 — **있는 레지스트리를 합친다**
 *
 * F02·F03·F04 의 목적지는 이미 `OPS_AREAS` 가 소유하고(`/ops` 가 그것으로 카드를 그린다),
 * F05~F10 은 `FEATURE_SCREENS` 가 소유한다. 여기서 경로를 다시 적으면 **같은 사실이 두
 * 벌**이 되고, 한쪽만 고쳐지는 날이 온다([[sync-list-cannot-count-itself]]).
 * 손으로 적는 것은 F01 하나뿐이다 — 오늘 브리핑은 탭 자체이므로 소유할 레지스트리가 없다.
 *
 * 🔒 **모르는 기능은 `null` 이다.** 아무 데나 보내는 링크는 404 보다 나쁘다(신뢰 손실).
 *    빠진 것이 조용히 넘어가지 않도록 `feature-destinations.test.ts` 가
 *    `FEATURE_CODES` 전수를 대조하고, 갈 곳이 없는 코드는 **명시 목록**으로만 허용한다.
 */

import { featureScreenOf } from '@/lib/feature-screens';
import { OPS_AREAS } from '@/lib/ops-areas';

export type FeatureDestination = {
  href: string;
  /** 어느 탭에서 쓰는가 — 카드의 둘째 줄. 화면 이름이 아니라 **가는 길**이다. */
  where: string;
};

/** 소유할 레지스트리가 없는 유일한 항목. 오늘 브리핑은 탭 그 자체다. */
const TAB_ONLY: Record<string, FeatureDestination> = {
  F01: { href: '/today', where: '오늘 탭에서 봅니다' },
};

export function featureDestination(feature: string): FeatureDestination | null {
  const tab = TAB_ONLY[feature];
  if (tab) return tab;

  const area = OPS_AREAS.find((item) => item.id === feature);
  if (area) return { href: area.href, where: `운영 탭 · ${area.label}` };

  const screen = featureScreenOf(feature);
  return screen ? { href: screen.href, where: '매장 탭에서 엽니다' } : null;
}
