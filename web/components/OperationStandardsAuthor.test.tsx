import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { OperationStandardsAuthor } from './OperationStandardsAuthor';
import type { ManualPlan, StandardDraft, StandardReview, StandardPublication } from '@/lib/operation-standards';

const ID = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const OTHER = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const DIGEST = 'a'.repeat(64);
const stores = [{ id: ID, name: '서면점' }, { id: OTHER, name: '광안점' }];
const body: ManualPlan = { operationKind: 'open', timezone: 'Asia/Seoul', calendarRule: 'daily', items: [{
  itemId: 'fridge', label: '냉장고 확인', requiredRole: 'staff', dueOffsetMinutes: 30,
  severityOnMiss: 'warning', evidenceRule: { allowedKinds: ['acknowledgment'], minimumCount: 1, acknowledgmentRequired: true },
  privacyClass: 'internal', standardText: null, dependsOn: [],
}] };
const draft: StandardDraft = { draftId: ID, templateId: ID, storeId: null, revision: 2, baseVersion: 0,
  body, bodyDigest: DIGEST, missingFields: [], isEffectiveDeclaration: false };
const review: StandardReview = { reviewId: ID, draftId: ID, draftRevision: 2, reviewDigest: DIGEST,
  publicationVersion: 1, contentSha256: DIGEST, effectiveFrom: '2026-09-11T00:00:00Z',
  applicationScope: 'all_tenant_stores', storeId: null, notificationStoreIds: [ID], inFlightPolicy: 'keep',
  stores: [{ storeId: ID, layer: 'brand', overridden: false, declarationRef: `template:${ID}@1`, contentSha256: DIGEST },
    { storeId: OTHER, layer: 'store', overridden: true, declarationRef: `template:${OTHER}@3`, contentSha256: 'b'.repeat(64) }],
  items: [{ itemId: 'fridge', maturity: 'M0', canBlock: false }] };
const publication: StandardPublication = { draftId: ID, reviewId: ID, distributionId: ID, templateId: ID,
  templateVersion: 1, contentSha256: DIGEST, effectiveFrom: review.effectiveFrom, applicationScope: review.applicationScope,
  notificationStoreIds: [ID], inFlightPolicy: 'keep', stores: review.stores, cancelledSessionIds: [] };
const response = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status });

afterEach(() => { vi.unstubAllGlobals(); vi.clearAllMocks(); });

function mountSaved(fetch: (url: string, init: RequestInit) => Promise<Response>) {
  vi.stubGlobal('fetch', (url: string, init: RequestInit) => url.endsWith('/publication')
    ? Promise.resolve(response(null)) : fetch(url, init));
  render(<OperationStandardsAuthor canAuthor stores={stores} storesAvailable initialDraftId={ID} />);
}
async function reviewSaved() {
  await screen.findByDisplayValue('냉장고 확인');
  fireEvent.change(screen.getByLabelText('발효 시각(한국 표준시)'), { target: { value: '2026-09-11T09:00' } });
  fireEvent.click(screen.getByLabelText('서면점'));
  fireEvent.click(screen.getByRole('button', { name: '저장한 초안의 적용 범위 검토' }));
  await screen.findByRole('heading', { name: '3. 검토한 기준 발행' });
}

