import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { resolveVars, stripComments } from './css-tokens';

/**
 * 형태·조판 규약 (2026-08-21 도입 · 2026-09-14 형태 규칙을 마이파이소 값으로 되돌림).
 *
 * 🔴 **왜 이 파일이 생겼나.** 브랜드 색은 `brand-tokens.test.ts` 가 지키고 있었는데,
 * 화면 인상의 절반은 **색이 아니라 형태와 조판**이었다:
 *   · `.button` 이 `border-radius: 0` 이라 다른 라운드 요소와 형태 기준이 달라졌다.
 *   · `text-transform: uppercase` 가 **한글이 들어오는 셀렉터**에 걸려 있어
 *     `Agent가 진행 중인 일` 이 `AGENT가 진행 중인 일` 로 렌더됐다.
 *   · `letter-spacing: .12em` 은 라틴 소문자용 값이라 한글에서 어절 경계를 지운다.
 * 셋 다 **렌더에 성공하고 스냅샷도 통과**한다 — 사람이 보고 "촌스럽다" 고 말하기
 * 전까지 아무 센서도 울리지 않았다. 그래서 규칙을 코드로 내린다.
 *
 * ⚠️ 이 파일은 **사실**을 검사한다. 문구(프로즈)를 지키지 않는다.
 */

const css = readFileSync(join(process.cwd(), 'app/globals.css'), 'utf8');

/**
 * 주석 제거 + **토큰 해석**.
 *
 * 🔴 해석이 없으면 이 파일의 검사들이 값을 토큰 뒤로 옮기는 순간 전부 실명한다.
 * 2026-08-24 에 `--r-pill` 도입으로 `주요 CTA 는 pill` 검사가 실제로 그렇게 됐다 —
 * `.button` 은 여전히 pill 인데 센서만 `999px` 리터럴을 못 찾아 빨개졌다.
 * 규칙이 깨진 것이 아니라 **센서가 문법 모양으로 대상을 찾고 있었다.**
 *
 * 🔒 주석 제거도 여기서 직접 하지 않는다 — 이 레포에 그 코드가 세 벌 있었고
 * 그중 하나가 이미 같은 버그를 겪었다. 파서는 `css-tokens.ts` 단일 출처다.
 */
const declarations = resolveVars(css, stripComments(css));

/** `{ … }` 선언 블록과 그 앞의 셀렉터. */
function blocks(): { selector: string; body: string }[] {
  const out: { selector: string; body: string }[] = [];
  const re = /([^{}]+)\{([^{}]*)\}/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(declarations))) {
    out.push({ selector: m[1].trim().split('\n').pop()!.trim(), body: m[2] });
  }
  return out;
}

describe('형태: 마이파이소 웹은 버튼 10px, 카드 12px 이다', () => {
  it('🔒 공허한 통과 방지 — 파싱된 선언 블록이 충분히 많다', () => {
    expect(blocks().length).toBeGreaterThan(150);
  });

  it('직각(`border-radius: 0`)을 쓰지 않는다', () => {
    // 마이파이소 화면은 버튼과 카드 모두 라운드다. 직각은 스케일에 없다.
    const offenders = blocks()
      .filter((b) => /border-radius:\s*0(\s*;|\s*$)/.test(b.body))
      .map((b) => b.selector);
    expect(offenders).toEqual([]);
  });

  it('🔒 위 검사가 실제로 잡는지 (양성 대조)', () => {
    const fake = '.x { border-radius: 0; }';
    expect(/border-radius:\s*0(\s*;|\s*$)/.test(fake)).toBe(true);
  });

  it('주요 CTA 는 버튼 라운드(10px)를 쓴다', () => {
    // 셀렉터를 이름으로 못박는다. '어딘가에 10px 이 있다' 는 지워도 통과한다.
    for (const selector of ['.button', '.reg-cta', '.intro-cta', '.oauth-button']) {
      const block = blocks().find((b) => b.selector === selector);
      expect(block, `${selector} 선언이 없다`).toBeDefined();
      expect(block!.body, `${selector} 가 버튼 라운드가 아니다`).toMatch(/border-radius:\s*10px/);
    }
  });

  it('카드와 패널은 카드 라운드(12px)를 쓴다', () => {
    // 🔴 `.login-card` 는 2026-08-21 고객사 시연 스킨이 적용한 18px 을 2026-09-14 되돌림에서
    //    누락한 셀렉터다(2026-09-15 확인). 따라서 셀렉터 이름을 목록에 추가해야 같은 누락을
    //    이 검사가 발견할 수 있다.
    for (const selector of ['.panel', '.case-card', '.hub-card', '.staff-card', '.login-card']) {
      const block = blocks().find((b) => b.selector === selector);
      expect(block, `${selector} 선언이 없다`).toBeDefined();
      expect(block!.body, `${selector} 가 카드 라운드가 아니다`).toMatch(/border-radius:\s*12px/);
    }
  });
});

