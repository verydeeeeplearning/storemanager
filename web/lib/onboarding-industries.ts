/**
 * 매장 등록 폼의 업종 선택지 (P71-F052 · `GET /v1/onboarding/industries`).
 *
 * 🔒 **선택지는 서버 카탈로그가 정한다.** 화면이 업종 목록을 따로 들고 있으면 카탈로그에
 *    업종이 늘어도 화면은 알지 못하고, 반대로 화면에만 있는 업종은 고르면 기본 구성이
 *    비어 버린다. `value` 는 카탈로그의 정본 이름이고 `label` 은 화면에 적는 한국어 이름이다.
 *
 * 🔒 **모양이 틀리면 전체를 버린다**(부분 렌더링 금지). 반쯤 읽은 목록은 누락된 업종이 있는
 *    사실을 숨긴다. 호출자는 `null` 이나 빈 배열이면 업종 칸을 그리지 않고, 등록은 막지 않는다.
 */

export type IndustryOption = {
  /** 요청 본문의 `bizType` 으로 돌아가는 카탈로그 정본 이름. */
  value: string;
  label: string;
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim().length > 0 ? value : null;
}

export function parseIndustryOptions(payload: unknown): IndustryOption[] | null {
  const root = record(payload);
  if (!root || !Array.isArray(root.items)) return null;

  const options: IndustryOption[] = [];
  const seen = new Set<string>();
  for (const item of root.items) {
    const entry = record(item);
    const value = entry ? text(entry.value) : null;
    const label = entry ? text(entry.label) : null;
    if (!value || !label || seen.has(value)) return null;
    seen.add(value);
    options.push({ value, label });
  }
  return options;
}
