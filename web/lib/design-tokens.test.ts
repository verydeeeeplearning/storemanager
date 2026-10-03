import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { AA_BODY, AA_LARGE, contrast } from './contrast';
import {
  isReferenced,
  pxTokenValue,
  stripComments,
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
 * 굵기 4단 (PLAN_59 Phase 9 · 리뷰 F-05).
 *
 * 🔴 이 축만 스케일도 상한도 없어서 원시값이 **9종 137회**까지 늘어 있었다
 *    (500·560·570·600·650·700·720·750·800). `PretendardVariable` 은 가변 축이
 *    `45 920` 이라 아홉 개가 전부 다르게 그려진다 — 다르게 그려지되 **아무 뜻도
 *    없는 차이**다. 28~32px 에서 `560` 과 `570` 을 구별하는 사람은 없다.
 */
const WEIGHT_SCALE = ['--w-body', '--w-strong', '--w-title', '--w-display'] as const;

/**
 * 모션 2단 + 이징 1개 (PLAN_59 Phase 9 · 리뷰 E-05).
 *
 * 🔴 **다른 축은 전부 토큰인데 모션만 예외였다.** 조작 전환 지속시간이 `.14s`·`.15s`·
 *    `.18s` 3종인데 **40ms 안에 몰려** 있었다 — 사람이 구별하지 못하는 차이이므로
 *    스케일이 아니라 그때그때 적은 값이다(굵기 `560`/`570` 과 같은 모양).
 */
const MOTION_SCALE = ['--motion-fast', '--motion-base', '--motion-ease'] as const;

/**
 * 🔴 **스케일 밖 원시값 상한.** **올릴 수 없다.**
 *
 * 이 숫자는 목표가 아니라 **현재 부채**다. 프리미티브가 흡수하며 내린다.
 *
 * | 축 | 2026-08-24 (Phase 1 착수 전) | 2026-08-25 (Phase 1~3 후) | 2026-08-26 (PLAN_59 Phase 9) |
 * |---|---|---|---|
 * | `font-size` | 145 | 64 | **55** |
 * | `border-radius` | 67 | 11 | **11** |
 * | 간격 | 319 | 161 | **160** |
 * | `font-weight` | (센서 없음) | (센서 없음) | **0** |
 *
 * 🔴 굵기 축은 2026-08-26 에 **새로 등재**했다(리뷰 F-05). 다른 축과 달리 상한이 0 인
 *    이유는 137회를 전부 4단으로 흡수했기 때문이다 — 부채가 남아 있지 않다.
 *
 * 🔒 2026-08-26 의 `font-size` 감소는 두 몫이다. ① 죽은 규칙 13개를 지웠다(리뷰 F-12) —
 *    화면에 아무 일도 안 하면서 예산을 먹던 자리다(`.briefing-counts dt` 11px · `dd`
 *    28px). ② `--t-h1` 을 실제로 배선하며 `28px`·`32px` 7곳을 흡수했다(리뷰 F-06).
 *
 * 🔒 **여유를 두지 않는다.** 상한을 현재값보다 높게 잡으면 그 차이만큼이 조용히 쓸 수
 *    있는 예산이 되고, 예산은 반드시 쓰인다. 새 단이 정말 필요하면 스케일에 추가하고
 *    이유를 여기 적어라 — 숫자만 올리는 것은 결함을 예산으로 바꾸는 일이다.
 */
const OFF_SCALE_BUDGET = {
  fontSize: 55,
  radius: 11,
  spacing: 160,
  fontWeight: 0,
} as const;

const rawValues = (property: RegExp) => rawPxValues(css, property);

/**
 * `<Name` 을 여는 태그로 쓰는 파일 목록 — **생산자 자신과 테스트는 뺀다.**
 *
 * 🔒 생산자 파일이 자기 이름을 담고 있는 것은 소비의 증거가 아니다. 테스트가 자기를
 *    부르는 것도 마찬가지다([[readers-without-a-writer]] 셋째 형태).
 */
function jsxUsersOf(name: string): string[] {
  const out: string[] = [];
  const stack = ['app', 'components'];
  while (stack.length > 0) {
    const dir = stack.pop() as string;
    for (const entry of readdirSync(join(process.cwd(), dir), { withFileTypes: true })) {
      const rel = `${dir}/${entry.name}`;
      if (entry.isDirectory()) {
        stack.push(rel);
        continue;
      }
      if (!rel.endsWith('.tsx') || rel.includes('.test.')) continue;
      if (rel.endsWith(`/${name}.tsx`)) continue;
      const source = readFileSync(join(process.cwd(), rel), 'utf8');
      if (new RegExp(`<${name}[\\s/>]`).test(source)) out.push(rel);
    }
  }
  return out.sort();
}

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
    // pill 은 배지·점·트랙·토글·제안 칩 전용 단이다(`globals.css` 라운드 주석).
    expect(pxToken('--r-pill')).toBeGreaterThanOrEqual(999);
  });

  it('엘리베이션 3단이 선언된다', () => {
    for (const name of ELEVATION) {
      expect(tokenValue(name), `${name} 미선언`).toBeTruthy();
    }
  });
});

