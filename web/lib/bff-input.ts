/**
 * BFF 입력 검증 프리미티브 — 방어심도 (`AUDIT_remaining_plan_20260817` §9.2).
 *
 * ## 🔴 무엇이 문제였나
 *
 * 진단이 "무검증 26개" 라고 적었으나 전수 확인 결과 **4개**였다(`actions`·`inquiries`·
 * `approvals`·`consents`). 오차가 안전한 방향이라 사고로 이어지진 않았지만, 그 4개는
 * 실제로 형식·길이를 보지 않는다. 그리고 하나(`consents`)는 더 나빴다 —
 * **클라이언트 본문을 통째로 spread** 해서 업스트림에 넘겼다:
 *
 *     body: JSON.stringify({ ...body, subjectId: identity.actorId })
 *
 * `SPEC_화면_배선` §5 절차 5 가 *"허용 필드만 재구성해 전달한다"* 라고 적어 둔 바로
 * 그 규칙이 깨져 있었다. 업스트림이 `extra="forbid"` 라 지금은 422 로 막히지만, 그것은
 * **업스트림이 엄격해서 안전한 것**이지 BFF 가 막고 있는 것이 아니다.
 *
 * ## 🔒 왜 길이 상한이 방어인가
 *
 * 상한 없는 문자열은 업스트림까지 갔다가 거절된다. 그 왕복이 곧 증폭이고, 로그·트레이스에
 * 남는 것도 그만큼 커진다. 여기서 자르면 그 표면이 사라진다.
 */

export const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export function hasSameOrigin(request: Request): boolean {
  try {
    const url = new URL(request.url);
    const host = request.headers.get('host') ?? url.host;
    if (!['http:', 'https:'].includes(url.protocol) || !host || /[\\/\s,@?#]/.test(host)) return false;
    return request.headers.get('origin') === new URL(`${url.protocol}//${host}`).origin;
  } catch { return false; }
}

/** 🔒 느슨한 `[0-9a-f-]{36}` 은 `------------------------------------` 도 통과시킨다. */
export function isUuid(value: unknown): value is string {
  return typeof value === 'string' && UUID_PATTERN.test(value);
}

/**
 * 다듬은 문자열 — 비었거나 상한을 넘으면 `null`.
 *
 * 🔒 **자르지 않고 거절한다.** 조용히 자르면 사용자가 쓴 것과 저장된 것이 달라지고,
 *    그 차이는 나중에 "왜 내 글이 잘렸지" 로만 보인다.
 */
export function boundedText(value: unknown, max: number, min = 1): string | null {
  if (typeof value !== 'string') return null;
  const trimmed = value.trim();
  if (trimmed.length < min || trimmed.length > max) return null;
  return trimmed;
}

/** 정해진 어휘 중 하나. 🔒 모르는 값은 `null` — 업스트림에 흘려보내 판단시키지 않는다. */
export function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T | null {
  return typeof value === 'string' && (allowed as readonly string[]).includes(value)
    ? (value as T)
    : null;
}

/**
 * `null`·`undefined` 가 하나라도 있으면 전체가 `null`.
 *
 * 사용:
 * ```ts
 * const fields = allPresent({ purpose: boundedText(body?.purpose, 100), ... });
 * if (!fields) return error422;
 * ```
 * 🔒 필드별로 `if` 를 쓰면 하나를 빠뜨려도 통과한다 — 한 번에 모아서 판정한다.
 */
export function allPresent<T extends Record<string, unknown>>(
  fields: T,
): { [K in keyof T]: NonNullable<T[K]> } | null {
  for (const value of Object.values(fields)) {
    if (value === null || value === undefined) return null;
  }
  return fields as { [K in keyof T]: NonNullable<T[K]> };
}
