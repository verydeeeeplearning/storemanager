import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { DEEP_SURFACES, HUB_BY_API_NAMESPACE, deepSurfacesFor } from '@/lib/deep-surfaces';
import { NAV_ORDER } from '@/lib/nav';
import { surfaces } from '@/lib/surfaces';

const ROOT = join(__dirname, '..');

function read(relative: string): string {
  return readFileSync(join(ROOT, relative), 'utf8');
}

/** `LiveSurfaceKey` 유니온의 실제 멤버 — 타입에서 뽑는다(손으로 적으면 낡는다). */
function liveSurfaceKeys(): string[] {
  const source = read('lib/live-feature-types.ts');
  const union = source.slice(
    source.indexOf('export type LiveSurfaceKey ='),
    source.indexOf(';', source.indexOf('export type LiveSurfaceKey =')),
  );
  return [...union.matchAll(/'([a-z-]+)'/g)].map((match) => match[1]);
}

/** `LiveFeatureSurface` 가 실제로 부르는 BFF 경로. */
function endpointsBySurface(): Map<string, string> {
  const source = read('components/LiveFeatureSurface.tsx');
  const found = new Map<string, string>();
  for (const match of source.matchAll(/surface === '([a-z-]+)'\) return `\/api\/([a-z-]+)\//g)) {
    found.set(match[1], match[2]);
  }
  return found;
}

describe('deep surfaces — 라이브 화면이 제품 내비에서 도달 가능한가', () => {
  it('🔒 스캐너가 실제로 무언가를 찾는다 (양성 대조)', () => {
    // 0건이면 아래 단언들이 전부 공허하게 통과한다.
    expect(liveSurfaceKeys().length).toBeGreaterThanOrEqual(10);
    expect(endpointsBySurface().size).toBeGreaterThanOrEqual(6);
  });

  it('승격 대상이 전부 실재하는 라이브 화면이다', () => {
    const live = new Set(liveSurfaceKeys());
    for (const surface of DEEP_SURFACES) {
      expect(live.has(surface.key), `${surface.key} 는 라이브 화면이 아니다`).toBe(true);
      expect(surfaces, `${surface.key} 정의가 없다`).toHaveProperty(surface.key);
    }
  });

  it('같은 화면을 두 번 걸지 않는다', () => {
    const keys = DEEP_SURFACES.map((surface) => surface.key);
    expect(new Set(keys).size).toBe(keys.length);
  });

  it('허브가 실재하는 1차 내비 항목이다', () => {
    for (const surface of DEEP_SURFACES) {
      expect(NAV_ORDER as readonly string[]).toContain(surface.hub);
    }
  });

  it('🔒 배치가 BFF 네임스페이스 규칙을 따른다 — 취향이 아니다', () => {
    const endpoints = endpointsBySurface();
    for (const surface of DEEP_SURFACES) {
      const namespace = endpoints.get(surface.key);
      expect(namespace, `${surface.key} 의 BFF 경로를 못 찾았다`).toBeTruthy();
      expect(
        HUB_BY_API_NAMESPACE[namespace as string],
        `${surface.key} 는 /api/${namespace}/ 를 부르므로 허브 규칙과 어긋난다`,
      ).toBe(surface.hub);
    }
  });

  it('🔴 정적 라우트를 만들지 않았다 — 만들면 [surface] 가 조용히 가려진다', () => {
    // `[[static-route-shadows-dynamic]]`: 같은 이름의 정적 라우트는 동적 라우트를 이긴다.
    for (const surface of DEEP_SURFACES) {
      let shadowed = true;
      try {
        read(`app/${surface.key}/page.tsx`);
      } catch {
        shadowed = false;
      }
      expect(shadowed, `web/app/${surface.key}/page.tsx 가 [surface] 를 가린다`).toBe(false);
    }
  });

  it('링크 문구가 도착 화면 제목과 같은 것을 말한다', () => {
    // 🔒 *보기* 를 약속하고 *확정* 화면을 연 적이 있다(리뷰 A-09).
    for (const surface of DEEP_SURFACES) {
      const title = (surfaces as Record<string, { title: string }>)[surface.key].title;
      expect(surface.label, `${surface.key}: 링크 '${surface.label}' vs 화면 '${title}'`).toBe(
        title,
      );
    }
  });

  it('부제가 비어 있지 않다', () => {
    for (const surface of DEEP_SURFACES) {
      expect(surface.summary.trim().length, `${surface.key} 부제가 비었다`).toBeGreaterThan(0);
    }
  });

  it('🥇 라이브 화면에는 전부 집이 있다 — 정적 라우트이거나 이 목록이거나', () => {
    // 이것이 이 파일의 값이다: 새 라이브 화면을 더하면서 문을 안 달면 여기가 빨개진다.
    // 그러지 않으면 증상이 **오류가 아니라 부재**라 어떤 스위트도 말하지 않는다.
    const homed = new Set(DEEP_SURFACES.map((surface) => surface.key));
    // 제품 셸에 동등 라우트가 이미 있는 것들.
    const productRoutes: Record<string, string> = {
      schedule: 'app/ops/schedule/page.tsx',
      margin: 'app/store/margin/page.tsx',
      grants: 'app/store/grants/page.tsx',
      // 🔴 `/store/orders` 는 **페이지가 아니다** — `[proposalId]/` 뿐이다. 발주 목록
      //    화면은 재고 쪽이고, BFF 경로(`/api/inventory/status`)가 그것을 말한다.
      //    이 줄을 `app/store/orders/page.tsx` 로 적었다가 존재 검사에 잡혔다.
      orders: 'app/store/inventory/page.tsx',
      campaigns: 'app/store/campaigns/page.tsx',
      reviews: 'app/store/incidents/page.tsx',
      staff: 'app/work/page.tsx',
      'store-onboarding': 'app/onboarding/page.tsx',
    };
    const orphans: string[] = [];
    for (const key of liveSurfaceKeys()) {
      if (homed.has(key as never)) continue;
      const route = productRoutes[key];
      if (!route) {
        orphans.push(key);
        continue;
      }
      // 🔒 경로가 **실재하는지**도 본다 — 이름만 적어 두면 존재 검사가 아니다
      //    ([[existence-check-is-not-correctness]]).
      expect(() => read(route), `${key} 의 제품 라우트 ${route} 가 없다`).not.toThrow();
    }
    expect(
      orphans,
      `내비에서 닿을 수 없는 라이브 화면: ${orphans.join(', ')} — ` +
        'DEEP_SURFACES 에 넣거나 제품 라우트를 만들어라',
    ).toEqual([]);
  });

  it('허브별 조회가 선언 순서를 지킨다', () => {
    expect(deepSurfacesFor('ops').map((s) => s.key)).toEqual([
      'labor',
      'monitoring',
      'forecast',
      'franchise',
    ]);
    expect(deepSurfacesFor('store').map((s) => s.key)).toEqual(['social', 'location']);
  });
});
