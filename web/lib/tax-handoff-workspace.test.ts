import { describe, expect, it } from 'vitest';
import * as rules from './tax-handoff';
import { TAX_PACKET, TAX_STORE, taxWorkspace, savedTaxPacket, taxApproval, taxOwnerReport, taxEvidenceChange } from '@/test/tax-packet-fixture';

type Parser = (value: unknown, scope: { storeId: string; start: string; end: string }) => unknown | null;
const scope = { storeId: TAX_STORE, start: '2026-09-01', end: '2026-09-30' };
function parse(value: unknown, target = scope) {
  const fn = (rules as unknown as { parseTaxWorkspace?: Parser }).parseTaxWorkspace;
  expect(fn).toBeTypeOf('function');
  return fn!(value, target);
}
describe('세무 자료 기록의 읽기 경계', () => {
  it('증빙 변경 판과 이전 준비본 제한을 보존한다', () => {
    const state = taxWorkspace();
    Object.assign(state, { evidence_revision: 'e'.repeat(64) });
    Object.assign(state.links[0], { latest_change: taxEvidenceChange() });
    Object.assign(state.packets[0], { restriction: 'evidence_changed', evidence_revision: 'f'.repeat(64) });
    expect(parse(state)).toEqual(state);
  });
  it.each([
    { store_id: '99999999-9999-4999-8999-999999999999' },
    { link_ref: TAX_PACKET }, { version: true }, { version: 0 },
    { active: 'false' }, { reason: '' }, { changed_by: '' }, { changed_at: '2026-10-18T02:00' },
  ])('변경 이력의 범위나 값이 잘못되면 거절한다: %j', (values) => {
    const state = taxWorkspace({ packets: [] });
    Object.assign(state.links[0], { latest_change: { ...taxEvidenceChange(), ...values } });
    expect(parse(state)).toBeNull();
  });
  it('다른 증빙 판의 준비본을 사용 가능하다고 읽지 않는다', () => {
    const state = taxWorkspace();
    Object.assign(state, { evidence_revision: 'e'.repeat(64) });
    Object.assign(state.packets[0], { evidence_revision: 'f'.repeat(64) });
    expect(parse(state)).toBeNull();
  });
  it('기간별 설정과 승인·점주 기록을 같은 준비본에 결속해 읽는다', () => {
    const body = taxWorkspace({ packets: [savedTaxPacket({ latest_approval: taxApproval(), latest_owner_report: taxOwnerReport() })] });
    expect(parse(body)).toEqual(body);
  });
  it('선택한 매장·기간과 다른 응답이나 하위 기록을 노출하지 않는다', () => {
    const foreign = '99999999-9999-4999-8999-999999999999';
    expect(parse(taxWorkspace({ store_id: foreign }))).toBeNull();
    expect(parse(taxWorkspace(), { ...scope, end: '2026-09-29' })).toBeNull();
    for (const key of ['recipients', 'links', 'packets', 'documents'] as const) {
      const body = taxWorkspace();
      Object.assign(body[key][0], { store_id: foreign });
      expect(parse(body), key).toBeNull();
    }
  });
  it('다른 준비본의 승인이나 보고를 붙일 수 없다', () => {
    expect(parse(taxWorkspace({ packets: [savedTaxPacket({ latest_approval: { ...taxApproval(), packet_fingerprint: 'f'.repeat(64) } })] }))).toBeNull();
    expect(parse(taxWorkspace({ packets: [savedTaxPacket({ latest_owner_report: { ...taxOwnerReport(), packet_ref: TAX_STORE } })] }))).toBeNull();
    expect(TAX_PACKET).not.toBe(TAX_STORE);
  });
  it('점주 보고를 수신 확인·전문가 검토·공급자 영수증으로 읽지 않는다', () => {
    for (const key of ['provider_receipt', 'recipient_acknowledged', 'professional_review_done']) {
      const report = { ...taxOwnerReport(), [key]: true };
      expect(parse({ ...taxWorkspace(), packets: [{ ...savedTaxPacket(), latest_owner_report: report }] }), key).toBeNull();
    }
  });
  it('깨진 값·누락된 기록·확인되지 않은 ready 상태를 거절한다', () => {
    for (const body of [null, {}, { ...taxWorkspace(), recipients: [null] },
      { ...taxWorkspace(), packets: [{}] },
      taxWorkspace({ packets: [savedTaxPacket({ stored_at: null })] }),
      taxWorkspace({ packets: [savedTaxPacket({ byte_size: -1 })] })]) {
      expect(() => parse(body)).not.toThrow();
      expect(parse(body)).toBeNull();
    }
  });
});
