import { LIVE_FEATURE_FETCHABLE, type LiveFetchableSurface } from '@/lib/live-feature-types';
import type { SurfaceKey } from '@/lib/surfaces';

/**
 * `[surface]` 라우트가 레지스트리 키마다 **어느 렌더러를 쓰는가** (PLAN_70 Phase 2 GS-1).
 *
 * 🔴 예전에는 `[surface]/page.tsx` 의 마지막 분기가 `SurfaceClient` 였고, 어느 분기에도 안 걸린
 *    키는 거기로 떨어졌다. 그 폴백을 걷어내면서 *"키는 있는데 그릴 곳이 없다"* 가 생길 수 있게
 *    됐고, 그 증상은 오류가 아니라 `404` 다. 그래서 선택을 이 함수 하나가 소유하고,
 *    `surfaces.test.ts` 가 **레지스트리 전 키**에 렌더러가 있는지 강제한다.
 *
 * 🔒 `null` 이면 라우트가 `notFound()` 를 낸다. 빈 화면으로 조용히 그리지 않는다.
 *
 * 🔒 라이브 화면의 정본은 `LIVE_FEATURE_FETCHABLE` 하나다 — 여기서 목록을 다시 적지 않는다
 *    (`[[sync-list-cannot-count-itself]]`).
 */
export type SurfaceRender =
  | { kind: 'policies' }
  | { kind: 'incidents' }
  | { kind: 'live'; surface: LiveFetchableSurface }
  | { kind: 'manager' };

function isLiveSurface(value: string): value is LiveFetchableSurface {
  return (LIVE_FEATURE_FETCHABLE as readonly string[]).includes(value);
}

export function surfaceRender(surface: SurfaceKey): SurfaceRender | null {
  if (surface === 'policies') return { kind: 'policies' };
  if (surface === 'incidents') return { kind: 'incidents' };
  if (isLiveSurface(surface)) return { kind: 'live', surface };
  if (surface === 'owner' || surface === 'hq') return { kind: 'manager' };
  return null;
}
