import { afterEach, describe, expect, it, vi } from 'vitest';
import { acknowledgeCommand, deliveryLabel, distributionFailure, distributionRequest, isDistributionId, parseDistributionAck, parseDistributionDetail, parseDistributionHeader, parseDistributionInbox, parseDistributionPage, parseDistributionStores, receiptLabel } from './operation-distributions';
import { ack, detail, header, inbox, overview, STORE } from './operation-distributions.test-data';
afterEach(() => vi.unstubAllGlobals());

describe('HQ-02 typed receipt semantics', () => {
  it('accepts current typed DTOs with explicit nullable fields', () => {
    expect(parseDistributionHeader(header)).toEqual(header);
    expect(parseDistributionPage(overview)).toEqual(overview);
    expect(parseDistributionInbox(inbox)).toEqual(inbox);
    expect(parseDistributionDetail(detail)).toEqual(detail);
    expect(parseDistributionAck(ack)).toEqual(ack);
  });
  it('normalizes omitted OpenAPI-optional nullable fields to null without weakening bindings', () => {
    const headerWithoutStore: Record<string, unknown> = { ...header };
    delete headerWithoutStore.declarationStoreId;
    expect(parseDistributionHeader(headerWithoutStore)).toEqual(header);
    const ackWithoutMembershipStore: Record<string, unknown> = { ...ack };
    delete ackWithoutMembershipStore.membershipStoreId;
    expect(parseDistributionAck(ackWithoutMembershipStore)).toEqual({ ...ack, membershipStoreId: null });
    const pageWithoutCursor: Record<string, unknown> = { ...overview };
    delete pageWithoutCursor.nextCursor;
    expect(parseDistributionPage(pageWithoutCursor)).toEqual(overview);
    const inboxWithoutCursor: Record<string, unknown> = { ...inbox };
    delete inboxWithoutCursor.nextCursor;
    expect(parseDistributionInbox(inboxWithoutCursor)).toEqual(inbox);

    const itemWithNullOptionals = { ...detail.declaration.items[0], standardText: null, defaultSource: null };
    const itemWithoutOptionals: Record<string, unknown> = { ...itemWithNullOptionals };
    delete itemWithoutOptionals.standardText; delete itemWithoutOptionals.defaultSource;
    const declarationWithoutOptionals: Record<string, unknown> = {
      ...detail.declaration, items: [itemWithoutOptionals], recurrence: null, recurrenceExpr: null,
    };
    delete declarationWithoutOptionals.recurrence; delete declarationWithoutOptionals.recurrenceExpr;
    expect(parseDistributionDetail({ ...detail, distribution: headerWithoutStore, declaration: declarationWithoutOptionals })).toEqual({
      ...detail, declaration: { ...detail.declaration, items: [itemWithNullOptionals], recurrence: null, recurrenceExpr: null },
    });
  });
  it('accepts existing PostgreSQL UUID values without inventing an RFC variant constraint', () => {
    const existing = 'aaaaaaaa-1111-1111-1111-111111111111';
    expect(isDistributionId(existing)).toBe(true);
    expect(isDistributionId('------------------------------------')).toBe(false);
    expect(acknowledgeCommand({ storeId: existing, expectedContentSha256: header.contentSha256 })?.storeId).toBe(existing);
    expect(parseDistributionStores({ items: [{ id: existing, name: '기존 매장' }], default_store_id: existing })).toEqual({ items: [{ id: existing, name: '기존 매장' }], preferred: existing });
    expect(parseDistributionStores({ items: [{ id: '------------------------------------', name: '오류' }] })).toBeNull();
  });
  it.each(['------------------------------------', 'gggggggg-1111-1111-1111-111111111111', 'aaaaaaaa111111111111111111111111', 'aaaaaaaa-1111-1111-1111-11111111111', '../acknowledgements'])('rejects malformed identity %s', (value) => {
    expect(isDistributionId(value)).toBe(false);
    expect(acknowledgeCommand({ storeId: value, expectedContentSha256: header.contentSha256 })).toBeNull();
  });
  it('normalizes UUID case across request, response, store choices and duplicate detection without changing text actors', () => {
    expect(acknowledgeCommand({ storeId: STORE.toUpperCase(), expectedContentSha256: header.contentSha256 })?.storeId).toBe(STORE);
    const upperReceipt = { ...ack, receiptId: ack.receiptId.toUpperCase(), distributionId: ack.distributionId.toUpperCase(), storeId: STORE.toUpperCase(), membershipId: ack.membershipId.toUpperCase(), membershipStoreId: STORE.toUpperCase(), actorId: 'CaseSensitiveActor' };
    expect(parseDistributionAck(upperReceipt)).toEqual({ ...ack, actorId: 'CaseSensitiveActor' });
    expect(parseDistributionInbox({ ...inbox, storeId: STORE.toUpperCase(), items: [{ distribution: { ...header, distributionId: header.distributionId.toUpperCase() }, receipt: { ...detail.targets[0], storeId: STORE.toUpperCase() } }] })).toEqual(inbox);
    expect(parseDistributionStores({ items: [{ id: STORE.toUpperCase(), name: '매장' }], default_store_id: STORE })).toEqual({ items: [{ id: STORE, name: '매장' }], preferred: STORE });
    expect(parseDistributionPage({ ...overview, items: [overview.items[0], { ...overview.items[0], distributionId: header.distributionId.toUpperCase() }] })).toBeNull();
  });
  it('does not invent zero counts or permit contradictory counts and scopes', () => {
    const { unconfirmedStoreCount: ignored, ...missing } = overview.items[0]; void ignored;
    for (const item of [missing, { ...overview.items[0], confirmedStoreCount: 9 }, { ...overview.items[0], legacyUnattributedCount: 2 }]) {
      expect(parseDistributionPage({ ...overview, items: [item] })).toBeNull();
    }
    expect(parseDistributionHeader({ ...header, applicationScope: 'store' })).toBeNull();
    expect(parseDistributionPage({ ...overview, items: [overview.items[0], overview.items[0]] })).toBeNull();
  });
  it('requires pinned body and actor-attributed receipts to belong to the same distribution/store/hash', () => {
    expect(parseDistributionDetail({ ...detail, declaration: { ...detail.declaration, contentSha256: 'b'.repeat(64) } })).toBeNull();
    for (const invalid of [{ ...ack, storeId: header.templateId }, { ...ack, contentSha256: 'b'.repeat(64) }, { ...ack, actorId: '' }]) {
      expect(parseDistributionDetail({ ...detail, targets: [{ ...detail.targets[0], firstConfirmation: invalid, receiptState: 'confirmed', confirmationCount: 1 }] })).toBeNull();
    }
    expect(parseDistributionInbox({ ...inbox, storeId: header.templateId })).toBeNull();
    expect(parseDistributionAck({ ...ack, scope: 'standard_confirmation' })).toBeNull();
  });
  it('preserves historical role/store snapshots on exact receipt replay', () => {
    expect(parseDistributionAck({ ...ack, actorRole: 'hq_admin', membershipStoreId: null })).toMatchObject({ actorRole: 'hq_admin', membershipStoreId: null });
  });
  it('keeps legacy reach metadata unknown instead of claiming a current actor or completed work', () => {
    const target = { ...detail.targets[0], receiptState: 'legacy_unattributed' as const, legacyReachedAt: header.distributedAt };
    expect(parseDistributionDetail({ ...detail, targets: [target] })?.targets[0]).toEqual(target);
    expect(receiptLabel(target)).toContain('확인자 미상');
    expect(deliveryLabel({ ...overview.items[0], confirmedStoreCount: 0, unconfirmedStoreCount: 2, legacyUnattributedCount: 2 })).toBe('모든 대상 매장 수신 미확인');
    expect(parseDistributionDetail({ ...detail, targets: [{ ...target, legacyReachedAt: null }] })).toBeNull();
  });
  it('constructs only the expected acknowledgement body and refuses caller authority', () => {
    const command = { storeId: STORE, expectedContentSha256: header.contentSha256 };
    expect(acknowledgeCommand(command)).toEqual(command);
    expect(acknowledgeCommand({ ...command, actorId: ack.actorId })).toBeNull();
    expect(acknowledgeCommand({ ...command, confirmedAt: ack.confirmedAt })).toBeNull();
    expect(acknowledgeCommand({ ...command, scope: 'standard_confirmation' })).toBeNull();
  });
  it('distinguishes conflict, permission denial, unavailable wiring and malformed success', async () => {
    expect(distributionFailure(409).retryable).toBe(false);
    expect(distributionFailure(403).retryable).toBe(false);
    expect(distributionFailure(503, { detail: 'declaration_inbox_not_configured' }).message).toContain('연결이 아직 준비');
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{"items":[]}')));
    expect((await distributionRequest('', parseDistributionPage)).ok).toBe(false);
  });
});
