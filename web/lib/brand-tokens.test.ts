import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { cssRules, stripComments, tokenValue as sharedTokenValue } from './css-tokens';

/**
 * 마이파이소 브랜드 팔레트가 **한곳에만** 있는가 (PLAN_49 M0 · `22` §6-5 · `_설계브리프` §1).
 *
 * 🔴 2026-08-16 토큰명 정정 — `--brand-deep`/`--brand-tint` 는 이 레포가 임의로 붙인
 * 이름이었다. 정본은 **`--brand-dark`/`--brand-bg`** 다(`22` §6-5 승계 · 불변).
 * 이름이 다르면 설계 문서를 보고 온 사람이 토큰을 못 찾아 **또 하나를 만든다.**
 *
 * 🔒 그리고 D7의 다른 절반을 지킨다 — **"상태 의미색과 브랜드 컬러는 분리 유지"**.
 * `_설계브리프` §1: *"주황 CTA와 '대기(amber)' 배지가 같은 화면에 놓일 때 색이 붙어
 * 보이지 않도록"*. 상태색에 브랜드 값이 들어가면 "경고"와 "우리 색"이 같아져 둘 다
 * 의미를 잃는다.
 */

function walk(dir: string): string[] {
  let entries: string[];
  try {
    entries = readdirSync(dir);
  } catch {
    return [];
  }
  const files: string[] = [];
  for (const entry of entries) {
    if (entry === 'node_modules' || entry.startsWith('.')) continue;
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) files.push(...walk(full));
    else if (/\.(tsx?|css)$/.test(entry)) files.push(full);
  }
  return files;
}

const CSS_PATH = join(process.cwd(), 'app/globals.css');
const css = readFileSync(CSS_PATH, 'utf8');

/**
 * `_설계브리프` §1 — 이름과 값 모두 정본이다.
 *
 * 🔴 **`demo/cheongsolro9` 브랜치에서 값만 청솔로9 오렌지로 교체했다**(2026-08-21).
 * 이름(`--brand`/`--brand-dark`/`--brand-bg`)과 이 센서의 역할은 그대로다 — 값이
 * `:root` 밖으로 새는 것을 계속 막는다. **센서를 지우지 않은 이유가 그것이다.**
 * `main` 복귀 시 `#d97757`/`#c15f3c`/`#fbefe9` 로 되돌린다.
 *
 * 🔴 **2026-08-21 값 정정** — 첫 채택값 `#cd562b` 는 히어로 **제품컷의 스튜디오
 * 배경**에서 픽셀을 뽑은 것이라 브랜드색이 아니었다. 정본은 웹 KV 헤드라인과 기본
 * pill CTA 가 쓰는 `#e44812` 다(`10_UIUX_진단_개선계획` §1.2 실측표).
 */
const BRAND = {
  '--brand': '#e44812',
  '--brand-dark': '#c73f10',
  '--brand-bg': '#fdf0e9',
};

/**
 * 색 리터럴이 `:root` 밖에 남아도 되는 선택자 (PLAN_59 Phase 9 · 리뷰 F-07).
 *
 * 🔒 전부 **구 `[surface]` 프로토타입 셸**과 **로그인 히어로**다. 전자는 제품 표면이
 *    아니고(AGENTS.md), 후자는 브랜드가 처음 말을 거는 자리라 어두운 것이 의도다
 *    (`_설계브리프` §2). `design-tokens.test.ts` 의 어두운-면 허용 목록과 같은 취지다.
 *
 * ⚠️ **여기에 이름을 더하기 전에 물어라 — 그 선택자가 제품 표면인가?** `.pos-*` 는
 *    제품이고 `.nav`·`.sidebar`·`.mobile-*` 는 프로토타입이다. 이름이 닮아서 실제로
 *    한 번 헷갈렸다(`.pos-nav a:hover` 를 잔여로 묶을 뻔했다 — 지금은 `--rail-hover`).
 */
