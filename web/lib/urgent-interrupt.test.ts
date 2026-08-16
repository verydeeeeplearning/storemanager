import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * 긴급 인터럽트의 **구조 규약** (PLAN_49 M4 · `42` §3 · 데모 `W-TODAY` states).
 *
 * 렌더 테스트로는 잡히지 않는 것들이라 소스를 본다:
 * - **닫기 버튼이 생기면** 안전 인터럽트를 사용자가 끌 수 있게 된다. 닫기 동작은
 *   렌더에 성공하므로 스냅샷도 통과한다.
 * - **배너 순서**가 뒤집히면 결제 안내가 사고 알림을 가린다. 둘 다 렌더되므로
 *   "보이는지"만 보는 테스트는 통과한다.
 */

function source(relative: string): string {
  return readFileSync(join(process.cwd(), relative), 'utf8');
}

function withoutComments(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
}

const banner = withoutComments(source('components/UrgentInterrupt.tsx'));
const today = withoutComments(source('app/today/page.tsx'));

describe('공허한 통과 방지', () => {
  it('주석은 걷히고 실제 코드는 남는다', () => {
    expect(banner).toContain('urgent-interrupt');
    expect(banner).not.toContain('닫기 버튼을 다는 순간');
    expect(today).toContain('UrgentInterrupt');
  });
});

describe('긴급 배너는 끌 수 없다', () => {
  it('🔒 닫기·해제·숨기기 조작이 없다', () => {
    for (const dismiss of ['닫기', '해제', '숨기기', 'onDismiss', 'dismiss', 'onClose']) {
      expect(banner, `안전 인터럽트에 해제 수단이 생겼다: ${dismiss}`).not.toContain(dismiss);
    }
  });

  it('🔒 버튼 자체가 없다 — 링크(진입)만 있다', () => {
    // `<button>` 이 하나라도 생기면 그것이 닫기가 될 수 있는 자리다.
    expect(banner).not.toContain('<button');
    expect(banner).toContain('<Link');
  });

  it('assertive 하게 알린다', () => {
    expect(banner).toContain('role="alert"');
  });
});

describe('신고를 대신하지 않는다', () => {
  it('🔒 119·관계기관 고지가 있다', () => {
    // 사고 접수 화면이 신고처럼 보이면 점주가 실제 신고를 미룬다.
    expect(banner).toContain('119');
    expect(banner).toMatch(/대신하지 않습니다/);
  });

  it('🔒 고지 문구 검사기가 실제로 동작한다 (양성 대조)', () => {
    expect(withoutComments('const x = <p>119 신고를 대신하지 않습니다</p>;')).toContain('119');
    expect(withoutComments('const x = <p>다른 문구</p>;')).not.toContain('119');
  });
});

describe('배너 순서', () => {
  it('🔒 긴급이 유예 안내보다 위다', () => {
    const urgentAt = today.indexOf('<UrgentInterrupt');
    const graceAt = today.indexOf('<GraceBanner');
    expect(urgentAt, '오늘 화면이 긴급 배너를 렌더하지 않는다').toBeGreaterThan(-1);
    expect(graceAt, '오늘 화면이 유예 배너를 렌더하지 않는다').toBeGreaterThan(-1);
    expect(urgentAt, '결제 안내가 사고 알림을 가린다').toBeLessThan(graceAt);
  });
});

describe('자동 종결은 숨기지 않는다', () => {
  it('🔒 오늘 화면이 자동 종결 구획을 갖는다 (L4 투명 노출)', () => {
    expect(today).toContain('auto-closed');
    expect(today).toContain('숨기지 않고');
  });

  it('🔒 모를 때 0 으로 말하지 않는다', () => {
    expect(today).toContain('확인하지 못했습니다');
  });
});
