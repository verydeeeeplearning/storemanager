import { afterEach, describe, expect, it, vi } from 'vitest';

import { managerContactFixture } from '@/test/manager-contact-fixture';
import { decidability, parseApprovalQueue } from './approval-queue';

const semanticHash = 'e'.repeat(64);
function row(overrides: Record<string, unknown> = {}) {
  const preview = managerContactFixture();
  return {
    id: 'approval:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaab', kind: 'run', source: 'runtime_approval',
    store_id: preview.manager_binding.store_id, store_name: '성수점', target_kind: 'agent_execute',
    action_preview: 'raw backend preview is not the display source', action_risk_tier: 'R3', required_role: 'owner',
    preview_hash: 'f'.repeat(64), preview_ref: `manager-contact:v1:sha256:${semanticHash}`,
    manager_contact_preview: preview, manager_contact_semantic_hash: semanticHash,
    execute_before: preview.review_expires_at, review_state: 'ready', ...overrides,
  };
}
afterEach(() => vi.useRealTimers());

describe('manager contact in the existing approval queue', () => {
  it('uses the current authorized structured preview and preserves the exact existing approval hash', () => {
    const parsed = parseApprovalQueue({ items: [row()] })!.items[0];
    expect(parsed.managerContact?.message).toBe(managerContactFixture().contact.message);
    expect(parsed.previewHash).toBe('f'.repeat(64));
    expect(parsed.actionPreview).not.toContain('raw backend preview');
    expect(parsed.contactUnavailable).toBe(false);
  });
  it.each([
    { review_state: undefined }, { review_state: 'unavailable' },
    { review_state: 'ready', manager_contact_preview: null, manager_contact_semantic_hash: null, preview_ref: undefined },
    { review_state: 'unknown', manager_contact_preview: null, manager_contact_semantic_hash: null, preview_ref: undefined },
    { manager_contact_semantic_hash: null }, { preview_ref: `manager-contact:v1:sha256:${'b'.repeat(64)}` },
    { store_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa' }, { execute_before: '2026-10-05T11:00:00+00:00' },
    { manager_contact_preview: { selected_manager: { reason: 'private reason must not display' } } },
  ])('keeps an unreviewable row visible, hides its raw/private preview, and refuses approval %j', (change) => {
    const parsed = parseApprovalQueue({ items: [row(change)] })!;
    expect(parsed.items).toHaveLength(1);
    expect(parsed.dropped).toBe(0);
    expect(parsed.items[0].contactUnavailable).toBe(true);
    expect(parsed.items[0].managerContact).toBeNull();
    expect(JSON.stringify(parsed.items[0])).not.toMatch(/raw backend|private reason|selected_manager/);
    expect(decidability(parsed.items[0]).ok).toBe(false);
  });
  it('blocks approval after review expiry and permits explicit refusal using the same existing hash', () => {
    vi.useFakeTimers(); vi.setSystemTime(new Date('2026-10-05T10:00:00Z'));
    const ready = parseApprovalQueue({ items: [row()] })!.items[0];
    const unavailable = parseApprovalQueue({ items: [row({ review_state: 'unavailable', manager_contact_preview: null, manager_contact_semantic_hash: null })] })!.items[0];
    expect(decidability(ready).ok).toBe(false);
    expect(decidability(ready, 'reject').ok).toBe(true);
    expect(decidability(unavailable, 'reject').ok).toBe(true);
  });
});
