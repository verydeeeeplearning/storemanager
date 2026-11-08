import type { components } from '../lib/api/generated';
export const TAX_STORE = 'aaaaaaaa-1111-4111-8111-111111111111';
export const TAX_RECIPIENT = 'bbbbbbbb-2222-4222-8222-222222222222';
export const TAX_POLICY = 'cccccccc-3333-4333-8333-333333333333';
export const TAX_PACKET = 'dddddddd-4444-4444-8444-444444444444';
export const TAX_DOCUMENT = 'eeeeeeee-5555-4555-8555-555555555555';
export const TAX_APPROVAL = '11111111-6666-4666-8666-666666666666';
export const TAX_REPORT = '22222222-7777-4777-8777-777777777777';
type Schema = components['schemas'];
export function taxOriginal(change: Partial<Schema['TaxOriginalDTO']> = {}): Schema['TaxOriginalDTO'] {
  return { original_ref: TAX_DOCUMENT, store_id: TAX_STORE, filename: '9월 매출 증빙.txt',
    content_type: 'text/plain', original_sha256: 'c'.repeat(64), byte_size: 5,
    manifest_sha256: 'd'.repeat(64), created_at: '2026-10-17T00:00:00Z',
    stored_at: null, storage_state: 'pending', ...change };
}
export function taxUpload(change: Partial<Schema['TaxUploadDTO']> = {}): Schema['TaxUploadDTO'] {
  return { track_id: TAX_DOCUMENT, store_id: TAX_STORE, title: '9월 매출 증빙',
    uploaded_at: '2026-10-17T00:00:00Z', ingest_status: 'pending', ...change };
}
export function taxEvidenceChange(change: Partial<Schema['TaxEvidenceLinkChangeDTO']> = {}): Schema['TaxEvidenceLinkChangeDTO'] {
  return { change_ref: '44444444-9999-4999-8999-999999999999', store_id: TAX_STORE,
    link_ref: '33333333-8888-4888-8888-888888888888', version: 1, active: false,
    reason: '다른 원본을 잘못 연결했습니다', changed_by: 'synthetic-owner',
    changed_at: '2026-10-18T02:00:00Z', ...change };
}
export function savedTaxPacket(change: Partial<Schema['TaxSavedPacketDTO']> = {}): Schema['TaxSavedPacketDTO'] {
  return { store_id: TAX_STORE, packet_ref: TAX_PACKET, recipient_ref: TAX_RECIPIENT, policy_ref: TAX_POLICY,
    period_start: '2026-09-01', period_end: '2026-09-30', fingerprint: 'a'.repeat(64), content_sha256: 'b'.repeat(64),
    byte_size: 2000, prepared_at: '2026-10-18T01:00:00Z', stored_at: '2026-10-18T01:00:01Z', storage_state: 'ready',
    required_kinds: ['sales'], missing_kinds: [], source_gaps: [], restriction: null, latest_approval: null,
    latest_owner_report: null, ...change };
}
export function taxApproval(): Schema['TaxPacketApprovalDTO'] {
  return { approval_ref: TAX_APPROVAL, packet_fingerprint: 'a'.repeat(64), approver_ref: 'synthetic-owner',
    approved_at: '2026-10-18T02:00:00Z', expires_at: '2026-10-19T02:00:00Z' };
}
export function taxOwnerReport(): Schema['TaxPacketOwnerHandoverDTO'] {
  return { report_ref: TAX_REPORT, packet_ref: TAX_PACKET, packet_fingerprint: 'a'.repeat(64),
    approval_ref: TAX_APPROVAL, owner_ref: 'synthetic-owner', handed_over_at: '2026-10-18T02:30:00Z',
    reported_at: '2026-10-18T02:30:01Z', provider_receipt: false, recipient_acknowledged: false,
    professional_review_done: false, external_effect_count: 0 };
}
export function taxWorkspace(change: Partial<Schema['TaxWorkspaceDTO']> = {}): Schema['TaxWorkspaceDTO'] {
  return { store_id: TAX_STORE, period_start: '2026-09-01', period_end: '2026-09-30', observed_at: '2026-10-18T03:00:00Z',
    recipients: [{ store_id: TAX_STORE, recipient_ref: TAX_RECIPIENT, display_name: '세무 담당자',
      created_by: 'synthetic-owner', created_at: '2026-10-18T00:00:00Z', revoked_at: null }],
    policy: { store_id: TAX_STORE, policy_ref: TAX_POLICY, period_start: '2026-09-01', period_end: '2026-09-30',
      required_kinds: ['sales'], approval_valid_for_seconds: 86400, created_by: 'synthetic-owner', created_at: '2026-10-18T00:00:00Z' },
    documents: [{ track_id: TAX_DOCUMENT, store_id: TAX_STORE, document_ref: 'synthetic-document',
      title: '9월 매출 증빙', uploaded_at: '2026-10-17T00:00:00Z', original_sha256: 'c'.repeat(64), manifest_sha256: 'd'.repeat(64) }],
    links: [{ store_id: TAX_STORE, link_ref: '33333333-8888-4888-8888-888888888888', track_id: TAX_DOCUMENT,
      kind_key: 'sales', period_start: '2026-09-01', period_end: '2026-09-30', created_by: 'synthetic-owner', created_at: '2026-10-18T00:00:00Z' }],
    packets: [savedTaxPacket()], uploads: [], originals: [], ...change };
}
