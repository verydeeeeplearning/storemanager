import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { AA_BODY, contrast } from './contrast';
import {
  isReferenced,
  pxTokenValue,
  rawPxValues,
  ruleBody,
  selectorsReferencing as selectorsRef,
  tokenValue as tokenValueOf,
} from './css-tokens';

/**
 * 디자인 시스템 **스케일** 센서 (PLAN_55 Phase 1).
 *
 * ## 무엇이 있었나 (2026-08-24 실측, `globals.css` 858줄)
 *
 * | 축 | 서로 다른 원시값 |
 * |---|---|
 * | `font-size` | **16종** (9·10·11·12·13·14·15·16·17·18·19·20·22·24·28·32px) |
 * | `border-radius` | **8종** (4·6·8·10·12·16·18·999px) |
 * | 간격(padding·gap·margin) | **20종+** (1·2·3·4·5·6·8·10·12·14·16·18·20·22·24·28·30·36·40·48px) |
 * | `box-shadow` | 3종, 서로 다른 색·번짐 |
 *
 * 스케일이 **선언되지 않았다.** 그래서 새 화면을 만들 때마다 "대충 비슷한 값"이 하나씩
 * 늘었고, 17·19·22px 같은 1회용 값이 생겼다. 이것이 "일관성이 없다"의 기계적 원인이다.
 *
 * ## 이 센서의 전략 — 일괄 재작성이 아니라 **래칫**
 *
 * 🔒 시연 직전에 858줄을 갈아엎으면 47개 화면에 회귀가 난다. 그래서 Phase 1 은
 * **시각적 변화 0** 을 목표로 한다:
 *
 * 1. 스케일을 **선언**한다 (아래 상수들이 정본)
 * 2. 각 스케일이 **실제로 쓰인다**를 단언한다 (안 쓰는 토큰 = 다음 사람에게 거짓 선택지)
 * 3. 스케일 밖 원시값 개수를 **상한으로 못박는다** — 줄어드는 건 되고 느는 건 안 된다
 *
 * 3번이 핵심이다. 큰 이주 없이 **드리프트를 멈춘다.** 실제 이주는 Phase 3(프리미티브)이
 * 하고, 그때 이 상한을 함께 내린다.
 *
 * ⚠️ **상한을 올리지 마라.** 올리는 것은 "새 임의값을 허용한다"와 같은 말이다. 새 값이
 * 필요하면 스케일에 단을 추가하고 그 이유를 여기 적어라.
 *
 * 🔒 **파싱은 `css-tokens` 에 위임한다.** 이 파일이 처음 쓰일 때 정규식을 새로 짰고,
 * `brand-tokens.test.ts` 가 이미 겪은 함정(주석 문장을 선언으로 읽음)에 **똑같이** 빠졌다.
 * 파서가 둘이면 한쪽만 고쳐지고 두 센서가 다른 답을 내면서 둘 다 맞아 보인다.
 */

const CSS_PATH = join(process.cwd(), 'app/globals.css');
const css = readFileSync(CSS_PATH, 'utf8');

const tokenValue = (name: string) => tokenValueOf(css, name);

function pxToken(name: string): number {
  const value = pxTokenValue(css, name);
  expect(value, `${name} 이 선언되지 않았거나 px 값이 아니다`).not.toBeNull();
  return value as number;
}

/** 선언 순서 = 크기 순서. 이름이 곧 위계여야 읽는 사람이 표를 안 찾는다. */
const TYPE_SCALE = [
  '--t-caption', // 12 · 메타·배지
  '--t-sm', // 13 · 보조 설명
  '--t-body', // 15 · 본문 = PoS 기본
  '--t-lead', // 17 · 카드 제목
  '--t-h3', // 20
  '--t-h2', // 24
  '--t-h1', // 30
] as const;

/** 4px 배수. PoS 터치 간격 하한(8px)이 `--s-2` 다. */
const SPACE_SCALE = ['--s-1', '--s-2', '--s-3', '--s-4', '--s-5', '--s-6', '--s-7'] as const;

const RADIUS_SCALE = ['--r-sm', '--r-md', '--r-lg'] as const;
const ELEVATION = ['--e-1', '--e-2'] as const;

