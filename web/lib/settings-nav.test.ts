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

  /**
   * 🔴 **2026-08-17: 막힌 항목이 0건이 됐다.** `F0` 초대 백엔드가 생겨 `W-MEMBERS` 가
   * 열렸고, 그 순간 이 검사는 **공허해졌다** — 순회할 것이 없으면 어떤 단언도 참이다.
   * 원래 있던 `expect(blocked.length).toBeGreaterThan(0)` 가 그것을 막으려던 가드였고,
   * 실제로 빨개져서 이 사실을 알렸다. **그 가드를 지우고 끝내지 않는다.**
   *
   * 대신 모양 검사는 남기고 **양성 대조**로 그 검사가 실제로 작동함을 증명한다
   * ([[register-gaps-as-sensors]] — 열거 0건이면 전부 공허하므로 대조가 필수다).
   */
  function assertBlockedShape(entry: (typeof SETTINGS_ENTRIES)[number]): void {
    expect(entry.state.kind).toBe('blocked');
    if (entry.state.kind !== 'blocked') return;
    expect(entry.state.reason.length, `${entry.id}: 사유가 비었다`).toBeGreaterThan(10);
    expect(entry.state.unblock.length, `${entry.id}: 해제 조건이 비었다`).toBeGreaterThan(10);
    expect(entry.state.reason).not.toBe(entry.state.unblock);
  }

  it('막힌 항목은 사유와 해제 조건을 **둘 다** 말한다', () => {
    for (const entry of blockedEntries()) assertBlockedShape(entry);
  });

  it('🔒 위 검사가 실제로 작동한다 — 양성 대조', () => {
    // 사유·해제조건이 부실한 항목을 넣으면 반드시 실패해야 한다. 이것이 없으면
    // "막힌 항목 0건" 인 동안 위 테스트는 무엇을 넣어도 통과한다.
    expect(() =>
      assertBlockedShape({
        id: 'synthetic',
        screen: 'X',
        href: '/x',
        label: 'x',
        description: 'x',
        upstream: null,
        state: { kind: 'blocked', reason: '짧음', unblock: '짧음' },
      }),
    ).toThrow();
  });

  it('막힌 항목이 없다면 모두 상류가 있다 — 조용한 반쪽 상태를 막는다', () => {
    // `blocked` 도 아니고 `upstream` 도 없는 항목은 "열렸다고 적혀 있는데 부를 데가 없는"
    // 상태다. `/store` 가 정확히 그렇게 됐던 적이 있다(잠금 목록만 그리고 진입 링크 0개).
    for (const entry of SETTINGS_ENTRIES) {
      if (entry.state.kind === 'ready') {
        expect(entry.upstream, `${entry.id}: ready 인데 상류가 없다`).not.toBeNull();
      }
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
