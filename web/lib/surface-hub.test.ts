import { describe, expect, it } from 'vitest';

import { DEEP_SURFACES } from '@/lib/deep-surfaces';
import { NAV_ORDER } from '@/lib/nav';
import { declaredSurfaceHubs, surfaceHub } from '@/lib/surface-hub';
import { surfaces, type SurfaceKey } from '@/lib/surfaces';

const SURFACE_KEYS = Object.keys(surfaces) as SurfaceKey[];

describe('surfaceHub', () => {
  it('레지스트리를 읽는다 — 0개면 아래 검사가 전부 공허하다', () => {
    // 🔒 양성 대조. `surfaces` 를 못 읽으면 전수성 검사가 **빈 배열을 순회하며** 통과한다.
    // 🔒 2026-10-07: 구 표면 16개 키를 걷어내 레지스트리가 8개였다(PLAN_70 Phase 2 GS).
    // 🔒 2026-10-11(p8e2, 사용자 결정): `owner` 키를 걷어내 7개가 됐다(라이브 여섯과 `hq`). 하한을 8에서 7로
    //    낮춘 이유는 키 하나가 의도적으로 사라졌기 때문이다. 하한은 '빈 레지스트리 방지'용이므로 정확한
    //    키 목록은 `surfaces.test.ts` 의 '남은 키는 정확히 일곱이다' 가 지킨다.
    expect(SURFACE_KEYS.length).toBeGreaterThanOrEqual(7);
  });

  it('모든 화면에 탭이 있다 — 폴백에 기대지 않는다', () => {
    // 🔴 `AppShell` 이 스스로 경고한 실패다: *"27개 화면 중 하나는 반드시 잊고, 그 화면만
    //    스위처 없이 늘 1호점을 보여 준다"*. 여기서는 오류 없이 **잘못된 탭이 밝혀진다** —
    //    증상이 원인을 안 닮으므로 표의 전수성을 코드로 강제한다.
    const declared = declaredSurfaceHubs();
    const missing = SURFACE_KEYS.filter((key) => !declared.has(key));
    expect(missing).toEqual([]);
  });

  it('탭 값이 실제 내비 키다', () => {
    for (const key of SURFACE_KEYS) {
      expect(NAV_ORDER).toContain(surfaceHub(key));
    }
  });

  it('허브에서 링크한 6장은 그 허브를 밝힌다', () => {
    // 🔒 허브에서 눌러 들어왔는데 레일이 다른 탭을 밝히면 사용자는 자기가 어디 있는지
    //    모른다. `DEEP_SURFACES` 가 링크를 소유하므로 탭도 거기서 파생돼야 한다.
    expect(DEEP_SURFACES.length).toBeGreaterThan(0);
    for (const item of DEEP_SURFACES) {
      expect(surfaceHub(item.key as SurfaceKey)).toBe(item.hub);
    }
  });

  it('표가 실물보다 오래 살지 않는다', () => {
    // 화면이 사라졌는데 항목이 남으면 다음에 같은 이름이 생겼을 때 근거 없이 탭을 정한다.
    const stale = [...declaredSurfaceHubs()].filter((key) => !(key in surfaces));
    expect(stale).toEqual([]);
  });
});
