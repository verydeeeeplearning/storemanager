import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * PoS 해상도 매트릭스와 터치 규칙 (PLAN_49 M0 · `archive/prototypes/데모웹앱/README.md`).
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

/**
 * 아이콘 전용 레일 프리셋의 **위 경계** (PLAN_59 Phase 2 · 사용자 결정 DC-02).
 *
 * 🔴 종전에는 1199px 이었다. 그 경계에서 창을 **넓혔는데 카드 열이 줄었다** — 1199px 에서
 *    3열이던 허브가 1200px 에서 2열이 되고 1260px 에서 다시 3열이 됐다(리뷰 C-10). 원인은
 *    그 1px 에서 `--rail` 이 72 → 196px 로 **124px** 늘어 본문이 오히려 좁아지기 때문이다.
 *
 * 🔒 **이름 붙은 프리셋은 하나도 자리를 옮기지 않는다** — 그것이 이 숫자를 고를 수 있었던
 *    이유다. 아래 검사가 그 사실을 직접 센다. 값을 바꾸려면 그 검사부터 통과시켜야 한다.
 */
const ICON_RAIL_MAX = 1279;
const ICON_RAIL_QUERY = `@media (max-width: ${ICON_RAIL_MAX}px)`;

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
  // ⚠️ 점은 **전부** 이스케이프한다. `replace('.', …)` 는 첫 하나만 바꿔서
  //    `.pos-content > .gate-list` 같은 자손 셀렉터에서 뒤쪽 `.` 이 "아무 글자"가 된다.
  const match = new RegExp(`(^|\\n)\\s*${selector.replace(/\./g, '\\.')}\\s*\\{`).exec(scope);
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
  it('사이드바 폭을 토큰으로 둔다', () => {
    // 컴포넌트가 폭을 직접 알면 프리셋이 늘 때마다 컴포넌트를 고쳐야 한다.
    expect(tokenValue('--rail'), '--rail 미선언').not.toBeNull();
  });

  it('🔴 본문 컬럼 프리셋은 없다 — 되살리려면 쓰는 화면과 함께', () => {
    /*
      🔴 `--content-cols`(1·2·3)는 **PLAN_59 Phase 9 에서 내려갔다**(리뷰 F-01). 트랙만
         2·3개고 내용은 늘 한 칸이었다 — 5화면 × 2뷰포트 실측 10/10 이 전폭이었고,
         `data-span` 의 유일한 생산자 `Block` 은 JSX 사용처가 0건이었다.

      ⚠️ 이 파일의 프리셋 검사 넷이 그때 **함께 낡았는데 아무도 말하지 않았다** —
         `lib/design-tokens` 만 좁게 돌렸기 때문이다. 그래서 여기에도 사실을 남긴다:
         지운 상태가 정상이라는 것을, **지운 쪽 파일이 아니라 이 파일에서도** 못박는다.

      🔒 되살릴 거라면 **쓰는 화면과 같은 커밋에** 되살리고, 아래 세 프리셋 검사에
         컬럼 수 단언을 되돌려라. 정본 설명은 `design-tokens.test.ts` 의
         *'다단 프리셋이 되살아나지 않았다'* 에 있다.
    */
    expect(tokenValue('--content-cols'), '`--content-cols` 가 돌아왔다').toBeNull();
    // 🔒 양성 대조 — 조회기가 아무거나 null 로 답하는 것이 아니다.
    expect(tokenValue('--rail'), '조회기가 살아 있는 토큰도 못 찾는다').not.toBeNull();
  });

  it(`4:3 (≤${ICON_RAIL_MAX}px) 은 아이콘 전용 72px 사이드바`, () => {
    const block = mediaBlock(ICON_RAIL_QUERY);
    expect(block, 'PoS 4:3 프리셋 미정의').not.toBeNull();
    expect(tokenValue('--rail', block!)).toBe('72px');
  });

  it('🔒 경계를 옮겨도 이름 붙은 프리셋은 자리를 안 옮긴다', () => {
    // 이 검사가 `ICON_RAIL_MAX` 라는 숫자에 뜻을 준다. 없으면 그 값은 아무 데나 둬도
    // 되는 상수처럼 보이고, 다음 사람이 1200 으로 되돌려도 아무것도 빨개지지 않는다.
    const PRESETS = [
      { name: 'PoS 4:3', width: 1024, iconOnly: true },
      { name: 'PoS 5:4', width: 1280, iconOnly: false },
      { name: 'PoS 와이드', width: 1366, iconOnly: false },
      { name: 'FHD', width: 1920, iconOnly: false },
    ];
    for (const preset of PRESETS) {
      expect(
        preset.width <= ICON_RAIL_MAX,
        `${preset.name}(${preset.width}px) 이 경계 ${ICON_RAIL_MAX}px 를 넘나들었다`,
      ).toBe(preset.iconOnly);
    }
  });

  it('FHD (≥1600px) 는 240px 사이드바 · 헤더 68 · 본문 16px', () => {
    const block = mediaBlock('@media (min-width: 1600px)');
    expect(block, 'FHD 프리셋 미정의').not.toBeNull();
    expect(tokenValue('--rail', block!)).toBe('240px');
    // 수치 정본 = 데모 `PRESETS` 의 hh·fs.
    expect(tokenValue('--topbar-h', block!)).toBe('68px');
    expect(tokenValue('--font-base', block!)).toBe('16px');
  });

  it('기본값(1200~1599 · PoS 5:4·와이드)은 196px · 헤더 64 · 본문 15px', () => {
    const root = css.slice(css.indexOf(':root'), css.indexOf('}', css.indexOf(':root')));
    expect(tokenValue('--rail', root)).toBe('196px');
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
    const label = ruleBlock('.pos-nav-label', mediaBlock(ICON_RAIL_QUERY)!);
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
    expect(mediaBlock(ICON_RAIL_QUERY)).toContain('--rail');
    expect(mediaBlock('@media (min-width: 99999px)')).toBeNull();
  });
});

