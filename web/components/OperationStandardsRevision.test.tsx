import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { OperationStandardsAuthor } from './OperationStandardsAuthor';
import { head, jsonResponse, manualBody, saved, source, STORE, stores, TEMPLATE } from '@/test/operation-standards-revision-fixtures';

afterEach(() => { vi.unstubAllGlobals(); vi.clearAllMocks(); });
function mount(fetch: ReturnType<typeof vi.fn>, initialDraftId?: string) {
  vi.stubGlobal('fetch', fetch);
  render(<OperationStandardsAuthor canAuthor stores={stores} storesAvailable initialDraftId={initialDraftId} />);
  fireEvent.click(screen.getByText('기존 기준 개정·매장 예외·과거 내용 복원'));
}
async function loadHead() {
  fireEvent.click(screen.getByRole('button', { name: '선택한 대상의 기준 불러오기' }));
  await screen.findByText(/새 초안 발행 예정 버전/);
}
async function startSource() {
  fireEvent.click(screen.getByRole('button', { name: '이 내용으로 새 버전 초안 작성' }));
  await screen.findByDisplayValue('개점 준비 확인');
}
function transport(value: unknown) {
  return vi.fn(async (_url: string, init: RequestInit) => init.method === 'POST'
    ? jsonResponse(saved(JSON.parse(String(init.body))), 201) : jsonResponse(value));
}
const writes = (fetch: ReturnType<typeof vi.fn>) => fetch.mock.calls.filter(([, init]) => init.method === 'POST');