/**
 * 🔴 **스케일 밖 원시값 상한.** **올릴 수 없다.**
 *
 * 이 숫자는 목표가 아니라 **현재 부채**다. 프리미티브가 흡수하며 내린다.
 *
 * | 축 | 2026-08-24 (Phase 1 착수 전) | 2026-08-25 (Phase 1~3 후) |
 * |---|---|---|
 * | `font-size` | 145 | **64** |
 * | `border-radius` | 67 | **11** |
 * | 간격 | 319 | **161** |
 *
 * 🔒 **여유를 두지 않는다.** 상한을 현재값보다 높게 잡으면 그 차이만큼이 조용히 쓸 수
 *    있는 예산이 되고, 예산은 반드시 쓰인다. 새 단이 정말 필요하면 스케일에 추가하고
 *    이유를 여기 적어라 — 숫자만 올리는 것은 결함을 예산으로 바꾸는 일이다.
 */
const OFF_SCALE_BUDGET = {
  fontSize: 64,
  radius: 11,
  spacing: 161,
} as const;

const rawValues = (property: RegExp) => rawPxValues(css, property);

describe('타이포 스케일', () => {
  it('7단이 선언되고 크기가 단조 증가한다', () => {
    const sizes = TYPE_SCALE.map(pxToken);
    for (let i = 1; i < sizes.length; i += 1) {
      expect(sizes[i], `${TYPE_SCALE[i]} 가 ${TYPE_SCALE[i - 1]} 보다 크지 않다`).toBeGreaterThan(
        sizes[i - 1],
      );
    }
  });

  it('🔒 하한이 12px 이다 — PoS 터치 패널에서 그 아래는 안 읽힌다', () => {
    // `_설계브리프` §3.1: "텍스트 최소 13px". 배지·메타만 12px 을 허용하고 그 아래는 없다.
    expect(pxToken(TYPE_SCALE[0])).toBeGreaterThanOrEqual(12);
  });

  it('🔒 본문 단이 PoS 기본 폰트와 **같은 값**이다', () => {
    // 둘이 갈리면 "본문"이 두 개가 된다 — 어느 쪽을 고쳐야 하는지 아무도 모른다.
    expect(pxToken('--t-body')).toBe(pxToken('--font-base'));
  });
});

describe('간격 스케일', () => {
  it('전부 4px 배수다', () => {
    for (const name of SPACE_SCALE) {
      const value = pxToken(name);
      expect(value % 4, `${name}=${value}px 가 4의 배수가 아니다`).toBe(0);
    }
  });

  it('단조 증가한다', () => {
    const values = SPACE_SCALE.map(pxToken);
    for (let i = 1; i < values.length; i += 1) {
      expect(values[i]).toBeGreaterThan(values[i - 1]);
    }
  });

  it('🔒 터치 간격 하한(8px)이 스케일 안에 있다', () => {
    // `_설계브리프` §3.1 — 인접 조작 요소 간격 최소 8px(오탭 방지).
    expect(SPACE_SCALE.map(pxToken)).toContain(8);
  });
});

describe('라운드 · 엘리베이션', () => {
  it('라운드 3단이 단조 증가하고 pill 이 따로 있다', () => {
    const values = RADIUS_SCALE.map(pxToken);
    for (let i = 1; i < values.length; i += 1) {
      expect(values[i]).toBeGreaterThan(values[i - 1]);
    }
    // 청솔로9 는 완전 pill 버튼이 형태 언어다(`10_UIUX_진단` §1.4).
    expect(pxToken('--r-pill')).toBeGreaterThanOrEqual(999);
  });

  it('엘리베이션 3단이 선언된다', () => {
    for (const name of ELEVATION) {
      expect(tokenValue(name), `${name} 미선언`).toBeTruthy();
    }
  });
});

describe('스케일이 실제로 쓰인다', () => {
  /**
   * 🔒 안 쓰는 토큰은 다음 사람에게 **거짓 선택지**를 준다 — 있는 줄 알고 골랐는데
   * 아무 데도 안 걸려 있으면 그 사람이 또 원시값을 쓴다.
   */
  it.each([
    ['타이포', TYPE_SCALE],
    ['간격', SPACE_SCALE],
    ['라운드', RADIUS_SCALE],
    ['엘리베이션', ELEVATION],
  ])('%s 스케일이 최소 한 번은 참조된다', (_label, scale) => {
    const used = (scale as readonly string[]).filter((name) => isReferenced(css, name));
    expect(used.length, `${_label} 스케일이 한 번도 var() 로 안 쓰였다`).toBeGreaterThan(0);
  });
});

