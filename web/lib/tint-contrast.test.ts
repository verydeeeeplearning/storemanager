import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { cssRules, resolveVars } from './css-tokens';

/**
 * 틴트 면 위의 글자가 AA(4.5:1)를 넘는가 — 글자 규칙과 면 규칙을 쌍으로 계산한다
 * (리뷰 2026-09-15).
 *
 * 🔴 **왜 이 파일이 생겼나.** 2026-09-14 에 고객사 시연 팔레트를 마이파이소 값으로 되돌리면서
 *    `--sub` 가 흰 배경 기준 값(`#6b7280`)으로 돌아갔다. `#6b7280` 은 흰 배경과 `--paper` 에서는
 *    AA 를 넘지만, 상태 틴트와 `--brand-bg` 위에서는 3.96~4.40:1 이다. 반면 틴트 안의 보조 글자
 *    규칙은 시연 팔레트 시절에 만들어져 `--sub` 를 그대로 썼고, 되돌림 뒤 여러 화면이 AA 에
 *    미달했다. 기존 센서는 `--sub` 를 흰 배경과 `--paper` 에서만 계산했다. 또한 axe 는 페이지를
 *    연 직후 상태만 측정하므로, 선택 행, 펼친 상세, 열린 목록처럼 클릭 뒤에 나타나는 틴트를
 *    측정하지 않는다.
 *
 * 🔒 **면 색은 이 파일에 적지 않고 면 규칙의 `background` 선언에서 읽는다.** 따라서 토큰 값이나
 *    면 규칙이 바뀌면 이 검사가 새 값으로 다시 계산한다.
 *
 * ⚠️ 쌍 목록은 JSX 중첩을 대신 확인하지 않는다. 새 틴트 면 안에 보조 글자를 놓으면 여기에
 *    쌍을 추가해야 한다(`globals.css` 의 `--sub-on-tint` 주석).
 */

const css = readFileSync(join(process.cwd(), 'app/globals.css'), 'utf8');

const SELECTED_ROW = ".tbl tr[data-selected='true']";
const PROPOSAL_CARD = ".asst-card[data-kind='proposal']";

/** [글자 규칙, 그 글자를 담는 틴트 면 규칙] */
const TINTED_TEXT: readonly (readonly [string, string])[] = [
  ['.briefing-normal span', '.briefing-normal'],
  ['.pos-storepick-list button[aria-current] .reg-hint', '.pos-storepick-list button[aria-current]'],
  [`${SELECTED_ROW} .tbl-sub`, SELECTED_ROW],
  [`${SELECTED_ROW} .approval-basis dt`, SELECTED_ROW],
  [`${SELECTED_ROW} .approval-basis dd[data-wait='aging']`, SELECTED_ROW],
  [`${SELECTED_ROW} .tbl-grace`, SELECTED_ROW],
  [`${SELECTED_ROW} .tbl-warn:not([role='alert'])`, SELECTED_ROW],
  [`${SELECTED_ROW} .chart-heat[data-tone='none']`, SELECTED_ROW],
  ['.margin-line-refs dt', '.margin-line-detail'],
  ['.margin-line-refs code', '.margin-line-detail'],
  ['.deep-state--gated .deep-state-hint', '.deep-state--gated'],
  ['.sched-gaps .reg-hint', '.sched-gaps'],
  ['.sched-blockers .reg-hint', '.sched-blockers'],
  ['.reg-skeleton .reg-hint', '.reg-skeleton'],
  ['.reg-similar .reg-hint', '.reg-similar'],
  [`${PROPOSAL_CARD} .asst-evi-toggle`, PROPOSAL_CARD],
  [`${PROPOSAL_CARD} .asst-evi-cue`, PROPOSAL_CARD],
  [`${PROPOSAL_CARD} .asst-evi-links a`, PROPOSAL_CARD],
  ['.asst-send:disabled', '.asst-send:disabled'],
  ['.urgent-interrupt .reg-hint', '.urgent-interrupt'],
];

function channel(value: number): number {
  const c = value / 255;
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

function luminance(hex: string): number {
  const full = hex.length === 4 ? `#${[...hex.slice(1)].map((c) => c + c).join('')}` : hex;
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(full.slice(i, i + 2), 16));
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

function contrast(a: string, b: string): number {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (high + 0.05) / (low + 0.05);
}

function isHex(value: string | null): value is string {
  return value !== null && /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.test(value);
}

/**
 * 선택자 목록에 `selector` 가 정확히 들어 있는 규칙들 가운데 **마지막** 선언을 읽는다.
 * 같은 선택자끼리는 뒤에 온 규칙이 이기기 때문이다. `var()` 는 `:root` 값으로 되푼다.
 */
function declared(selector: string, property: 'color' | 'background'): string | null {
  const pattern =
    property === 'color'
      ? /(?:^|;)\s*color\s*:\s*([^;]+)/
      : /(?:^|;)\s*background(?:-color)?\s*:\s*([^;]+)/;
  let value: string | null = null;
  for (const rule of cssRules(css)) {
    if (!rule.selector.split(',').map((part) => part.trim()).includes(selector)) continue;
    const match = rule.body.match(pattern);
    if (match) value = match[1].trim();
  }
  return value === null ? null : resolveVars(css, value).trim();
}

describe('틴트 면 위의 글자는 AA(4.5:1)를 넘는다', () => {
  for (const [text, surface] of TINTED_TEXT) {
    it(`${text} (면: ${surface})`, () => {
      const fg = declared(text, 'color');
      const bg = declared(surface, 'background');
      expect(isHex(fg), `${text} 의 color 선언을 hex 로 읽지 못했다: ${fg}`).toBe(true);
      expect(isHex(bg), `${surface} 의 background 선언을 hex 로 읽지 못했다: ${bg}`).toBe(true);
      expect(contrast(fg as string, bg as string), `${text} on ${surface}`).toBeGreaterThanOrEqual(4.5);
    });
  }

  it('`--sub-on-tint` 는 상태 틴트 6종과 `--brand-bg`, `--notice-bg` 위에서 4.5:1 을 넘는다', () => {
    const text = resolveVars(css, 'var(--sub-on-tint)').trim();
    expect(isHex(text), `--sub-on-tint 를 hex 로 읽지 못했다: ${text}`).toBe(true);
    for (const surface of [
      '--st-user-bg',
      '--st-sys-bg',
      '--st-wait-bg',
      '--st-done-bg',
      '--st-error-bg',
      '--st-policy-bg',
      '--brand-bg',
      '--notice-bg',
    ]) {
      const bg = resolveVars(css, `var(${surface})`).trim();
      expect(isHex(bg), `${surface} 를 hex 로 읽지 못했다: ${bg}`).toBe(true);
      expect(contrast(text, bg), `--sub-on-tint on ${surface}`).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('🔒 양성 대조 — 계산기가 되돌림 직후의 조합(틴트 위 `#6b7280`)을 미달로 계산한다', () => {
    expect(contrast('#6b7280', '#fee2e2')).toBeLessThan(4.5);
    expect(contrast('#565e6b', '#fee2e2')).toBeGreaterThanOrEqual(4.5);
    expect(contrast('#fff', '#ffffff')).toBe(1);
  });
});
