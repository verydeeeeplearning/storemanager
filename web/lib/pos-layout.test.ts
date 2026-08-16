import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * PoS 해상도 매트릭스와 터치 규칙 (PLAN_49 M0 · `prototypes/데모웹앱/README.md`).
 *
 * 왜 단순 반응형이 아닌가: 데모 README 가 *"핵심은 폭이 아니라 **레이아웃 계층 수가
 * 바뀐다**는 점"* 이라고 규정했다. 국내 매장 PoS 는 15" 4:3 터치 패널부터 FHD 외부
 * 모니터까지 폭이 넓고, 같은 화면이 프리셋마다 컬럼 수·사이드바 형태까지 달라진다.
 *
 * | 프리셋 | 해상도 | 사이드바 | 본문 |
 * |---|---|---|---|
 * | PoS 4:3 | 1024×768 | 아이콘 전용 72px | 1컬럼 |
 * | PoS 5:4 | 1280×1024 | 라벨 196px | 2컬럼 |
 * | PoS 와이드 | 1366×768 | 196px | 2컬럼 + 세로 압축 대응 |
 * | FHD | 1920×1080 | 240px | 3컬럼 + 우측 상세 패널 상주 |
 *
 * 🔒 터치 규칙 — 조작 요소 최소 48×48, 주요 CTA 56, 간격 ≥8. **hover 전용 기능 금지**
 * (PoS 는 터치라 hover 가 없다). 가로 스크롤 금지(사이드바 상시 고정 — PoS 에는
 * 하드웨어 뒤로가기가 없다).
 */

const css = readFileSync(join(process.cwd(), 'app/globals.css'), 'utf8');

function tokenValue(name: string, scope: string = css): string | null {
  const match = scope.match(new RegExp(`${name}\\s*:\\s*([^;]+);`));
  return match ? match[1].trim().toLowerCase() : null;
}

/** `from` 위치의 `{` 부터 짝이 맞는 `}` 까지. */
function balanced(from: number): string | null {
  const open = css.indexOf('{', from);
  if (open < 0) return null;
  let depth = 0;
  for (let i = open; i < css.length; i += 1) {
    if (css[i] === '{') depth += 1;
    else if (css[i] === '}') {
      depth -= 1;
      if (depth === 0) return css.slice(open, i);
    }
  }
  return null;
}

/**
 * 같은 쿼리를 쓰는 미디어 블록 **전부**를 이어 붙인다.
 *
 * 🔒 첫 블록만 보면 안 된다 — 이 파일은 같은 브레이크포인트를 두 번 쓴다(토큰 재정의
 *    한 번, 셸 레이아웃 한 번). `indexOf` 하나로 끝내면 뒤 블록의 규칙을 통째로 못 본다.
 */
function mediaBlock(query: string): string | null {
  const found: string[] = [];
  for (let at = css.indexOf(query); at >= 0; at = css.indexOf(query, at + 1)) {
    const block = balanced(at);
    if (block) found.push(block);
  }
  return found.length ? found.join('\n') : null;
}

/** 셀렉터 규칙 본문. 주석 속 언급에 걸리지 않도록 줄머리 셀렉터만 본다. */
function ruleBlock(selector: string, scope: string = css): string | null {
  const match = new RegExp(`(^|\\n)\\s*${selector.replace('.', '\\.')}\\s*\\{`).exec(scope);
  if (!match) return null;
  const from = match.index + match[0].length - 1;
  const open = scope.indexOf('{', from);
  const close = scope.indexOf('}', open);
  return close < 0 ? null : scope.slice(open, close);
}

describe('PoS 터치 규칙', () => {
  it('터치 타깃 토큰을 선언한다', () => {
    expect(tokenValue('--touch-min'), '최소 조작 크기 미선언').toBe('48px');
    expect(tokenValue('--touch-cta'), '주요 CTA 크기 미선언').toBe('56px');
    expect(tokenValue('--touch-gap'), '조작 요소 간격 미선언').toBe('8px');
  });

  it('🔒 가로 스크롤을 허용하지 않는다', () => {
    expect(css).toMatch(/overflow-x\s*:\s*hidden/);
  });
});

