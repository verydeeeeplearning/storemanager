/**
 * 매출·원가 직접 입력의 **판정** (PLAN_54 C2 Phase 4).
 *
 * 🔴 마진 화면의 빈 상태가 오래 *"POS 연동 또는 직접 입력"* 이라 말했는데, 직접 입력하는
 *    경로가 제품에 없었다. 백엔드도 없었고(C2 Phase 3 에서 만들었다) 화면도 없었다.
 *
 * 🔒 **판정을 컴포넌트에서 빼 둔다.** 이 레포의 웹 검증은 `web/lib/*` 에 몰려 있고
 *    컴포넌트는 렌더만 본다. 숫자 판정이 JSX 안에 있으면 그 규칙은 검증되지 않는다.
 */

export type MenuCostDraft = {
  readonly menuId: string;
  readonly name: string;
  readonly unitCost: string;
  readonly sellPrice: string;
};

export type SalesDraft = {
  readonly menuId: string;
  readonly units: string;
};

/** 왜 아직 보낼 수 없는지. 🔒 빈 배열이면 보낼 수 있다 — 버튼만 잠그지 않는다. */
export type Blocker = { readonly field: string; readonly reason: string };

const MAX_KRW = 100_000_000;
const MAX_UNITS = 1_000_000;

function wholeNumber(raw: string): number | null {
  const trimmed = raw.trim();
  // 🔒 `Number('')` 은 0 이다. 빈 칸을 0 으로 받으면 "입력하지 않음"과 "0원"이 섞인다.
  if (trimmed === '') return null;
  if (!/^\d+$/.test(trimmed)) return null;
  return Number(trimmed);
}

export function menuCostBlockers(draft: MenuCostDraft): Blocker[] {
  const blockers: Blocker[] = [];
  if (draft.menuId.trim() === '') {
    blockers.push({ field: 'menuId', reason: '메뉴 코드를 적어 주세요.' });
  }
  if (draft.name.trim() === '') {
    blockers.push({ field: 'name', reason: '메뉴 이름을 적어 주세요.' });
  }
  const cost = wholeNumber(draft.unitCost);
  const price = wholeNumber(draft.sellPrice);
  if (cost === null || cost > MAX_KRW) {
    blockers.push({ field: 'unitCost', reason: '원가를 0 이상의 숫자로 적어 주세요.' });
  }
  if (price === null || price > MAX_KRW) {
    blockers.push({ field: 'sellPrice', reason: '판매가를 0 이상의 숫자로 적어 주세요.' });
  }
  // 🔒 **판매가보다 원가가 높은 것을 막지 않는다.** 그건 실제로 일어나는 일이고,
  //    화면이 `적자` 로 말해야 하는 상태다. 여기서 막으면 적자 메뉴를 기록할 수 없다.
  return blockers;
}

export function salesBlockers(draft: SalesDraft): Blocker[] {
  const blockers: Blocker[] = [];
  if (draft.menuId.trim() === '') {
    blockers.push({ field: 'menuId', reason: '메뉴 코드를 적어 주세요.' });
  }
  const units = wholeNumber(draft.units);
  if (units === null || units < 1 || units > MAX_UNITS) {
    blockers.push({ field: 'units', reason: '판매 수량을 1 이상의 숫자로 적어 주세요.' });
  }
  return blockers;
}

export function menuCostBody(
  draft: MenuCostDraft,
  storeId: string,
  businessDate: string,
): Record<string, unknown> | null {
  if (menuCostBlockers(draft).length > 0) return null;
  return {
    store_id: storeId,
    menu_id: draft.menuId.trim(),
    name: draft.name.trim(),
    unit_cost_krw: Number(draft.unitCost.trim()),
    sell_price_krw: Number(draft.sellPrice.trim()),
    effective_from: businessDate,
  };
}

export function salesBody(
  draft: SalesDraft,
  storeId: string,
  businessDate: string,
  idempotencyKey: string,
): Record<string, unknown> | null {
  if (salesBlockers(draft).length > 0) return null;
  return {
    store_id: storeId,
    business_date: businessDate,
    menu_id: draft.menuId.trim(),
    units_sold: Number(draft.units.trim()),
    idempotency_key: idempotencyKey,
  };
}

/**
 * 같은 (매장·영업일·메뉴) 입력은 **같은 키**를 만든다.
 *
 * 🔴 키를 매번 새로 만들면(`crypto.randomUUID()`) 두 번 눌렀을 때 **매출이 두 배**가
 *    된다. 멱등키의 뜻이 "이 요청을 다시 보낸 것"인데, 무작위 키는 매번 다른 요청이라
 *    말하는 셈이다. 백엔드는 멱등을 지키는데 화면이 그것을 무력화한다.
 *
 * 🔒 수량이 키에 **들어가지 않는다.** 같은 메뉴의 수량을 고쳐 다시 보내는 것은 같은
 *    사실의 정정이므로 409 로 드러나야 한다 — 조용히 두 줄이 되면 합계가 부푼다.
 */
export function salesIdempotencyKey(storeId: string, businessDate: string, menuId: string): string {
  return `manual-sale:${storeId}:${businessDate}:${menuId.trim()}`;
}

/** 응답 상태 → 사람 말. 🔒 재시도가 통하는 실패와 통하지 않는 실패를 섞지 않는다. */
export function entryFailureMessage(status: number): string {
  if (status === 409) {
    return '같은 메뉴에 다른 수량이 이미 기록돼 있습니다. 기존 기록을 확인해 주세요.';
  }
  if (status === 403) return '이 매장에 입력할 권한이 없습니다.';
  if (status === 401) return '로그인이 만료되었습니다. 다시 로그인해 주세요.';
  if (status === 422 || status === 400) return '입력 값을 다시 확인해 주세요.';
  if (status === 503) return '지금은 입력을 받을 수 없습니다. 잠시 후 다시 시도해 주세요.';
  return '저장하지 못했습니다. 잠시 후 다시 시도해 주세요.';
}

/**
 * 두 판정을 합칠 때 **같은 칸을 두 번 말하지 않는다**.
 *
 * 🔴 원가 판정과 판매량 판정이 **둘 다** `menuId` 를 본다. 그대로 이어 붙이면 빈 폼에
 *    *"메뉴 코드를 적어 주세요"* 가 두 줄 뜨고, React 는 같은 `key` 로 경고를 낸다.
 *    한 칸이 두 번 지적당하면 사용자는 두 가지가 잘못된 줄로 읽는다.
 *
 * 🔒 **먼저 나온 것을 남긴다** — 원가 쪽 문구가 더 구체적이다.
 */
export function mergeBlockers(...groups: readonly Blocker[][]): Blocker[] {
  const seen = new Set<string>();
  const merged: Blocker[] = [];
  for (const blocker of groups.flat()) {
    if (seen.has(blocker.field)) continue;
    seen.add(blocker.field);
    merged.push(blocker);
  }
  return merged;
}
