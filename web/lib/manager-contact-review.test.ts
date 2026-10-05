import { describe, expect, it } from 'vitest';

import { managerContactFixture } from '@/test/manager-contact-fixture';
import { parseManagerContactReview } from './manager-contact-review';

describe('exact manager contact display projection', () => {
  it('extracts reviewed purpose, exact recipients/message/window/counts and version without private metadata', () => {
    const parsed = parseManagerContactReview(managerContactFixture());
    expect(parsed).toMatchObject({ purpose: 'transactional_information', channel: 'app', initialCount: 1, followupCount: 1, decisionVersion: 2, headVersion: 3 });
    expect(parsed?.recipientIds).toEqual(managerContactFixture().contact.recipient_ids);
    expect(JSON.stringify(parsed)).not.toMatch(/policy_hash|private_snapshot_hash|basis_hash|canonical_decision_hash|reason|confidence/);
  });
  it.each([
    (v: ReturnType<typeof managerContactFixture>) => ({ ...v, schema_version: 2 }),
    (v: ReturnType<typeof managerContactFixture>) => ({ ...v, selected_manager: { reason: 'private text' } }),
    (v: ReturnType<typeof managerContactFixture>) => ({ ...v, contact: { ...v.contact, purpose: ['transactional_information'] } }),
    (v: ReturnType<typeof managerContactFixture>) => ({ ...v, contact: { ...v.contact, channel: 'kakao' } }),
    (v: ReturnType<typeof managerContactFixture>) => ({ ...v, contact: { ...v.contact, recipient_ids: ['not-a-verified-id'] } }),
    (v: ReturnType<typeof managerContactFixture>) => ({ ...v, contact: { ...v.contact, recipient_ids: [v.contact.recipient_ids[0], v.contact.recipient_ids[0]] } }),
    (v: ReturnType<typeof managerContactFixture>) => ({ ...v, contact: { ...v.contact, message: '' } }),
    (v: ReturnType<typeof managerContactFixture>) => ({ ...v, contact: { ...v.contact, followup_count: 2 } }),
    (v: ReturnType<typeof managerContactFixture>) => ({ ...v, contact: { ...v.contact, initial_count: '1' } }),
    (v: ReturnType<typeof managerContactFixture>) => ({ ...v, review_expires_at: v.prepared_at }),
    (v: ReturnType<typeof managerContactFixture>) => ({ ...v, review_expires_at: '2026-10-05T13:00:00+00:00' }),
    (v: ReturnType<typeof managerContactFixture>) => ({ ...v, manager_binding: { ...v.manager_binding, subject_kind: 'responsibility' } }),
    (v: ReturnType<typeof managerContactFixture>) => ({ ...v, manager_binding: { ...v.manager_binding, stop_epoch: 1 } }),
    (v: ReturnType<typeof managerContactFixture>) => ({ ...v, manager_binding: { ...v.manager_binding, basis_refs: ['private-conversation:secret'] } }),
  ])('refuses an unsupported or nonpublic payload %#', (change) => {
    expect(parseManagerContactReview(change(managerContactFixture()))).toBeNull();
  });
});