describe('🔴 스케일 밖 원시값 — 상한 래칫', () => {
  /**
   * ⚠️ **이 단언이 빨개졌다면 두 가지 중 하나다.**
   * ① 새 임의값을 넣었다 → 스케일 토큰으로 바꿔라
   * ② 스케일에 없는 단이 정말 필요하다 → 스케일에 추가하고 이유를 적어라
   *
   * 상한을 올려서 통과시키지 마라. 그것은 결함을 예산으로 바꾸는 일이다.
   */
  it('font-size 원시값이 예산을 넘지 않는다', () => {
    const count = rawValues(/font-size:\s*([0-9.]+)px/g).length;
    expect(count, `font-size 원시값 ${count}개`).toBeLessThanOrEqual(OFF_SCALE_BUDGET.fontSize);
  });

  it('border-radius 원시값이 예산을 넘지 않는다', () => {
    const count = rawValues(/border-radius:\s*([0-9.]+)px/g).length;
    expect(count, `border-radius 원시값 ${count}개`).toBeLessThanOrEqual(OFF_SCALE_BUDGET.radius);
  });

  it('간격 원시값이 예산을 넘지 않는다', () => {
    const count = rawValues(/(?:padding|gap|margin)[a-z-]*:\s*([0-9.]+)px/g).length;
    expect(count, `간격 원시값 ${count}개`).toBeLessThanOrEqual(OFF_SCALE_BUDGET.spacing);
  });
});

describe('대비 — 라이트 표면', () => {
  it('🔒 계산기 양성 대조', () => {
    // 이 단언이 없으면 아래가 전부 공허하게 통과할 수 있다.
    expect(contrast('#000000', '#ffffff')).toBeCloseTo(21, 1);
    expect(contrast('#009c3d', '#ffffff')).toBeLessThan(AA_BODY);
  });

  it('본문·보조가 종이 배경에서 AA 를 넘는다', () => {
    const paper = tokenValue('--paper') as string;
    expect(contrast(tokenValue('--ink') as string, paper)).toBeGreaterThanOrEqual(7);
    expect(contrast(tokenValue('--sub') as string, paper)).toBeGreaterThanOrEqual(AA_BODY);
  });
});

/* ─────────────────────────────────────────────────────────────────────────────
   라이트 레일 (PLAN_55 Phase A)

   🔴 이 묶음이 이 계획서에서 **가장 위험한 변경**이다. §6 위험표가 확률 High 로 적은
   것이 정확히 이것 — 어두운 면을 밝게 바꾸면 그 위에 있던 밝은 글자가 *렌더에 성공한
   채로* 안 보이게 된다. `toBeVisible()` 은 대비를 보지 않는다(AGENTS.md).
   ───────────────────────────────────────────────────────────────────────────── */
