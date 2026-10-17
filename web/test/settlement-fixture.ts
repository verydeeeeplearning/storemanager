import type { SettlementReport } from '../lib/settlement';

export const SETTLEMENT_STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
export const SETTLEMENT_FIXTURE: SettlementReport = {
  store_id: SETTLEMENT_STORE, date_from: '2026-09-01', date_to: '2026-09-30',
  effect: 'read_only', evidence_basis: 'owner_entered_statements', warnings: [],
  forbidden_claims: ['cash_reconciled', 'operating_profit', 'settlement_complete'],
  totals: [{ currency: 'KRW', expected_net_minor: 9250, deposited_minor: 5000, difference_minor: 4250 }],
  unlinked_deposits: [],
  lines: [{ expectation_id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', source_label: '합성 카드사',
    source_ref: 'statement-1', currency: 'KRW', period_start_at: '2026-09-01T00:00:00+09:00',
    period_end_at: '2026-09-02T00:00:00+09:00', first_business_date: '2026-09-01', last_business_date: '2026-09-01',
    gross_minor: 10000, cancel_minor: 0, fee_minor: 750, expected_net_minor: 9250,
    expected_deposit_on: '2026-09-03', business_day_cutoff_hour: 0, deposited_minor: 5000,
    difference_minor: 4250, status: 'partially_deposited', warnings: [], confirmed_claims: ['deposit_confirmed'],
    deposits: [{ id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc', source_label: '합성 은행', source_ref: 'deposit-1',
      amount_minor: 5000, currency: 'KRW', deposited_at: '2026-09-03T09:00:00+09:00', deposited_on: '2026-09-03', counted: true }],
  }],
};
