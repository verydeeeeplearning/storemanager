import { expect, it } from 'vitest';
import { feedbackReplyMutation, parseTaskFeedback } from './manager-task-feedback';

const ID = '11111111-1111-4111-8111-111111111111';
const request = { note_id: ID, case_id: ID, store_id: ID,
  artifact_ref: `manager-agent-case-result:${ID}`, interaction_version: 2,
  body: '원가가 오른 메뉴도 비교할까요?', created_at: '2026-10-21T00:00:00Z', expires_at: '2099-01-01T00:00:00Z',
  artifact_body: '커피의 마진을 확인했습니다.', artifact_created_at: '2026-10-20T23:59:00Z' };
it('keeps artifact and interaction revision in the feedback contract', () => {
  expect(parseTaskFeedback({ items: [request] }, ID)).toEqual([request]);
  const mutation = { store_id: ID, body: '추가 비교해 주세요.', artifact_ref: request.artifact_ref,
    expected_interaction_version: 2, idempotency_key: 'feedback-original-key' };
  expect(feedbackReplyMutation(mutation)?.body).toEqual({ store_id: ID, body: mutation.body,
    artifact_ref: request.artifact_ref, expected_interaction_version: 2 });
  expect(feedbackReplyMutation({ ...mutation, actor_id: ID })).toBeNull();
  expect(feedbackReplyMutation({ ...mutation, expected_interaction_version: true })).toBeNull();
  expect(feedbackReplyMutation({ ...mutation, artifact_ref: 'free-url' })).toBeNull();
});
it('rejects cross-store, duplicate, expired, and invented artifact requests', () => {
  for (const value of [{ ...request, store_id: 'other' }, { ...request, expires_at: '2020-01-01T00:00:00Z' },
    { ...request, artifact_ref: 'free-url' }]) expect(parseTaskFeedback({ items: [value] }, ID)).toBeNull();
  expect(parseTaskFeedback({ items: [request, request] }, ID)).toBeNull();
});