describe('HQ03 revision and historical-source authoring', () => {
  it('publishes a v2 revision through the existing reviewed keep receipt path', async () => {
    let created: ReturnType<typeof saved>;
    const application = { storeId: STORE, layer: 'brand', overridden: false,
      declarationRef: `template:${TEMPLATE}@2`, contentSha256: '2'.repeat(64) };
    const fetch = vi.fn(async (url: string, init: RequestInit) => {
      if (init.method === 'GET') return jsonResponse(head());
      if (url.endsWith('/reviews')) return jsonResponse({ reviewId: TEMPLATE, draftId: created.draftId,
        draftRevision: created.revision, reviewDigest: 'b'.repeat(64), publicationVersion: 2,
        contentSha256: '2'.repeat(64), effectiveFrom: '2026-09-11T09:00:00+09:00',
        applicationScope: 'all_tenant_stores', storeId: null, notificationStoreIds: [STORE], inFlightPolicy: 'keep',
        stores: [application], items: manualBody.items.map((item) => ({ itemId: item.itemId, maturity: 'M0', canBlock: false })) }, 201);
      if (url.endsWith('/publish')) return jsonResponse({ draftId: created.draftId, reviewId: TEMPLATE,
        distributionId: STORE, templateId: TEMPLATE, templateVersion: 2, contentSha256: '2'.repeat(64),
        effectiveFrom: '2026-09-11T09:00:00+09:00', applicationScope: 'all_tenant_stores',
        notificationStoreIds: [STORE], inFlightPolicy: 'keep', stores: [application], cancelledSessionIds: [] });
      created = saved(JSON.parse(String(init.body))); return jsonResponse(created, 201);
    });
    mount(fetch); await loadHead(); await startSource();
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' })); await screen.findByText('초안 1차 저장됨');
    fireEvent.change(screen.getByLabelText('발효 시각(한국 표준시)'), { target: { value: '2026-09-11T09:00' } });
    fireEvent.click(screen.getByLabelText('서면점'));
    fireEvent.click(screen.getByRole('button', { name: '저장한 초안의 적용 범위 검토' }));
    await screen.findByRole('heading', { name: '3. 검토한 기준 발행' });
    fireEvent.click(screen.getByLabelText('발효 시각, 매장별 적용 기준과 수신 대상을 확인했습니다.'));
    fireEvent.click(screen.getByRole('button', { name: '검토한 기준 발행' }));
    await screen.findByRole('heading', { name: '발행 기록 확인' });
    expect(JSON.parse(writes(fetch).at(-1)![1].body)).toMatchObject({ expectedBaseVersion: 1, expectedDraftRevision: 1 });
    expect(screen.getByText('수신 대상 1개 매장 기록 · 진행 중 점검 유지')).toBeTruthy();
  });
  it('starts brand v2 from the v1 body with current target CAS and retained item order', async () => {
    const fetch = transport(head()); mount(fetch); await loadHead(); await startSource();
    fireEvent.change(screen.getByLabelText('항목 1 이름'), { target: { value: '개정된 개점 준비' } });
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' }));
    await screen.findByText('초안 1차 저장됨');
    expect(JSON.parse(writes(fetch)[0][1].body)).toMatchObject({ storeId: null, expectedBaseVersion: 1,
      body: { items: [{ itemId: 'z-first', label: '개정된 개점 준비' }, { itemId: 'a-second', dependsOn: ['z-first'] }] } });
  });
  it('copies inherited brand content into a new store exception with base 0 and one recipient', async () => {
    const fetch = transport(head(0, STORE, true)); mount(fetch);
    fireEvent.change(screen.getByLabelText('새 초안 대상'), { target: { value: STORE } });
    await loadHead(); await startSource();
    expect(screen.getByText(/이 초안은 서면점의 자체 기준/)).toBeTruthy();
    expect(screen.getByText(/향후 본사 개정을 자동 상속하는 기능은 아닙니다/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' }));
    await screen.findByText('초안 1차 저장됨');
    expect(JSON.parse(writes(fetch)[0][1].body)).toMatchObject({ storeId: STORE, expectedBaseVersion: 0, body: manualBody });
    expect((screen.getByLabelText('서면점') as HTMLInputElement).checked).toBe(true);
    expect(screen.queryByLabelText('광안점')).toBeNull();
  });
  it('shows effective v2 and future head v3 and uses base3 for a historical v1 copy', async () => {
    const fetch = vi.fn(async (url: string, init: RequestInit) => init.method === 'POST'
      ? jsonResponse(saved(JSON.parse(String(init.body))), 201)
      : jsonResponse(url.includes('/sources/') ? source() : head(3)));
    mount(fetch); await loadHead();
    expect(screen.getByText(/현재 적용 기준: 본사 공통 기준 · 버전 2/)).toBeTruthy();
    expect(screen.getByText(/최고 발행 기준: 버전 3 · 발효 예정/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText('복원할 원본 버전'), { target: { value: '1' } });
    fireEvent.click(screen.getByRole('button', { name: '과거 원본 불러오기' }));
    await screen.findByText('선택한 원본: 본사 공통 기준 · 버전 1');
    await startSource();
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' }));
    await screen.findByText('초안 1차 저장됨');
    expect(JSON.parse(writes(fetch)[0][1].body).expectedBaseVersion).toBe(3);
    expect(fetch.mock.calls.some(([url]) => url === `/api/operation-standards/sources/${TEMPLATE}/1`)).toBe(true);
    expect(screen.getAllByText(/원본은 그대로 보존/).length).toBeGreaterThan(0);
  });
  it('never turns an unsupported source into an editable empty draft', async () => {
    const unsupported = { ...source(), manualBody: null, unsupportedFields: ['gates', 'items.z-first.provisional'],
      declaration: { ...source().declaration, gates: [{ gateId: 'gate', condition: '확인 근거 필요', onViolation: 'warn' }] } };
    mount(transport({ ...head(), effective: unsupported, head: unsupported })); await loadHead();
    expect(screen.getByText(/설정을 빠짐없이 옮길 수 없어/)).toBeTruthy();
    expect(screen.getByText(/확인 근거 필요/)).toBeTruthy();
    expect((screen.getByRole('button', { name: '이 내용으로 새 버전 초안 작성' }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByDisplayValue('개점 준비 확인')).toBeNull();
  });
  it('ignores a late head response after the selected target changes', async () => {
    let resolveOld!: (value: Response) => void;
    const fetch = vi.fn().mockImplementationOnce(() => new Promise<Response>((resolve) => { resolveOld = resolve; }))
      .mockResolvedValueOnce(jsonResponse(head(0, STORE, true)));
    mount(fetch);
    fireEvent.click(screen.getByRole('button', { name: '선택한 대상의 기준 불러오기' }));
    fireEvent.change(screen.getByLabelText('새 초안 대상'), { target: { value: STORE } });
    await loadHead();
    await act(async () => resolveOld(jsonResponse(head(3))));
    expect(screen.getByText(/새 초안 발행 예정 버전: 1/)).toBeTruthy();
    expect(screen.queryByText(/최고 발행 기준: 버전 3/)).toBeNull();
  });
  it.each([403, 404])('keeps denied source %s visible without starting an editable copy', async (status) => {
    const fetch = vi.fn().mockResolvedValueOnce(jsonResponse(head(3)))
      .mockResolvedValueOnce(jsonResponse({ detail: status === 403 ? 'forbidden' : 'not_found' }, status));
    mount(fetch); await loadHead();
    fireEvent.click(screen.getByRole('button', { name: '과거 원본 불러오기' }));
    await screen.findByRole('alert');
    expect(screen.queryByRole('button', { name: '이 내용으로 새 버전 초안 작성' })).toBeNull();
  });
  it('requires an explicit idle-draft confirmation and leaves edits intact on cancel', async () => {
    const fetch = transport(head()); mount(fetch); await loadHead(); await startSource();
    fireEvent.change(screen.getByLabelText('항목 1 이름'), { target: { value: '저장하지 않은 수정' } });
    fireEvent.click(screen.getByRole('button', { name: '이 내용으로 새 버전 초안 작성' }));
    const confirmation = screen.getByRole('region', { name: '새 초안 시작 확인' });
    expect(screen.getByDisplayValue('저장하지 않은 수정')).toBeTruthy();
    fireEvent.click(within(confirmation).getByRole('button', { name: '현재 초안 계속 작성' }));
    expect(screen.getByDisplayValue('저장하지 않은 수정')).toBeTruthy();
    expect(writes(fetch)).toHaveLength(0);
  });
  it('locks target changes after a lost create POST and retries exactly that saved command', async () => {
    const fetch = vi.fn(async (_url: string, init: RequestInit) => init.method === 'POST'
      ? jsonResponse(saved(JSON.parse(String(init.body))), 201) : jsonResponse(head()));
    mount(fetch); await loadHead(); await startSource();
    fetch.mockRejectedValueOnce(new TypeError('response lost'));
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' }));
    const retry = await screen.findByRole('button', { name: '같은 저장 요청 다시 보내기' });
    expect((screen.getByLabelText('새 초안 대상') as HTMLSelectElement).disabled).toBe(true);
    expect((screen.getByLabelText('항목 1 이름').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);
    fireEvent.click(retry);
    await waitFor(() => expect(writes(fetch)).toHaveLength(2));
    expect(writes(fetch)[1][1].body).toBe(writes(fetch)[0][1].body);
    await screen.findByText('초안 1차 저장됨');
  });
  it('keeps the exact create retry after a temporary 404 result lookup', async () => {
    const fetch = transport(head()); mount(fetch); await loadHead(); await startSource();
    fetch.mockRejectedValueOnce(new TypeError('response lost'));
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' }));
    await screen.findByRole('button', { name: '같은 저장 요청 다시 보내기' });
    fetch.mockResolvedValueOnce(jsonResponse({ detail: 'not_found' }, 404));
    fireEvent.click(screen.getByRole('button', { name: '저장 결과 확인' }));
    await screen.findByText(/저장된 초안을 아직 확인하지 못했습니다/);
    expect((screen.getByLabelText('새 초안 대상') as HTMLSelectElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: '같은 저장 요청 다시 보내기' }));
    await screen.findByText('초안 1차 저장됨');
    expect(writes(fetch)[1][1].body).toBe(writes(fetch)[0][1].body);
  });
  it('preserves unusual supported manual values without replacing their evidence or dependencies', async () => {
    const body = { ...manualBody, timezone: 'Asia/Tokyo', calendarRule: 'daily 09:00',
      items: [{ ...manualBody.items[0], requiredRole: 'quality_lead', dueOffsetMinutes: 2000,
        evidenceRule: { allowedKinds: ['photo', 'text'] as ('photo' | 'text')[], minimumCount: 2, acknowledgmentRequired: true } }, manualBody.items[1]] };
    const fetch = transport({ ...head(), effective: source(1, null, body), head: source(1, null, body) });
    mount(fetch); await loadHead(); await startSource();
    expect(screen.getByDisplayValue('기존 시간대: Asia/Tokyo')).toBeTruthy();
    expect(screen.getByDisplayValue('기존 운영일: daily 09:00')).toBeTruthy();
    expect(screen.getByDisplayValue('기존 증빙 조건 유지')).toBeTruthy();
    expect((screen.getByRole('button', { name: '항목 1 삭제' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' })); await screen.findByText('초안 1차 저장됨');
    expect(JSON.parse(writes(fetch)[0][1].body).body).toEqual(body);
  });
  it('does not accept an unrelated create response as a resolved save', async () => {
    const fetch = transport(head()); mount(fetch); await loadHead(); await startSource();
    fetch.mockImplementationOnce(async (_url: string, init: RequestInit) => jsonResponse({
      ...saved(JSON.parse(String(init.body))), storeId: STORE,
    }));
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' }));
    await screen.findByRole('button', { name: '같은 저장 요청 다시 보내기' });
    expect((screen.getByLabelText('새 초안 대상') as HTMLSelectElement).disabled).toBe(true);
    expect(screen.queryByText('초안 1차 저장됨')).toBeNull();
  });
  it('freezes selection and review inputs until a lost review POST is retried exactly', async () => {
    const existing = saved({ draftId: TEMPLATE, storeId: null, expectedBaseVersion: 1, body: manualBody });
    const fetch = vi.fn().mockResolvedValueOnce(jsonResponse(existing)).mockResolvedValueOnce(jsonResponse(null))
      .mockRejectedValueOnce(new TypeError('review response lost')).mockResolvedValueOnce(jsonResponse({
        reviewId: TEMPLATE, draftId: TEMPLATE, draftRevision: 1, reviewDigest: 'a'.repeat(64), publicationVersion: 2,
        contentSha256: 'b'.repeat(64), effectiveFrom: '2026-09-11T09:00:00+09:00', applicationScope: 'all_tenant_stores',
        storeId: null, notificationStoreIds: [STORE], inFlightPolicy: 'keep', stores: [],
        items: manualBody.items.map((item) => ({ itemId: item.itemId, maturity: 'M0', canBlock: false })),
      }));
    mount(fetch, TEMPLATE); await screen.findByDisplayValue('개점 준비 확인');
    fireEvent.change(screen.getByLabelText('발효 시각(한국 표준시)'), { target: { value: '2026-09-11T09:00' } });
    fireEvent.click(screen.getByLabelText('서면점'));
    fireEvent.click(screen.getByRole('button', { name: '저장한 초안의 적용 범위 검토' }));
    const retry = await screen.findByRole('button', { name: '같은 검토 요청 다시 보내기' });
    expect((screen.getByLabelText('새 초안 대상') as HTMLSelectElement).disabled).toBe(true);
    expect((screen.getByLabelText('발효 시각(한국 표준시)') as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(retry);
    await screen.findByRole('heading', { name: '3. 검토한 기준 발행' });
    expect(writes(fetch)[1][1].body).toBe(writes(fetch)[0][1].body);
  });
});