describe('굵기 스케일', () => {
  it('4단이 선언되고 단조 증가한다', () => {
    const weights = WEIGHT_SCALE.map((name) => {
      const raw = tokenValue(name);
      expect(raw, `${name} 미선언`).toBeTruthy();
      return Number(raw);
    });
    for (let i = 1; i < weights.length; i += 1) {
      expect(
        weights[i],
        `${WEIGHT_SCALE[i]} 가 ${WEIGHT_SCALE[i - 1]} 보다 굵지 않다`,
      ).toBeGreaterThan(weights[i - 1]);
    }
  });

  it('🔒 단 사이가 사람 눈에 구별될 만큼 떨어져 있다', () => {
    // 🔴 이 검사가 없어서 `560`·`570` 이 공존했다. 가변 폰트라 렌더는 달랐지만
    //    **뜻이 같았다** — 그것이 "일관성이 없다"의 기계적 원인이다.
    const weights = WEIGHT_SCALE.map((name) => Number(tokenValue(name)));
    for (let i = 1; i < weights.length; i += 1) {
      expect(
        weights[i] - weights[i - 1],
        `${WEIGHT_SCALE[i - 1]}→${WEIGHT_SCALE[i]} 차이가 100 미만이라 구별되지 않는다`,
      ).toBeGreaterThanOrEqual(100);
    }
  });
});

/**
 * 🔒 안 쓰는 토큰은 다음 사람에게 **거짓 선택지**를 준다 — 있는 줄 알고 골랐는데 아무
 *    데도 안 걸려 있으면 그 사람이 또 원시값을 쓴다.
 *
 * 🔴 **죽은 단이 있어도 되는 경우**를 여기 등재한다. 지금은 없다 — 비어 있는 것이 정상
 *    상태다. 이 목록은 *예외를 허용하는 자리*가 아니라 **예외를 눈에 띄게 만드는**
 *    자리다: 목록과 실측이 정확히 같아야 통과하므로, 새로 죽은 단도 되살아났는데 목록에
 *    남은 항목도 둘 다 빨개진다.
 */
const DEAD_RUNGS_ON_PURPOSE: readonly string[] = [];

