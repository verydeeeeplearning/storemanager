import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * 마스코트 스프라이트가 원본 디자인 에셋과 어긋나지 않는가 (PLAN_49 M0).
 *
 * `components/BrandSprite.tsx` 는 **생성물**이다. 생성물에 drift 검사가 없으면 원본이
 * 바뀌어도 아무도 모르고, 화면에는 옛 마크가 계속 뜬다. B10 팔레트 확정이 바로 그
 * 시나리오다 — 디자인이 SVG 를 고쳐도 앱은 그대로다.
 *
 * 🔒 브랜드 hex 가 이 파일에 들어 있는 것은 **의도적이다.** 색의 소유자는
 * `archive/design/캐릭터/svg/` 이고, 앱 스타일링 토큰(`globals.css`)과는 다른 계통이다.
 * 그래서 `brand-tokens.test.ts` 의 하드코딩 금지에서 생성물만 예외로 둔다.
 */

const SPRITE = join(process.cwd(), 'components/BrandSprite.tsx');

/**
 * `_설계브리프` §2 가 자리를 지정한 에셋.
 *
 * 마스코트 5종 + J 서비스 아이콘 3종. J 세트는 6종(dashboard·inventory·schedule·payroll·
 * insight·support)이지만 **내비가 쓰는 셋만** 싣는다 — 안 쓰는 심볼을 넣으면 문서에
 * gradient 정의만 늘고 쓰이지 않는다.
 */
const REQUIRED = [
  'brand-mark',
  'brand-lockup',
  'brand-wave',
  'brand-thumbsup',
  'brand-shrug',
  'brand-today',
  'brand-store',
  'brand-ops',
];

describe('브랜드 스프라이트', () => {
  it('원본 SVG 와 일치한다 (drift 없음)', () => {
    // 생성기의 --check 를 그대로 쓴다. 검사 로직이 두 곳이면 한쪽만 고쳐진다.
    expect(() =>
      execFileSync('node', ['scripts/build-brand-sprite.mjs', '--check'], {
        cwd: process.cwd(),
        stdio: 'pipe',
      }),
    ).not.toThrow();
  });

  it('설계가 지정한 심볼을 모두 담는다', () => {
    const sprite = readFileSync(SPRITE, 'utf8');
    for (const id of REQUIRED) {
      expect(sprite, `#${id} 누락`).toContain(`id="${id}"`);
    }
  });

  it('심볼마다 viewBox 가 있다 (크기 대응 불가 방지)', () => {
    const sprite = readFileSync(SPRITE, 'utf8');
    const symbols = sprite.match(/<symbol[^>]*>/g) ?? [];
    expect(symbols.length, '심볼이 하나도 없다').toBe(REQUIRED.length);
    for (const symbol of symbols) {
      expect(symbol, `viewBox 없는 심볼: ${symbol}`).toMatch(/viewBox="/);
    }
  });

  it('🔒 스크린리더 문자열을 정규화한다 — 폐기 표기가 남지 않는다', () => {
    // 원본 aria-label 은 `MyPieSo` 다. 그대로 두면 시각장애 사용자에게 폐기된 이름이 읽힌다.
    const sprite = readFileSync(SPRITE, 'utf8');
    expect(sprite).not.toContain('MyPieSo');
    expect(sprite).toContain('마이파이소');
  });

  it('🔒 줄바꿈은 drift 가 아니다 — CRLF 체크아웃에서도 통과한다', () => {
    // 생성기는 LF 로 쓰지만 git 은 Windows 에서 CRLF 로 준다(`core.autocrlf`).
    // 정규화 전에는 이 검사가 **Windows 에서 항상 빨갛고 Linux CI 에서만 통과**했다
    // (2026-08-17 실측: 재생성 후 `git diff` 0줄인데 --check 실패). 상시 빨간 게이트는
    // 진짜 drift 를 가린다.
    //
    // 🔒 CI 는 리눅스라 파일이 LF 다 — 그냥 --check 를 부르면 정규화를 되돌려도
    // **그린이다.** 그래서 여기서 CRLF 를 **직접 만들어** 확인한다. 이 회귀를 잡을 수
    // 있는 곳은 이 테스트뿐이다.
    const { writeFileSync } = require('node:fs') as typeof import('node:fs');
    const original = readFileSync(SPRITE, 'utf8');
    try {
      const crlf = original.replace(/\r\n/g, '\n').replace(/\n/g, '\r\n');
      expect(crlf, 'CRLF 변환이 아무것도 안 바꿨다 — 대조가 공허하다').toContain('\r\n');
      writeFileSync(SPRITE, crlf, 'utf8');
      expect(() =>
        execFileSync('node', ['scripts/build-brand-sprite.mjs', '--check'], {
          cwd: process.cwd(),
          stdio: 'pipe',
        }),
      ).not.toThrow();
    } finally {
      writeFileSync(SPRITE, original, 'utf8');
    }
  });

  it('🔒 공허한 통과 방지 — 원본을 건드리면 drift 검사가 실제로 실패한다', () => {
    // 위 drift 검사가 항상 통과하는 껍데기가 아님을 확인한다.
    const original = readFileSync(SPRITE, 'utf8');
    try {
      const { writeFileSync } = require('node:fs') as typeof import('node:fs');
      writeFileSync(SPRITE, original.replace('id="brand-mark"', 'id="brand-mark-x"'), 'utf8');
      expect(() =>
        execFileSync('node', ['scripts/build-brand-sprite.mjs', '--check'], {
          cwd: process.cwd(),
          stdio: 'pipe',
        }),
      ).toThrow();
    } finally {
      const { writeFileSync } = require('node:fs') as typeof import('node:fs');
      writeFileSync(SPRITE, original, 'utf8');
    }
  });
});
