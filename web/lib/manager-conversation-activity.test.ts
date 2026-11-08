import { describe, expect, it } from 'vitest';
import { conversationWithActivity, mergeConversationActivity, readConversationActivity, type ConversationActivity } from './manager-conversation-activity';
const ID = '11111111-1111-4111-8111-111111111111';
const OTHER = '22222222-2222-4222-8222-222222222222';
export const activity: ConversationActivity = { activity_id: `note:${ID}`, kind: 'artifact', note_id: ID,
  case_id: ID, store_id: ID, body: '확인한 실제 산출물', created_at: '2026-10-20T00:00:00Z',
  expires_at: '2099-01-01T00:00:00Z', observed_at: '2026-10-21T00:00:00Z', source_message_id: ID,
  case_version: 3, case_state: 'monitoring', reply_idempotency_key: null };
describe('private conversation activity', () => {
  it('checks store scope, original identity, duplicates and retention before rendering', () => {
    const page = { items: [activity], next_cursor: null, as_of: activity.observed_at };
    expect(readConversationActivity(page, [ID])?.items).toEqual([activity]);
    expect(readConversationActivity(page, [OTHER])).toBeNull();
    expect(readConversationActivity({ ...page, items: [activity, activity] }, [ID])).toBeNull();
    expect(readConversationActivity({ ...page, items: [{ ...activity, note_id: OTHER }] }, [ID])).toBeNull();
    expect(readConversationActivity(page, [ID], Date.parse(activity.expires_at))?.items).toEqual([]);
  });
  it('does not let an older page replace a newer Case state or duplicate the original note', () => {
    expect(mergeConversationActivity([activity], [{ ...activity, case_version: 2, case_state: 'planned' }])).toEqual([activity]);
    expect(conversationWithActivity([], [activity])).toHaveLength(1);
  });
});
