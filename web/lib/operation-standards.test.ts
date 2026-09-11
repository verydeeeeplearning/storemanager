import { describe, expect, it } from 'vitest';
import { parseDraft, parseReview, parsePublication, draftCreateCommand, reviewCommand, publicationCommand, authoringFailure } from './operation-standards';

const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const digest = 'a'.repeat(64);
const body = { operationKind: 'open', timezone: 'Asia/Seoul', calendarRule: null, items: [] };
const draft = { draftId: id, templateId: id, storeId: null, revision: 1, baseVersion: 0, body, bodyDigest: digest, missingFields: ['calendar_rule', 'items'], isEffectiveDeclaration: false };
const review = { reviewId: id, draftId: id, draftRevision: 1, reviewDigest: digest, publicationVersion: 1, contentSha256: digest, effectiveFrom: '2026-09-12T00:00:00Z', applicationScope: 'all_tenant_stores', storeId: null, notificationStoreIds: [id], inFlightPolicy: 'keep', stores: [{ storeId: id, layer: 'brand', overridden: false, declarationRef: `template:${id}@1`, contentSha256: digest }], items: [{ itemId: 'check', maturity: 'M0', canBlock: false }] };
const publication = { draftId: id, reviewId: id, distributionId: id, templateId: id, templateVersion: 1, contentSha256: digest, effectiveFrom: review.effectiveFrom, applicationScope: 'all_tenant_stores', notificationStoreIds: [id], inFlightPolicy: 'keep', stores: review.stores, cancelledSessionIds: [] };

describe('HQ-01 boundary contract', () => {
  it('accepts incomplete saved drafts while rejecting effective-declaration claims', () => {
    expect(parseDraft(draft)).toEqual(draft);
    expect(parseDraft({ ...draft, isEffectiveDeclaration: true })).toBeNull();
    expect(parseDraft({ ...draft, missingFields: 0 })).toBeNull();
  });
  it('requires actual review scope, pinned versions and unpromoted maturity', () => {
    expect(parseReview(review)).toEqual(review);
    expect(parseReview({ ...review, inFlightPolicy: 'switch' })).toBeNull();
    expect(parseReview({ ...review, items: [{ itemId: 'check', maturity: 'M2', canBlock: true }] })).toBeNull();
    expect(parseReview({ ...review, stores: [{ ...review.stores[0], contentSha256: null }] })).toBeNull();
  });
  it('does not accept a publication that claims session cancellation', () => {
    expect(parsePublication(publication)).toEqual(publication);
    expect(parsePublication({ ...publication, cancelledSessionIds: [id] })).toBeNull();
  });
  it('reconstructs only permitted command fields and preserves review binding', () => {
    expect(draftCreateCommand({ draftId: id, storeId: null, expectedBaseVersion: 0, body })).toEqual({ draftId: id, storeId: null, expectedBaseVersion: 0, body });
    expect(draftCreateCommand({ draftId: id, storeId: null, expectedBaseVersion: 0, body, actorId: 'forged' })).toBeNull();
    expect(reviewCommand({ expectedRevision: 1, expectedBodyDigest: digest, effectiveFrom: review.effectiveFrom, notificationStoreIds: [id], inFlightPolicy: 'switch' })).toBeNull();
    expect(publicationCommand({ reviewId: id, expectedDraftRevision: 1, expectedReviewDigest: digest, expectedBaseVersion: 0 })).toEqual({ reviewId: id, expectedDraftRevision: 1, expectedReviewDigest: digest, expectedBaseVersion: 0 });
  });
  it('explains stale review and unconfigured service without inventing success', () => {
    expect(authoringFailure(409, { detail: 'draft_or_review_changed' }).message).toContain('다시 검토');
    const unavailable = authoringFailure(503, { detail: 'headquarters_authoring_not_configured' });
    expect(unavailable.retryable).toBe(false);
    expect(unavailable.message).not.toContain('잠시 후');
  });
});
