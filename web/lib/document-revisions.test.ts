import { describe, expect, it } from 'vitest';
import { revisionCommand, sourceCommand, decisionCommand, parseDocumentReview } from './document-revisions';

const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const next = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const digest = 'a'.repeat(64);
describe('document revision boundaries', () => {
  it('rejects caller identity and ambiguous page mappings', () => {
    const body = { revisionId: id, oldTrackId: id, newTrackId: next,
      oldDigest: digest, newDigest: digest, pageMapping: [[0, 0]] };
    expect(revisionCommand(body)).toEqual(body);
    expect(revisionCommand({ ...body, tenantId: id })).toBeNull();
    expect(revisionCommand({ ...body, pageMapping: [[0, 0], [0, 1]] })).toBeNull();
    expect(revisionCommand({ ...body, pageMapping: [[true, 0]] })).toBeNull();
  });
  it('requires an exact verified source and an explicit replacement publication', () => {
    const source = { templateId: id, templateVersion: 1, itemId: 'check', trackId: next,
      pageIndex: 0, manifestDigest: digest };
    expect(sourceCommand(source)).toEqual(source);
    expect(sourceCommand({ ...source, maturity: 'M3' })).toBeNull();
    expect(decisionCommand({ decisionId: id, decision: 'replace', reason: '개정' })).toBeNull();
    expect(decisionCommand({ decisionId: id, decision: 'keep', reason: '유지', publicationDraftId: null }))
      .toEqual({ decisionId: id, decision: 'keep', reason: '유지', publicationDraftId: null });
  });
  it('does not render malformed or conflicting decision evidence as accepted', () => {
    expect(parseDocumentReview({ reviewId: id, state: 'accepted', decision: null })).toBeNull();
  });
});