describe('HQ-01 manual author/review/publish', () => {
  it.each([403, 404, 503])('does not describe initial GET %s as a lost save', async (status) => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ detail: 'unavailable' }, status)));
    render(<OperationStandardsAuthor canAuthor stores={stores} storesAvailable initialDraftId={ID} />);
    await screen.findByRole('alert');
    expect(screen.queryByRole('button', { name: '저장 결과 확인' })).toBeNull();
    expect((screen.getByRole('button', { name: '초안 저장' }) as HTMLButtonElement).disabled).toBe(true);
  });
  it('accepts the same publication store semantics in a different array order', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(draft)).mockResolvedValueOnce(response(review, 201))
      .mockResolvedValueOnce(response({ ...publication, stores: [...publication.stores].reverse() }));
    mountSaved(fetch); await reviewSaved();
    fireEvent.click(screen.getByLabelText('발효 시각, 매장별 적용 기준과 수신 대상을 확인했습니다.'));
    fireEvent.click(screen.getByRole('button', { name: '검토한 기준 발행' }));
    await screen.findByRole('heading', { name: '발행 기록 확인' });
  });
  it('recovers an existing publication on a fresh page without submitting another write', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(draft)).mockResolvedValueOnce(response(publication));
    vi.stubGlobal('fetch', fetch);
    render(<OperationStandardsAuthor canAuthor stores={stores} storesAvailable initialDraftId={ID} />);
    await screen.findByRole('heading', { name: '발행 기록 확인' });
    expect(fetch.mock.calls[1][0]).toBe(`/api/operation-standards/drafts/${ID}/publication`);
    expect(fetch.mock.calls.every(([, init]) => init.method === 'GET')).toBe(true);
    expect((screen.getByLabelText('항목 1 이름').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);
  });
  it('saves an incomplete first draft without treating it as effective', async () => {
    const fetch = vi.fn().mockImplementation(async (_url: string, init: RequestInit) => {
      const command = JSON.parse(String(init.body));
      return response({ ...draft, draftId: command.draftId, revision: 1, body: command.body,
        missingFields: ['calendar_rule', 'items'] }, 201);
    });
    vi.stubGlobal('fetch', fetch);
    render(<OperationStandardsAuthor canAuthor stores={stores} storesAvailable />);
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' }));
    await screen.findByText('검토 전에 채울 항목:');
    const sent = JSON.parse(String(fetch.mock.calls[0][1].body));
    expect(sent).toMatchObject({ storeId: null, expectedBaseVersion: 0, body: { items: [], calendarRule: null } });
    expect(screen.queryByRole('button', { name: '검토한 기준 발행' })).toBeNull();
    expect((screen.getByRole('button', { name: '저장한 초안의 적용 범위 검토' }) as HTMLButtonElement).disabled).toBe(true);
  });
  it('shows nonrecipient override scope and publishes exactly the reviewed revision', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(draft)).mockResolvedValueOnce(response(review, 201)).mockResolvedValueOnce(response(publication));
    mountSaved(fetch); await reviewSaved();
    const summary = screen.getByRole('region', { name: '3. 검토한 기준 발행' });
    expect(within(summary).getByText('광안점')).toBeTruthy();
    expect(within(summary).getByText('수신 대상 밖')).toBeTruthy();
    expect(within(summary).getByText(/본사 기준보다 매장 기준 우선/)).toBeTruthy();
    expect(within(summary).getByText(/자동 차단 권한 없음/)).toBeTruthy();
    fireEvent.click(screen.getByLabelText('발효 시각, 매장별 적용 기준과 수신 대상을 확인했습니다.'));
    fireEvent.click(screen.getByRole('button', { name: '검토한 기준 발행' }));
    await screen.findByRole('heading', { name: '발행 기록 확인' });
    const sent = JSON.parse(String(fetch.mock.calls[2][1].body));
    expect(sent).toEqual({ reviewId: review.reviewId, expectedDraftRevision: draft.revision,
      expectedReviewDigest: review.reviewDigest, expectedBaseVersion: draft.baseVersion });
    expect(screen.getByText('실제 도달과 직원의 수행 결과는 이 발행 기록에 포함되지 않습니다.')).toBeTruthy();
  });
  it.each(['body', 'time', 'targets'])('invalidates the review when %s changes', async (field) => {
    const fetch = vi.fn().mockResolvedValueOnce(response(draft)).mockResolvedValueOnce(response(review, 201));
    mountSaved(fetch); await reviewSaved();
    if (field === 'body') fireEvent.change(screen.getByLabelText('항목 1 이름'), { target: { value: '수정된 점검' } });
    if (field === 'time') fireEvent.change(screen.getByLabelText('발효 시각(한국 표준시)'), { target: { value: '2026-09-12T09:00' } });
    if (field === 'targets') fireEvent.click(screen.getByLabelText('광안점'));
    expect(screen.queryByRole('button', { name: '검토한 기준 발행' })).toBeNull();
    expect(fetch).toHaveBeenCalledTimes(2);
  });
  it('removes a stale review on 409 and offers explicit latest-draft reload', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(draft)).mockResolvedValueOnce(response(review, 201))
      .mockResolvedValueOnce(response({ detail: 'draft_or_review_changed' }, 409))
      .mockResolvedValueOnce(response({ ...draft, revision: 3 }));
    mountSaved(fetch); await reviewSaved();
    fireEvent.click(screen.getByLabelText('발효 시각, 매장별 적용 기준과 수신 대상을 확인했습니다.'));
    fireEvent.click(screen.getByRole('button', { name: '검토한 기준 발행' }));
    await screen.findByRole('alert');
    expect(screen.queryByRole('button', { name: '검토한 기준 발행' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '저장된 최신 초안으로 바꾸기' }));
    await screen.findByText('초안 3차 저장됨');
  });
  it('preserves the publication request after a lost response for an exact replay', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(draft)).mockResolvedValueOnce(response(review, 201))
      .mockRejectedValueOnce(new TypeError('connection lost')).mockResolvedValueOnce(response(publication));
    mountSaved(fetch); await reviewSaved();
    fireEvent.click(screen.getByLabelText('발효 시각, 매장별 적용 기준과 수신 대상을 확인했습니다.'));
    fireEvent.click(screen.getByRole('button', { name: '검토한 기준 발행' }));
    const retry = await screen.findByRole('button', { name: '같은 발행 요청의 결과 다시 확인' });
    expect((screen.getByLabelText('항목 1 이름').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);
    expect((screen.getByLabelText('발효 시각(한국 표준시)') as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(retry);
    await screen.findByRole('heading', { name: '발행 기록 확인' });
    expect(fetch.mock.calls[3][1].body).toBe(fetch.mock.calls[2][1].body);
  });
  it('does not claim publication success when the returned scope differs from the review', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(draft)).mockResolvedValueOnce(response(review, 201))
      .mockResolvedValueOnce(response({ ...publication, notificationStoreIds: [OTHER] }));
    mountSaved(fetch); await reviewSaved();
    fireEvent.click(screen.getByLabelText('발효 시각, 매장별 적용 기준과 수신 대상을 확인했습니다.'));
    fireEvent.click(screen.getByRole('button', { name: '검토한 기준 발행' }));
    await screen.findByRole('alert');
    expect(screen.queryByRole('heading', { name: '발행 기록 확인' })).toBeNull();
    expect((screen.getByLabelText('발효 시각(한국 표준시)') as HTMLInputElement).disabled).toBe(true);
  });
  it('shows unconfigured 503 without success or a time-based retry promise', async () => {
    const fetch = vi.fn().mockResolvedValue(response({ detail: 'headquarters_authoring_not_configured' }, 503));
    vi.stubGlobal('fetch', fetch);
    render(<OperationStandardsAuthor canAuthor stores={stores} storesAvailable />);
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' }));
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('아직 준비되지 않았습니다');
    expect(alert.textContent).not.toContain('잠시 후');
    expect(screen.queryByRole('heading', { name: '발행 기록 확인' })).toBeNull();
  });
  it('exposes no authoring controls to a nonauthor and performs no request', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    render(<OperationStandardsAuthor canAuthor={false} stores={stores} storesAvailable />);
    expect(screen.queryByRole('button', { name: '초안 저장' })).toBeNull();
    await waitFor(() => expect(fetch).not.toHaveBeenCalled());
  });
});
