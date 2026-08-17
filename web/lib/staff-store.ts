/**
 * `GET /api/stores` 응답에서 쓸 매장을 고른다 — 직원 화면 공용.
 *
 * 🔒 **"못 읽음"과 "매장 없음"을 부르는 쪽에서 구별할 수 있어야 한다.** 직원이 할 일이
 *    정반대이기 때문이다: 전자는 다시 시도, 후자는 점주에게 배정을 요청.
 *    그래서 이 함수는 **파싱 결과만** 돌려주고(`null` = 접근 가능한 매장 0건), 통신 실패는
 *    호출자의 `catch` 가 따로 잡는다.
 *
 * 백엔드 `GET /v1/stores` 는 `hq_admin` 이면 테넌트 전 매장, 그 외는 **활성 멤버십 매장만**
 * 준다. `default_store_id` 는 접근 가능할 때만 채워지고 아니면 `null` 이다.
 */

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export type StoreOption = { readonly id: string; readonly name: string };

export function parseStoreOptions(payload: unknown): StoreOption[] {
  const raw = (payload ?? {}) as { items?: unknown };
  if (!Array.isArray(raw.items)) return [];
  const options: StoreOption[] = [];
  for (const entry of raw.items) {
    const item = entry as { id?: unknown; name?: unknown };
    if (typeof item?.id !== 'string' || !UUID.test(item.id)) continue;
    options.push({ id: item.id, name: typeof item.name === 'string' && item.name ? item.name : '이름 없는 매장' });
  }
  return options;
}

/** 기본 매장 — 서버가 지정한 것이 접근 가능하면 그것, 아니면 첫 번째. 없으면 `null`. */
export function pickDefaultStore(payload: unknown): string | null {
  const options = parseStoreOptions(payload);
  const raw = (payload ?? {}) as { default_store_id?: unknown };
  const preferred = raw.default_store_id;
  if (typeof preferred === 'string' && options.some((item) => item.id === preferred)) {
    return preferred;
  }
  return options[0]?.id ?? null;
}
