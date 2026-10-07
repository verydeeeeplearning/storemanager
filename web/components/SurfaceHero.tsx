import type { SurfaceDefinition } from '@/lib/surfaces';

/**
 * 화면 머리 — eyebrow · 제목 · 한 줄 요약 (PLAN_60 P6.2).
 *
 * ⚠️ 2026-10-07 (PLAN_70 Phase 2 GS-1·GS-2): 아래 다섯 컴포넌트 중 `SurfaceClient` 와
 *    `IncidentOwnerSurface` 는 삭제됐다. 남은 셋이 이 머리를 쓴다.
 *
 * 🔴 **다섯 컴포넌트가 같은 다섯 줄을 각자 들고 있었다.** `SurfaceClient` ·
 *    `LiveFeatureSurface` · `ManagerBriefingSurface` · `IncidentOwnerSurface` ·
 *    `DelegationPolicySurface`. 그 상태로 `[surface]` 를 `AppShell` 에 얹으면 제목이
 *    **두 번** 뜬다(셸의 `<h1>` + 본문의 `<h1>`) — 같은 값을 두 곳에서 줄이다가 아바타에
 *    글자가 두 번 떴던 것과 같은 부류다.
 *
 * 🔒 **`shellOwnsHeading` 일 때 지우는 것은 `<h1>` 뿐이다.** eyebrow 와 요약은 남긴다 —
 *    `LiveFeatureSurface` 의 `· 실시간` 처럼 그 줄에만 있는 신호가 있고, 셸의 제목은
 *    그것을 대신하지 못한다.
 */
export function SurfaceHero({
  definition,
  className,
  live = false,
  shellOwnsHeading = false,
}: {
  /** 없으면 아무것도 그리지 않는다 — 셸이 머리를 통째로 소유하는 화면. */
  definition?: SurfaceDefinition;
  /** 추가 클래스(예: `manager-hero`). */
  className?: string;
  /** eyebrow 에 `· 실시간` 을 덧붙인다 — 이 화면이 상류를 실제로 읽는다는 표시. */
  live?: boolean;
  /** `AppShell` 이 제목을 그리는 화면. 본문에서 `<h1>` 을 빼 중복을 없앤다. */
  shellOwnsHeading?: boolean;
}) {
  if (!definition) return null;
  return (
    <section className={className ? `hero ${className}` : 'hero'}>
      <p className="eyebrow">{live ? `${definition.eyebrow} · 실시간` : definition.eyebrow}</p>
      {shellOwnsHeading ? null : <h1>{definition.title}</h1>}
      <p className="hero-summary">{definition.summary}</p>
    </section>
  );
}
