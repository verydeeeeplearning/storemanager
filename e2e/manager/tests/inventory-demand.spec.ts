import { expect, test, type Page } from '@playwright/test';
import { RUN_TAG, DEV_STORE_ID } from '../harness';
import type { InventoryDemand } from '../../../web/lib/inventory-demand';
import { requireNativeProfile } from '../fixtures/native-work';

async function prepareDemand(page: Page, sku: string, actualOrder = 7) {
  requireNativeProfile();
  await page.goto('/store/inventory');
  async function occurredNow() {
    return page.evaluate(() => {
      const value = new Date();
      return new Date(value.getTime() - value.getTimezoneOffset() * 60_000).toISOString().slice(0, 19);
    });
  }
  const times = await page.evaluate(() => {
    function local(offset: number) {
      const value = new Date(Date.now() + offset);
      return new Date(value.getTime() - value.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
    }
    return { ordered: local(-600_000), acknowledged: local(-300_000), arrived: local(-60_000),
      start: local(86_400_000), end: local(108_000_000), later: local(864_000_000) };
  });
  await page.getByRole('button', { name: '재고 적기', exact: true }).click();
  await page.getByLabel('품목 1', { exact: true }).fill(sku);
  await page.getByLabel('단위', { exact: true }).fill('kg');
  await page.getByLabel('지금 남은 수량', { exact: true }).fill('0');
  await page.getByLabel('하루에 쓰는 양', { exact: true }).fill('1');
  await page.getByLabel('단위당 원가 (원)', { exact: true }).fill('1000');
  const count = page.waitForResponse(r => r.url().endsWith('/inventory/snapshots') && r.request().method() === 'POST');
  await page.getByRole('button', { name: '재고 기록하기', exact: true }).click();
  expect((await count).status()).toBe(201);
  await page.reload();
  await page.getByRole('button', { name: '발주 규칙 정하기', exact: true }).click();
  await page.getByLabel('어떤 품목', { exact: true }).selectOption(sku);
  await page.getByLabel('어디서 받나요', { exact: true }).fill('합성 공급처');
  await page.getByLabel('주문하고 받기까지 (일)', { exact: true }).fill('0');
  await page.getByLabel('받은 뒤 버틸 기간 (일)', { exact: true }).fill('7');
  await page.getByLabel('안전 재고', { exact: true }).fill('0');
  await page.getByLabel('한 묶음 수량', { exact: true }).fill('1');
  await page.getByLabel('최소 주문 수량', { exact: true }).fill('1');
  const policy = page.waitForResponse(r => r.url().includes('/inventory/policies/') && r.request().method() === 'PUT');
  await page.getByRole('button', { name: '발주 규칙 저장', exact: true }).click();
  expect((await policy).status()).toBe(200);
  await page.reload();
  await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
  await page.getByLabel('필요한 품목', { exact: true }).fill(sku);
  await page.getByLabel('필요 수량의 단위', { exact: true }).fill('kg');
  await page.getByLabel('필요 수량', { exact: true }).fill('7');
  await page.getByLabel('필요 시작 시각', { exact: true }).fill(times.start);
  await page.getByLabel('필요 마감 시각', { exact: true }).fill(times.end);
  await page.getByLabel('수요 근거', { exact: true }).fill(`${sku} 합성 행사 ${RUN_TAG}`);
  const demand = page.waitForResponse(r => r.url().endsWith('/inventory/demands') && r.request().method() === 'POST');
  await page.getByRole('button', { name: '필요 물량 기록하기', exact: true }).click();
  const demandResponse = await demand;
  expect(demandResponse.status()).toBe(201);
  const demandId = (await demandResponse.json()).item.demand_id;
  await page.getByRole('button', { name: '발주안 만들기', exact: true }).click();
  await page.getByLabel('어떤 품목', { exact: true }).selectOption(sku);
  await page.getByLabel('지금 남은 수량', { exact: true }).fill('0');
  await page.getByLabel('하루에 쓰는 양', { exact: true }).fill('1');
  await page.getByLabel('단위당 원가 (원)', { exact: true }).fill('1000');
  const proposal = page.waitForResponse(r => r.url().endsWith('/api/orders') && r.request().method() === 'POST');
  await page.getByRole('button', { name: '발주안 만들기', exact: true }).click();
  const proposalResponse = await proposal;
  expect(proposalResponse.status()).toBe(201);
  const proposalId = (await proposalResponse.json()).item.proposal_id;
  await page.goto(`/store/orders/${proposalId}`);
  await page.getByText('이 발주가 채울 수요 연결', { exact: true }).click();
  await page.getByLabel('채울 수요', { exact: true }).selectOption(demandId);
  await page.getByLabel('연결할 발주 품목', { exact: true }).selectOption(sku);
  await page.getByLabel('공급받을 예정 시각', { exact: true }).fill(times.start);
  const linked = page.waitForResponse(r => r.url().endsWith('/order-lines') && r.request().method() === 'POST');
  await page.getByRole('button', { name: '발주 물량 연결하기', exact: true }).click();
  expect((await linked).status()).toBe(201);
  await page.getByRole('button', { name: '주문했다고 적기', exact: true }).click();
  await page.getByLabel('어디에 어떻게 주문하셨나요', { exact: true }).fill(`합성 전화 주문 ${RUN_TAG}`);
  await page.getByLabel('언제 주문하셨나요', { exact: true }).fill(times.ordered);
  await page.getByLabel('언제쯤 온다고 하나요 (선택)', { exact: true }).fill(times.start);
  if (actualOrder !== 7) await page.getByLabel(`${sku} 실제 주문 수량`, { exact: true }).fill(String(actualOrder));
  const ordered = page.waitForResponse(r => r.url().endsWith('/manual-order-attestations') && r.request().method() === 'POST');
  await page.getByRole('button', { name: '기록하기', exact: true }).click();
  expect((await ordered).status()).toBe(201);
  return { times, demandId, proposalId, occurredNow };
}

for (const [actualOrder, cancelled] of [[7, 0], [5, 0], [9, 0], [9, 1]]) {
test(`실제 주문 ${actualOrder}kg·취소 ${cancelled}kg의 잔량을 뒤 기간에 배분하고 입고를 한 번만 반영한다`, async ({ page }) => {
  const caseKey = `${actualOrder}-${cancelled}`;
  const pending = actualOrder - 2 - cancelled;
  const confirmed = Math.max(0, 1 - cancelled);
  const sku = `기간 배분 원두 ${caseKey} ${RUN_TAG}`;
  const { times, demandId, proposalId, occurredNow } = await prepareDemand(page, sku, actualOrder);
  const listing = await page.request.get(`/api/inventory/demands?storeId=${DEV_STORE_ID}`);
  expect(listing.ok()).toBeTruthy();
  const original = ((await listing.json()).items as InventoryDemand[]).find(item => item.demand_id === demandId)!;
  const allocation = original.allocations[0].allocation_id;
  const ack = await page.request.post(`/api/inventory/allocations/${allocation}/supplier-events`, { data: {
    kind: 'accepted', quantity: '3', unit: 'kg', occurredAt: new Date().toISOString(),
    sourceRef: `합성 부분 수락 ${caseKey} ${RUN_TAG}`, idempotencyKey: `move-ack:${caseKey}:${RUN_TAG}`,
  } });
  expect(ack.status(), await ack.text()).toBe(201);
  async function receive(key: string, quantity: string) {
    const response = await page.request.post(`/api/order-proposals/${proposalId}/arrival-events`, { data: {
      proposalVersion: 1, arrivedAt: new Date().toISOString(), eventType: 'partial',
      receivedLines: [{ sku, unit: 'kg', quantity }], evidenceRef: `합성 납품서 ${key} ${RUN_TAG}`,
      idempotencyKey: `move-receipt:${caseKey}:${key}:${RUN_TAG}`,
    } });
    expect(response.status(), await response.text()).toBe(201);
  }
  await receive('before', '2');
  if (cancelled) {
    const response = await page.request.post(`/api/inventory/allocations/${allocation}/supplier-events`, { data: {
      kind: 'cancelled', quantity: String(cancelled), unit: 'kg', occurredAt: new Date().toISOString(),
      sourceRef: `합성 부분 취소 ${caseKey} ${RUN_TAG}`, idempotencyKey: `move-cancel:${caseKey}:${RUN_TAG}`,
    } });
    expect(response.status(), await response.text()).toBe(201);
  }
  const eta = await page.evaluate(value => new Date(value).toISOString(), times.later);
  const future = await page.request.post('/api/inventory/demands', { data: {
    storeId: DEV_STORE_ID, sku, unit: 'kg', quantity: '7', allowedSurplus: '0',
    neededFrom: new Date(Date.parse(eta) - 3_600_000).toISOString(),
    neededUntil: new Date(Date.parse(eta) + 21_600_000).toISOString(),
    sourceRef: `합성 다음 행사 ${caseKey} ${RUN_TAG}`,
  } });
  expect(future.status(), await future.text()).toBe(201);
  const targetId = (await future.json()).item.demand_id;
  await page.goto('/store/inventory');
  await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
  const regions = page.getByRole('region', { name: `${sku} 물량 수요`, exact: true });
  const originalSupply = `공급 물량 7 kg · 받은 양 2 · 해제 ${Math.max(0, 7 - actualOrder) + cancelled}`;
  const originalRegion = regions.filter({ has: page.getByText(originalSupply, { exact: true }) });
  await originalRegion.getByText(originalSupply, { exact: true }).click();
  await originalRegion.getByText('납기 확인 기록하기', { exact: true }).click();
  await originalRegion.getByLabel('새로 확인한 입고 예정일').fill(times.later);
  await originalRegion.getByLabel('납기를 확인한 시각').fill(await occurredNow());
  await originalRegion.getByLabel('납기 확인 근거').fill(`다음 행사 전 도착 확인 ${RUN_TAG}`);
  const promised = page.waitForResponse(r => r.url().endsWith('/delivery-promises') && r.request().method() === 'POST');
  await originalRegion.getByRole('button', { name: '납기 확인 저장', exact: true }).click();
  expect((await promised).status()).toBe(201);
  await originalRegion.getByText('미입고 잔량을 다른 기간에 배분하기', { exact: true }).click();
  await expect(originalRegion.getByText(new RegExp(`늦게 올 잔량 전체 ${pending} kg`))).toBeVisible();
  await originalRegion.getByLabel('배분받을 수요').selectOption(targetId);
  await originalRegion.getByLabel('배분 근거', { exact: true }).fill(`합성 다음 행사 배분 ${RUN_TAG}`);
  const moved = page.waitForResponse(r => r.url().endsWith('/reallocations') && r.request().method() === 'POST');
  await originalRegion.getByRole('button', { name: '미입고 잔량 옮기기', exact: true }).click();
  const moveResponse = await moved;
  expect(moveResponse.status(), await moveResponse.text()).toBe(201);
  expect((await moveResponse.json()).item.source_unallocated_before).toBe(String(Math.max(0, actualOrder - 7)));
  const oldResult = regions.filter({ has: page.getByText(/^뒤 기간 수요로 옮긴 미입고 잔량/) });
  const target = regions.filter({ has: page.getByText(/^이전 기간 수요에서 옮겨 온 미입고 잔량/) });
  await expect(oldResult.getByText(/입고 2 · 수락한 미입고 0 · 확인 전 미입고 0/)).toBeVisible();
  await expect(target.getByText(`입고 0 · 수락한 미입고 ${confirmed} · 확인 전 미입고 ${pending - confirmed} kg`, { exact: true })).toBeVisible();
  const currentRow = page.getByRole('row').filter({ hasText: sku }).filter({ has: page.getByText('입출고 반영 재고', { exact: true }) });
  for (const [label, amount] of [['다른 기간 수요에 배분한 미입고 물량', String(pending)],
    ['이번 계산의 새 발주를 막는 미입고 물량', '0'], ['이번 계산에 배분된 수락 미입고', '0'], ['제안 수량', '5']]) {
    await expect(currentRow.locator('dl > div').filter({ has: page.getByText(label, { exact: true }) }).locator('dd')).toHaveText(`${amount} kg`);
  }
  await receive('after-one', '2');
  await receive('after-two', String(pending - 2));
  await page.reload();
  await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
  await expect(oldResult.getByText(/입고 2 · 수락한 미입고 0 · 확인 전 미입고 0/)).toBeVisible();
  await expect(target.getByText(`입고 ${pending} · 수락한 미입고 0 · 확인 전 미입고 0 kg`, { exact: true })).toBeVisible();
  const stockRow = page.getByRole('row').filter({ hasText: sku }).filter({ has: page.getByText('입출고 반영 재고', { exact: true }) });
  await expect(stockRow.getByText('남은 재고 2 kg', { exact: true })).toBeVisible();
  await expect(stockRow.locator('dl > div').filter({ has: page.getByText('입출고 반영 재고', { exact: true }) }).locator('dd')).toHaveText(`${pending + 2} kg`);
  await expect(stockRow.locator('dl > div').filter({ has: page.getByText('예약 중', { exact: true }) }).locator('dd')).toHaveText(`${pending} kg`);
  if (cancelled) {
    await page.getByLabel('기록을 찾을 품목', { exact: true }).fill(sku);
    const filtered = page.waitForResponse(response => response.request().method() === 'GET'
      && response.url().includes('/api/inventory/demands?') && new URL(response.url()).searchParams.get('sku') === sku);
    await page.getByRole('button', { name: '이 품목의 수요 찾기', exact: true }).click();
    const filteredResponse = await filtered;
    expect(filteredResponse.status()).toBe(200);
    const filteredItems = (await filteredResponse.json()).items as InventoryDemand[];
    expect(filteredItems).toHaveLength(2);
    expect(filteredItems.every(item => item.sku === sku)).toBe(true);
    expect(filteredItems.find(item => item.demand_id === targetId)?.received_quantity).toBe(String(pending));
    expect(filteredItems.find(item => item.demand_id === targetId)?.fulfilled).toBe(false);
    await expect(regions).toHaveCount(2);
    await expect(target.getByText(`입고 ${pending} · 수락한 미입고 0 · 확인 전 미입고 0 kg`, { exact: true })).toBeVisible();
  }
  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  await target.screenshot({ path: `tmp/r3b-r5-20261016/inventory-reallocation-${caseKey}-${RUN_TAG}-mobile.png` });
});
}

test('미입고 5kg을 두 기간에 3kg·2kg으로 나누고 실제 입고를 각각 예약한다', async ({ page }) => {
  const sku = `분할 배분 원두 ${RUN_TAG}`;
  const { times, demandId, proposalId } = await prepareDemand(page, sku);
  const listing = await page.request.get(`/api/inventory/demands?storeId=${DEV_STORE_ID}&sku=${encodeURIComponent(sku)}`);
  expect(listing.status()).toBe(200);
  const original = ((await listing.json()).items as InventoryDemand[]).find(item => item.demand_id === demandId)!;
  const allocation = original.allocations[0].allocation_id;
  async function receive(key: string, quantity: string) {
    const response = await page.request.post(`/api/order-proposals/${proposalId}/arrival-events`, { data: {
      proposalVersion: 1, arrivedAt: new Date().toISOString(), eventType: 'partial',
      receivedLines: [{ sku, unit: 'kg', quantity }], evidenceRef: `합성 분할 납품 ${key} ${RUN_TAG}`,
      idempotencyKey: `split-receipt:${key}:${RUN_TAG}`,
    } });
    expect(response.status(), await response.text()).toBe(201);
  }
  await receive('before', '2');
  const ack = await page.request.post(`/api/inventory/allocations/${allocation}/supplier-events`, { data: {
    kind: 'accepted', quantity: '3', unit: 'kg', occurredAt: new Date().toISOString(),
    sourceRef: `합성 분할 수락 ${RUN_TAG}`, idempotencyKey: `split-ack:${RUN_TAG}`,
  } });
  expect(ack.status(), await ack.text()).toBe(201);
  const eta = await page.evaluate(value => new Date(value).toISOString(), times.later);
  const promise = await page.request.post(`/api/inventory/allocations/${allocation}/delivery-promises`, { data: {
    expectedArrival: eta, occurredAt: new Date().toISOString(), sourceRef: `합성 분할 납기 ${RUN_TAG}`,
    idempotencyKey: `split-promise:${RUN_TAG}`,
  } });
  expect(promise.status(), await promise.text()).toBe(201);
  const targets: string[] = [];
  for (const [index, quantity] of ['3', '2'].entries()) {
    const response = await page.request.post('/api/inventory/demands', { data: {
      storeId: DEV_STORE_ID, sku, unit: 'kg', quantity, allowedSurplus: '0',
      neededFrom: new Date(Date.parse(eta) + index * 86_400_000 - 3_600_000).toISOString(),
      neededUntil: new Date(Date.parse(eta) + index * 86_400_000 + 21_600_000).toISOString(),
      sourceRef: `합성 분할 수요 ${index} ${RUN_TAG}`,
    } });
    expect(response.status(), await response.text()).toBe(201);
    targets.push((await response.json()).item.demand_id);
  }
  await page.goto('/store/inventory');
  await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
  const regions = page.getByRole('region', { name: `${sku} 물량 수요`, exact: true });
  const source = regions.filter({ has: page.getByRole('heading', { name: `${sku} · 필요 7 kg`, exact: true }) });
  for (const [index, quantity] of ['3', '2'].entries()) {
    const supply = `공급 물량 7 kg · 받은 양 2 · 해제 ${index === 0 ? 0 : 3}`;
    await source.getByText(supply, { exact: true }).click();
    await source.getByText('미입고 잔량을 다른 기간에 배분하기', { exact: true }).click();
    await expect(source.getByText(new RegExp(`늦게 올 잔량 전체 ${index === 0 ? 5 : 2} kg`))).toBeVisible();
    await source.getByLabel('배분받을 수요').selectOption(targets[index]);
    await source.getByLabel('이번 배분량', { exact: true }).fill(quantity);
    await source.getByLabel('배분 근거', { exact: true }).fill(`합성 기간 ${index} 배분 ${RUN_TAG}`);
    const response = page.waitForResponse(r => r.url().endsWith('/reallocations') && r.request().method() === 'POST');
    await source.getByRole('button', { name: '미입고 잔량 옮기기', exact: true }).click();
    const applied = await response;
    expect(applied.status(), await applied.text()).toBe(201);
    expect((await applied.json()).item.quantity).toBe(quantity);
    // Revisit between moves to prove that the persisted remainder is usable.
    await page.reload();
    await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
  }
  const first = regions.filter({ has: page.getByRole('heading', { name: `${sku} · 필요 3 kg`, exact: true }) });
  const second = regions.filter({ has: page.getByRole('heading', { name: `${sku} · 필요 2 kg`, exact: true }) });
  await expect(first.getByText('입고 0 · 수락한 미입고 1 · 확인 전 미입고 2 kg', { exact: true })).toBeVisible();
  await expect(second.getByText('입고 0 · 수락한 미입고 0 · 확인 전 미입고 2 kg', { exact: true })).toBeVisible();
  await receive('after', '5');
  await page.reload();
  await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
  for (const region of [first, second]) {
    await expect(region.getByText('필요한 입고량을 채웠습니다. 품절·폐기 효과는 별도로 확인합니다.', { exact: true })).toBeVisible();
    await expect(region.getByText(/이 수요에 쓰도록 재고도 예약했습니다/)).toBeVisible();
  }
  await expect(source.getByText(/입고 2 · 수락한 미입고 0 · 확인 전 미입고 0/)).toBeVisible();
  const stock = page.getByRole('row').filter({ hasText: sku }).filter({ has: page.getByText('입출고 반영 재고', { exact: true }) });
  for (const [label, quantity] of [['입출고 반영 재고', '7'], ['예약 중', '5']]) {
    await expect(stock.locator('dl > div').filter({ has: page.getByText(label, { exact: true }) }).locator('dd')).toHaveText(`${quantity} kg`);
  }
  await expect(stock.getByText('남은 재고 2 kg', { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  await first.screenshot({ path: `tmp/r3b-r5-20261016/inventory-split-mobile-${RUN_TAG}.png` });
});

test('배분한 미입고가 다시 늦어지면 받은 양을 남기고 두 번 재이동한다', async ({ page }) => {
  const sku = `재이동 원두 ${RUN_TAG}`;
  const { times, demandId, proposalId } = await prepareDemand(page, sku);
  const now = () => new Date(Date.now() - 1000).toISOString();
  async function list() {
    const response = await page.request.get(`/api/inventory/demands?storeId=${DEV_STORE_ID}&sku=${encodeURIComponent(sku)}`);
    expect(response.status()).toBe(200);
    return (await response.json()).items as InventoryDemand[];
  }
  async function post(path: string, data: Record<string, unknown>) {
    const response = await page.request.post(path, { data });
    expect(response.status(), await response.text()).toBe(201);
    return response.json();
  }
  const physical = (await list()).find(item => item.demand_id === demandId)!.allocations[0].allocation_id;
  await post(`/api/order-proposals/${proposalId}/arrival-events`, {
    proposalVersion: 1, arrivedAt: now(), eventType: 'partial', receivedLines: [{ sku, unit: 'kg', quantity: '2' }],
    evidenceRef: `합성 재이동 선입고 ${RUN_TAG}`, idempotencyKey: `retarget-first-receipt:${RUN_TAG}`,
  });
  await post(`/api/inventory/allocations/${physical}/supplier-events`, {
    kind: 'accepted', quantity: '3', unit: 'kg', occurredAt: now(),
    sourceRef: `합성 재이동 수락 ${RUN_TAG}`, idempotencyKey: `retarget-ack:${RUN_TAG}`,
  });
  const eta = await page.evaluate(value => new Date(value).toISOString(), times.later);
  await post(`/api/inventory/allocations/${physical}/delivery-promises`, {
    expectedArrival: eta, occurredAt: now(), sourceRef: `합성 첫 납기 ${RUN_TAG}`,
    idempotencyKey: `retarget-promise:first:${RUN_TAG}`,
  });
  const firstEnd = Date.parse(eta) + 21_600_000;
  const first = (await post('/api/inventory/demands', {
    storeId: DEV_STORE_ID, sku, unit: 'kg', quantity: '5', allowedSurplus: '0',
    neededFrom: new Date(Date.parse(eta) - 3_600_000).toISOString(), neededUntil: new Date(firstEnd).toISOString(),
    sourceRef: `합성 첫 배분 수요 ${RUN_TAG}`,
  })).item.demand_id as string;
  await page.goto('/store/inventory');
  await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
  const regions = page.getByRole('region', { name: `${sku} 물량 수요`, exact: true });
  const original = regions.filter({ has: page.getByRole('heading', { name: `${sku} · 필요 7 kg`, exact: true }) });
  await original.getByText('공급 물량 7 kg · 받은 양 2 · 해제 0', { exact: true }).click();
  await original.getByText('미입고 잔량을 다른 기간에 배분하기', { exact: true }).click();
  await original.getByLabel('배분받을 수요').selectOption(first);
  await original.getByLabel('배분 근거').fill(`합성 첫 배분 ${RUN_TAG}`);
  const initialResponse = page.waitForResponse(r => r.url().endsWith('/reallocations') && r.request().method() === 'POST');
  await original.getByRole('button', { name: '미입고 잔량 옮기기', exact: true }).click();
  const initial = await initialResponse;
  expect(initial.status()).toBe(201);
  const child = (await initial.json()).item.allocation_id as string;
  const newEta = firstEnd + 86_400_000;
  await post(`/api/inventory/allocations/${physical}/delivery-promises`, {
    expectedArrival: new Date(newEta).toISOString(), occurredAt: now(),
    sourceRef: `합성 추가 납기 지연 ${RUN_TAG}`, idempotencyKey: `retarget-promise:second:${RUN_TAG}`,
  });
  const target = (await post('/api/inventory/demands', {
    storeId: DEV_STORE_ID, sku, unit: 'kg', quantity: '6', allowedSurplus: '0',
    neededFrom: new Date(newEta - 3_600_000).toISOString(), neededUntil: new Date(newEta + 21_600_000).toISOString(),
    sourceRef: `합성 재이동 대상 수요 ${RUN_TAG}`,
  })).item.demand_id as string;
  await page.setViewportSize({ width: 320, height: 700 });
  const source = regions.filter({ has: page.getByRole('heading', { name: `${sku} · 필요 5 kg`, exact: true }) });
  for (const [index, quantity] of ['2', '3'].entries()) {
    await page.reload();
    await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
    await source.getByText(`공급 물량 5 kg · 받은 양 0 · 해제 ${index === 0 ? 0 : 2}`, { exact: true }).click();
    await source.getByText('미입고 잔량을 다른 기간에 배분하기', { exact: true }).click();
    await expect(source.getByText(/이미 배분한 주문의 납기가 이 수요의 마감보다 다시 늦어져/)).toBeVisible();
    await source.getByLabel('배분받을 수요').selectOption(target);
    await source.getByLabel('이번 배분량', { exact: true }).fill(quantity);
    await source.getByLabel('배분 근거').fill(`합성 재이동 ${index} ${RUN_TAG}`);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
    if (index === 0) await source.screenshot({ path: `tmp/r3b-r5-20261016/inventory-retarget-form-mobile-${RUN_TAG}.png` });
    const changed = page.waitForResponse(r => r.url().endsWith(`/allocations/${child}/reallocations`) && r.request().method() === 'POST');
    await source.getByRole('button', { name: '미입고 잔량 옮기기', exact: true }).click();
    const response = await changed;
    expect(response.status(), await response.text()).toBe(201);
    expect((await response.json()).item).toMatchObject({ previous_allocation_id: child, source_allocation_id: physical, quantity });
  }
  const beforeArrival = await list();
  expect(beforeArrival.find(item => item.demand_id === first)).toMatchObject({ received_quantity: '0', fulfilled: false });
  expect(beforeArrival.find(item => item.demand_id === target)).toMatchObject({ confirmed_pending_quantity: '1', potential_pending_quantity: '4' });
  const receipt = { proposalVersion: 1, arrivedAt: now(), eventType: 'partial',
    receivedLines: [{ sku, unit: 'kg', quantity: '5' }], evidenceRef: `합성 재이동 후 입고 ${RUN_TAG}`,
    idempotencyKey: `retarget-final-receipt:${RUN_TAG}` };
  for (let replay = 0; replay < 2; replay += 1) await post(`/api/order-proposals/${proposalId}/arrival-events`, receipt);
  await page.reload();
  await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
  const destination = regions.filter({ has: page.getByRole('heading', { name: `${sku} · 필요 6 kg`, exact: true }) });
  await expect(source.getByText(/^이전 기간 수요에서 옮겨 온 미입고 잔량/)).toHaveCount(1);
  await expect(source.getByText(/^뒤 기간 수요로 옮긴 미입고 잔량/)).toHaveCount(2);
  await expect(destination.getByText(/^이전 기간 수요에서 옮겨 온 미입고 잔량/)).toHaveCount(2);
  await expect(destination.getByText(/^뒤 기간 수요로 옮긴 미입고 잔량/)).toHaveCount(0);
  await expect(destination.getByText('입고 5 · 수락한 미입고 0 · 확인 전 미입고 0 kg', { exact: true })).toBeVisible();
  await expect(destination.getByText(/실제 입고 부족 1/)).toBeVisible();
  await expect(destination.getByText('필요한 입고량을 채웠습니다. 품절·폐기 효과는 별도로 확인합니다.', { exact: true })).toHaveCount(0);
  const after = await list();
  expect(after.find(item => item.demand_id === first)).toMatchObject({ received_quantity: '0', fulfilled: false });
  expect(after.find(item => item.demand_id === demandId)?.received_quantity).toBe('2');
  expect(after.find(item => item.demand_id === target)).toMatchObject({ received_quantity: '5', fulfilled: false });
  const stock = page.getByRole('row').filter({ hasText: sku }).filter({ has: page.getByText('입출고 반영 재고', { exact: true }) });
  for (const [label, quantity] of [['입출고 반영 재고', '7'], ['예약 중', '5']]) {
    await expect(stock.locator('dl > div').filter({ has: page.getByText(label, { exact: true }) }).locator('dd')).toHaveText(`${quantity} kg`);
  }
  await expect(stock.getByText('남은 재고 2 kg', { exact: true })).toBeVisible();
  await source.screenshot({ path: `tmp/r3b-r5-20261016/inventory-retarget-history-mobile-${RUN_TAG}.png` });
  await destination.screenshot({ path: `tmp/r3b-r5-20261016/inventory-retarget-result-mobile-${RUN_TAG}.png` });
});

test('필요 물량과 발주를 연결하고 부분 수락·입고·취소 후 늦은 입고를 구별한다', async ({ page }) => {
  const sku = `수요 원두 ${RUN_TAG}`;
  const { times, proposalId, occurredNow } = await prepareDemand(page, sku);
  await page.goto('/store/inventory');
  await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
  const item = page.getByRole('region', { name: `${sku} 물량 수요`, exact: true });
  await expect(item.getByText(/수락한 미입고 0 · 확인 전 미입고 7/)).toBeVisible();
  await item.getByText('공급 물량 7 kg · 받은 양 0 · 해제 0', { exact: true }).click();
  await item.getByLabel(/수락한 전체 수량/).fill('3');
  await item.getByLabel('확인한 시각', { exact: true }).fill(times.acknowledged);
  await item.getByLabel('공급자 확인 근거', { exact: true }).fill(`합성 부분 수락 메시지 ${RUN_TAG}`);
  const accepted = page.waitForResponse(r => r.url().endsWith('/supplier-events') && r.request().method() === 'POST');
  await item.getByRole('button', { name: '공급자 확인 기록하기', exact: true }).click();
  expect((await accepted).status()).toBe(201);
  await expect(item.getByText(/입고 0 · 수락한 미입고 3 · 확인 전 미입고 4/)).toBeVisible();
  await expect(item.getByText(/추가로 연결할 수량 0/)).toBeVisible();
  await page.reload();
  const stockRow = page.getByRole('row').filter({ hasText: sku }).filter({
    has: page.getByText('입출고 반영 재고', { exact: true }),
  });
  for (const [label, quantity] of [
    ['수락한 미입고 물량', '3'],
    ['확인 전 미입고 물량', '4'],
    ['기록된 주문의 남은 물량 — 수락·확인 전 합계', '7'],
    ['실재고·수락 미입고를 합해도 부족한 물량', '4'],
    ['이번 기간의 수락 미입고', '3'],
    ['이번 기간 뒤에 올 예정인 물량', '0'],
    ['입고 예정일을 모르는 물량', '0'],
    ['예정일이 지났지만 받지 못한 물량', '0'],
    ['이번 기간에 아직 확보하지 못한 양', '4'],
    ['제안 수량', '0'],
  ]) {
    await expect(stockRow.locator('dl > div').filter({
      has: page.getByText(label, { exact: true }),
    }).locator('dd')).toHaveText(`${quantity} kg`);
  }
  await expect(stockRow.getByText('발주 계산 기간', { exact: true })).toBeVisible();
  await expect(stockRow.getByText(/직접 기록한 입고 예정일 기준이며 실제 도착 보장/)).toBeVisible();
  await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
  await item.getByText('공급 물량 7 kg · 받은 양 0 · 해제 0', { exact: true }).click();
  for (const change of [
    { key: 'later', expected: times.later, after: '7', unknown: '0' },
    { key: 'unknown', expected: null, after: '0', unknown: '7' },
  ]) {
    await item.getByText('납기 확인 기록하기', { exact: true }).click();
    if (change.expected) await item.getByLabel('새로 확인한 입고 예정일', { exact: true }).fill(change.expected);
    else await item.getByLabel('현재 입고 예정일을 모릅니다', { exact: true }).check();
    await item.getByLabel('납기를 확인한 시각', { exact: true }).fill(await occurredNow());
    await item.getByLabel('납기 확인 근거', { exact: true }).fill(`합성 납기 ${change.key} ${RUN_TAG}`);
    const promise = page.waitForResponse(r => r.url().endsWith('/delivery-promises') && r.request().method() === 'POST');
    await item.getByRole('button', { name: '납기 확인 저장', exact: true }).click();
    const response = await promise;
    expect(response.status()).toBe(201);
    expect((await response.json()).demand).toMatchObject({
      confirmed_pending_quantity: '3', potential_pending_quantity: '4', occupied_quantity: '7',
    });
    await page.reload();
    for (const [label, quantity] of [
      ['이번 기간의 수락 미입고', '0'], ['이번 기간 뒤에 올 예정인 물량', change.after],
      ['입고 예정일을 모르는 물량', change.unknown], ['이번 기간에 아직 확보하지 못한 양', '7'],
      ['기록된 주문의 남은 물량 — 수락·확인 전 합계', '7'], ['제안 수량', '0'],
    ]) {
      await expect(stockRow.locator('dl > div').filter({
        has: page.getByText(label, { exact: true }),
      }).locator('dd')).toHaveText(`${quantity} kg`);
    }
    await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
    await expect(item.getByText(`마감 후 예정 ${change.after} · 예정일 미확인 ${change.unknown} · 예정 시각 경과 0 kg`, { exact: true })).toBeVisible();
    await expect(item.getByText('실제 입고 부족 7 · 마감 전 수락 물량을 제외한 부족 7 kg', { exact: true })).toBeVisible();
    await item.getByText('공급 물량 7 kg · 받은 양 0 · 해제 0', { exact: true }).click();
  }
  await expect(item.getByText(/가장 최근 납기 확인:/)).toContainText('입고 예정일 미확인');
  await expect(item.getByText('납기 확인 이력 2건', { exact: true })).toBeVisible();
  await item.getByLabel(/수락한 전체 수량/).fill('');
  await item.getByLabel('확인한 시각', { exact: true }).fill(await occurredNow());
  await item.getByLabel('공급자 확인 근거', { exact: true }).fill(`합성 전량 수락 통화 ${RUN_TAG}`);
  const fullAccepted = page.waitForResponse(r => r.url().endsWith('/supplier-events') && r.request().method() === 'POST');
  await item.getByRole('button', { name: '공급자 확인 기록하기', exact: true }).click();
  expect((await fullAccepted).status()).toBe(201);
  await expect(item.getByText(/수락한 미입고 7 · 확인 전 미입고 0/)).toBeVisible();
  await expect(item.getByText('필요한 입고량을 아직 채우지 못했습니다.', { exact: true })).toBeVisible();
  await page.goto(`/store/orders/${proposalId}`);
  await page.getByRole('button', { name: '받았다고 적기', exact: true }).click();
  await page.getByLabel('어떻게 받으셨나요', { exact: true }).selectOption('partial');
  await page.getByLabel('언제 받으셨나요', { exact: true }).fill(await occurredNow());
  await page.getByLabel('무엇을 보고 확인하셨나요', { exact: true }).fill(`합성 부분 납품서 ${RUN_TAG}`);
  await page.getByLabel(`${sku} — 받은 수량 (kg)`, { exact: true }).fill('2');
  const arrived = page.waitForResponse(r => r.url().endsWith('/arrival-events') && r.request().method() === 'POST');
  await page.getByRole('button', { name: '기록하기', exact: true }).click();
  expect((await arrived).status()).toBe(201);
  await page.goto('/store/inventory');
  await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
  await expect(item.getByText(/입고 2 · 수락한 미입고 5 · 확인 전 미입고 0/)).toBeVisible();
  await item.getByText('공급 물량 7 kg · 받은 양 2 · 해제 0', { exact: true }).click();
  await item.getByLabel('공급자 확인 내용', { exact: true }).selectOption('cancelled');
  await item.getByLabel('확인한 시각', { exact: true }).fill(await occurredNow());
  await item.getByLabel('공급자 확인 근거', { exact: true }).fill(`합성 잔량 취소 ${RUN_TAG}`);
  const cancelled = page.waitForResponse(r => r.url().endsWith('/supplier-events') && r.request().method() === 'POST');
  await item.getByRole('button', { name: '공급자 확인 기록하기', exact: true }).click();
  expect((await cancelled).status()).toBe(201);
  await expect(item.getByText(/입고 2 · 수락한 미입고 0 · 확인 전 미입고 0/)).toBeVisible();
  await page.reload();
  await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
  await expect(item.getByText('공급 물량 7 kg · 받은 양 2 · 해제 5', { exact: true })).toBeVisible();
  await page.goto(`/store/orders/${proposalId}`);
  await page.getByRole('button', { name: '받았다고 적기', exact: true }).click();
  await page.getByLabel('언제 받으셨나요', { exact: true }).fill(await occurredNow());
  await page.getByLabel('무엇을 보고 확인하셨나요', { exact: true }).fill(`합성 취소 후 도착 ${RUN_TAG}`);
  await page.getByLabel(`${sku} — 받은 수량 (kg)`, { exact: true }).fill('5');
  const lateGoods = page.waitForResponse(r => r.url().endsWith('/arrival-events') && r.request().method() === 'POST');
  await page.getByRole('button', { name: '기록하기', exact: true }).click();
  expect((await lateGoods).status()).toBe(201);
  await page.goto('/store/inventory');
  await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
  await expect(item.getByText(/입고 2 · 수락한 미입고 0 · 확인 전 미입고 0/)).toBeVisible();
  await expect(item.getByText('수요에 배정되지 않은 공급 5 · 추가로 연결할 수량 0 kg', { exact: true })).toBeVisible();
  await expect(item.getByText('필요한 입고량을 아직 채우지 못했습니다.', { exact: true })).toBeVisible();
  const competing = await page.request.post('/api/inventory/reservations', { data: {
    storeId: DEV_STORE_ID, sku, quantity: '5', unit: 'kg',
    expiresAt: new Date(Date.now() + 3_600_000).toISOString(),
    sourceRef: `합성 다른 수요 ${RUN_TAG}`, idempotencyKey: `apportion-competing:${RUN_TAG}`,
  } });
  expect(competing.status(), await competing.text()).toBe(201);
  const competingId = (await competing.json()).item.id;
  await item.getByText('이미 기록된 여유 입고 배정', { exact: true }).click();
  const receiptSelect = item.getByLabel('기록된 입고 근거', { exact: true });
  const receiptOption = receiptSelect.getByRole('option').filter({ hasText: `합성 취소 후 도착 ${RUN_TAG}` });
  await expect(receiptOption).toHaveCount(1);
  await expect(receiptOption).toContainText('현재 최대 2 kg');
  await receiptSelect.selectOption(await receiptOption.getAttribute('value') ?? '');
  await item.getByLabel('배정할 입고 수량 (kg)', { exact: true }).fill('5');
  await expect(item.getByRole('button', { name: '기존 입고 배정하기', exact: true })).toBeDisabled();
  const releasedHold = await page.request.post(`/api/inventory/reservations/${competingId}/events`, { data: {
    kind: 'release', quantity: '5', unit: 'kg', occurredAt: new Date().toISOString(),
    sourceRef: `합성 다른 수요 해제 ${RUN_TAG}`, idempotencyKey: `apportion-release:${RUN_TAG}`,
  } });
  expect(releasedHold.status(), await releasedHold.text()).toBe(201);
  await item.getByRole('button', { name: '여유 입고 새로 불러오기', exact: true }).click();
  await expect(receiptOption).toContainText('현재 최대 5 kg');
  const assigned = page.waitForResponse(r => r.url().endsWith('/received-stock') && r.request().method() === 'POST');
  await item.getByRole('button', { name: '기존 입고 배정하기', exact: true }).click();
  const assignedResponse = await assigned;
  expect(assignedResponse.status()).toBe(201);
  expect((await assignedResponse.json()).item.reservation_ref).toMatch(/^state:inventory_reservations:/);
  await expect(item.getByText('필요한 입고량을 채웠습니다. 품절·폐기 효과는 별도로 확인합니다.', { exact: true })).toBeVisible();
  await expect(item.getByText('수요에 배정되지 않은 공급 0 · 추가로 연결할 수량 0 kg', { exact: true })).toBeVisible();
  await expect(item.getByText('공급 물량 7 kg · 받은 양 2 · 해제 5', { exact: true })).toBeVisible();
  await expect(stockRow.getByText('남은 재고 2 kg', { exact: true })).toBeVisible();
  await expect(stockRow.locator('dl > div').filter({ has: page.getByText('입출고 반영 재고', { exact: true }) }).locator('dd')).toHaveText('7 kg');
  await expect(stockRow.locator('dl > div').filter({ has: page.getByText('예약 중', { exact: true }) }).locator('dd')).toHaveText('5 kg');
  await page.reload();
  await page.getByText('필요한 물량·공급 확인', { exact: true }).click();
  await expect(item.getByText('필요한 입고량을 채웠습니다. 품절·폐기 효과는 별도로 확인합니다.', { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  const safetyQuantity = stockRow.locator('dl > div').filter({
    has: page.getByText('안전 재고 — 예상보다 더 팔릴 때를 위한 여유', { exact: true }),
  }).locator('dd');
  expect(await safetyQuantity.evaluate(element => {
    const range = document.createRange(); range.selectNodeContents(element);
    return range.getClientRects().length;
  })).toBe(1);
  await stockRow.screenshot({ path: `tmp/r3b-r5-20261016/inventory-supply-timing-mobile-after-${RUN_TAG}.png` });
});