/* ─────────────────────────────────────────────────────────────────────────────
   본문 폭 — 같은 셸의 화면이 같은 폭을 쓴다 (2026-08-26)

   🔴 **한 셸 안에서 화면마다 폭 규칙이 달랐다.** 1440×900 시연 캡처 30장을 픽셀로 재보니
      본문 컬럼은 1202px 인데 실제로 쓰는 폭이 갈렸다:

      | 화면 | 패널 폭 | 오른쪽 사공간 |
      |---|---|---|
      | `오늘` 외 24장 | 1202px | 0 |
      | 알림함 `.inbox` | 758px | **445px** |
      | 등록 진행 `.reg-board` | 758px | **445px** |
      | 설정·매장 `.gate-list` | 760px | **442px** |
      | 운영 허브 `.ops-areas` | 592px×2 | 3카드 / 2컬럼 → 아래 오른쪽 **593px** |

      원인은 하나다 — **블록이 자기 폭을 스스로 정했다.** `.auto-closed` 는 이미 같은
      이유로 상한을 뗐는데(globals.css 의 그 주석) 형제 셋이 남아 있었다.

   🔒 이 스위트가 고정하는 것은 *폭 숫자*가 아니라 **누가 폭을 정하는가**다.
      본문 컬럼의 직계 자식은 상한을 갖지 않고, 좁은 부모 안에서 사는 블록은 유지한다.
   ───────────────────────────────────────────────────────────────────────────── */
