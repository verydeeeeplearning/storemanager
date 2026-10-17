import { expect, it } from 'vitest';
import { amountMinor, formatSettlementMoney, parseSettlementReport, settlementCommand, settlementSettingsCommand } from './settlement';
import { SETTLEMENT_FIXTURE } from '@/test/settlement-fixture';

it('converts decimal money without floating point rounding and rejects excess precision', () => {
  expect(amountMinor('0.29', 'USD')).toBe(29);
  expect(amountMinor('10000', 'KRW')).toBe(10000);
  expect(amountMinor('1.001', 'USD')).toBeNull();
  expect(amountMinor('-1', 'KRW')).toBeNull();
  expect(formatSettlementMoney(29, 'USD')).toContain('0.29');
});
it('rejects unknown caller fields and invalid cutoff changes', () => {
  const body = { store_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', business_day_cutoff_hour: 5, expected_cutoff_hour: 0 };
  expect(settlementSettingsCommand(body)).toEqual(body);
  expect(settlementSettingsCommand({ ...body, tenant_id: 'forged' })).toBeNull();
  expect(settlementSettingsCommand({ ...body, business_day_cutoff_hour: true })).toBeNull();
  expect(settlementCommand({ entry_kind: 'deposit', ...body, amount_minor: 5 })).toBeNull();
});
it('never presents a malformed or provider-backed response as an owner-entered report', () => {
  expect(parseSettlementReport(SETTLEMENT_FIXTURE)).toEqual(SETTLEMENT_FIXTURE);
  expect(parseSettlementReport({ ...SETTLEMENT_FIXTURE, lines: [{ ...SETTLEMENT_FIXTURE.lines[0], status: { toString: null } }] })).toBeNull();
  expect(parseSettlementReport({ effect: 'act', lines: [] })).toBeNull();
  expect(parseSettlementReport({ evidence_basis: 'bank_confirmed', lines: [] })).toBeNull();
});
