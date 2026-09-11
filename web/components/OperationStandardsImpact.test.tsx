import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { OperationStandardsImpact } from './OperationStandardsImpact';
import { OperationStandardsAuthor } from './OperationStandardsAuthor';
import { OperationSessionTransitions } from './OperationSessionTransitions';
import { parsePublication, parseReview, reviewCommand, type StandardReview } from '@/lib/operation-standards';
import { parseSession } from '@/lib/operation-session';
import { jsonResponse, manualBody, saved, STORE, OTHER_STORE, stores, TEMPLATE } from '@/test/operation-standards-revision-fixtures';

vi.mock('next/navigation', () => ({ usePathname: () => '/work/inspections/current' }));
afterEach(() => { vi.unstubAllGlobals(); vi.clearAllMocks(); });
const OLD = '11111111-1111-4111-8111-111111111111';
const NEW = '22222222-2222-4222-8222-222222222222';
const application = { storeId: STORE, layer: 'brand' as const, overridden: false,
  declarationRef: `template:${TEMPLATE}@2`, contentSha256: '2'.repeat(64) };
const impact = { sessionId: OLD, storeId: STORE, sessionVersion: 3, lifecycle: 'collecting',
  businessDate: '2026-09-10', dueAt: '2026-09-10T14:00:00Z', declarationRef: `template:${TEMPLATE}@1`,
  contentSha256: '1'.repeat(64), replacementEligible: true };
const review: StandardReview = { reviewId: TEMPLATE, draftId: TEMPLATE, draftRevision: 1,
  reviewDigest: 'b'.repeat(64), publicationVersion: 2, contentSha256: '2'.repeat(64),
  effectiveFrom: '2026-09-10T00:00:00Z', applicationScope: 'all_tenant_stores', storeId: null,
  notificationStoreIds: [STORE], inFlightPolicy: 'keep', stores: [application],
  items: manualBody.items.map((item) => ({ itemId: item.itemId, maturity: 'M0', canBlock: false })),
  sessionImpactDigest: 'c'.repeat(64), sessionImpacts: [impact], replacements: [], switchReason: null };
const members = { items: [
  { assignee_id: 'staff-a', name: '직원 가', role: 'staff', is_self: false },
  { assignee_id: 'owner-a', name: '점주 가', role: 'owner', is_self: false },
] };
const replacement = { sessionId: OLD, dueAt: impact.dueAt,
  assignments: manualBody.items.map((item) => ({ itemId: item.itemId, assigneeId: 'staff-a' })) };
const transition = { storeId: STORE, oldSessionId: OLD, newSessionId: NEW,
  oldDeclarationRef: impact.declarationRef, newDeclarationRef: application.declarationRef, reason: '새 안전 점검 적용' };

it('requires every new assignment and reason and never turns an overridden store into a target', async () => {
  const fetch = vi.fn(async () => jsonResponse(members)); vi.stubGlobal('fetch', fetch);
  const onSwitch = vi.fn();
  render(<OperationStandardsImpact review={{ ...review, sessionImpacts: [impact, { ...impact, sessionId: NEW, storeId: OTHER_STORE, replacementEligible: false }] }}
    items={manualBody.items} stores={stores} disabled={false} onSwitch={onSwitch} />);
  fireEvent.click(screen.getByRole('button', { name: '새 기준으로 전환할 점검 검토' }));
  await screen.findAllByRole('option', { name: '직원 가' });
  expect(screen.queryByRole('option', { name: '점주 가' })).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(1);
  const submit = screen.getByRole('button', { name: '선택한 담당자로 전환 다시 검토' }) as HTMLButtonElement;
  expect(submit.disabled).toBe(true);
  for (const item of manualBody.items) fireEvent.change(screen.getByRole('combobox', { name: `서면점 ${item.label} 새 담당자` }), { target: { value: 'staff-a' } });
  expect(submit.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText('전환 사유'), { target: { value: transition.reason } });
  fireEvent.click(submit);
  expect(onSwitch).toHaveBeenCalledWith([replacement], transition.reason);
});

it('rejects switch receipts and reviews that name a different impact set', () => {
  const switched = { ...review, inFlightPolicy: 'switch', replacements: [replacement], switchReason: transition.reason };
  expect(parseReview(switched)?.inFlightPolicy).toBe('switch');
  expect(parseReview({ ...switched, replacements: [{ ...replacement, sessionId: NEW }] })).toBeNull();
  expect(reviewCommand({ expectedRevision: 1, expectedBodyDigest: 'a'.repeat(64), effectiveFrom: review.effectiveFrom,
    notificationStoreIds: [STORE], inFlightPolicy: 'switch', replacements: [replacement], switchReason: transition.reason })).toBeNull();
  const receipt = { ...switched, templateId: TEMPLATE, templateVersion: 2, distributionId: NEW,
    cancelledSessionIds: [OLD], replacementSessions: [transition] };
  expect(parsePublication(receipt)?.replacementSessions).toEqual([transition]);
  expect(parsePublication({ ...receipt, cancelledSessionIds: [NEW] })).toBeNull();
  expect(parsePublication({ ...receipt, inFlightPolicy: 'keep' })).toBeNull();
});