const LITERAL_SELECTORS = [
  '.sidebar',
  '.nav-label',
  '.nav a',
  '.nav a:hover',
  '.nav a[data-active="true"]',
  '.sidebar-foot',
  '.sidebar-foot strong',
  '.avatar',
  '.login-story',
  '.login-story p',
  '.login-story small',
  '.mobile-appbar',
  '.menu-control',
  '.mobile-menu',
  '.mobile-menu::backdrop',
  '.mobile-nav a',
  '.mobile-nav a small',
  '.mobile-nav a[data-active="true"]',
  '.mobile-menu-foot',
  '.actions',
] as const;

/**
 * 웜 뉴트럴 — 청솔로9 매장 인테리어 실측(웜 스톤 `#d3baa3` · 오트밀 `#bbab9b` ·
 * 오크 `#946f4e`) 계열로 맞춘 값. 브랜드 토큰은 아니지만 **대비 검증 대상**이다.
 */
const NEUTRAL = {
  '--ink': '#1c1815',
  '--sub': '#6f6862',
  '--paper': '#faf7f3',
};

/** `_설계브리프` §1 상태 의미색 6종 — fg/bg 쌍. */
const STATE = {
  '--st-user-fg': '#1d4ed8',
  '--st-user-bg': '#dbeafe',
  '--st-sys-fg': '#374151',
  '--st-sys-bg': '#f3f4f6',
  '--st-wait-fg': '#b45309',
  '--st-wait-bg': '#fef3c7',
  '--st-done-fg': '#15803d',
  '--st-done-bg': '#dcfce7',
  '--st-error-fg': '#b91c1c',
  '--st-error-bg': '#fee2e2',
  '--st-policy-fg': '#6d28d9',
  '--st-policy-bg': '#ede9fe',
};

/**
 * 🔴 **주석을 걷어내고 읽는다.** 설명은 대상 안에 산다 — `globals.css` 의 주석이
 * 대비값을 `--sub: 4.53 → 5.13:1` 처럼 적자, 아래 정규식이 그 **주석을 선언으로**
 * 읽어 실제 선언보다 먼저 매치했다(2026-08-21 실측). 문구를 피해 다니는 대신
 * 파서를 고친다 — 다음 사람이 무심코 토큰명을 문장에 쓸 때 또 걸린다.
 */
// 🔒 파서는 `css-tokens.ts` 단일 출처다. 아래 주석의 교훈이 파일 하나에만 남아
//    있었기 때문에 `design-tokens.test.ts` 가 2026-08-24 에 같은 버그를 반복했다.
function tokenValue(name: string): string | null {
  const value = sharedTokenValue(css, name);
  return value === null ? null : value.toLowerCase();
}

/** `:root { … }` 블록. 리터럴이 허용되는 유일한 구역. */
function rootBlock(): string {
  const start = css.indexOf(':root');
  const end = css.indexOf('}', start);
  return css.slice(start, end);
}

