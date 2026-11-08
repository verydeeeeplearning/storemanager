import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { DataTable } from '@/components/ui/primitives';

import { describe, expect, it } from 'vitest';

/**
 * JSX 가 쓰는 클래스가 `globals.css` 에 **실재하는가** (PLAN_49 M3).
 *
 * 🔴 왜 생겼나 (2026-08-17): 설정군을 짜면서 `ghost-button` 이라는 **없는 클래스**를 썼다.
 *    타입체크·렌더·유닛 전부 통과한다 — CSS 클래스는 문자열이라 아무도 대조하지 않기
 *    때문이다. 증상은 오류가 아니라 **스타일이 조용히 빠진 버튼**이고, 화면을 직접 눈으로
 *    보기 전에는 드러나지 않는다.
 *
 * 이 센서가 보는 것은 **정적 리터럴**뿐이다. `` `state-badge--${x}` `` 같은 템플릿은
 * 대상이 아니다 — 값을 정적으로 알 수 없다. 그 한계를 아래 테스트가 명시한다.
 */

const CSS = readFileSync(join(process.cwd(), 'app/globals.css'), 'utf8');
const DEFINED = new Set(CSS.match(/\.[A-Za-z][A-Za-z0-9_-]*/g)?.map((m) => m.slice(1)) ?? []);

/**
 * M3 이전부터 정의 없이 쓰이던 클래스.
 *
 * ⚠️ **면제가 아니라 목록이다.** 새 코드가 여기 추가되지 못하게 막는 것이 목적이고,
 *    이 항목들 자체는 후속 정리 대상이다.
 *
 * ✅ `deep-state--unavailable` 은 2026-08-17 `G2` 로 해소됐다 — 그 상태가 색조 3종
 *    (`--gated`·`--blocked`·`--transient`)으로 갈리며 CSS 도 함께 생겼다.
 * ✅ **2026-08-23 (PLAN_54 C6 Phase 2) 로 목록이 비었다.** 근태 정정 4종
 *    (`labor-corrections`·`correction-detail`·`decision-controls`·`decision-actions`)은
 *    규칙이 생겼고, `run-inspector` 는 규칙도 선택자도 0건인 죽은 토큰이라 마크업에서
 *    뺐다. 🔒 **빈 채로 둔다** — 비어 있으면 다음 미정의 클래스가 곧바로 빨개진다.
 */
const KNOWN_UNDEFINED = new Set<string>([]);

/**
 * 템플릿 리터럴로 조립되는 클래스 — 위 정적 스캔이 **볼 수 없는** 사각지대.
 *
 * 🔴 여기는 원래 조립 결과를 **손으로 적은 목록**이었다(`deep-state--*` 3개). 손으로
 *    적은 목록은 대조가 아니라 **재구성**이라, 적지 않은 계열은 통째로 검사 밖이었다 —
 *    실측 2026-08-23 에 `state-badge--${…}`(9개 파일)와 `brand-mark--${…}` 가 그 상태로
 *    한 번도 검사된 적이 없었다.
 *
 * 🔒 그래서 **접두사를 소스에서 읽는다.** 값은 런타임이라 열거할 수 없지만, *그 계열에
 *    규칙이 하나라도 있는가* 는 물을 수 있다. 오타(`stat-badge--`)면 0건이라 빨개진다.
 *
 * ⚠️ **한계를 적어 둔다** (뮤테이션 실측): 계열 전체가 사라지면 잡지만, **값 하나만**
 *    빠진 것(`--user` 만 지움)은 나머지 5개가 있어 통과한다. 값 단위 대조는 그 값의
 *    정본(TS 유니온·백엔드 enum)과 맞대야 하는 다른 종류의 검사이고, 그것은
 *    `test_contract_enum_label_parity` 가 어휘 표에 대해 하는 일이다.
 * ⚠️ 보간 안에는 **공백이 있다**(`${a ? 'x' : 'y'}`). 공백으로 먼저 쪼개면 보간이 산산이
 *    부서져 접두사가 `state-badge--${TONE[section.category]` 처럼 잡힌다 — 첫 판이 실제로
 *    그랬다. 그래서 보간을 **한 글자로 접고** 나서 쪼갠다.
 */
const HOLE = '~';

/** 지금 규칙이 **없는 것이 사실인** 계열. 값은 왜 비었는지다 — 면죄부가 아니라 서술이다. */
const STYLELESS_FAMILIES: Record<string, string> = {
  'brand-mark--': '심볼 크기는 인라인 width/height 가 정한다 — 계열 규칙이 아직 없다',
};

