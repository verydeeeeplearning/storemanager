import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { featureLabel } from '@/lib/entitlements';
import { FEATURE_SCREENS, featureQuery, featureScreenOf } from '@/lib/feature-screens';

/**
 * 기능 5+ 진입 링크가 **실재하고 올바른** 화면을 가리키는가 (PLAN_49 M4 · D-2).
 *
 * 🔴 `/store` 는 잠금 목록만 그리고 진입 `<Link>` 가 **0개**였다. 게이트는 해제되는데
 *    눌러서 갈 곳이 없어 M2 Exit *"마진 열람 완주"* 가 도달 불가였다.
 *
 * 🔒 존재 검사만으로는 부족하다 — 여섯 화면이 전부 렌더되므로 링크가 서로 뒤바뀌어도
 *    눌러 봐서는 모른다. 그래서 화면 파일이 **자기 설계 ID** 를 선언하는지 함께 묻는다
 *    (이 레포는 F02 링크가 매출 대시보드를 가리키던 것을 그렇게 놓쳤다).
 *
 * 파라미터 표기(`store_id` vs `storeId`)의 정합성은 웹에서 확인할 수 없다 —
 * 백엔드 OpenAPI 와 대조하는 `test/harness/test_feature_screen_param_parity.py` 가 맡는다.
 */

const APP = join(process.cwd(), 'app');

function pageOf(href: string): string {
  return join(APP, ...href.replace(/^\//, '').split('/'), 'page.tsx');
}

describe('기능 화면 레지스트리', () => {
  it('열거가 비어 있지 않다', () => {
    expect(FEATURE_SCREENS.length).toBe(6);
  });

  it('feature · href · screen 이 각각 중복되지 않는다', () => {
    for (const key of ['feature', 'href', 'screen'] as const) {
      expect(new Set(FEATURE_SCREENS.map((item) => item[key])).size, key).toBe(6);
    }
  });

  it('① 모든 링크 대상 화면이 실재한다', () => {
    for (const screen of FEATURE_SCREENS) {
      expect(existsSync(pageOf(screen.href)), `${screen.feature}: ${screen.href} 없음`).toBe(true);
    }
  });

  it('② 그 화면이 **이 기능의** 화면이다 — 설계 ID 대조', () => {
    for (const screen of FEATURE_SCREENS) {
      const source = readFileSync(pageOf(screen.href), 'utf8');
      expect(source, `${screen.href} 가 ${screen.screen} 을 선언하지 않는다`).toContain(screen.screen);
      // 기능 코드도 함께 — ID 만 맞고 다른 기능을 로드하면 ②가 뚫린다.
      expect(source, `${screen.href} 가 ${screen.feature} 를 쓰지 않는다`).toContain(screen.feature);
    }
  });

  it('🔒 entitlements 가 돌려주는 기능이 전부 화면을 가진다 — 누를 수 없는 항목 방지', () => {
    for (const feature of ['F05', 'F06', 'F07', 'F08', 'F09', 'F10']) {
      expect(featureScreenOf(feature), `${feature}(${featureLabel(feature)}) 화면이 없다`).not.toBeNull();
    }
  });

  it('🔒 `/store` 가 레지스트리로 링크한다 — 하드코딩 금지', () => {
    const store = readFileSync(join(APP, 'store', 'page.tsx'), 'utf8');
    /*
      🔴 종전에는 `toContain('featureScreenOf')` 였다. 그것은 **함수 이름 하나**를 지켰을
         뿐이라, 2026-08-26 에 화면이 `featureDestination`(그 함수를 안에서 부르는 합성
         레지스트리)으로 바뀌자 곧바로 빨개졌다 — 지키려던 사실은 그대로인데.
      🔒 이름 대신 **사실**을 센다: 화면 소스에 `/store/...` 경로 리터럴이 없어야 한다.
    */
    expect(store).toMatch(/feature-(screens|destinations)/);
    expect(store).toContain('<Link');
    const hardcoded = [...store.matchAll(/['"]\/store\/[a-z-]+['"]/g)].map((m) => m[0]);
    expect(hardcoded, `화면이 경로를 손으로 적는다: ${hardcoded.join(', ')}`).toEqual([]);
  });

  it('🔒 위 검사가 공허하지 않다 — 리터럴이 있으면 잡는다 (양성 대조)', () => {
    const fake = `<Link href="/store/margin">마진</Link>`;
    expect([...fake.matchAll(/['"]\/store\/[a-z-]+['"]/g)]).toHaveLength(1);
  });

  it('질의문자열이 기능마다 올바른 표기를 쓴다', () => {
    const margin = featureScreenOf('F05')!;
    expect(featureQuery(margin, 'S1', '2026-08-17')).toEqual({ store_id: 'S1', date: '2026-08-17' });
    const inquiries = featureScreenOf('F08')!;
    // 🔒 표기가 다르다. 하나로 통일하면 한쪽이 422 가 된다.
    expect(featureQuery(inquiries, 'S1', '2026-08-17')).toEqual({ storeId: 'S1' });
  });
});
