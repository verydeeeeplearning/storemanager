/**
 * CSS 커스텀 프로퍼티 파서 — **의존 0 모듈**.
 *
 * 🔴 **이 파일이 있는 이유는 같은 버그를 두 번 겪었기 때문이다.**
 *
 * `brand-tokens.test.ts` 가 2026-08-21 에 `--sub: 4.53 → 5.13:1` 이라는 **주석 문장**을
 * 선언으로 읽어 실제 선언보다 먼저 매치했다. 그때 `stripComments` 로 고쳤다. 그런데
 * 2026-08-24 에 `design-tokens.test.ts` 를 새로 쓰면서 **파서를 새로 짰고, 같은 함정에
 * 똑같이 빠졌다.**
 *
 * 수정이 파일 하나에만 있었기 때문이다. 파서가 둘이면 한쪽만 고쳐지고, 두 센서가 **다른
 * 답**을 내면서 둘 다 맞아 보인다(`upsert-tests-half-the-code`).
 *
 * 🔒 CSS 토큰을 읽는 새 센서를 만들면 **여기를 쓴다.** 정규식을 새로 짜지 마라.
 */

/**
 * CSS 주석 제거.
 *
 * 🔒 파싱 전에 **반드시** 부른다. 이 레포의 `globals.css` 는 결정 근거를 주석으로 길게
 * 적는 관습이 있어서, 토큰명이 문장 속에 자주 등장한다 — 주석 밀도가 높을수록 문자열
 * 센서가 헛맞는다.
 */
export function stripComments(css: string): string {
  return css.replace(/\/\*[\s\S]*?\*\//g, '');
}

/** 선언된 토큰 값. 주석은 무시한다. 없으면 `null`. */
export function tokenValue(css: string, name: string): string | null {
  const match = stripComments(css).match(new RegExp(`${name}\\s*:\\s*([^;]+);`));
  return match ? match[1].trim() : null;
}

/**
 * `px` 단위 토큰의 수치. 선언이 없거나 px 가 아니면 `null`.
 *
 * 호출자가 단언 문구를 소유하도록 던지지 않고 `null` 을 돌려준다.
 */
export function pxTokenValue(css: string, name: string): number | null {
  const raw = tokenValue(css, name);
  if (raw === null) return null;
  const match = raw.match(/^([0-9.]+)px$/);
  return match ? Number(match[1]) : null;
}

/** `:root { … }` 블록. 리터럴 값이 허용되는 유일한 구역. */
export function rootBlock(css: string): string {
  const start = css.indexOf(':root');
  if (start < 0) return '';
  const end = css.indexOf('}', start);
  return end < 0 ? css.slice(start) : css.slice(start, end);
}

/** `var(--name)` 참조가 한 번이라도 있는가. 선언 자체는 세지 않는다. */
export function isReferenced(css: string, name: string): boolean {
  return new RegExp(`var\\(\\s*${name}\\s*[,)]`).test(stripComments(css));
}

/**
 * 주어진 속성의 원시 px 값 목록.
 *
 * @param pattern 캡처 그룹 1이 수치인 전역 정규식 (예: `/font-size:\s*([0-9.]+)px/g`)
 */
export function rawPxValues(css: string, pattern: RegExp): number[] {
  return [...stripComments(css).matchAll(pattern)].map((m) => Number(m[1]));
}

export type CssRule = { readonly selector: string; readonly body: string };

/**
 * 규칙 목록 — `선택자 { 본문 }` 쌍.
 *
 * `@media` 래퍼는 건너뛰고 **그 안의 규칙**을 집는다. 선택자 자리에 `{` 가 올 수 없으므로
 * 중첩 블록은 자연히 안쪽부터 매치된다.
 *
 * 🔒 정규식을 새로 짜지 말고 이것을 써라 — 파서가 둘이면 한쪽만 고쳐지고 두 센서가
 *    **다른 답**을 내면서 둘 다 맞아 보인다(이 파일이 존재하는 이유).
 */
export function cssRules(css: string): CssRule[] {
  const out: CssRule[] = [];
  for (const match of stripComments(css).matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const selector = match[1].trim();
    // `@media`·`@supports` 래퍼와 빈 선택자는 규칙이 아니다.
    if (!selector || selector.startsWith('@')) continue;
    out.push({ selector, body: match[2] });
  }
  return out;
}

/** 선택자 하나의 선언 본문. 콤마로 묶인 선택자 목록도 각각으로 본다. 없으면 `null`. */
export function ruleBody(css: string, selector: string): string | null {
  for (const rule of cssRules(css)) {
    const selectors = rule.selector.split(',').map((part) => part.trim());
    if (selectors.includes(selector)) return rule.body;
  }
  return null;
}

/**
 * 주어진 패턴을 **본문에서** 참조하는 선택자 목록.
 *
 * 허용 목록 방식 센서의 재료다 — "이 토큰을 아직 쓰는 곳"을 열거해 두면, 새 표면이
 * 조용히 그 목록에 들어오는 순간 센서가 빨개진다.
 *
 * ⚠️ `pattern` 에 `g` 플래그를 주지 마라 — `test`/`match` 가 상태를 갖는다.
 */
export function selectorsReferencing(css: string, pattern: RegExp): string[] {
  const found = new Set<string>();
  for (const rule of cssRules(css)) {
    if (!pattern.test(rule.body)) continue;
    for (const part of rule.selector.split(',')) found.add(part.trim());
  }
  return [...found];
}

/**
 * `var(--x)` 참조를 `:root` 선언값으로 되푼다.
 *
 * 🔴 **형태·크기를 검사하는 센서는 이것을 먼저 불러야 한다.** 값이 토큰 뒤로 들어가는
 * 순간 리터럴을 찾는 검사가 조용히 빗나가기 때문이다 — `brand-shape.test.ts` 가
 * 2026-08-24 에 정확히 그렇게 실명했다(`.button` 은 여전히 pill 인데 센서만 못 봤다).
 *
 * 중첩 참조(`--a: var(--b)`)를 위해 최대 `depth` 회 반복한다.
 */
export function resolveVars(css: string, text: string, depth = 4): string {
  const declared = new Map<string, string>();
  const root = stripComments(rootBlock(css));
  for (const m of root.matchAll(/(--[a-z0-9-]+)\s*:\s*([^;]+);/g)) {
    declared.set(m[1], m[2].trim());
  }

  let out = text;
  for (let i = 0; i < depth; i += 1) {
    const next = out.replace(/var\(\s*(--[a-z0-9-]+)\s*(?:,[^)]*)?\)/g, (whole, name) =>
      declared.has(name) ? (declared.get(name) as string) : whole,
    );
    if (next === out) break;
    out = next;
  }
  return out;
}