describe('마이파이소 브랜드 토큰', () => {
  it('정본 이름으로 세 브랜드 토큰을 선언한다', () => {
    // 공허한 통과 방지 — 토큰이 없으면 아래 검사들이 전부 무의미해진다.
    for (const [name, value] of Object.entries(BRAND)) {
      expect(tokenValue(name), `${name} 미선언`).toBe(value);
    }
  });

  it('🔴 폐기된 토큰명을 남겨 두지 않는다', () => {
    // 둘 다 살아 있으면 어느 쪽이 정본인지 다음 사람이 알 수 없다.
    for (const dead of ['--brand-deep', '--brand-tint']) {
      expect(tokenValue(dead), `${dead} 는 폐기된 이름이다`).toBeNull();
    }
  });

  it('상태 의미색 12개를 선언한다 (fg/bg 6쌍)', () => {
    for (const [name, value] of Object.entries(STATE)) {
      expect(tokenValue(name), `${name} 미선언`).toBe(value);
    }
  });

  it('🔒 상태 의미색에 브랜드 값을 넣지 않는다 (D7 분리)', () => {
    const brandValues = Object.values(BRAND);
    for (const name of Object.keys(STATE)) {
      expect(brandValues, `${name} 에 브랜드 값이 들어갔다`).not.toContain(tokenValue(name));
    }
  });

  it('🔒 브랜드 hex 리터럴을 :root 안에만 둔다 (B10 확정을 한 곳 수정으로)', () => {
    const root = rootBlock();
    for (const value of Object.values(BRAND)) {
      const occurrences = css.toLowerCase().split(value).length - 1;
      const inRoot = root.toLowerCase().split(value).length - 1;
      expect(occurrences, `${value} 가 :root 밖에도 있다 — B10 확정 시 놓친다`).toBe(inRoot);
    }
  });

  it('🔴 같은 색을 rgb 표기로 적어도 :root 밖이면 잡는다', () => {
    /*
      🔴 **바로 위 검사가 표기만 셌다** (PLAN_59 Phase 9 · 리뷰 F-07). `split('#c73f10')`
         은 문자열 일치라, `.button.secondary { border-color: rgba(199,63,16,.42) }` 를
         **통과시켰다** — `199,63,16` 이 정확히 `#c73f10` 인데도. 값이 아니라 모양을
         보고 있었던 것이다.

      🔒 그래서 hex 를 숫자로 풀어 `rgb()`/`rgba()` 안의 숫자쌍과 대조한다. 표기가 몇
         가지든 **값은 하나**다.
    */
    const outside = css.replace(rootBlock(), '');
    const offenders: string[] = [];
    for (const value of Object.values(BRAND)) {
      const [r, g, b] = [1, 3, 5].map((i) => parseInt(value.slice(i, i + 2), 16));
      const pattern = new RegExp(
        String.raw`rgba?\(\s*` + r + String.raw`\s*,\s*` + g + String.raw`\s*,\s*` + b + String.raw`\s*[,)]`,
        'g',
      );
      for (const hit of outside.match(pattern) ?? []) offenders.push(`${value} = ${hit}`);
    }
    expect(offenders, '브랜드 값이 rgb 표기로 :root 밖에 있다').toEqual([]);
  });

  it('🔒 위 검사가 공허하지 않다 — 심으면 잡는다 (양성 대조)', () => {
    // ⚠️ 기대값이 0 인 검사는 탐지기가 고장 나도 통과한다.
    const planted = '.x { border-color: rgba(199, 63, 16, .42); }';
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(BRAND['--brand-dark'].slice(i, i + 2), 16));
    const pattern = new RegExp(
      String.raw`rgba?\(\s*` + r + String.raw`\s*,\s*` + g + String.raw`\s*,\s*` + b + String.raw`\s*[,)]`,
      'g',
    );
    expect(planted.match(pattern), '브랜드 rgb 를 심었는데 못 잡는다').toHaveLength(1);
    // 🔒 음성 대조 — 다른 색은 잡지 않는다(반대쪽으로 넘어가지 않았다).
    expect('.y { color: rgba(200, 63, 16, .42); }'.match(pattern)).toBeNull();
  });

  it('🔴 색 리터럴이 남아도 되는 자리는 등재된 곳뿐이다', () => {
    /*
      🔒 `:root` 밖 색이 0 이 되는 날은 오지 않는다 — 구 `[surface]` 프로토타입 셸
         (`.sidebar`·`.nav`·`.mobile-*`)과 로그인 히어로는 **의도된 잔여**다
         (AGENTS.md: 프로토타입은 제품 표면이 아니다).

      🔴 그러니 '0건'이 아니라 **'등재된 것과 정확히 같음'** 을 센다. 그래야 ① 새 제품
         표면이 리터럴을 더해도 ② 잔여가 정리됐는데 목록에 남아 있어도 둘 다 빨개진다
         ([[register-gaps-as-sensors]]). '0 이하'는 정리를 영원히 침묵시킨다.
    */
    /*
      ⚠️ **주석을 먼저 걷고 나서 `:root` 를 잘라야 한다.** 위 `rootBlock()` 은 날것의 `css`
         에서 잘라 오는데, `:root` 안에는 이제 설명 주석이 들어 있다 — 그래서 걷어낸
         본문에서 그 문자열을 찾으면 **일치하지 않고 아무것도 안 잘린다.** 그러면 `:root`
         자체가 목록에 끼어들어 실패한다(실제로 그렇게 한 번 빨개졌다).
    */
    const stripped = stripComments(css);
    const rootStart = stripped.indexOf(':root');
    const bare =
      stripped.slice(0, rootStart) + stripped.slice(stripped.indexOf('}', rootStart) + 1);
    const found = new Set<string>();
    for (const rule of cssRules(bare)) {
      if (/#[0-9a-fA-F]{3,8}\b|rgba?\(|:\s*(?:white|black)\b/.test(rule.body)) {
        found.add(rule.selector);
      }
    }
    expect([...found].sort(), '색 리터럴을 든 선택자 목록이 바뀌었다').toEqual(
      [...LITERAL_SELECTORS].sort(),
    );
  });
  it('웹 소스 어디에도 브랜드 hex 를 하드코딩하지 않는다', () => {
    // 이 테스트가 없으면 다음 사람이 컴포넌트에 직접 `#d97757` 을 적고, B10 때 놓친다.
    const roots = ['app', 'components', 'lib'];
    const offenders: string[] = [];
    let scanned = 0;
    for (const root of roots) {
      for (const file of walk(join(process.cwd(), root))) {
        if (file.endsWith('brand-tokens.test.ts')) continue;
        scanned += 1;
        const text = readFileSync(file, 'utf8').toLowerCase();
        for (const value of Object.values(BRAND)) {
          if (!text.includes(value)) continue;
          if (file.endsWith(join('app', 'globals.css'))) continue;
          // 🔒 스프라이트는 **생성물**이고 색의 소유자는 `archive/design/캐릭터/svg/` 다.
          //    B10 은 원본 SVG → 재생성으로 흐르지 이 파일을 손으로 고쳐서 흐르지 않는다.
          //    원본과의 drift 는 `brand-sprite.test.ts` 가 따로 잡는다.
          if (file.endsWith(join('components', 'BrandSprite.tsx'))) continue;
          offenders.push(`${file}: ${value}`);
        }
      }
    }
    // 🔒 공허한 통과 방지 — 훑은 파일이 0개면 이 검사는 아무것도 보장하지 않는다.
    expect(scanned, '스캔한 파일이 0개다 — 경로가 틀렸다').toBeGreaterThan(20);
    expect(offenders, '브랜드 hex 가 globals.css 밖에 있다').toEqual([]);
  });
});