describe('스케일이 실제로 쓰인다', () => {
  /*
    🔴 **여기가 F-06 이 지적한 침묵의 자리였다** (PLAN_59 Phase 9).

       종전 단언은 `used.length > 0` — **묶음당 한 개 이상**만 요구했다. 그래서 타이포
       7단 중 6단이 쓰이는 동안 맨 윗단 `--t-h1` 은 참조 0건인 채로 초록이었고, 그 자리를
       원시값 `28px`·`32px` 7곳이 대신 쓰고 있었다. **스케일이 있는데 제일 큰 글자만
       스케일 밖**이었던 것이다.

    🔒 그래서 단마다 센다. 값만 고치고 이 검사를 그대로 두면 **다음 단이 같은 방식으로
       조용히 죽는다.**
  */
  it('모든 단이 최소 한 번은 참조된다', () => {
    const scales = {
      타이포: TYPE_SCALE,
      간격: SPACE_SCALE,
      라운드: RADIUS_SCALE,
      엘리베이션: ELEVATION,
      굵기: WEIGHT_SCALE,
    } as const;
    const dead = Object.values(scales)
      .flatMap((scale) => scale as readonly string[])
      .filter((name) => !isReferenced(css, name));
    expect(dead.sort(), `참조 0건인 단: ${dead.join(', ')}`).toEqual(
      [...DEAD_RUNGS_ON_PURPOSE].sort(),
    );
  });

  it('🔒 위 검사가 공허하지 않다 — 참조 조회가 아무거나 참이라고 하지 않는다', () => {
    // 열거가 0건이면 단언이 통째로 공허해진다. 없는 토큰과 있는 토큰을 각각 물어
    // 조회기가 **양쪽으로 갈리는지** 확인한다.
    expect(isReferenced(css, '--no-such-token')).toBe(false);
    expect(isReferenced(css, '--ink')).toBe(true);
  });

  it('🔒 모션 토큰도 실제로 쓰인다', () => {
    // ⚠️ 스케일 목록(`모든 단이 …`)에 모션을 넣지 않은 이유: `--motion-ease` 는 시간이
    //    아니라 이징이라 단조 증가 검사에 얹으면 뜻이 없다. 대신 **쓰이는지**만 여기서 센다.
    for (const name of MOTION_SCALE) {
      expect(tokenValue(name), `${name} 미선언`).toBeTruthy();
      expect(isReferenced(css, name), `${name} 을 아무도 안 쓴다`).toBe(true);
    }
  });

  it('🔴 조작 전환이 원시 지속시간을 쓰지 않는다', () => {
    /*
      🔒 반복 애니메이션(`animation:` 의 1.2s·1.4s)은 **대상이 아니다.** 그건 조작 전환이
         아니라 *"지금 일이 돌고 있다"* 는 표시이고, 리듬이 바뀌면 뜻이 바뀐다.
         그래서 `transition:` 선언만 센다.
    */
    const raw = [...stripComments(css).matchAll(/transition:\s*([^;]+);/g)]
      .map((m) => m[1])
      .filter((value) => /[0-9.]+m?s/.test(value));
    expect(raw, `원시 지속시간을 쓰는 transition: ${raw.join(' | ')}`).toEqual([]);
  });

  it('🔒 위 검사가 공허하지 않다 — transition 을 실제로 찾는다 (대조)', () => {
    const all = [...stripComments(css).matchAll(/transition:\s*([^;]+);/g)];
    expect(all.length, 'transition 선언을 한 줄도 못 찾았다').toBeGreaterThan(3);
    // 그리고 원시값이 있으면 잡는다.
    const planted = [...'.x { transition: transform .18s ease; }'.matchAll(/transition:\s*([^;]+);/g)]
      .map((m) => m[1])
      .filter((value) => /[0-9.]+m?s/.test(value));
    expect(planted).toHaveLength(1);
  });

  it('🔒 `--r-pill` 도 스케일이다 — 목록에서 빠지면 조용히 죽는다', () => {
    // ⚠️ `RADIUS_SCALE` 은 3단이고 pill 은 따로 있다. 검사 목록을 손으로 적으면 이런
    //    바깥 단이 빠지고, 빠진 것은 실패하지 않는다([[sync-list-cannot-count-itself]]).
    expect(isReferenced(css, '--r-pill'), '--r-pill 참조 0건').toBe(true);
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

  /*
    🔒 `rawPxValues` 는 이름에 px 가 있지만 **단위를 모른다** — 주석을 걷고 캡처 그룹 1을
       숫자로 읽을 뿐이다. 굵기는 단위가 없으므로 그대로 쓴다. 파서를 새로 짜지 않는 것이
       요점이다 — 파서가 둘이면 한쪽만 고쳐지고 두 센서가 다른 답을 내면서 둘 다 맞아
       보인다.
  */
  const WEIGHT_PATTERN = /font-weight:\s*([0-9]+)/g;

  it('🔴 font-weight 원시값이 하나도 없다', () => {
    const found = rawValues(WEIGHT_PATTERN);
    expect(found, `굵기 원시값 ${found.join(', ')}`).toHaveLength(OFF_SCALE_BUDGET.fontWeight);
  });

  it('🔒 위 검사가 공허하지 않다 — 원시 굵기를 실제로 잡는다 (양성 대조)', () => {
    // ⚠️ 기대값이 0 인 검사는 **탐지기가 고장 나도 통과**한다. 그래서 결함이 있다면
    //    걸릴 문자열을, 센서가 쓰는 **바로 그 파서**에 먹여 본다.
    expect(rawPxValues('.x { font-weight: 650; }', WEIGHT_PATTERN)).toEqual([650]);
  });

  it('🔒 토큰으로 쓴 굵기는 잡지 않는다 (음성 대조)', () => {
    // 양성 대조만 달면 탐지기가 **반대쪽으로 넘어가** 정상인 것까지 잡는다.
    expect(rawPxValues('.x { font-weight: var(--w-title); }', WEIGHT_PATTERN)).toEqual([]);
  });
});

describe('대비 — 라이트 표면', () => {
  it('🔒 계산기 양성 대조', () => {
    // 이 단언이 없으면 아래가 전부 공허하게 통과할 수 있다.
    expect(contrast('#000000', '#ffffff')).toBeCloseTo(21, 1);
    expect(contrast('#8a8a8a', '#ffffff')).toBeLessThan(AA_BODY);
  });

  it('본문·보조가 종이 배경에서 AA 를 넘는다', () => {
    const paper = tokenValue('--paper') as string;
    expect(contrast(tokenValue('--ink') as string, paper)).toBeGreaterThanOrEqual(7);
    expect(contrast(tokenValue('--sub') as string, paper)).toBeGreaterThanOrEqual(AA_BODY);
  });
});

/* ─────────────────────────────────────────────────────────────────────────────
   포커스 링 (PLAN_59 Phase 1)

   🔴 리뷰 실측(2026-08-26): 표면 25장의 탭 정거장 **367개 중 204개(55.6%)** 에서 포커스
   표시가 WCAG 1.4.11 의 3:1 미만이었다. 원인은 색이 세 자리에 하드코딩(`#4e8af7`)돼
   있었고 그것이 레일 면(`--rail-bg`)에서 2.72:1 이었다는 것 하나다.

   🔒 여기서는 **정적 사실**만 고정한다 — 토큰이 있고, 아무도 색을 손으로 적지 않고,
   그 값이 링이 놓이는 다섯 면 전부에서 3:1 을 넘는다. *실제로 보이는가* 는 렌더된
   화면에서 재야 하므로 `e2e/tests/focus-visible.spec.ts` 가 맡는다.
   ───────────────────────────────────────────────────────────────────────────── */
describe('포커스 링', () => {
  /**
   * 링이 실제로 놓이는 면 — 2026-08-26 에 25화면 367정거장을 순회해 **되읽은** 값이다.
   * ⚠️ 추측이 아니다. 늘리려면 다시 재고 늘려라(그 순회는 위 e2e spec 이 계속 돌린다).
   */
  const RING_SURFACES = ['--panel', '--paper', '--rail-bg', '--st-error-bg', '--brand-bg'] as const;

  it('토큰이 선언되고 실제로 쓰인다', () => {
    expect(tokenValue('--focus-ring'), '--focus-ring 이 :root 에 없다').not.toBeNull();
    expect(isReferenced(css, '--focus-ring'), '선언만 하고 아무도 안 쓴다').toBe(true);
  });

  it('링이 놓이는 다섯 면 전부에서 3:1 을 넘는다', () => {
    const ring = tokenValue('--focus-ring') as string;
    for (const surface of RING_SURFACES) {
      const bg = tokenValue(surface) as string;
      expect(contrast(ring, bg), `--focus-ring on ${surface}`).toBeGreaterThanOrEqual(AA_LARGE);
    }
  });

  it('🔒 위 검사가 공허하지 않다 — 종전 값이면 레일에서 떨어진다 (양성 대조)', () => {
    // 이 값이 실제로 제품에 있었고, 레일 면에서 2.72:1 이었다.
    expect(contrast('#4e8af7', tokenValue('--rail-bg') as string)).toBeLessThan(AA_LARGE);
  });

  it('🔒 3자리 hex 토큰도 계산에 든다 — `--panel: #fff` 가 그 형태다', () => {
    /*
      🔴 계산기가 6자리만 받던 시절 이 한 줄이 위 검사를 통째로 던지게 했다. 그때의
         실패는 "대비 미달" 이 아니라 **예외**라, 고치기 전까지 다섯 면 중 넷도 안 재졌다.
    */
    expect(tokenValue('--panel')).toBe('#fff');
    expect(contrast('#fff', '#000000')).toBeCloseTo(21, 1);
    expect(contrast('#fff', '#ffffff')).toBeCloseTo(1, 3);
  });

  it('🔴 포커스 규칙이 색을 손으로 적지 않는다', () => {
    /*
      🔒 **주석을 먼저 걷어낸다.** 바로 위 주석이 종전 값 `#4e8af7` 을 인용하고 있어서,
         원문을 그대로 훑으면 내 설명이 나를 빨갛게 만든다(이 레포가 이미 여러 번 겪었다).
    */
    const bare = stripComments(css);
    const focusRules = bare
      .split('\n')
      .filter((line) => /:focus(-visible)?[^{]*\{/.test(line));
    // 양성 대조 — 훑을 대상이 없으면 아래 단언은 공허하다.
    expect(focusRules.length, '포커스 규칙을 한 줄도 못 찾았다').toBeGreaterThan(2);

    const handWritten = focusRules
      .filter((line) => /outline\s*:/.test(line))
      .filter((line) => !/var\(--focus-ring\)/.test(line));
    expect(handWritten, '포커스 규칙이 토큰 대신 값을 직접 쓴다').toEqual([]);
  });

  it('🔴 포커스 표시를 끄는 규칙이 없다', () => {
    /*
      🔴 `.asst-input:focus { outline: none }` 한 줄이 전역 링을 그 컨트롤에서만 껐다.
         남는 표시는 1px 테두리 색 변화뿐이라 사실상 포커스가 안 보였다(리뷰 D-10).
      ⚠️ `outline: none` 자체가 금지는 아니다 — **대체 표시 없이** 끄는 것이 금지다.
         그래서 같은 줄에 `box-shadow` 가 있으면 봐준다.
    */
    const bare = stripComments(css);
    const killers = bare
      .split('\n')
      .filter((line) => /:focus(-visible)?[^{]*\{/.test(line))
      .filter((line) => /outline\s*:\s*none/.test(line))
      .filter((line) => !/box-shadow/.test(line));
    expect(killers, '대체 표시 없이 포커스 링을 끈다').toEqual([]);
  });

  it('🔒 위 검사가 공허하지 않다 — 끄는 줄이 있으면 잡는다 (양성 대조)', () => {
    const fake = '.x:focus { outline: none; }';
    const caught = fake
      .split('\n')
      .filter((line) => /:focus(-visible)?[^{]*\{/.test(line))
      .filter((line) => /outline\s*:\s*none/.test(line))
      .filter((line) => !/box-shadow/.test(line));
    expect(caught).toHaveLength(1);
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
    // `--brand` 는 흰 글자와 3.12:1 로 AA 미달이다(globals.css 주석). 활성 면은
    // 같은 색상에서 명도만 낮춘 `--brand-dark` 여야 한다.
    const white = '#ffffff';
    expect(contrast(tokenValue('--brand-dark') as string, white)).toBeGreaterThanOrEqual(AA_BODY);
    expect(contrast(tokenValue('--brand') as string, white)).toBeLessThan(AA_BODY);
  });

  it('🔒 레일이 본문 면과 구분된다 — 경계선이 실제로 있다', () => {
    // 레일 틴트와 종이는 명도가 가까워(1.10) **면만으로는 갈리지 않는다.** 그래서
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

  /*
    🔴 **여기 세 검사가 다단 프리셋을 지키고 있었다** (PLAN_59 Phase 9 · 리뷰 F-01).

       `--content-cols`(1·2·3)와 `data-span` 은 PLAN_55 Phase B 가 배선한 것인데,
       실측하면 5화면 × 2뷰포트에서 **10/10 이 전폭**이었다 — 트랙만 2·3개고 내용은
       늘 한 칸이다. `data-span` 의 유일한 생산자 `Block` 은 JSX 사용처가 0건이었다.
       즉 이 세 검사는 **화면에 없는 것**을 지키고 있었다.

    🔒 그래서 검사를 **없앤 사실 쪽으로** 돌린다. 그냥 지우면 다음 사람이 되살려도
       아무도 말하지 않고, 같은 자리에 *선언만 있고 소비자 없는 선택지*가 다시 생긴다
       ([[register-gaps-as-sensors]]).
  */
  it('.pos-content 는 한 칸 그리드다', () => {
    const rule = ruleFor('.pos-content') ?? '';
    expect(rule, '.pos-content 가 그리드가 아니다').toMatch(/display:\s*grid/);
    expect(rule, '컬럼 수가 다시 프리셋에 매였다').not.toMatch(/--content-cols/);
  });

  it('🔒 다단 프리셋이 되살아나지 않았다 — 되살리려면 쓰는 화면과 함께', () => {
    // ⚠️ **주석을 걷어낸다** — 위 설명이 그 낱말을 쓰므로 날것으로 세면 설명이 대상
    //    행세를 한다([[grep-shaped-conclusions]] 다섯째 형태). 실제로 이 검사를 처음
    //    쓴 자리에서 **내가 방금 적은 주석 때문에** 빨개졌다.
    const bare = stripComments(css);
    expect(bare, '`--content-cols` 가 돌아왔다').not.toContain('--content-cols');
    expect(bare, '`.pos-cols` 가 돌아왔다').not.toContain('.pos-cols');
    expect(bare, '`data-span` 규칙이 돌아왔다').not.toContain('[data-span');
    // 🔒 양성 대조 — 주석을 걷어낸 뒤에도 **규칙은 남아 있어야** 위 셋이 공허하지 않다.
    expect(bare, '주석을 걷었더니 CSS 가 통째로 비었다').toContain('.pos-content');
    /*
      ⚠️ **여기가 빨개졌다면 되살린 것 자체가 잘못은 아니다.** 물어야 할 것은 하나다:
         *그것을 쓰는 화면이 같은 커밋에 있는가?* 있으면 이 검사를 지우고 종전 셋
         (`repeat(var(--content-cols))` · 자식 기본 전폭 · 좁은 폭에서 span 접힘)을
         되살려라. 없으면 지금 지운 것과 같은 상태를 다시 만드는 것이다.
    */
  });

  it('🔒 프리미티브가 인라인 그리드 스타일을 쓰지 않는다', () => {
    // 프리미티브의 자기 규약이 *"스타일은 소유하지 않는다 — 색·간격은 스케일 토큰이
    // 정한다"* 다. 인라인은 미디어쿼리가 못 이기므로 좁은 폭 보정이 성립하지 않는다.
    // 🔴 `Block` 이 그 규약을 어기고 있었고, 그 컴포넌트는 Phase 9 에서 소비자 0건으로
    //    지워졌다(리뷰 F-01·F-12). 규약 자체는 남는다.
    const primitives = readFileSync(join(process.cwd(), 'components/ui/primitives.tsx'), 'utf8');
    expect(primitives, '프리미티브가 인라인 gridColumn 을 쓴다').not.toMatch(/gridColumn/);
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
describe('떠 있는 진입점과 본문 여백', () => {
  /*
    🔴 우하단 진입점(`.asst-entry`)이 표의 **조작요소를 덮었다** (리뷰 C-11 · 1024×768 에서
       `자세히 보기`·`자세히` 버튼). 처방은 *"본문 아래 여백을 진입점 높이만큼"* 이고 그것은
       들어와 있다 — 그런데 **두 값의 관계가 어디에도 적혀 있지 않았다.**

    🔒 진입점의 크기를 바꾸면 여백은 그대로 남고 그때부터 다시 덮는다. 그 실패는 **스크롤을
       끝까지 내렸을 때만** 보이므로 화면을 열어 보는 것으로는 안 잡힌다. 그래서 둘이
       **같은 토큰에서 나온다**를 못박는다.

    ⚠️ 스크롤 *중간*의 덮음은 이 여백으로 못 막는다(`position: fixed`). 키보드 사용자에게는
       D-02 의 비켜서기(`data-yield`)가 답한다 — `e2e/tests/assistant-panel.spec.ts`.
  */
  it('🔴 본문 아래 여백이 진입점 크기에서 나온다', () => {
    const entry = ruleBody(css, '.asst-entry') ?? '';
    const content = ruleBody(css, '.pos-content') ?? '';
    expect(entry, '.asst-entry 규칙이 없다').not.toBe('');
    expect(content, '.pos-content 규칙이 없다').not.toBe('');

    // 진입점이 쓰는 두 토큰(높이 · 바닥 여백)이 본문 여백 식에도 있어야 한다.
    for (const token of ['--touch-min', '--s-5']) {
      expect(entry, `진입점이 ${token} 을 안 쓴다 — 이 검사의 전제가 깨졌다`).toContain(token);
      expect(
        content,
        `본문 아래 여백이 ${token} 과 무관하다 — 진입점이 커지면 마지막 줄을 덮는다`,
      ).toContain(token);
    }
    expect(content, '아래 여백이 계산식이 아니다').toMatch(/padding:[^;]*calc\(/);
  });

  it('🔒 위 검사가 공허하지 않다 — 규칙 조회가 아무거나 돌려주지 않는다 (대조)', () => {
    expect(ruleBody(css, '.no-such-floating-entry')).toBeNull();
    expect(ruleBody(css, '.asst-entry')).toBeTruthy();
  });
});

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
    /*
      🔴 **이 검사가 한 겹 짧게 물었다** (PLAN_59 Phase 9 · 리뷰 F-08). 종전에는
         `PendingWiring.tsx` **자기 파일**에 `data-pending="true"` 가 있는지만 봤다.
         그 컴포넌트를 부르는 곳은 **0건**이었으므로, 표시는 코드에 있고 화면에는 없었다 —
         *완성된 기능*과 *미완*을 가르려고 만든 구별이 제품 어디에도 나타나지 않았다.

      🔒 생산자 파일은 자기를 증명할 수 없다. **소비자 쪽에서 센다.**
    */
    const writer = readFileSync(join(process.cwd(), 'components/PendingWiring.tsx'), 'utf8');
    expect(writer, 'PendingWiring 이 미완 표시를 달지 않는다').toContain('data-pending=');

    const users = jsxUsersOf('PendingWiring');
    expect(users, 'PendingWiring 을 부르는 화면이 없다 — 점선은 화면에 안 나타난다').not.toEqual(
      [],
    );
  });

  it('🔒 위 검사가 공허하지 않다 — 사용처 조회가 아무거나 세지 않는다 (대조)', () => {
    // 열거가 0건이면 위 단언이 통째로 공허하다. 양쪽으로 갈리는지 확인한다.
    expect(jsxUsersOf('NoSuchComponentXyz'), '없는 컴포넌트를 쓴다고 한다').toEqual([]);
    expect(jsxUsersOf('NoStoreYet'), '살아 있는 컴포넌트도 못 찾는다').not.toEqual([]);
  });

  it('🔴 실선 빈 상태와 점선 미완이 서로 다른 임자를 갖는다', () => {
    /*
      ⚠️ 리뷰의 수정 제안은 *"손으로 적은 50곳을 `PendingWiring` 으로 바꾸라"* 였는데,
         그 50곳을 실제로 읽어 보면 **미완이 아니다** — *"아직 등록한 매장이 없습니다"*
         (정상 빈 상태)와 *"불러오지 못했습니다"*(실패)다. 전부 점선으로 만들면 CSS
         머리말이 경고한 거짓말을 **반대 방향으로** 하게 된다.

      🔒 그래서 갈랐다: 미완은 `PendingWiring`(점선), 정상 빈 상태는 `NoStoreYet`(실선).
         `NoStoreYet` 이 점선을 달기 시작하면 이 검사가 빨개진다.
    */
    /*
      ⚠️ **파일 전체를 훑으면 내 설명이 나를 빨갛게 만든다.** `NoStoreYet` 의 머리말이
         *"점선(`data-pending`)이 아니다"* 라고 적고 있어서, 날것으로 세면 설명이 대상
         행세를 한다([[grep-shaped-conclusions]] 다섯째 형태 — 실제로 여기서 한 번 걸렸다).
         그래서 **여는 태그의 속성만** 본다.
    */
    const openingTag = (file: string) =>
      readFileSync(join(process.cwd(), file), 'utf8').match(/<section[^>]*>/)?.[0] ?? '';

    const empty = openingTag('components/NoStoreYet.tsx');
    expect(empty, 'NoStoreYet 의 여는 태그를 못 찾았다').toContain('pending-wiring');
    expect(empty, '정상 빈 상태가 미완 표시를 단다').not.toContain('data-pending');

    // 🔒 양성 대조 — 같은 방식으로 뽑았을 때 미완 쪽에는 **있어야** 한다.
    expect(openingTag('components/PendingWiring.tsx'), '미완 쪽에 표시가 없다').toContain(
      'data-pending',
    );
  });
});
