import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { NAV_ORDER, primaryNav } from '@/lib/nav';

/**
 * 웹 1차 내비가 **디자인 정본과 어긋나지 않는지** 본다 (PLAN_49 M1.2).
 *
 * 정본은 `archive/prototypes/데모웹앱/웹버전/index.html` 의 `NAVITEMS` 다. 우리가 메뉴를
 * 지어내거나, 디자인이 메뉴를 바꿨는데 코드가 모르는 상태를 여기서 잡는다.
 *
 * 🔒 **직원 표면이 내비에 있으면 실패다.** `_설계브리프` §6-1 이 점주 표면과 직원 표면
 *    사이의 직접 이동 링크를 금지하고, §4.1 이 직원을 웹버전에서 제외했다.
 */

const ROOT = join(process.cwd(), '..');
const DEMO = join(ROOT, 'archive', 'prototypes', '데모웹앱', '웹버전', 'index.html');

/** 데모 `NAVITEMS` → [{screen, label}] (선언 순서 유지). */
function demoNavItems(source: string): { screen: string; label: string }[] {
  const start = source.indexOf('const NAVITEMS=');
  if (start < 0) return [];
  const block = source.slice(start, source.indexOf('];', start));
  return [...block.matchAll(/\{id:'(W-[A-Z0-9]+)',[^}]*?t:'([^']+)'/g)].map((match) => ({
    screen: match[1],
    label: match[2].trim(),
  }));
}

const demo = demoNavItems(readFileSync(DEMO, 'utf8'));

describe('디자인 정본과의 대조', () => {
  it('🔒 공허한 통과 방지 — 데모에서 내비를 실제로 읽어냈다', () => {
    // 파서가 빈 배열을 주면 아래 비교들이 전부 자동 통과한다.
    expect(demo.length, '데모 NAVITEMS 파싱 실패').toBe(6);
    expect(demo[0]).toEqual({ screen: 'W-TODAY', label: '오늘' });
  });

  it('내비 파서가 다른 문자열에서는 아무것도 찾지 못한다', () => {
    expect(demoNavItems('const OTHER=[{id:"W-X"}];')).toEqual([]);
  });

  it('항목 수·순서·라벨이 데모와 같다', () => {
    expect(primaryNav.map((item) => item.screen)).toEqual(demo.map((item) => item.screen));
    expect(primaryNav.map((item) => item.label)).toEqual(demo.map((item) => item.label));
  });

  it('NAV_ORDER 가 실제 배열 순서와 어긋나지 않는다', () => {
    expect(primaryNav.map((item) => item.key)).toEqual([...NAV_ORDER]);
  });
});

describe('라우트 무결성', () => {
  it('모든 내비 항목에 실제 페이지가 있다', () => {
    // 데모 `verify.js` 의 "링크 무결성 — data-go 대상이 전부 해소" 검사에 대응한다.
    expect(primaryNav.length).toBeGreaterThan(0);
    for (const item of primaryNav) {
      const page = join(process.cwd(), 'app', item.key, 'page.tsx');
      expect(existsSync(page), `${item.href} 에 대응하는 페이지가 없다: ${page}`).toBe(true);
    }
  });

  it('href 가 key 와 일치한다', () => {
    for (const item of primaryNav) expect(item.href).toBe(`/${item.key}`);
  });

  it('🔒 공허한 통과 방지 — 존재하지 않는 라우트는 실제로 없다고 나온다', () => {
    expect(existsSync(join(process.cwd(), 'app', 'no-such-route', 'page.tsx'))).toBe(false);
  });
});

describe('아이콘 규약', () => {
  // 🔴 **2026-08-25 개정.** 종전 두 계약은 *"J 세트가 6종뿐이라 셋은 이모지"* 를 고정하고
  //    있었다. 그 전제가 틀렸다 — 정본 UI 아이콘 세트 28종에 `bell`·`register`·`settings` 가
  //    전부 있다(PLAN_55 §0.4). 계약이 결함을 지키고 있었으므로 계약을 바꾼다.

  it('전 항목이 정본 UI 아이콘을 갖는다 — 이모지 0', () => {
    /*
      🔴 `등록 진행` 이 `grant` 였다 (리뷰 F-11). 그 글리프의 뜻은 **지원사업 공고**이고
         그 화면은 `/store/grants` 로 따로 있다 — 같은 그림이 두 곳을 가리켰다. 근인은
         어휘 28종에 등록·결제·계정 글리프가 **없던 것**이라 셋을 새로 그려 넣었다.
      🔒 뜻이 갈리는 공유는 `icon-vocab.test.ts` 가 상시로 센다. 여기서는 목록 자체를
         못박아 **모르는 새 바뀌는 것**을 막는다(둘은 다른 질문이다).
    */
    expect(primaryNav.map((item) => item.icon)).toEqual([
      'today',
      'bell',
      'ops',
      'store',
      'register',
      'settings',
    ]);
  });

  it('🔒 아이콘이 한 계통이다 — 마스코트 심볼을 섞지 않는다', () => {
    for (const item of primaryNav) {
      // J 타일(64px 컬러)과 24px 스트로크를 한 줄에 두면 혼재가 된다. 옛 필드가
      // 되살아나는 것을 막는다.
      expect(item, `${item.key} 에 옛 필드가 남아 있다`).not.toHaveProperty('symbol');
      expect(item, `${item.key} 에 옛 필드가 남아 있다`).not.toHaveProperty('emoji');
    }
  });

  it('🔒 공허한 통과 방지 — 아이콘 이름은 실재하는 심볼이다', () => {
    const sprite = readFileSync(join(process.cwd(), 'components/IconSprite.tsx'), 'utf8');
    for (const item of primaryNav) {
      expect(sprite, `#ic-${item.icon} 심볼이 스프라이트에 없다`).toContain(`id="ic-${item.icon}"`);
    }
    // 존재 검사가 무엇이든 통과시키지 않음을 확인한다.
    expect(sprite).not.toContain('id="ic-no-such-icon"');
  });
});

describe('역할 경계', () => {
  it('🔒 직원(OPERATOR) 표면이 내비에 없다', () => {
    // `_설계브리프` §4.1 — 직원은 모바일 전용이고 웹버전에서 제외된다.
    const staffish = /staff|직원|checklist|attendance|출퇴근|체크리스트/i;
    for (const item of primaryNav) {
      expect(staffish.test(item.key), `${item.key} 가 직원 표면처럼 보인다`).toBe(false);
      expect(staffish.test(item.label), `${item.label} 이 직원 표면처럼 보인다`).toBe(false);
    }
  });

  it('🔒 공허한 통과 방지 — 그 정규식은 실제로 직원 표면을 잡아낸다', () => {
    const staffish = /staff|직원|checklist|attendance|출퇴근|체크리스트/i;
    expect(staffish.test('staff')).toBe(true);
    expect(staffish.test('출퇴근')).toBe(true);
    expect(staffish.test('오늘')).toBe(false);
  });
});