describe('조판 — 한글에 영문용 규칙을 걸지 않는다', () => {
  it('`text-transform: uppercase` 를 쓰지 않는다', () => {
    // 한글은 대문자가 없어서 이 속성은 **문장 속 라틴 조각만** 대문자로 만든다.
    // 그 결과가 `AGENT가` 같은 반쪽 대문자다.
    const offenders = blocks()
      .filter((b) => /text-transform:\s*uppercase/.test(b.body))
      .map((b) => b.selector);
    expect(offenders).toEqual([]);
  });

  it('🔒 위 검사가 실제로 잡는지 (양성 대조)', () => {
    expect(/text-transform:\s*uppercase/.test('.x { text-transform: uppercase; }')).toBe(true);
  });

  /**
   * 🔒 **허용 목록은 집합 차집합으로 둔다.** "한글이 들어오는 셀렉터" 를 내가 열거하면
   * 그건 검사가 아니라 정의가 된다(그리고 리팩터 때 조용히 빗나간다). 대신 반대로
   * 물어본다 — **양수 자간을 쓰는 셀렉터가 라틴 전용이라고 확인된 것뿐인가.**
   * 새 셀렉터가 자간을 쓰면 목록에 없으므로 실패하고, 그때 사람이 판단한다.
   */
  const LATIN_ONLY_TRACKING = new Set([
    '.nav-label', // 'Workspace'
    '.pos-brand-text small', // 'MY PIE, MY BUSINESS' (브랜드 슬로건)
    '.mobile-nav a small', // '/01' '/02' — 숫자
  ]);

  it('양수 자간은 라틴 전용 라벨에만 쓴다', () => {
    const tracked = blocks()
      .filter((b) => /letter-spacing:\s*\.\d+em/.test(b.body))
      .map((b) => b.selector);
    // 공허한 통과 방지 — 대상이 0건이면 차집합은 언제나 비어 있다.
    expect(tracked.length, '자간 쓰는 셀렉터가 0건 — 셀렉터 파싱이 깨졌다').toBeGreaterThan(0);
    expect(tracked.filter((s) => !LATIN_ONLY_TRACKING.has(s))).toEqual([]);
  });

  it('케이스 상세 제목은 히어로 크기를 쓰지 않는다', () => {
    // `h1` 전역값은 `clamp(48px, 5.4vw, 76px)` 편집디자인 스케일이다. 긴 한글 운영
    // 알림이 76px 로 두 줄 감기면 화면 상단 40%를 제목 하나가 먹는다.
    /*
      🔴 **선택자와 값이 둘 다 옮겨 갔다** (PLAN_59 Phase 9). 태그는 `h1` → `h2`(리뷰 Z-03 —
         문서에 `h1` 이 둘이었다), 값은 `clamp(26px, 2.4vw, 34px)` → `var(--t-h1)`(리뷰 Z-04 —
         스케일 밖 값이었다). **지키려던 사실은 그대로다** — 편집디자인 히어로 크기를 쓰지
         않는다. 그래서 이름을 갈아 끼우지 않고 사실로 다시 적는다
         ([[refactor-blinds-the-sensor]]).

      🔒 값의 *모양*(clamp 인가 단일값인가)을 요구하지 않는다. 요구할 것은 **크기**다 —
         모양을 요구하면 다음 리팩터가 또 이 검사를 실명시킨다.
    */
    const block = blocks().find((b) => b.selector === '.case-hero .case-hero-title');
    expect(block, '.case-hero .case-hero-title 재정의가 없다').toBeDefined();

    /** `clamp(a, …)` 이면 최솟값, 단일 px 면 그 값. */
    const sizeOf = (body: string): number | null => {
      const declared = body.match(/font-size:\s*([^;]+);/)?.[1]?.trim() ?? '';
      const clamped = declared.match(/clamp\(\s*([0-9.]+)px/);
      if (clamped) return Number(clamped[1]);
      const plain = declared.match(/^([0-9.]+)px$/);
      return plain ? Number(plain[1]) : null;
    };

    const size = sizeOf(block!.body);
    expect(size, `크기를 읽지 못했다: ${block!.body}`).not.toBeNull();
    expect(size!).toBeLessThanOrEqual(30);

    // 🔒 양성 대조 — 같은 계산기로 편집디자인 히어로 값을 재면 걸린다.
    expect(sizeOf('font-size: clamp(48px, 5.4vw, 76px);')).toBe(48);
  });
});
