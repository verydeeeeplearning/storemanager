import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { consentCommand, type PublishedConsentTerm } from '@/lib/consent-contract';
import { surfaces } from '@/lib/surfaces';
import { SurfaceClient } from './SurfaceClient';

const ID = '22222222-2222-4222-8222-222222222222';
const EVENT = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const NEXT_EVENT = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const legacy = { id: ID, purpose: 'location_verification', channel: 'web',
  version: '2026-07-13', status: 'granted' };
const approved: PublishedConsentTerm = { purpose: legacy.purpose, channel: 'web',
  version: 'approved-v2', content_digest: 'a'.repeat(64), approval_state: 'approved',
  source_ref: 'https://example.test/terms/location-v2' };

function response(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status });
}

function stubApi({ records = [legacy] as unknown[], terms = [] as unknown[],
  write = async (_body: Record<string, unknown>, method: string): Promise<Response> => response({
    item: { ...legacy, event_id: NEXT_EVENT, status: method === 'DELETE' ? 'revoked' : 'granted' },
  }), termsStatus = 200, recordsStatus = 200 } = {}) {
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method) return write(JSON.parse(String(init.body)), init.method);
    if (url.includes('view=terms')) return response({ items: terms }, termsStatus);
    return response({ items: records }, recordsStatus);
  });
  vi.stubGlobal('fetch', fetcher);
  return fetcher;
}

async function clickLocation(name = '위치 동의함') {
  const button = await screen.findByRole('button', { name });
  await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(button);
}

afterEach(() => vi.unstubAllGlobals());

describe('SurfaceClient legacy consent commands', () => {
  it('revokes legacy-only consent with an explicit null event and an idempotency key', async () => {
    const fetcher = stubApi();
    render(<SurfaceClient surface="consent" definition={surfaces.consent} />);
    await clickLocation();
    await waitFor(() => expect(fetcher.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(true));
    const write = fetcher.mock.calls.find(([, init]) => init?.method === 'DELETE')!;
    expect(JSON.parse(String(write[1]?.body))).toEqual({
      consentId: ID, expectedEventId: null, idempotencyKey: expect.any(String),
    });
    expect(fetcher.mock.calls.some(([url]) => url === '/api/consents?view=mine')).toBe(true);
    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('위치 동의가 철회되었습니다.'));
  });

  it('uses the current event even when its version differs from the old prototype', async () => {
    const fetcher = stubApi({ records: [{ ...legacy, version: 'approved-v1', event_id: EVENT }], termsStatus: 503 });
    render(<SurfaceClient surface="consent" definition={surfaces.consent} />);
    await clickLocation();
    await waitFor(() => expect(fetcher.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(true));
    const write = fetcher.mock.calls.find(([, init]) => init?.method === 'DELETE')!;
    expect(JSON.parse(String(write[1]?.body))).toMatchObject({ consentId: ID, expectedEventId: EVENT });
  });

  it('regrants only the displayed approved revision using the previous current event', async () => {
    const fetcher = stubApi({ records: [{ ...legacy, status: 'revoked', event_id: EVENT }], terms: [approved] });
    render(<SurfaceClient surface="consent" definition={surfaces.consent} />);
    await clickLocation('위치 동의 안 함');
    await waitFor(() => expect(fetcher.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(true));
    const write = fetcher.mock.calls.find(([, init]) => init?.method === 'POST')!;
    const body: unknown = JSON.parse(String(write[1]?.body));
    expect(body).toEqual({ purpose: legacy.purpose, channel: 'web', version: approved.version,
      status: 'granted', contentDigest: approved.content_digest, expectedEventId: EVENT,
      idempotencyKey: expect.any(String) });
    expect(consentCommand(body)).not.toBeNull();
    expect(screen.getByRole('link', { name: /승인된 문안 읽기.*approved-v2/ }).getAttribute('href')).toBe(approved.source_ref);
  });

  it.each([
    ['missing', []],
    ['draft version', [{ ...approved, version: 'draft-2026-09-10' }]],
    ['unapproved', [{ ...approved, approval_state: 'pending' }]],
    ['other purpose', [{ ...approved, purpose: 'photo_evidence' }]],
  ])('does not offer a new grant with %s terms', async (_name, terms) => {
    const fetcher = stubApi({ records: [], terms: terms as unknown[] });
    render(<SurfaceClient surface="consent" definition={surfaces.consent} />);
    await waitFor(() => expect(screen.getAllByText('승인된 문안 확인 대기').length).toBeGreaterThan(0));
    const button = screen.getByRole('button', { name: '위치 동의 안 함' }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    fireEvent.click(button);
    expect(fetcher.mock.calls.some(([, init]) => init?.method)).toBe(false);
  });

  it.each(['revoke', 'grant'])('replays the same %s command after an uncertain network response', async (kind) => {
    const writes: Record<string, unknown>[] = [];
    stubApi({ records: [{ ...legacy, status: kind === 'revoke' ? 'granted' : 'revoked', event_id: EVENT }],
      terms: [approved], write: async (body) => {
        writes.push(body);
        if (writes.length === 1) throw new Error('connection lost after commit');
        return response({ item: { ...legacy, status: kind === 'revoke' ? 'revoked' : 'granted', event_id: NEXT_EVENT } });
      } });
    render(<SurfaceClient surface="consent" definition={surfaces.consent} />);
    const label = kind === 'revoke' ? '위치 동의함' : '위치 동의 안 함';
    await clickLocation(label);
    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('네트워크 연결'));
    await clickLocation(label);
    await waitFor(() => expect(writes).toHaveLength(2));
    expect(writes[0].idempotencyKey).toEqual(expect.any(String));
    expect(writes[1]).toEqual(writes[0]);
  });

  it('blocks a new grant when current-state lookup fails instead of inventing a null event', async () => {
    const fetcher = stubApi({ terms: [approved], recordsStatus: 503 });
    render(<SurfaceClient surface="consent" definition={surfaces.consent} />);
    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('동의 현황을 불러오지 못했습니다.'));
    expect((screen.getByRole('button', { name: '위치 동의 안 함' }) as HTMLButtonElement).disabled).toBe(true);
    expect(fetcher.mock.calls.some(([, init]) => init?.method)).toBe(false);
  });

  it('reloads a conflicting event and requires another choice with a fresh command', async () => {
    const records = [{ ...legacy, event_id: EVENT }];
    const terms = [approved];
    const writes: Record<string, unknown>[] = [];
    stubApi({ records, terms, write: async (body) => {
      writes.push(body);
      if (writes.length === 1) {
        records[0] = { ...legacy, status: 'revoked', event_id: NEXT_EVENT };
        terms[0] = { ...approved, version: 'approved-v3', content_digest: 'b'.repeat(64) };
        return response({ detail: '동의 상태가 바뀌었습니다. 다시 확인해 주세요.' }, 409);
      }
      return response({ item: { ...records[0], status: 'granted', version: terms[0].version } });
    } });
    render(<SurfaceClient surface="consent" definition={surfaces.consent} />);
    await clickLocation();
    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('동의 상태가 바뀌었습니다.'));
    expect(writes).toHaveLength(1);
    expect(screen.getByRole('link', { name: /승인된 문안 읽기.*approved-v3/ })).toBeTruthy();
    await clickLocation('위치 동의 안 함');
    await waitFor(() => expect(writes).toHaveLength(2));
    expect(writes[1]).toMatchObject({ status: 'granted', version: 'approved-v3',
      contentDigest: 'b'.repeat(64), expectedEventId: NEXT_EVENT });
    expect(writes[1].idempotencyKey).not.toBe(writes[0].idempotencyKey);
  });
});