function templatePrefixes(): Map<string, Set<string>> {
  const prefixes = new Map<string, Set<string>>();
  for (const file of [...walk(join(process.cwd(), 'app')), ...walk(join(process.cwd(), 'components'))]) {
    const source = readFileSync(file, 'utf8');
    for (const match of source.matchAll(/className=\{`([^`]*)`\}/g)) {
      for (const token of match[1].replace(/\$\{[^{}]*\}/g, HOLE).split(/\s+/).filter(Boolean)) {
        if (!token.includes(HOLE) && !token.includes('$') && !token.includes('{')) continue;
        const head = token.split(/[~${}]/)[0];
        if (!head) continue;
        const seen = prefixes.get(head) ?? new Set<string>();
        seen.add(relative(file));
        prefixes.set(head, seen);
      }
    }
  }
  return prefixes;
}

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
    else if (full.endsWith('.tsx') && !full.endsWith('.test.tsx')) files.push(full);
  }
  return files;
}

/** 실패 메시지에 적는 경로. 두 스캔이 같은 모양으로 말하도록 한 곳에 둔다. */
function relative(file: string): string {
  return file.replace(process.cwd(), '').replace(/\\/g, '/');
}

function staticClasses(): Map<string, Set<string>> {
  const used = new Map<string, Set<string>>();
  for (const file of [...walk(join(process.cwd(), 'app')), ...walk(join(process.cwd(), 'components'))]) {
    const source = readFileSync(file, 'utf8');
    for (const match of source.matchAll(/className="([^"{}]*)"/g)) {
      for (const token of match[1].split(/\s+/).filter(Boolean)) {
        const seen = used.get(token) ?? new Set<string>();
        seen.add(relative(file));
        used.set(token, seen);
      }
    }
  }
  return used;
}

describe('CSS 클래스 실재', () => {
  it('열거가 비어 있지 않다', () => {
    // 0건이면 아래가 공허하게 통과한다.
    expect(DEFINED.size).toBeGreaterThan(50);
    expect(staticClasses().size).toBeGreaterThan(100);
  });

  it('정적 className 이 전부 정의돼 있다 (알려진 부채 제외)', () => {
    const offenders = [...staticClasses()]
      .filter(([token]) => !DEFINED.has(token) && !KNOWN_UNDEFINED.has(token))
      .map(([token, files]) => `${token} ← ${[...files].sort().join(', ')}`)
      .sort();
    expect(offenders, 'globals.css 에 없는 클래스를 쓰고 있다').toEqual([]);
  });

  it('🔒 부채 목록이 낡지 않았다 — 고쳐진 항목은 목록에서 뺀다', () => {
    // 정의가 생겼는데 목록에 남아 있으면, 그 자리는 영구 면제로 굳는다.
    const stale = [...KNOWN_UNDEFINED].filter((token) => DEFINED.has(token)).sort();
    expect(stale, '이미 정의된 클래스가 부채 목록에 남아 있다').toEqual([]);
  });

  it('열거가 비어 있지 않다 — 템플릿 계열', () => {
    // 0건이면 아래 두 개가 공허하게 통과한다.
    const prefixes = templatePrefixes();
    expect(prefixes.size).toBeGreaterThan(2);
    expect([...prefixes.keys()]).toContain('state-badge--');
  });

  it('🔒 템플릿으로 조립되는 계열에 규칙이 하나라도 있다 (정적 스캔 사각지대)', () => {
    const orphan = [...templatePrefixes()]
      .filter(([head]) => !Object.hasOwn(STYLELESS_FAMILIES, head))
      .filter(([head]) => ![...DEFINED].some((name) => name.startsWith(head)))
      .map(([head, files]) => `${head}* ← ${[...files].sort().join(', ')}`)
      .sort();
    expect(orphan, '규칙이 하나도 없는 클래스 계열을 템플릿으로 만들고 있다').toEqual([]);
  });

  it('🔒 "규칙 없음" 면제가 낡지 않았다 — 규칙이 생기면 목록에서 뺀다', () => {
    // 면제는 "지금 비어 있다"는 **사실**이다. 사실이 바뀌면 목록이 틀린 것이고,
    // 그것을 알려 주지 않으면 면제는 영구 사각지대로 굳는다.
    const prefixes = templatePrefixes();
    for (const [head, why] of Object.entries(STYLELESS_FAMILIES)) {
      expect(prefixes.has(head), `${head} 를 쓰는 곳이 없어졌다 — 면제를 지워라 (${why})`).toBe(true);
      const styled = [...DEFINED].filter((name) => name.startsWith(head)).sort();
      expect(styled, `${head} 계열에 규칙이 생겼다 — 면제를 지워라 (${why})`).toEqual([]);
    }
  });
});

/**
 * 🔴 CSS **변수**도 같은 병을 앓는다 (2026-08-17).
 *
 * 직원 셸을 짜면서 `background: var(--bg)` 를 썼는데 이 레포의 배경 토큰은 `--paper` 다.
 * 미정의 변수는 **오류가 아니라 빈 값**이라 배경이 조용히 투명해진다 — 위의 클래스
 * 센서는 클래스 이름만 보므로 통과하고, 타입체크·빌드·유닛 430건도 전부 통과했다.
 * 없는 클래스(`ghost-button`)와 정확히 같은 실패 방식인데 검사만 없었다.
 */
describe('CSS 변수 실재', () => {
  /**
   * 🔴 **정의가 CSS 밖에 있는 변수가 하나 있다** (2026-08-21). `next/font/local` 은
   *    폰트를 싣고 그 이름을 CSS 변수로 **런타임에 주입**한다 — `globals.css` 에는
   *    선언이 없다.
   *
   * 🔒 그렇다고 면제 목록으로 덮지 않는다. 면제는 "정의가 없어도 통과" 를 뜻하는데,
   *    그러면 이 센서가 막으려던 무증상 실패(변수가 비어 조용히 대체값)를 그대로
   *    허용하게 된다. 대신 **정의가 실재하는 곳을 읽어 온다** — `layout.tsx` 의
   *    `variable: '--…'` 선언. 그 선언이 사라지면 여기서도 다시 빨개진다.
   */
  const layoutSource = readFileSync(join(process.cwd(), 'app/layout.tsx'), 'utf8');
  const INJECTED_VARS = [...layoutSource.matchAll(/variable:\s*'(--[A-Za-z0-9-]+)'/g)].map(
    (match) => match[1],
  );

  const DEFINED_VARS = new Set([
    ...[...CSS.matchAll(/(--[A-Za-z0-9-]+)\s*:/g)].map((match) => match[1]),
    ...INJECTED_VARS,
  ]);
  const USED_VARS = [...CSS.matchAll(/var\(\s*(--[A-Za-z0-9-]+)/g)].map((match) => match[1]);

  it('열거가 비어 있지 않다', () => {
    expect(DEFINED_VARS.size).toBeGreaterThan(20);
    expect(USED_VARS.length).toBeGreaterThan(50);
    // 🔒 주입 경로를 읽는 데 실패하면 0건이 되고, 그러면 위 합집합이 아무것도 안 더한
    //    채로 조용히 통과한다 — 하한을 둬서 파싱이 깨진 것을 알아챈다.
    expect(INJECTED_VARS.length, 'layout 에서 주입 변수를 못 읽었다').toBeGreaterThan(0);
  });

  it('🔒 `var(--x)` 가 가리키는 토큰이 전부 정의돼 있다', () => {
    // 폴백이 있는 `var(--x, 12px)` 는 미정의여도 동작하지만, 이 레포는 폴백을 쓰지 않는다.
    const missing = [...new Set(USED_VARS.filter((name) => !DEFINED_VARS.has(name)))].sort();
    expect(missing, 'globals.css 에 정의가 없는 CSS 변수를 참조한다').toEqual([]);
  });
});

/**
 * 표 바닥폭 — **TS 상수와 CSS 규칙이 같은 값이어야 한다** (PLAN_56 Phase 8).
 *
 * 🔴 `DataTable` 이 표의 `min-width` 를 계산할 때, 폭을 안 준 열은 CSS 가 주는 바닥
 *    (`.tbl [data-flex='true'] { min-width: 240px }`)만큼 차지한다고 **가정**한다.
 *    두 숫자가 갈리면 계산된 바닥이 실제보다 작아지고, 그러면 표는 다시 짓눌린다 —
 *    그리고 그 짓눌림은 `toBeVisible()` 도 대비 검사도 통과한다
 *    (`[[clipped-layout-passes-every-sensor]]`).
 *
 * 🥇 그래서 **가정을 검사로** 바꾼다. 어느 쪽을 바꾸든 여기서 걸린다.
 */
describe('표 바닥폭 — 계산과 CSS 의 합의', () => {
  const SOURCE = readFileSync(join(process.cwd(), 'components/ui/primitives.tsx'), 'utf8');

  it('🔒 `FLEX_COLUMN_MIN_PX` 가 `.tbl [data-flex]` 의 min-width 와 같다', () => {
    const ts = /const FLEX_COLUMN_MIN_PX = (\d+);/.exec(SOURCE);
    const css = /\.tbl \[data-flex='true'\] \{ min-width: (\d+)px; \}/.exec(CSS);
    // 🥇 양성 대조 — 둘 중 하나라도 못 찾으면 아래 비교가 공허하다.
    expect(ts?.[1], 'primitives.tsx 에서 FLEX_COLUMN_MIN_PX 를 못 찾았다').toBeTruthy();
    expect(css?.[1], "globals.css 에서 .tbl [data-flex='true'] 규칙을 못 찾았다").toBeTruthy();
    expect(ts?.[1]).toBe(css?.[1]);
  });

  it('🔒 표가 바닥폭을 **실제로** 받는다 — 계산만 하고 안 쓰면 아무 일도 안 일어난다', () => {
    const table = renderToStaticMarkup(createElement(DataTable, {
      caption: '최소 폭 확인', columns: [{ key: 'what', header: '항목' }, { key: 'act', header: '보기', width: '80px' }],
      rows: [{ id: 'one', cells: { what: '업무', act: '보기' } }],
    }));
    expect(table).toMatch(/<table[^>]*style="min-width:320px"/);
  });
});

/**
 * 비슷한 매장 확인 창의 두 버튼 (webapp-upgrade F17 · R17).
 *
 * 🔴 `.reg-similar-actions button`(0,1,1)이 `.reg-cta`(0,1,0)보다 구체적이라, 주요 버튼
 *    '아니요, 별도 매장입니다'의 진한 면을 흰 면으로 덮었다. 글자는 `.reg-cta`의 흰색이 남아
 *    흰 면에 흰 글자가 됐다. 렌더·단위 시험은 CSS 순서를 보지 않아 이 결함을 잡지 못했다.
 */
describe('비슷한 매장 확인 창의 버튼 규칙 [F17]', () => {
  // 주석이 선택자 앞에 붙어 함께 잡히지 않게 먼저 지운다.
  const rules = [...CSS.replace(/\/\*[\s\S]*?\*\//g, '').matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .map(([, selector, body]) => ({ selector: selector.trim(), body }))
    .filter((rule) => rule.selector.includes('.reg-similar-actions button'));

  it('🔒 보조 버튼 규칙이 주요 버튼(.reg-cta)의 면을 덮지 않는다', () => {
    // 🥇 양성 대조 — 규칙을 못 찾으면 아래 검사가 공허하다.
    expect(rules.length).toBeGreaterThan(0);
    for (const rule of rules) {
      for (const selector of rule.selector.split(',').map((part) => part.trim())) {
        // 요청 중 잠김 규칙은 다른 비활성 버튼과 같은 면이라 주요 버튼에 걸려도 뜻이 같다.
        if (!selector.includes('.reg-similar-actions button') || selector.includes(':disabled')) continue;
        expect(selector, `${selector} 가 .reg-cta 까지 잡는다`).toContain(':not(.reg-cta)');
      }
    }
  });

  it('🔒 두 선택지가 같은 보조 버튼 모양이어도 요청 중 잠김을 보인다 [R7·R8]', () => {
    const disabled = [...CSS.replace(/\/\*[\s\S]*?\*\//g, '').matchAll(/([^{}]+)\{([^{}]*)\}/g)]
      .find(([, selector]) => selector.split(',').some((part) => part.trim() === '.reg-similar-actions button:disabled'));
    expect(disabled, '.reg-similar-actions button:disabled 규칙을 못 찾았다').toBeTruthy();
    expect(disabled?.[2]).toMatch(/cursor:\s*not-allowed/);
    expect(disabled?.[2]).toMatch(/background:\s*var\(--st-sys-bg\)/);
  });

  it('🔒 보조 버튼은 글자색을 본문 색으로 직접 정한다', () => {
    const secondary = rules.find((rule) => /background:\s*var\(--panel\)/.test(rule.body));
    expect(secondary, '보조 버튼의 흰 면 규칙을 못 찾았다').toBeTruthy();
    expect(secondary?.body).toMatch(/(^|;)\s*color:\s*var\(--ink\)/);
  });
});