describe('본문 폭', () => {
  const WIDE_BLOCKS = ['.inbox', '.reg-board', '.billing-panel'];

  it.each(WIDE_BLOCKS)('%s 는 스스로 폭 상한을 두지 않는다 — 폭은 본문 그리드가 정한다', (sel) => {
    const rule = ruleBlock(sel);
    expect(rule, `${sel} 미정의`).not.toBeNull();
    expect(rule, `${sel} 이 다시 자기 폭을 정한다`).not.toMatch(/max-width/);
  });

  it('🔒 `.gate-list` 는 상한을 유지하되 **본문 직계 자식일 때만** 푼다', () => {
    // 이 목록은 좁은 부모 안에서도 산다(직원 셸 560 · 초대 520 · 케이스 상세 391 ·
    // 마진/재고/점검 폼 패널). 거기서 전폭이 되면 `justify-content: space-between` 탓에
    // 라벨과 조작부가 1100px 넘게 벌어져 **넓혀서 더 안 읽히는** 상태가 된다.
    expect(ruleBlock('.gate-list'), '기본 상한이 사라졌다').toMatch(/max-width:\s*760px/);
    const scoped = ruleBlock('.pos-content > .gate-list');
    expect(scoped, '허브 화면(설정·매장)에서 상한을 푸는 규칙이 없다').not.toBeNull();
    expect(scoped).toMatch(/max-width:\s*none/);
  });

  it('운영 허브 카드는 프리셋 컬럼 수가 아니라 **카드 최소폭**으로 줄을 잡는다', () => {
    // `--content-cols` 는 *본문 컬럼*의 수다. 카드가 셋인데 컬럼이 둘이면 셋째가 홀로
    // 서고 그 옆이 통째로 빈다 — 카드가 제 최소폭을 말하면 어느 프리셋에서도 한 줄이다.
    const rule = ruleBlock('.ops-areas');
    expect(rule, '.ops-areas 미정의').not.toBeNull();
    expect(rule, '아직 프리셋 컬럼 수를 쓴다').not.toMatch(/var\(--content-cols\)/);
    expect(rule).toMatch(/repeat\(\s*auto-fit\s*,\s*minmax\(\s*min\(/);
  });

  it('🔒 좁은 프리셋 되돌림이 `.ops-areas` **뒤**에 온다 — 미디어쿼리는 우선순위를 올리지 않는다', () => {
    // 이것을 위쪽(레일 접기) 블록에 넣으면 뒤의 `.ops-areas` 가 같은 특정도로 이겨서
    // **아무 일도 일어나지 않는다.** 실패가 조용하다: 좁은 화면에서 300px 카드가 두 장씩
    // 서는데 오류는 없다. 그래서 "존재"가 아니라 **순서**를 센다.
    const base = css.indexOf('.ops-areas {');
    expect(base, '.ops-areas 기본 규칙을 찾지 못했다').toBeGreaterThan(-1);
    const overrides = [...css.matchAll(/@media \(max-width: 1199px\)/g)]
      .map((m) => m.index ?? -1)
      .filter((at) => (balanced(at) ?? '').includes('.ops-areas'));
    expect(overrides, '좁은 프리셋에서 1컬럼으로 되돌리는 규칙이 없다').not.toHaveLength(0);
    expect(Math.max(...overrides), '되돌림이 기본 규칙보다 앞에 있어 무력하다').toBeGreaterThan(
      base,
    );
  });

  it('🔒 영역 카드는 **바깥은 늘리고 안쪽은 위로 모은다** — 둘은 짝이다', () => {
    /*
      🔴 `.ops-areas { align-items: start }` 탓에 카드가 각자 제 내용 높이로만 서서
         한 줄에 선 셋의 밑변이 세 군데였다(1440px 실측: 445 · 355 · 292px).
      🔒 되돌리는 것만으로는 부족하다. grid 의 `align-content` 기본값이 `normal`(= auto
         행을 늘림)이라, 카드가 늘어나면 **안쪽 행까지** 늘어나 내용이 적은 카드는 항목
         사이가 벌어진다. 그래서 두 선언이 **함께** 있어야 한다 —
         이 검사는 그 짝을 고정한다(`hard-fail-default-needs-a-supplier`).
    */
    const outer = ruleBlock('.ops-areas');
    expect(outer, '.ops-areas 미정의').not.toBeNull();
    expect(outer, '카드가 내용 높이로만 선다 — 한 줄에 선 카드의 밑변이 갈린다').not.toMatch(
      /align-items:\s*(start|flex-start)/,
    );

    const inner = ruleBlock('.ops-area');
    expect(inner, '.ops-area 미정의').not.toBeNull();
    expect(inner, '카드가 늘어난 만큼 안쪽 내용이 벌어진다').toMatch(/align-content:\s*start/);
  });

  it('🔒 공허한 통과 방지 — 위 두 선언을 실제로 읽고 있다 (양성 대조)', () => {
    // `not.toMatch` 는 규칙을 **못 찾아도** 통과한다. 둘 다 실재하는지 먼저 못박는다.
    expect(ruleBlock('.ops-areas')).toMatch(/grid-template-columns/);
    expect(ruleBlock('.ops-area')).toMatch(/border-radius/);
  });

  it('🔒 카드가 좁아져도 영역 지표는 3열을 유지한다', () => {
    // 공용 `.stats` 는 `minmax(132px,1fr)` 자동 배치라 390px 카드 안에서 2+1 로 접힌다.
    // 그러면 "지표가 셋"이라는 사실을 화면이 잃는다.
    const rule = ruleBlock('.ops-area .stats');
    expect(rule, '영역 카드 지표 규칙이 없다').not.toBeNull();
    expect(rule).toMatch(/repeat\(\s*3\s*,/);
  });

  /* ───────────────────────────────────────────────────────────────────────────
     패널 여백 (2026-08-26 · `/settings/policy`)

     🔴 `.panel` 은 여백을 스스로 갖지 않는다 — 구 셸에서는 `.panel-title`(`18px 22px`)이
        그 일을 했다. 그래서 **제목 줄을 두지 않은 패널만** 내용이 테두리에 붙었고,
        `자동 처리 권한` 의 왼쪽 패널이 정확히 그 모양이었다(그 화면에서 가장 긴 본문이
        좌우 여백 0). 컴포넌트마다 감싸개를 넣어 고치면 다음 패널이 또 빠진다.
     ─────────────────────────────────────────────────────────────────────────── */
  it('🔒 제목 줄이 없는 패널은 스스로 여백을 갖는다', () => {
    const at = css.indexOf('.panel:not(');
    expect(at, '제목 없는 패널의 여백 규칙이 없다').toBeGreaterThan(-1);
    const rule = css.slice(at, css.indexOf('}', at) + 1);
    // 제목이 있는 패널은 제외해야 한다 — 안 그러면 여백이 두 번 쌓인다.
    expect(rule).toContain(':has(> .panel-title)');
    expect(rule).toContain(':has(> .panel-title-row)');
    // 제 여백을 가진 편집 패널도 제외한다(특정도로 이겨 30px 을 덮는다).
    expect(rule, '.action-panel 을 제외하지 않아 오른쪽 패널 여백이 줄어든다').toContain(
      ':not(.action-panel)',
    );
    expect(rule).toMatch(/padding:\s*[^;]+;/);
  });

  it('🔒 본문 그리드 안에서는 `.content-grid` 가 위 여백을 두 번 주지 않는다', () => {
    // `.pos-content` 가 이미 `gap: var(--s-4)` 로 형제를 띄운다. 48px 을 더하면
    // 표와 패널 사이가 90px 이 되어 한 화면이 두 화면처럼 끊긴다.
    const scoped = ruleBlock('.pos-content > .content-grid');
    expect(scoped, '새 셸용 상단 여백 규칙이 없다').not.toBeNull();
    expect(scoped).toMatch(/margin-top:\s*0/);
    // 구 셸(`.main`)의 기본값은 그대로 남아야 한다 — 그쪽에는 gap 이 없다.
    expect(ruleBlock('.content-grid')).toMatch(/margin-top:\s*var\(--s-7\)/);
  });

  it('🔒 공허한 통과 방지 — 상한이 남아 있는 규칙은 그대로 잡힌다', () => {
    // 위 `not.toMatch(/max-width/)` 들이 "규칙을 못 찾아서" 통과하는 것이 아님을 보인다.
    expect(ruleBlock('.reg-fields'), '폼 입력칸 상한이 사라졌다').toMatch(/max-width/);
    expect(ruleBlock('.staff-main')).toMatch(/max-width/);
    expect(ruleBlock('.no-such-block')).toBeNull();
  });
});
