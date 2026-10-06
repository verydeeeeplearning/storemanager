import { describe, expect, it } from 'vitest';

import { parseManagerContactReview } from '@/lib/manager-contact-review';
import { parseApprovalQueue } from '@/lib/approval-queue';
import { managerContactFixture } from '@/test/manager-contact-fixture';

export function v2(at = '2026-10-05T08:30:00+00:00') {
  const old = managerContactFixture();
  return { ...old, schema_version: 2, contact: { ...old.contact, followup_at: at } };
}

describe('explicit reviewed followup instant public display', () => {
  it('reads exact v2 time without private fields and preserves old v1 display', () => {
    expect(parseManagerContactReview(v2())).toMatchObject({ schemaVersion: 2, followupAt: '2026-10-05T08:30:00+00:00' });
    expect(parseManagerContactReview(managerContactFixture())).toMatchObject({ schemaVersion: 1, followupAt: null });
    expect(JSON.stringify(parseManagerContactReview(v2()))).not.toMatch(/policy_hash|basis_hash|private_snapshot_hash/);
  });

  it.each([
    (v: ReturnType<typeof v2>) => ({ ...v, schema_version: 1 }),
    (v: ReturnType<typeof v2>) => ({ ...v, schema_version: 3 }),
    (v: ReturnType<typeof v2>) => ({ ...v, contact: { ...v.contact, followup_at: null } }),
    (v: ReturnType<typeof v2>) => ({ ...v, contact: { ...v.contact, followup_at: '2026-10-05T08:30:00' } }),
    (v: ReturnType<typeof v2>) => ({ ...v, contact: { ...v.contact, followup_at: v.contact.window_start } }),
    (v: ReturnType<typeof v2>) => ({ ...v, contact: { ...v.contact, followup_at: v.contact.window_end } }),
    (v: ReturnType<typeof v2>) => ({ ...v, contact: { ...v.contact, followup_count: 0 } }),
    (v: ReturnType<typeof v2>) => ({ ...v, contact: { ...v.contact, internal_reason: 'private' } }),
  ])('refuses version, time, count or private-field mismatches %#', (change) => {
    expect(parseManagerContactReview(change(v2()))).toBeNull();
  });

  it('compares the exact followup microsecond against its UTC window', () => {
    const value = v2('2026-10-05T17:00:00.000001+09:00');
    value.contact.window_start = '2026-10-05T08:00:00.000000+00:00';
    value.contact.window_end = '2026-10-05T08:00:00.001000+00:00';
    value.review_expires_at = value.contact.window_end;
    expect(parseManagerContactReview(value)?.followupAt).toBe(value.contact.followup_at);
    value.contact.followup_at = '2026-10-05T17:00:00.000000+09:00';
    expect(parseManagerContactReview(value)).toBeNull();
  });

  it('requires the queue reference to match the parsed public schema version', () => {
    const payload = v2();
    const hash = 'e'.repeat(64);
    const row = {
      id: 'approval:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaab', kind: 'run', source: 'runtime_approval',
      store_id: payload.manager_binding.store_id, review_state: 'ready', preview_hash: 'f'.repeat(64),
      preview_ref: `manager-contact:v2:sha256:${hash}`, manager_contact_preview: payload,
      manager_contact_semantic_hash: hash, execute_before: payload.review_expires_at,
    };
    const item = parseApprovalQueue({ items: [row] })!.items[0];
    expect(item.contactUnavailable).toBe(false);
    expect(item.managerContact?.followupAt).toBe(payload.contact.followup_at);
    expect(item.previewHash).toBe('f'.repeat(64));
    expect(parseApprovalQueue({ items: [{ ...row, preview_ref: `manager-contact:v1:sha256:${hash}` }] })!.items[0].contactUnavailable).toBe(true);
  });
});