it('binds returned links to the current store/session and keeps staff navigation in the staff surface', () => {
  const payload = { data: { sessionId: OLD, storeId: STORE, lifecycle: 'cancelled', items: [], transitions: [transition] } };
  expect(parseSession(payload)?.transitions).toEqual([transition]);
  expect(parseSession({ data: { ...payload.data, storeId: OTHER_STORE } })).toBeNull();
  render(<OperationSessionTransitions sessionId={OLD} storeId={STORE} transitions={[transition]} />);
  expect(screen.getByRole('link', { name: '전환된 새 점검 보기' }).getAttribute('href')).toBe(`/work/inspections/${NEW}?storeId=${STORE}`);
});

it('retries a lost switch review using the exact displayed impact and assignments before publishing', async () => {
  const draft = saved({ draftId: TEMPLATE, storeId: null, expectedBaseVersion: 1, body: manualBody });
  const switchCommands: string[] = [];
  const switched: StandardReview = { ...review, inFlightPolicy: 'switch', reviewDigest: 'd'.repeat(64),
    replacements: [replacement], switchReason: transition.reason };
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    if (url.includes('assignable-members')) return jsonResponse(members);
    if (url.endsWith('/publication')) return jsonResponse(null);
    if (!init?.method || init.method === 'GET') return jsonResponse(draft);
    if (url.endsWith('/reviews')) {
      const command = JSON.parse(String(init.body));
      if (command.inFlightPolicy === 'keep') return jsonResponse(review, 201);
      switchCommands.push(String(init.body));
      if (switchCommands.length === 1) throw new TypeError('lost review response');
      return jsonResponse(switched, 201);
    }
    return jsonResponse({ ...switched, templateId: TEMPLATE, templateVersion: 2, distributionId: NEW,
      cancelledSessionIds: [OLD], replacementSessions: [transition] });
  });
  vi.stubGlobal('fetch', fetch);
  render(<OperationStandardsAuthor canAuthor stores={stores} storesAvailable initialDraftId={TEMPLATE} />);
  await screen.findByText('초안 1차 저장됨');
  fireEvent.change(screen.getByLabelText('발효 시각(한국 표준시)'), { target: { value: '2026-09-10T09:00' } });
  fireEvent.click(screen.getByLabelText('서면점'));
  fireEvent.click(screen.getByRole('button', { name: '저장한 초안의 적용 범위 검토' }));
  await screen.findByRole('heading', { name: '진행 중 점검 영향 검토' });
  fireEvent.click(screen.getByRole('button', { name: '새 기준으로 전환할 점검 검토' }));
  await screen.findAllByRole('option', { name: '직원 가' });
  for (const item of manualBody.items) fireEvent.change(screen.getByRole('combobox', { name: `서면점 ${item.label} 새 담당자` }), { target: { value: 'staff-a' } });
  fireEvent.change(screen.getByLabelText('전환 사유'), { target: { value: transition.reason } });
  fireEvent.click(screen.getByRole('button', { name: '선택한 담당자로 전환 다시 검토' }));
  const retry = await screen.findByRole('button', { name: '같은 검토 요청 다시 보내기' });
  expect((screen.getByLabelText('발효 시각(한국 표준시)') as HTMLInputElement).disabled).toBe(true);
  fireEvent.click(retry);
  await screen.findByText(`확정할 전환 사유: ${transition.reason}`);
  expect(switchCommands).toHaveLength(2);
  expect(switchCommands[0]).toBe(switchCommands[1]);
  expect(JSON.parse(switchCommands[0])).toMatchObject({ expectedImpactDigest: review.sessionImpactDigest, replacements: [replacement] });
  fireEvent.click(screen.getByLabelText('발효 시각, 매장별 적용 기준과 수신 대상을 확인했습니다.'));
  fireEvent.click(screen.getByRole('button', { name: '검토한 기준 발행' }));
  await waitFor(() => expect(screen.getByRole('heading', { name: '발행 기록 확인' })).toBeTruthy());
  expect(screen.getByRole('link', { name: '전환된 새 점검 보기' }).getAttribute('href')).toBe(`/ops/sessions/${NEW}?storeId=${STORE}`);
});