describe('라이트 레일', () => {
  const RAIL_TOKENS = ['--rail-bg', '--rail-fg', '--rail-fg-strong', '--rail-line'] as const;
  const ruleFor = (selector: string) => ruleBody(css, selector);
  const selectorsReferencing = (pattern: RegExp) => selectorsRef(css, pattern);

  it('레일 토큰이 선언된다', () => {
    for (const name of RAIL_TOKENS) {
      expect(tokenValue(name), `${name} 미선언`).toBeTruthy();
    }
  });

  it('레일 글자가 레일 면에서 AA 를 넘는다', () => {
    const bg = tokenValue('--rail-bg') as string;
    expect(contrast(tokenValue('--rail-fg') as string, bg)).toBeGreaterThanOrEqual(AA_BODY);
    expect(contrast(tokenValue('--rail-fg-strong') as string, bg)).toBeGreaterThanOrEqual(7);
  });

  it('🔒 활성 항목이 흰 글자를 얹을 수 있는 면을 쓴다', () => {
    // `--brand` 는 흰 글자와 4.01:1 로 AA 미달이다(globals.css 주석). 활성 면은
    // 같은 색상에서 명도만 낮춘 `--brand-dark` 여야 한다.
    const white = '#ffffff';
    expect(contrast(tokenValue('--brand-dark') as string, white)).toBeGreaterThanOrEqual(AA_BODY);
    expect(contrast(tokenValue('--brand') as string, white)).toBeLessThan(AA_BODY);
  });

  it('🔒 레일이 본문 면과 구분된다 — 경계선이 실제로 있다', () => {
    // 레일 틴트와 종이는 명도가 가까워(1.15) **면만으로는 갈리지 않는다.** 그래서
    // 경계선을 필수로 만든다. 이 단언이 없으면 "레일이 어디까지인지" 가 사라진다.
    const rule = ruleFor('.pos-rail');
    expect(rule, '.pos-rail 규칙을 찾지 못했다').toBeTruthy();
    expect(rule, '.pos-rail 에 경계선이 없다').toMatch(/border-right:\s*[^;]*var\(--rail-line\)/);
  });

  it('🔒 어두운 면이 제품 셸에서 사라진다', () => {
    // `--inverse` 자체를 지우지는 않는다 — 로그인 히어로는 어두운 것이 옳다
    // (`_설계브리프` §2 · PLAN_55 Phase 2.7 "의도된 자리로만"). 대신 **어디에 남아도
    // 되는지**를 목록으로 못박아, 새 제품 표면이 조용히 어두워지는 것을 막는다.
    const allowed = [
      // 로그인 — 브랜드가 처음 말을 거는 자리. 의도된 어두운 면이다.
      '.login-shell',
      '.login-story',
      // 구 `[surface]` 프로토타입 — 제품 표면이 아니다(AGENTS.md).
      '.sidebar',
      '.nav a[data-active="true"]',
      '.sidebar-foot',
      '.avatar',
      '.mobile-appbar',
      '.menu-control',
      '.menu-control.inverse',
      '.mobile-menu',
      '.mobile-menu-head',
      '.mobile-nav a',
      '.mobile-nav a:last-child',
      '.actions',
    ];
    const offenders = selectorsReferencing(/var\(--(?:line-)?inverse\)/).filter(
      (selector) => !allowed.includes(selector),
    );
    expect(offenders, `제품 표면에 어두운 면이 남아 있다: ${offenders.join(' · ')}`).toEqual([]);
  });

  it('🔒 공허한 통과 방지 — 레일 허용 목록이 실제로 무언가를 걸러낸다', () => {
    // 열거가 0건이면 위 검사는 아무것도 안 한 것과 같다(`register-gaps-as-sensors`).
    expect(selectorsReferencing(/var\(--(?:line-)?inverse\)/).length).toBeGreaterThan(5);
    // 그리고 존재하지 않는 패턴은 0건으로 나온다 — 파서가 아무거나 잡는 게 아니다.
    expect(selectorsReferencing(/var\(--no-such-token\)/)).toEqual([]);
  });
});

/* ─────────────────────────────────────────────────────────────────────────────
   본문 그리드 (PLAN_55 Phase B)

   🔴 **`--content-cols` 는 선언만 돼 있고 아무 일도 하지 않았다** (실측 2026-08-25,
   라이브 DOM: `--content-cols: 2` 인데 `.pos-content` 가 `display: block`, `.pos-cols`
   소비자 0건). 프리셋이 컬럼을 바꿔도 화면은 1컬럼이었고, 그 결과가 §0.1 H 의
   *"운영 허브 우측 하단 대량 여백"* 이다 — 카드가 왼쪽에만 쌓이니 오른쪽이 통째로 빈다.

   `읽는 곳 16, 쓰는 곳 0` 의 거울상이다: **쓰는 곳은 있는데 읽는 곳이 없었다.**
   ───────────────────────────────────────────────────────────────────────────── */
