import { describe, expect, it } from 'vitest';
import { parseSession } from '@/lib/operation-session';
import { declaration, session } from '@/lib/operation-scheduling.test-data';

describe('immutable instruction snapshot consumer', () => {
  it('retains authored order and full instructions across session reads', () => {
    expect(parseSession(session)?.declaration).toEqual(declaration);
  });
  it('rejects a body whose SHA does not match the session pin', () => {
    expect(parseSession({ data: { ...session.data, templateSha256: 'b'.repeat(64) } })).toBeNull();
  });
  it('rejects an execution item outside the pinned declaration', () => {
    expect(parseSession({ data: { ...session.data, items: [{ ...session.data.items[0], itemId: 'foreign' }] } })).toBeNull();
  });
  it('allows a staff projection of only one assigned result without dropping the full instructions', () => {
    const parsed = parseSession({ data: { ...session.data, items: [session.data.items[0]] } });
    expect(parsed?.items).toHaveLength(1);
    expect(parsed?.declaration?.items).toHaveLength(2);
  });
});
