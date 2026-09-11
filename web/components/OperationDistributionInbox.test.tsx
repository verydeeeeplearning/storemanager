import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { OperationDistributionInbox } from './OperationDistributionInbox';
import { ack, detail, header, inbox, overview, STORE, ID } from '../lib/operation-distributions.test-data';

vi.mock('next/link', () => ({ default: ({ children, ...props }: React.ComponentProps<'a'>) => <a {...props}>{children}</a> }));
const response = (payload: unknown, status = 200) => new Response(JSON.stringify(payload), { status });
const stores = { items: [{ id: STORE, name: '성수점' }], default_store_id: STORE };
afterEach(() => { vi.unstubAllGlobals(); vi.clearAllMocks(); });

function mountDetail(fetch: ReturnType<typeof vi.fn>, props: Partial<React.ComponentProps<typeof OperationDistributionInbox>> = {}) {
  vi.stubGlobal('fetch', fetch);
  return render(<OperationDistributionInbox mode="store" actorId="staff-one" role="staff" basePath="/work/standards" initialStoreId={STORE} distributionId={ID} {...props} />);
}
describe('HQ-02 receipt UI boundary', () => {
  it('shows scheduled effectivity, partial confirmation and brand-wide scope separately', async () => {
    const fetch = vi.fn().mockResolvedValue(response(overview)); vi.stubGlobal('fetch', fetch);
    render(<OperationDistributionInbox mode="overview" actorId="hq" role="hq_admin" basePath="/ops/distributions" />);
    await screen.findByText('일부 매장만 수신 확인');
    expect(screen.getByText(/브랜드 전체 매장 적용/)).toBeTruthy();
    expect(screen.getByText(/효력 시작 예약/)).toBeTruthy();
    expect(screen.getByText(/통지 대상 2곳/)).toBeTruthy();
    expect(screen.getByRole('link', { name: /배포 내용과 수신 현황/ }).getAttribute('href')).toBe(`/ops/distributions?distribution=${ID}`);
    expect(fetch.mock.calls[0][0]).toBe('/api/operation-distributions');
  });
  it('keeps a legacy receipt unattributed and never acknowledges on GET', async () => {
    const legacy = { ...detail, targets: [{ ...detail.targets[0], receiptState: 'legacy_unattributed', legacyReachedAt: header.distributedAt }] };
    const fetch = vi.fn().mockResolvedValueOnce(response(stores)).mockResolvedValueOnce(response(legacy));
    mountDetail(fetch);
    await screen.findByText('과거 도달 시각만 있음 · 확인자 미상');
    expect((screen.getByRole('button', { name: '내 수신 확인 기록' }) as HTMLButtonElement).disabled).toBe(true);
    expect(fetch.mock.calls.every(([, init]) => !init?.method || init.method === 'GET')).toBe(true);
    expect(screen.queryByText(/수행 완료됨/)).toBeNull();
  });
  it('keeps own confirmation available when another member has confirmed and posts only the pinned command', async () => {
    const other = { ...ack, actorId: 'another-person' };
    const confirmedByOther = { ...detail, targets: [{ ...detail.targets[0], receiptState: 'confirmed', firstConfirmation: other, confirmationCount: 1 }] };
    const fetch = vi.fn().mockResolvedValueOnce(response(stores)).mockResolvedValueOnce(response(confirmedByOther)).mockResolvedValueOnce(response(ack));
    mountDetail(fetch);
    await screen.findByText('다른 구성원의 수신 확인 기록 있음');
    fireEvent.click(screen.getByLabelText('이 매장에 배포된 기준 내용을 읽었습니다.'));
    fireEvent.click(screen.getByRole('button', { name: '내 수신 확인 기록' }));
    await screen.findByText(/내 수신 확인을 기록했습니다/);
    expect(JSON.parse(fetch.mock.calls[2][1].body)).toEqual({ storeId: STORE, expectedContentSha256: header.contentSha256 });
    expect(screen.queryByRole('button', { name: '내 수신 확인 기록' })).toBeNull();
  });
  it('keeps a lost-response command exact and recovers my confirmation on fresh entry', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(stores)).mockResolvedValueOnce(response(detail))
      .mockRejectedValueOnce(new TypeError('lost response')).mockResolvedValueOnce(response(ack));
    const view = mountDetail(fetch);
    await screen.findByLabelText('이 매장에 배포된 기준 내용을 읽었습니다.');
    fireEvent.click(screen.getByLabelText('이 매장에 배포된 기준 내용을 읽었습니다.'));
    fireEvent.click(screen.getByRole('button', { name: '내 수신 확인 기록' }));
    const retry = await screen.findByRole('button', { name: '같은 수신 확인 요청 다시 확인' });
    expect((screen.getByLabelText('이 매장에 배포된 기준 내용을 읽었습니다.') as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(retry); await screen.findByText(/내 수신 확인을 기록했습니다/);
    expect(fetch.mock.calls[3][1].body).toBe(fetch.mock.calls[2][1].body);
    view.unmount();
    fetch.mockReset().mockResolvedValueOnce(response(stores)).mockResolvedValueOnce(response({ ...detail, targets: [{ ...detail.targets[0], receiptState: 'confirmed', firstConfirmation: ack, myConfirmation: ack, confirmationCount: 1, canAcknowledge: false }] }));
    mountDetail(fetch);
    await screen.findByText('내 수신 확인 기록 있음');
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole('button', { name: '내 수신 확인 기록' })).toBeNull();
  });
  it('requires fresh detail on 409 and never calls malformed success confirmed', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(stores)).mockResolvedValueOnce(response(detail)).mockResolvedValueOnce(response({ detail: 'distribution_receipt_conflict' }, 409));
    mountDetail(fetch);
    await screen.findByLabelText('이 매장에 배포된 기준 내용을 읽었습니다.');
    fireEvent.click(screen.getByLabelText('이 매장에 배포된 기준 내용을 읽었습니다.'));
    fireEvent.click(screen.getByRole('button', { name: '내 수신 확인 기록' }));
    await screen.findByText(/수신 확인 대상이 변경되었습니다/);
    expect(screen.queryByRole('button', { name: '같은 수신 확인 요청 다시 확인' })).toBeNull();
    expect(screen.getByRole('button', { name: '최신 배포 내용 다시 열기' })).toBeTruthy();
  });
  it('does not accept a different actor receipt as my confirmation and retains the exact retry', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(stores)).mockResolvedValueOnce(response(detail))
      .mockResolvedValueOnce(response({ ...ack, actorId: 'somebody-else' })).mockResolvedValueOnce(response(ack));
    mountDetail(fetch);
    await screen.findByLabelText('이 매장에 배포된 기준 내용을 읽었습니다.');
    fireEvent.click(screen.getByLabelText('이 매장에 배포된 기준 내용을 읽었습니다.'));
    fireEvent.click(screen.getByRole('button', { name: '내 수신 확인 기록' }));
    const retry = await screen.findByRole('button', { name: '같은 수신 확인 요청 다시 확인' });
    expect(screen.queryByText(/내 수신 확인을 기록했습니다/)).toBeNull();
    fireEvent.click(retry); await screen.findByText(/내 수신 확인을 기록했습니다/);
    expect(fetch.mock.calls[3][1].body).toBe(fetch.mock.calls[2][1].body);
    expect(screen.queryByText('수신 확인 기록 없음')).toBeNull();
  });
  it('a revoked role response disables further confirmation attempts', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(stores)).mockResolvedValueOnce(response(detail)).mockResolvedValueOnce(response({ detail: 'forbidden' }, 403));
    mountDetail(fetch);
    await screen.findByLabelText('이 매장에 배포된 기준 내용을 읽었습니다.');
    fireEvent.click(screen.getByLabelText('이 매장에 배포된 기준 내용을 읽었습니다.'));
    fireEvent.click(screen.getByRole('button', { name: '내 수신 확인 기록' }));
    await screen.findByRole('alert');
    expect((screen.getByRole('button', { name: '내 수신 확인 기록' }) as HTMLButtonElement).disabled).toBe(true);
    expect(fetch).toHaveBeenCalledTimes(3);
  });
  it('scope change removes old content while the next actor/store request is still loading', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(stores)).mockResolvedValueOnce(response(detail));
    const view = mountDetail(fetch);
    await screen.findByText('문 열기 전 확인');
    fetch.mockReturnValueOnce(new Promise(() => {}));
    view.rerender(<OperationDistributionInbox mode="store" actorId="another-actor" role="staff" basePath="/work/standards" initialStoreId={STORE} distributionId={ID} />);
    expect(screen.queryByText('문 열기 전 확인')).toBeNull();
    expect(screen.getByRole('status').textContent).toContain('매장을 확인');
  });
  it('auditor is read-only even if a malformed server permission flag offers a mutation', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(stores)).mockResolvedValueOnce(response(detail));
    mountDetail(fetch, { actorId: 'auditor', role: 'auditor', basePath: '/notifications/standards' });
    await screen.findByText('감사 역할은 수신 기록을 조회할 수 있습니다.');
    expect(screen.queryByRole('button', { name: '내 수신 확인 기록' })).toBeNull();
  });
  it('waits for assigned store resolution, then loads its inbox; explicit null does not auto-select', async () => {
    let resolveStores!: (value: Response) => void;
    const fetch = vi.fn().mockReturnValueOnce(new Promise<Response>((resolve) => { resolveStores = resolve; })).mockResolvedValueOnce(response(inbox));
    vi.stubGlobal('fetch', fetch);
    const view = render(<OperationDistributionInbox mode="store" actorId="staff-one" role="staff" basePath="/work/standards" />);
    expect(screen.getByRole('status').textContent).toContain('수신함을 열 매장을 확인하고 있습니다');
    expect(fetch).toHaveBeenCalledTimes(1);
    resolveStores(response(stores));
    await screen.findByText('수신 확인 기록 없음');
    expect(fetch.mock.calls[1][0]).toBe(`/api/operation-distributions/inbox?storeId=${STORE}`);
    view.unmount(); fetch.mockReset().mockResolvedValueOnce(response(stores));
    render(<OperationDistributionInbox mode="store" actorId="staff-one" role="staff" basePath="/work/standards" initialStoreId={null} />);
    await screen.findByText('수신함을 열 매장을 선택해 주세요.');
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it('direct store outside the accessible list does not fall back or fetch another store', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(stores));
    mountDetail(fetch, { initialStoreId: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc' });
    await screen.findByText('선택한 매장에 접근할 수 없습니다. 소속과 매장 주소를 확인해 주세요.');
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it('distinguishes 503 from an empty successful list and preserves cursor encoding', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response({ detail: 'declaration_inbox_not_configured' }, 503)); vi.stubGlobal('fetch', fetch);
    const view = render(<OperationDistributionInbox mode="overview" actorId="hq" role="hq_admin" basePath="/ops/distributions" />);
    await screen.findByText(/기준 수신함 연결이 아직 준비되지 않았습니다/);
    expect(screen.queryByText('배포된 기준이 없습니다.')).toBeNull();
    view.unmount(); fetch.mockReset().mockResolvedValueOnce(response({ ...overview, nextCursor: 'opaque+cursor/=' })).mockResolvedValueOnce(response({ ...overview, items: [], nextCursor: null }));
    render(<OperationDistributionInbox mode="overview" actorId="hq" role="hq_admin" basePath="/ops/distributions" />);
    fireEvent.click(await screen.findByRole('button', { name: '다음 배포 목록' }));
    await waitFor(() => expect(fetch.mock.calls[1][0]).toBe('/api/operation-distributions?cursor=opaque%2Bcursor%2F%3D'));
    expect(within(await screen.findByRole('region', { name: '배포 목록' })).getByText('배포된 기준이 없습니다.')).toBeTruthy();
  });
});
