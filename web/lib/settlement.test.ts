import { expect, it } from 'vitest';
import { amountMinor, formatSettlementMoney, parseSettlementReport, settlementCommand, settlementCorrectionCommand, settlementSettingsCommand } from './settlement';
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

it('binds corrections to one store and rejects caller authority fields', () => {
  const command = { store_id: SETTLEMENT_FIXTURE.store_id,
    entry_id: SETTLEMENT_FIXTURE.lines[0].expectation_id, reason: '철회 사유', replacement: null };
  expect(settlementCorrectionCommand(command)).toEqual(command);
  expect(settlementCorrectionCommand({ store_id: command.store_id, entry_id: command.entry_id, reason: command.reason })).toBeNull();
  for (const extra of [{ tenant_id: command.store_id }, { created_by: 'forged' }, { reason: '  ' }, { entry_id: 'bad' }]) {
    expect(settlementCorrectionCommand({ ...command, ...extra })).toBeNull();
  }
  expect(settlementCorrectionCommand({ ...command, replacement: { entry_kind: 'deposit', store_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd',
    source_label: '은행', source_ref: 'ref', currency: 'KRW', amount_minor: 1, deposited_at: '2026-09-03T09:00:00+09:00' } })).toBeNull();
  expect(parseSettlementReport({ ...SETTLEMENT_FIXTURE, corrections: [{ is_void: 'yes' }] })).toBeNull();
});

it('rejects a malformed correction kind without coercing response objects', () => {
  expect(parseSettlementReport({ ...SETTLEMENT_FIXTURE, corrections: [{
    entry_id: SETTLEMENT_FIXTURE.lines[0].expectation_id,
    replaces_entry_id: SETTLEMENT_FIXTURE.lines[0].expectation_id,
    is_void: false, entry_kind: { toString: null },
  }] })).toBeNull();
});
