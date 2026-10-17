import { describe, expect, it } from 'vitest';
import {
  completionConfirmMutation, completionReviewQuery,
  parseCompletionConfirmation, parseCompletionReview,
} from './manager-completion';

export const CASE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
export const STORE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
export const SNAPSHOT = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
export const review = {
  case_id: CASE, store_id: STORE, accepted_snapshot_id: SNAPSHOT, contract_hash: 'a'.repeat(64),
  case_version: 3, completion_conditions: ['상품별 마진과 확인한 근거를 설명합니다'],
  human_confirmation_required: true, latest_confirmation: null,
};
export const confirmation = {
  attestation_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd', confirmed: true,
  recorded_at: '2026-10-09T00:00:00Z',
};

describe('human completion contract', () => {
  it('requires the exact reviewed case/store/snapshot/hash/version and a real boolean', () => {
    expect(parseCompletionReview(review, CASE, STORE)).toEqual(review);
    const body = { store_id: STORE, accepted_snapshot_id: SNAPSHOT, contract_hash: review.contract_hash,
      expected_case_version: 3, confirmed: false, idempotency_key: 'human-record-001' };
    expect(completionConfirmMutation(body)).toEqual({
      body: { store_id: STORE, accepted_snapshot_id: SNAPSHOT, contract_hash: review.contract_hash,
        expected_case_version: 3, confirmed: false }, idempotencyKey: 'human-record-001',
    });
    for (const extra of [{ actor_id: CASE }, { recorded_at: confirmation.recorded_at }, { evidence_ref: 'model' }]) {
      expect(completionConfirmMutation({ ...body, ...extra })).toBeNull();
    }
    for (const confirmed of [1, 'true', null]) expect(completionConfirmMutation({ ...body, confirmed })).toBeNull();
    expect(completionConfirmMutation({ ...body, expected_case_version: 0 })).toBeNull();
  });

  it('refuses cross-store/case reviews, extra private data and malformed human records', () => {
    for (const changes of [{ case_id: STORE }, { store_id: CASE }, { actor_id: CASE },
      { case_version: 0 }, { contract_hash: 'model' }, { completion_conditions: [null] },
      { human_confirmation_required: 'true' }]) {
      expect(parseCompletionReview({ ...review, ...changes }, CASE, STORE)).toBeNull();
    }
    expect(parseCompletionConfirmation(confirmation)).toEqual(confirmation);
    expect(parseCompletionConfirmation({ ...confirmation, confirmed: 1 })).toBeNull();
    expect(parseCompletionConfirmation({ ...confirmation, evidence: 'model' })).toBeNull();
  });

  it('permits only one explicit store in a private read', () => {
    expect(completionReviewQuery(new URLSearchParams(`store_id=${STORE}`))).toEqual({ store_id: STORE });
    for (const value of ['', `store_id=${STORE}&store_id=${STORE}`, `store_id=${STORE}&actor_id=${CASE}`]) {
      expect(completionReviewQuery(new URLSearchParams(value))).toBeNull();
    }
  });
});
