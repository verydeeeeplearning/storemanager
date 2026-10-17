import { describe, expect, it } from 'vitest';
import { activityListQuery, parseActivityPage } from './manager-activity';

const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const CASE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const row = {
  entry_id: `case_active:${CASE}`, kind: 'case_active', store_id: STORE,
  occurred_at: '2026-10-09T00:00:00Z', label: '업무를 살피고 있어요.', status: 'monitoring',
  scheduled_for: null, case_id: CASE, approval_id: null,
};
const page = { items: [row], next_cursor: null, as_of: '2026-10-09T00:00:01Z' };

describe('scoped activity parser', () => {
  it('reads fixed labels and verified existing links without exposing source identifiers as text', () => {
    expect(parseActivityPage(page, STORE)).toMatchObject({ rows: [{ label: row.label, href: `/cases/${CASE}` }] });
  });

  it('requires an explicit store and rejects duplicates, injected scope and mutable commands', () => {
    expect(activityListQuery(new URLSearchParams(`store_id=${STORE}`))).toEqual({ store_id: STORE, limit: '50' });
    for (const query of ['', `store_id=${STORE}&actor_id=someone`, `store_id=${STORE}&store_id=${STORE}`, `store_id=${STORE}&limit=101`]) {
      expect(activityListQuery(new URLSearchParams(query))).toBeNull();
    }
  });

  it('rejects unknown labels, leaked fields, wrong stores and future recorded events', () => {
    for (const changes of [
      { label: 'PRIVATE model says complete' }, { body: 'PRIVATE' }, { actor_id: CASE },
      { store_id: CASE }, { status: 'resolved' }, { occurred_at: '2026-10-10T00:00:00Z' },
    ]) expect(parseActivityPage({ ...page, items: [{ ...row, ...changes }] }, STORE)).toBeNull();
  });

  it('shows an actual future appointment without claiming completion', () => {
    const parsed = parseActivityPage({ ...page, items: [{ ...row,
      entry_id: `followup_scheduled:${CASE}`, kind: 'followup_scheduled', status: 'active',
      label: '다음 확인을 예약했어요.', scheduled_for: '2026-10-10T00:00:00Z',
    }] }, STORE);
    expect(parsed?.rows[0]).toMatchObject({ label: '다음 확인을 예약했어요.', scheduledFor: '2026-10-10T00:00:00Z' });
    expect(parsed?.rows[0].label).not.toContain('완료');
  });
});
