// Synthetic typed transport data for unit tests only; never imported by product modules.
import type { DistributionAck, DistributionDetail, DistributionHeader, DistributionInboxPage, DistributionPage } from './operation-distributions';
export const ID = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
export const STORE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
export const header: DistributionHeader = { distributionId: ID, templateId: ID, templateVersion: 1,
  contentSha256: 'a'.repeat(64), operationKind: 'open', applicationScope: 'all_tenant_stores', declarationStoreId: null,
  effectiveFrom: '2026-10-01T00:00:00Z', distributedAt: '2026-09-10T03:00:00Z', distributedBy: 'hq', effectivity: 'scheduled', acknowledgementScope: 'distribution_receipt' };
export const ack: DistributionAck = { receiptId: ID, distributionId: ID, storeId: STORE, actorId: 'staff-one', actorRole: 'staff', membershipId: ID, membershipStoreId: STORE, confirmedAt: '2026-09-10T03:30:00Z', contentSha256: header.contentSha256, scope: 'distribution_receipt' };
export const detail: DistributionDetail = { distribution: header, observedAt: '2026-09-10T03:01:00Z',
  targets: [{ storeId: STORE, receiptState: 'unconfirmed', firstConfirmation: null, myConfirmation: null, confirmationCount: 0, legacyReachedAt: null, canAcknowledge: true }],
  declaration: { declarationRef: `brand:${ID}:v1`, contentSha256: header.contentSha256, operationKind: 'open', timezone: 'Asia/Seoul', calendarRule: '0 9 * * *',
    items: [{ itemId: 'opening', label: '문 열기 전 확인', requiredRole: 'staff', dueOffsetMinutes: 0, severityOnMiss: 'warning',
      evidenceRule: { allowedKinds: ['check'], minimumCount: 1, acknowledgmentRequired: false }, privacyClass: 'internal', dependsOn: [], standardText: '출입문과 작업 공간을 확인합니다.', provisional: false, defaultSource: null }],
    recurrence: null, recurrenceExpr: null, triggerKind: 'schedule', anchor: 'forward', leadDays: [], gates: [] } };
export const inbox: DistributionInboxPage = { storeId: STORE, items: [{ distribution: header, receipt: detail.targets[0] }], nextCursor: null, observedAt: detail.observedAt };
export const overview: DistributionPage = { items: [{ ...header, recipientStoreCount: 2, confirmedStoreCount: 1, unconfirmedStoreCount: 1, legacyUnattributedCount: 0 }], nextCursor: null, observedAt: detail.observedAt };
