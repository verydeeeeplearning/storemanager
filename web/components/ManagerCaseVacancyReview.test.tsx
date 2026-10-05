import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { ManagerCaseBundle } from '@/lib/manager-types';
import { ManagerCaseDetailSurface } from './ManagerCaseDetailSurface';

const router = vi.hoisted(() => ({ push: vi.fn(), refresh: vi.fn() }));
vi.mock('next/navigation', () => ({ useRouter: () => router }));
const vacancy = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const store = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const previousStore = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
function bundle(refs: readonly string[] = [`schedule-vacancy:${vacancy}`], feature: ManagerCaseBundle['detail']['case']['feature_id'] = 'F03'): ManagerCaseBundle {
  return { detail: {
    case: { case_id: vacancy, store_id: store, feature_id: feature, primary_capability_id: 'peo01',
      kind: 'exception', title: '근무 요청 검토', lifecycle: 'needs_takeover', severity: 'urgent', user_attention: 'decision',
      confidence: 1, execution_status: 'not_executed', status_basis: 'INTERNAL_STATE', retry_state: 'none',
      cancel_outcome: 'not_requested', available_actions: [], evidence_count: 0, version: 3, updated_at: '2026-10-05T08:00:00+09:00' },
    summary: '직원 검토 필요', goal: '근무 공백 확인', state: 'needs_takeover', state_reason: '점주 검토 대기',
    plan_steps: [], canonical_facts: refs.map((ref) => ({ ref })), evidence: [], policy_snapshot_summary: {},
    approvals: [], execution_receipts: [], execution_status: 'not_executed', retry_state: 'none', status_basis: 'INTERNAL_STATE',
    timeline_cursor: null, available_actions: [], privacy_notice: null, completion_status: 'not_satisfied', forbidden_claims: [], limitations: [],
  }, events: { items: [], next_cursor: null } };
}
afterEach(() => { vi.unstubAllGlobals(); vi.clearAllMocks(); });

describe('existing Case to scoped vacancy review navigation', () => {
  it('selects the server Case store before opening its canonical vacancy review', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('{}', { status: 200 })); vi.stubGlobal('fetch', fetch);
    render(<ManagerCaseDetailSurface bundle={bundle()} storeName="합성 매장" shellStoreId={previousStore} />);
    fireEvent.click(screen.getByRole('button', { name: '직원 근무 요청 검토' }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/ops/schedule/vacancies/${vacancy}?from=${previousStore}`));
    expect(fetch).toHaveBeenCalledOnce(); expect(fetch.mock.calls[0][0]).toBe('/api/stores/select');
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ storeId: store });
  });
  it('does not navigate when current store selection authority is denied', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 403 })));
    render(<ManagerCaseDetailSurface bundle={bundle()} storeName="합성 매장" shellStoreId={previousStore} />);
    fireEvent.click(screen.getByRole('button', { name: '직원 근무 요청 검토' }));
    await screen.findByText('이 케이스의 매장으로 전환하지 못했습니다. 좌측 상단에서 매장을 바꿔 주세요.');
    expect(router.push).not.toHaveBeenCalled();
  });
  it.each([
    { refs: [`schedule-vacancy:${vacancy}?staff_id=foreign`], feature: 'F03' },
    { refs: [`schedule-vacancy:${vacancy}`, `schedule-vacancy:${store}`], feature: 'F03' },
    { refs: [`schedule-vacancy:${vacancy}`], feature: 'F01' },
  ] as const)('does not invent a review destination from unsupported or ambiguous Case refs %j', ({ refs, feature }) => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    render(<ManagerCaseDetailSurface bundle={bundle(refs, feature)} storeName="합성 매장" shellStoreId={previousStore} />);
    expect(screen.queryByRole('button', { name: '직원 근무 요청 검토' })).toBeNull();
    expect(fetch).not.toHaveBeenCalled();
  });
});
