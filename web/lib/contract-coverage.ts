/**
 * 계약이 보낸 필드를 화면이 읽고 있는가 (PLAN_56 Phase 1).
 *
 * ## 🔴 왜 이것이 필요한가
 *
 * 2026-08-25 시연 캡처를 보고 나온 피드백 다섯 개(*"정보가 너무 없어"*)의 원인을 세어
 * 보니, **백엔드가 이미 보내고 있는데 화면이 그리지 않는 필드**였다:
 *
 * | 화면 | 그리는 것 | 계약이 싣는 것 |
 * |---|---|---|
 * | 알림함 | 3 | 26 |
 * | 마진 줄 | 4 | 13 |
 * | 정책 | 10 (기능 1개분) | 25 |
 * | 승인함 | 7 | 15 |
 *
 * 이 레포에서 **다섯 번째** 같은 결함이다 — 근무표가 `assignments.length` 로 접었고
 * (`[[parser-discards-what-backend-sends]]`), 마진 파서가 6필드를 흘렸다(PLAN_54 C2).
 * 매번 사람이 눈으로 발견했다. 그래서 센서로 만든다.
 *
 * ## 어떻게 재는가 — 그리고 무엇을 못 재는가
 *
 * 🔒 **대조 대상을 바깥에서 읽는다.** 계약 필드 목록은 `lib/api/generated.ts`(백엔드
 *    OpenAPI 생성물)에서 파싱한다. 센서가 목록을 스스로 적으면 그것은 검사가 아니라
 *    **정의**가 된다(`[[register-gaps-as-sensors]]`).
 *
 * ⚠️ **소비 여부는 소스 문자열로 판정한다.** 타입체커 없이 "이 필드를 읽는가" 를 정확히
 *    아는 방법은 없다. 그래서 **주석을 걷어내고**(`[[grep-shaped-conclusions]]` 다섯 번째
 *    — 설명은 대상 안에 산다) `.field` · `'field'` · `"field"` 형태의 **접근 모양**만 센다.
 *
 * ⚠️ 이 판정은 **과대 계상 쪽으로 틀린다** — 파싱만 하고 렌더하지 않아도 "읽음" 이 된다.
 *    즉 이 센서가 통과해도 화면이 두껍다는 보장은 아니고, **얇아지는 것은 반드시 잡는다.**
 *    그 한계 때문에 화면 쪽 두께는 `e2e/demo/tests` 가 따로 지킨다.
 */

const COMMENT = /\/\*[\s\S]*?\*\/|(^|[^:])\/\/.*$/gm;

/** 주석을 걷어낸다 — 설명 안의 필드 이름이 "읽고 있다" 로 세어지면 센서가 헛맞는다. */
export function stripComments(source: string): string {
  return source.replace(COMMENT, (match, lead: string | undefined) =>
    match.startsWith('/*') ? ' ' : `${lead ?? ''}`,
  );
}

/**
 * `generated.ts` 한 줄에서 스키마의 필드 이름을 뽑는다.
 *
 * 형식: `"Name": { "field" : T; "opt"?: T | null; … };`
 */
export function schemaFields(generated: string, schema: string): string[] {
  const head = `"${schema}": {`;
  const start = generated.indexOf(head);
  if (start < 0) throw new Error(`generated.ts 에 ${schema} 가 없다`);
  const from = start + head.length;
  // 🔒 중첩 `{` 는 이 생성기 형식에 없다(중첩 타입은 `components["schemas"][…]` 참조다).
  const end = generated.indexOf('};', from);
  if (end < 0) throw new Error(`${schema} 의 끝을 못 찾았다`);
  const body = generated.slice(from, end);
  return [...body.matchAll(/"([a-z0-9_]+)"\s*\??\s*:/g)].map((match) => match[1]);
}

export type CoverageResult = {
  readonly schema: string;
  readonly total: number;
  readonly read: string[];
  /** 계약에 있는데 어느 소비자에서도 접근 모양이 안 보이는 필드. */
  readonly unread: string[];
};

/**
 * 필드가 소비자 소스에 **접근 모양**으로 등장하는가.
 *
 * `.field` (점 접근) · `'field'` / `"field"` (키 접근·구조분해 재명명) 셋만 인정한다.
 * 맨 문자열 포함(`in`)으로 세면 다른 질의·주석·클래스명에 얻어걸린다
 * (`[[grep-shaped-conclusions]]` 네 번째 — `in` 은 "어딘가에 있다" 만 묻는다).
 */
export function readsField(sources: readonly string[], field: string): boolean {
  const patterns = [
    new RegExp(`\\.${field}\\b`),
    new RegExp(`(['"\`])${field}\\1`),
  ];
  return sources.some((source) => patterns.some((pattern) => pattern.test(source)));
}

export function coverage(
  schema: string,
  generated: string,
  consumers: readonly string[],
): CoverageResult {
  const fields = schemaFields(generated, schema);
  const sources = consumers.map(stripComments);
  const read: string[] = [];
  const unread: string[] = [];
  for (const field of fields) {
    (readsField(sources, field) ? read : unread).push(field);
  }
  return { schema, total: fields.length, read, unread };
}