describe('본문 그리드', () => {
  const ruleFor = (selector: string) => ruleBody(css, selector);

  it('.pos-content 가 프리셋 컬럼 수를 실제로 쓴다', () => {
    const rule = ruleFor('.pos-content') ?? '';
    expect(rule, '.pos-content 가 그리드가 아니다').toMatch(/display:\s*grid/);
    expect(rule, '컬럼 수가 프리셋과 무관하다').toMatch(
      /grid-template-columns:\s*repeat\(\s*var\(--content-cols\)/,
    );
  });

  it('🔒 미이관 화면이 깨지지 않는다 — 직접 자식 기본값이 전폭이다', () => {
    // 47화면을 하루에 다 옮길 수 없다. 기본값이 전폭이 아니면 **아직 안 옮긴 화면이
    // 그날로 2컬럼에 반토막** 난다 — 캐스케이드가 개선이 아니라 사고가 된다.
    const rule = ruleFor('.pos-content > *') ?? '';
    expect(rule, '직접 자식 기본 span 규칙이 없다').toMatch(/grid-column:\s*1\s*\/\s*-1/);
  });

  it('🔒 좁은 프리셋에서 span 이 접힌다 — 가로 스크롤 금지', () => {
    // `span 2` 를 1컬럼 그리드에 두면 **암시적 2번째 컬럼**이 생겨 가로로 넘친다.
    // PoS 는 가로 스크롤이 결함이다(`_설계브리프` §3.1). 1024 프리셋 블록 안에서
    // span 을 되돌리는 규칙이 있어야 한다.
    const narrow = css.slice(css.indexOf('@media (max-width: 1199px)'));
    expect(narrow, '1024 프리셋에서 span 을 접는 규칙이 없다').toMatch(
      /\.pos-content\s*>\s*\[data-span\][^{]*\{[^}]*grid-column:\s*1\s*\/\s*-1/,
    );
  });

  it('🔒 span 은 인라인 스타일이 아니라 data-span 이다', () => {
    // 프리미티브의 자기 규약이 *"스타일은 소유하지 않는다 — data-* 로 내보내고 색·간격은
    // 스케일 토큰이 정한다"* 인데 `Block` 만 인라인 `gridColumn` 을 쓰고 있었다.
    // 인라인은 미디어쿼리가 못 이겨서 위 "접힘"이 성립하지 않는다.
    const primitives = readFileSync(join(process.cwd(), 'components/ui/primitives.tsx'), 'utf8');
    expect(primitives, 'Block 이 인라인 gridColumn 을 쓴다').not.toMatch(/gridColumn/);
    expect(primitives, 'data-span 을 내보내지 않는다').toMatch(/data-span/);
  });

  it('🔒 공허한 통과 방지 — 규칙 조회가 아무거나 돌려주지 않는다', () => {
    expect(ruleFor('.no-such-selector')).toBeNull();
    expect(ruleFor('.pos-content')).toBeTruthy();
  });
});

/* ─────────────────────────────────────────────────────────────────────────────
   점선 테두리 (PLAN_55 Phase C10)

   🔴 **제품 패널 60여 곳이 점선 테두리를 두르고 있었다** (실측 2026-08-25).
   `.pending-wiring` 은 이름만 "배선 전"이지 실제로는 발송안·답변·재고 적기·발주 규칙·
   사고 종결 같은 **완성된 기능**을 담는 공용 패널이다. 그런데 `border: 1px dashed` 라,
   제품 전체가 **미완성 와이어프레임처럼** 보였다. 사용자가 *"디자인이 이상하다"* 고
   말한 지점 중 하나다.

   🔒 **점선을 통째 없애지는 않는다.** 진짜로 미완인 자리(`PendingWiring`)는 그것으로
   구별돼야 한다 — 둘을 같은 모양으로 만들면 반대 방향으로 똑같이 거짓말을 한다.
   ───────────────────────────────────────────────────────────────────────────── */
describe('점선 테두리는 미완의 표시다', () => {
  it('🔴 공용 패널은 실선 테두리다', () => {
    const body = ruleBody(css, '.pending-wiring');
    expect(body, '.pending-wiring 규칙을 찾지 못했다').not.toBeNull();
    expect(body, '완성된 기능이 점선 상자에 담겨 있다').not.toContain('dashed');
    expect(body).toContain('solid');
  });

  it('🔒 진짜 미완은 여전히 점선이다 — 위 검사가 구별을 통째 없앤 것이 아니다', () => {
    const body = ruleBody(css, ".pending-wiring[data-pending='true']");
    expect(body, '미완 표시 규칙이 없다').not.toBeNull();
    expect(body).toContain('dashed');
  });

  it('🔒 그 표시를 실제로 다는 곳이 있다 — 소비자 없는 선택자는 아무 일도 안 한다', () => {
    // 🔒 생산자가 없는 선택자는 단언만 초록으로 만들고 화면에는 아무 일도 안 한다
    //    (`readers-without-a-writer`). 여기서는 **쓰는 쪽**을 센다.
    const writer = readFileSync(join(process.cwd(), 'components/PendingWiring.tsx'), 'utf8');
    expect(writer, 'PendingWiring 이 미완 표시를 달지 않는다').toContain('data-pending="true"');
  });
});