describe('PoS 해상도 프리셋', () => {
  it('사이드바 폭과 컬럼 수를 토큰으로 둔다', () => {
    // 컴포넌트가 폭을 직접 알면 프리셋이 늘 때마다 컴포넌트를 고쳐야 한다.
    expect(tokenValue('--rail'), '--rail 미선언').not.toBeNull();
    expect(tokenValue('--content-cols'), '--content-cols 미선언').not.toBeNull();
  });

  it('4:3 (≤1199px) 은 아이콘 전용 72px 사이드바 · 1컬럼', () => {
    const block = mediaBlock('@media (max-width: 1199px)');
    expect(block, 'PoS 4:3 프리셋 미정의').not.toBeNull();
    expect(tokenValue('--rail', block!)).toBe('72px');
    expect(tokenValue('--content-cols', block!)).toBe('1');
  });

  it('FHD (≥1600px) 는 240px 사이드바 · 3컬럼 · 헤더 68 · 본문 16px', () => {
    const block = mediaBlock('@media (min-width: 1600px)');
    expect(block, 'FHD 프리셋 미정의').not.toBeNull();
    expect(tokenValue('--rail', block!)).toBe('240px');
    expect(tokenValue('--content-cols', block!)).toBe('3');
    // 수치 정본 = 데모 `PRESETS` 의 hh·fs.
    expect(tokenValue('--topbar-h', block!)).toBe('68px');
    expect(tokenValue('--font-base', block!)).toBe('16px');
  });

  it('기본값(1200~1599 · PoS 5:4·와이드)은 196px · 2컬럼 · 헤더 64 · 본문 15px', () => {
    const root = css.slice(css.indexOf(':root'), css.indexOf('}', css.indexOf(':root')));
    expect(tokenValue('--rail', root)).toBe('196px');
    expect(tokenValue('--content-cols', root)).toBe('2');
    expect(tokenValue('--topbar-h', root)).toBe('64px');
    expect(tokenValue('--font-base', root)).toBe('15px');
  });

  it('세로 768px 압축에 대응한다 (PoS 와이드 — 헤더 52)', () => {
    // 1366×768 은 폭은 넉넉한데 세로가 짧다 — 헤더를 줄이지 않으면 본문이 안 보인다.
    const block = mediaBlock('@media (max-height: 800px)');
    expect(block, '세로 압축 대응 미정의').not.toBeNull();
    expect(tokenValue('--topbar-h', block!)).toBe('52px');
  });

  it('🔒 본문만 독립 스크롤한다 — 레일·헤더가 밀려 올라가면 홈 도달 경로가 사라진다', () => {
    const content = ruleBlock('.pos-content');
    expect(content, '.pos-content 미정의').not.toBeNull();
    expect(content).toMatch(/overflow\s*:\s*hidden\s+auto/);
  });

  it('🔒 아이콘 전용 레일에서도 라벨이 DOM 에 남는다', () => {
    // `display:none` 이면 스크린리더에 이름 없는 버튼 6개가 남는다.
    const label = ruleBlock('.pos-nav-label', mediaBlock('@media (max-width: 1199px)')!);
    expect(label, '아이콘 전용 프리셋에 라벨 규칙이 없다').not.toBeNull();
    expect(label).not.toMatch(/display\s*:\s*none/);
    // 시각적으로는 반드시 숨겨져야 한다 — 72px 레일에 라벨이 그대로 보이면 넘친다.
    expect(label).toMatch(/clip-path|clip\s*:/);
  });

  it('🔒 공허한 통과 방지 — ruleBlock 이 주석 속 언급에 걸리지 않는다', () => {
    // `.pos-content` 는 주석에도 등장한다. 주석을 규칙으로 잘라내면 위 검사가 헛돈다.
    expect(ruleBlock('.pos-content')).not.toContain('독립 스크롤한다');
    expect(ruleBlock('.no-such-rule')).toBeNull();
  });

  it('🔒 공허한 통과 방지 — mediaBlock 이 실제로 블록을 잘라낸다', () => {
    // 이 헬퍼가 항상 null 을 주면 위 검사들이 전부 "미정의"로 실패하고,
    // 항상 비지 않은 문자열을 주면 전부 통과한다. 둘 다 아님을 확인한다.
    expect(mediaBlock('@media (max-width: 1199px)')).toContain('--rail');
    expect(mediaBlock('@media (min-width: 99999px)')).toBeNull();
  });
});