/* ─────────────────────────────────────────────────────────────────────────────
   대비 (WCAG 2.1)

   🔴 **위 센서들은 값이 한곳에 있는지만 묻고, 그 값이 읽히는지는 안 물었다.**
   그래서 팔레트를 갈아 끼울 때 "토큰은 정상, 글자는 안 보임" 이 통과한다. 실제로
   BI 컬러표의 GREEN(`#009c3d`)은 흰 배경에서 3.61:1 이라 지금 수치·라벨이 쓰는
   자리를 대신할 수 없는데, 그 사실을 잡아 주는 것이 이 레포에 없었다.
   ───────────────────────────────────────────────────────────────────────────── */

function relativeLuminance(hex: string): number {
  const h = hex.replace('#', '');
  const channels = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
  const [r, g, b] = channels.map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** 대비비는 **대칭**이다 — 같은 값이 '면'과 '글자' 두 역할을 모두 통과하거나 모두 떨어진다. */
function contrast(a: string, b: string): number {
  const [hi, lo] = [relativeLuminance(a), relativeLuminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

describe('청솔로9 팔레트 대비', () => {
  const WHITE = '#ffffff';

  it('🔒 계산기 자체가 맞는가 (양성 대조)', () => {
    // 이 단언이 없으면 아래가 전부 공허하게 통과할 수 있다.
    expect(contrast('#000000', WHITE)).toBeCloseTo(21, 1);
    expect(contrast('#ffffff', WHITE)).toBeCloseTo(1, 1);
    // 실제로 **떨어져야 하는** 값 — BI GREEN 은 본문 텍스트로 쓸 수 없다.
    expect(contrast('#009c3d', WHITE)).toBeLessThan(4.5);
  });

  it('웜 뉴트럴을 정본 값으로 선언한다', () => {
    for (const [name, value] of Object.entries(NEUTRAL)) {
      expect(tokenValue(name), `${name} 미선언`).toBe(value);
    }
  });

  it('본문·보조 텍스트가 AA(4.5:1)를 넘는다', () => {
    const paper = NEUTRAL['--paper'];
    expect(contrast(NEUTRAL['--ink'], paper), '--ink on --paper').toBeGreaterThanOrEqual(7);
    expect(contrast(NEUTRAL['--sub'], paper), '--sub on --paper').toBeGreaterThanOrEqual(4.5);
    expect(contrast(NEUTRAL['--sub'], WHITE), '--sub on 패널(흰)').toBeGreaterThanOrEqual(4.5);
  });

  it('🔒 --brand-dark 는 면·글자 양쪽으로 AA 를 넘는다 (버튼 배경이자 텍스트 색)', () => {
    const dark = BRAND['--brand-dark'];
    expect(contrast(dark, WHITE), '흰 글자를 얹는 면').toBeGreaterThanOrEqual(4.5);
    expect(contrast(dark, NEUTRAL['--paper']), '밝은 배경 위 텍스트').toBeGreaterThanOrEqual(4.5);
    expect(contrast(dark, BRAND['--brand-bg']), '틴트 배너 위 텍스트').toBeGreaterThanOrEqual(4.5);
  });

  it('--brand 는 UI 요소 하한(3:1)을 넘는다', () => {
    expect(contrast(BRAND['--brand'], NEUTRAL['--paper'])).toBeGreaterThanOrEqual(3);
  });

  it('🔴 --brand 위에 흰 글자를 얹지 않는다 (4.5:1 미달이라 라벨이 안 읽힌다)', () => {
    // 근거: #e44812 과 흰색은 4.01:1 이다. 브랜드 정체값이라 유지하되, **글자를 얹는
    // 면**은 같은 색상(H=15°)에서 명도만 낮춘 `--brand-dark`(5.06:1)가 맡는다.
    expect(contrast(BRAND['--brand'], WHITE)).toBeLessThan(4.5);

    // 규칙을 프로즈가 아니라 CSS 구조로 확인한다 — 한 선언 블록이 흰 글자와
    // `background: var(--brand)` 를 **동시에** 갖지 않는가.
    const offenders: string[] = [];
    for (const block of css.match(/\{[^{}]*\}/g) ?? []) {
      const whiteText = /color:\s*(#fff(f{3})?\b|white\b)/i.test(block);
      const brandFill = /background(-color)?:\s*var\(--brand\)/.test(block);
      if (whiteText && brandFill) offenders.push(block.trim().slice(0, 90));
    }
    expect(offenders, '흰 글자 + var(--brand) 배경 조합').toEqual([]);
  });
});

/*
 * 🔴 **D7 의 "시각적 분리" 는 여기서 테스트하지 않는다.**
 * 처음엔 `--brand` 와 `--st-wait-fg` 의 RGB 거리에 하한을 두려 했는데, 둘은 애초에
 * 비교 대상이 아니다 — `--brand` 는 **면**이고 `--st-wait-fg` 는 옅은 노랑
 * (`--st-wait-bg: #fef3c7`) 위에 얹히는 **글자**다. 사용자가 실제로 나란히 보는 것은
 * 주황 면과 옅은 노랑 면이고 그 둘은 멀다.
 * 임계값 60 을 세웠다가 실측 50.06 이 나오자 45 로 내리고 싶어졌는데, 그건 사실을
 * 검사하는 게 아니라 **내 추측을 통과할 때까지 조정하는 것**이다. 값의 동일성 검사
 * (위 "상태 의미색에 브랜드 값을 넣지 않는다")가 D7 의 검사 가능한 절반이고,
 * 나머지 절반은 사람이 화면을 보고 판단한다.
 */
