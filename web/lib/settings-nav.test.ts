import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { SETTINGS_ENTRIES, blockedEntries, readyEntries } from '@/lib/settings-nav';

/**
 * 설정 허브가 **실재하고 올바른** 화면을 가리키는가 (PLAN_49 M3 · 데모 `W-SET`).
 *
 * 🔒 존재 검사만으로는 부족하다. `hasOwn(registry, key)` 류는 **대상이 있는지**만 묻고,
 *    두 화면 다 렌더되면 눌러 봐도 404 가 안 난다 — 이 레포는 F02 링크가 매출 대시보드를
 *    가리키는 것을 그렇게 놓친 적이 있다. 그래서 여기서는 ①`page.tsx` 실재 ②그 파일이
 *    **자기 화면 ID**(`W-STORES` 등)를 선언하는지를 **둘 다** 묻는다.
 *
 * 🔒 막힌 항목은 *"준비 중"* 으로 끝나면 안 된다. 사유와 **해제 조건**을 함께 요구한다 —
 *    `/store` 게이트 허브가 이미 그 규칙을 지키고 있다(숨기면 "없는 기능"이 된다).
 */

const APP = join(process.cwd(), 'app');

function pageOf(href: string): string {
  return join(APP, ...href.replace(/^\//, '').split('/'), 'page.tsx');
}

describe('설정 허브 레지스트리', () => {
  it('열거가 비어 있지 않다', () => {
    // 0건이면 아래 전부가 공허하게 통과한다.
    expect(SETTINGS_ENTRIES.length).toBeGreaterThanOrEqual(5);
    expect(readyEntries().length).toBeGreaterThanOrEqual(4);
  });

  it('id 와 href 가 중복되지 않는다', () => {
    expect(new Set(SETTINGS_ENTRIES.map((e) => e.id)).size).toBe(SETTINGS_ENTRIES.length);
    expect(new Set(SETTINGS_ENTRIES.map((e) => e.href)).size).toBe(SETTINGS_ENTRIES.length);
  });

  it('① 모든 링크 대상 화면이 실재한다', () => {
    for (const entry of SETTINGS_ENTRIES) {
      expect(existsSync(pageOf(entry.href)), `${entry.id}: ${entry.href} 화면이 없다`).toBe(true);
    }
  });

  it('② 그 화면이 **이 항목의** 화면이다 — 설계 ID 대조', () => {
    for (const entry of SETTINGS_ENTRIES) {
      const source = readFileSync(pageOf(entry.href), 'utf8');
      expect(source, `${entry.href} 가 ${entry.screen} 을 선언하지 않는다`).toContain(entry.screen);
    }
  });

  it('🔒 설계 ID 대조가 공허하지 않다 — 서로 다른 ID 를 쓴다', () => {
    // 전부 같은 문자열이면 ②가 아무것도 구분하지 못한다.
    expect(new Set(SETTINGS_ENTRIES.map((e) => e.screen)).size).toBe(SETTINGS_ENTRIES.length);
  });

  it('막힌 항목은 사유와 해제 조건을 **둘 다** 말한다', () => {
    const blocked = blockedEntries();
    expect(blocked.length).toBeGreaterThan(0); // W-MEMBERS 가 실제로 막혀 있다
    for (const entry of blocked) {
      expect(entry.state.kind).toBe('blocked');
      if (entry.state.kind !== 'blocked') continue;
      expect(entry.state.reason.length, `${entry.id}: 사유가 비었다`).toBeGreaterThan(10);
      expect(entry.state.unblock.length, `${entry.id}: 해제 조건이 비었다`).toBeGreaterThan(10);
      expect(entry.state.reason).not.toBe(entry.state.unblock);
    }
  });

  it('🔒 허브 화면이 모든 항목을 링크한다 — 고아 없음', () => {
    const hub = readFileSync(join(APP, 'settings', 'page.tsx'), 'utf8');
    // 레지스트리를 순회해 그리므로 하드코딩 링크가 아니어야 한다.
    expect(hub).toContain('SETTINGS_ENTRIES');
    expect(hub).not.toContain('PendingWiring');
  });

  it('🔒 준비된 항목은 실제 상류 경로를 명시한다', () => {
    for (const entry of readyEntries()) {
      expect(entry.upstream, `${entry.id}: 상류 경로가 없다`).toMatch(/^\/api\//);
    }
  });
});
