import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { DecisionReviewCard } from '@/components/DecisionReviewCard';
import { parseApprovalQueue, decidability } from '@/lib/approval-queue';
import { parseManagerContactReview } from '@/lib/manager-contact-review';
import { managerContactFixture, nativeContactFixture } from '@/test/manager-contact-fixture';

type Native = ReturnType<typeof nativeContactFixture>;

describe('native staff contact binding (schema v3)', () => {
  it('reads run, Case version and prepared hash without Decision or head fields', () => {
    const parsed = parseManagerContactReview(nativeContactFixture());
    expect(parsed).toMatchObject({
      schemaVersion: 3, followupAt: null, followupCount: 0, initialCount: 1, senderKind: 'human',
      caseVersion: 3, decisionId: null, decisionVersion: null, headVersion: null, policyVersion: null,
    });
    expect(parsed?.native).toMatchObject({
      runId: nativeContactFixture().native_binding.run_id,
      acceptedSnapshotId: nativeContactFixture().native_binding.accepted_snapshot_id,
      actingForRole: 'owner',
      preparedHash: 'd'.repeat(64),
    });
    expect(JSON.stringify(parsed)).not.toMatch(/policy_hash|private_snapshot_hash|basis_hash|canonical_decision_hash/);
  });

  it('keeps the legacy v1 display unchanged', () => {
    expect(parseManagerContactReview(managerContactFixture())).toMatchObject({ schemaVersion: 1, native: null, decisionVersion: 2, headVersion: 3 });
  });

  it.each<[string, (v: Native) => unknown]>([
    ['legacy Decision binding next to the native key', (v) => ({ ...v, manager_binding: { decision_id: v.native_binding.case_id } })],
    ['legacy private hash key', (v) => ({ ...v, private_snapshot_hash: 'd'.repeat(64) })],
    ['missing prepared hash', (v) => { const { prepared_hash: _omitted, ...rest } = v; return rest; }],
    ['non-digest prepared hash', (v) => ({ ...v, prepared_hash: 'D'.repeat(64) })],
    ['missing run', (v) => ({ ...v, native_binding: { ...v.native_binding, run_id: undefined } })],
    ['extra binding key', (v) => ({ ...v, native_binding: { ...v.native_binding, decision_id: v.native_binding.case_id } })],
    ['Case version zero', (v) => ({ ...v, native_binding: { ...v.native_binding, case_version: 0 } })],
    ['unknown acting role', (v) => ({ ...v, native_binding: { ...v.native_binding, acting_for_role: 'staff' } })],
    ['service requester equals the acceptor', (v) => ({ ...v, native_binding: { ...v.native_binding, requester_actor_id: v.native_binding.acting_for_actor_id } })],
    ['sender is not the acceptor', (v) => ({ ...v, contact: { ...v.contact, sender: { kind: 'human', principal_id: v.native_binding.requester_actor_id } } })],
    ['service sender', (v) => ({ ...v, contact: { ...v.contact, sender: { kind: 'service', principal_id: v.native_binding.acting_for_actor_id } } })],
    ['followup count', (v) => ({ ...v, contact: { ...v.contact, followup_count: 1 } })],
    ['followup instant', (v) => ({ ...v, contact: { ...v.contact, followup_at: v.contact.window_end } })],
    ['advertisement', (v) => ({ ...v, contact: { ...v.contact, purpose: 'advertisement' } })],
    ['acceptor as recipient', (v) => ({ ...v, contact: { ...v.contact, recipient_ids: [v.native_binding.acting_for_actor_id] } })],
    ['eleven recipients', (v) => ({ ...v, contact: { ...v.contact, recipient_ids: Array.from({ length: 11 }, (_, i) => `cccccccc-cccc-4ccc-8ccc-cccccccccc${String(i).padStart(2, '0')}`) } })],
    ['message over 2000', (v) => ({ ...v, contact: { ...v.contact, message: '가'.repeat(2001) } })],
    ['window over seven days', (v) => ({ ...v, contact: { ...v.contact, window_end: '2026-10-20T08:00:00+00:00' }, review_expires_at: '2026-10-20T08:00:00+00:00' })],
    ['review expiry earlier than the window end', (v) => ({ ...v, review_expires_at: '2026-10-12T07:00:00+00:00' })],
    ['review expiry later than the window end', (v) => ({ ...v, review_expires_at: '2026-10-12T09:00:00+00:00' })],
    ['naive timestamp', (v) => ({ ...v, prepared_at: '2026-10-12T02:00:00' })],
  ])('refuses %s', (_name, change) => {
    expect(parseManagerContactReview(change(nativeContactFixture()))).toBeNull();
  });

  it('refuses a v1 or v2 label on the native shape', () => {
    expect(parseManagerContactReview({ ...nativeContactFixture(), schema_version: 1 })).toBeNull();
    expect(parseManagerContactReview({ ...nativeContactFixture(), schema_version: 2 })).toBeNull();
  });

  function queueRow(overrides: Record<string, unknown> = {}) {
    const preview = nativeContactFixture();
    const hash = 'e'.repeat(64);
    return {
      id: 'approval:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaab', kind: 'run', source: 'runtime_approval',
      store_id: preview.native_binding.store_id, store_name: '성수점', target_kind: 'manager_prepare_staff_contact',
      action_preview: 'raw backend preview is not the display source', action_risk_tier: 'R3', required_role: 'store_mgr',
      preview_hash: 'f'.repeat(64), preview_ref: `manager-contact:v3:sha256:${hash}`,
      manager_contact_preview: preview, manager_contact_semantic_hash: hash,
      execute_before: preview.review_expires_at, review_state: 'ready', ...overrides,
    };
  }

  it('shows a ready v3 row in the existing queue and keeps the existing approval hash', () => {
    const item = parseApprovalQueue({ items: [queueRow()] })!.items[0];
    expect(item.contactUnavailable).toBe(false);
    expect(item.managerContact?.native?.runId).toBe(nativeContactFixture().native_binding.run_id);
    expect(item.previewHash).toBe('f'.repeat(64));
    expect(item.previewRef).toBe(`manager-contact:v3:sha256:${'e'.repeat(64)}`);
  });

  it.each([
    { preview_ref: `manager-contact:v2:sha256:${'e'.repeat(64)}` },
    { preview_ref: `manager-contact:v4:sha256:${'e'.repeat(64)}` },
    { store_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa' },
    { execute_before: '2026-10-12T07:59:59+00:00' },
    { review_state: 'unavailable' },
  ])('keeps an unreviewable v3 row visible but undecidable %j', (change) => {
    const item = parseApprovalQueue({ items: [queueRow(change)] })!.items[0];
    expect(item.contactUnavailable).toBe(true);
    expect(item.managerContact).toBeNull();
    expect(decidability(item).ok).toBe(false);
  });

  it('renders the hold rule, the native versions and the prepared hash, not Decision versions', () => {
    render(<DecisionReviewCard preview={parseManagerContactReview(nativeContactFixture())} now="2026-10-12T03:00:00Z" />);
    expect(screen.getByText(/22:00부터 08:00 전까지는 발송하지 않고 08:00 이후에 처리/)).toBeTruthy();
    expect(screen.getByText(/업무 v3 · 준비본 dddddddddddd/)).toBeTruthy();
    expect(screen.queryByText(/판단 v/)).toBeNull();
    expect(screen.getByText(/요청 주체\(서비스\)/)).toBeTruthy();
    expect(screen.getByText(/발송·응답·근무 확정이 완료된 것은 아닙니다/)).toBeTruthy();
    expect(screen.getByRole('link', { name: '업무 확인' }).getAttribute('href')).toContain(nativeContactFixture().native_binding.case_id);
  });

  it('tells the reviewer a different prepared version needs another decision', () => {
    const changed = nativeContactFixture();
    changed.prepared_hash = '1'.repeat(64);
    changed.native_binding.run_id = 'cccccccc-cccc-4ccc-8ccc-ccccccccccc1';
    render(<DecisionReviewCard preview={parseManagerContactReview(changed)} previous={parseManagerContactReview(nativeContactFixture())} now="2026-10-12T03:00:00Z" />);
    expect(screen.getByText(/연락 준비본이 바뀌었습니다/)).toBeTruthy();
    expect(screen.getByText(/바뀐 내용을 읽고 새로 결정해야 합니다/)).toBeTruthy();
  });
});
