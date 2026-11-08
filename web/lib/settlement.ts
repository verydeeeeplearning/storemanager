import type { components } from './api/generated';
import { boundedText, isUuid } from './bff-input';

export type SettlementReport = components['schemas']['SettlementReconciliationDTO'];
export type SettlementSettings = components['schemas']['SettlementSettingsDTO'];
export type SettlementEntryInput = components['schemas']['ExpectedSettlementBody'] | components['schemas']['DepositBody'];
export const SETTLEMENT_CURRENCIES = ['KRW', 'USD', 'JPY', 'EUR', 'CNY'] as const;
export const SETTLEMENT_STATUS = {
  awaiting_deposit: '입금 확인 대기', partially_deposited: '일부 입금', matched: '입금액 일치',
  overdeposited: '예정액보다 많은 입금', currency_mismatch: '통화 확인 필요', nothing_due: '입금 예정액 없음',
} as const;
export const SETTLEMENT_WARNINGS = {
  period_misaligned: '정산 기간과 영업일 경계가 다릅니다.', deposit_overdue: '예정 입금일이 지났습니다.',
  deposit_before_period_end: '기간이 끝나기 전에 입금된 내역이 있습니다.',
  mixed_business_day_rules: '서로 다른 영업일 마감 시각을 사용한 기록이 있습니다.',
} as const;

type Value = Record<string, unknown>;
const record = (v: unknown): Value | null => v !== null && typeof v === 'object' && !Array.isArray(v) ? v as Value : null;
const only = (v: Value, fields: string[]) => Object.keys(v).every((key) => fields.includes(key));
const integer = (v: unknown): v is number => typeof v === 'number' && Number.isSafeInteger(v);
const amount = (v: unknown): v is number => integer(v) && v >= 0 && v <= 10 ** 13;
const currency = (v: unknown): v is string => typeof v === 'string' && (SETTLEMENT_CURRENCIES as readonly string[]).includes(v);
const hour = (v: unknown): v is number => integer(v) && v >= 0 && v <= 11;
const instant = (v: unknown): v is string => typeof v === 'string' && /(?:Z|[+-]\d\d:\d\d)$/.test(v) && Number.isFinite(Date.parse(v));
export const settlementDate = (v: unknown): v is string => typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v) && Number.isFinite(Date.parse(`${v}T00:00:00Z`)) && new Date(`${v}T00:00:00Z`).toISOString().slice(0, 10) === v;
const strings = (v: unknown, allowed: readonly string[]) => Array.isArray(v) && v.every((s) => typeof s === 'string' && allowed.includes(s));

export function amountMinor(text: string, code: string): number | null {
  if (!currency(code)) return null;
  const digits = new Intl.NumberFormat('ko-KR', { style: 'currency', currency: code }).resolvedOptions().maximumFractionDigits ?? 0;
  if (!new RegExp(`^\\d+(?:\\.\\d{1,${Math.max(1, digits)}})?$`).test(text) || (digits === 0 && text.includes('.'))) return null;
  const [whole, fraction = ''] = text.split('.');
  const minor = Number(whole + fraction.padEnd(digits, '0'));
  return amount(minor) ? minor : null;
}
export function formatSettlementMoney(minor: number, code: string): string {
  const formatter = new Intl.NumberFormat('ko-KR', { style: 'currency', currency: code });
  return formatter.format(minor / 10 ** (formatter.resolvedOptions().maximumFractionDigits ?? 0));
}
export function settlementSettingsCommand(value: unknown) {
  const v = record(value);
  return v && only(v, ['store_id', 'business_day_cutoff_hour', 'expected_cutoff_hour']) && isUuid(v.store_id)
    && hour(v.business_day_cutoff_hour) && hour(v.expected_cutoff_hour) ? v : null;
}
export function settlementCommand(value: unknown) {
  const v = record(value);
  if (!v || !isUuid(v.store_id) || !boundedText(v.source_label, 64) || !boundedText(v.source_ref, 200) || !currency(v.currency)) return null;
  const shared = ['entry_kind', 'store_id', 'source_label', 'source_ref', 'currency'];
  if (v.entry_kind === 'expected_settlement') {
    if (!only(v, [...shared, 'gross_minor', 'cancel_minor', 'fee_minor', 'expected_net_minor', 'period_start_at', 'period_end_at', 'business_day_cutoff_hour', 'expected_deposit_on'])
      || !amount(v.gross_minor) || !amount(v.cancel_minor) || !amount(v.fee_minor) || !amount(v.expected_net_minor)
      || v.gross_minor - v.cancel_minor - v.fee_minor !== v.expected_net_minor
      || !instant(v.period_start_at) || !instant(v.period_end_at) || Date.parse(v.period_start_at) >= Date.parse(v.period_end_at)
      || !hour(v.business_day_cutoff_hour) || (v.expected_deposit_on != null && !settlementDate(v.expected_deposit_on))) return null;
  } else if (v.entry_kind === 'deposit') {
    if (!only(v, [...shared, 'amount_minor', 'deposited_at', 'settles_label', 'settles_ref'])
      || !amount(v.amount_minor) || v.amount_minor === 0 || !instant(v.deposited_at)
      || ((v.settles_label == null) !== (v.settles_ref == null))
      || (v.settles_label != null && (!boundedText(v.settles_label, 64) || !boundedText(v.settles_ref, 200)))) return null;
  } else return null;
  return v;
}
export function parseSettlementSettings(value: unknown): SettlementSettings | null {
  const v = record(value);
  return v && isUuid(v.store_id) && hour(v.business_day_cutoff_hour) ? v as SettlementSettings : null;
}
export function settlementCorrectionCommand(value: unknown) {
  const v = record(value);
  const reason = boundedText(v?.reason, 1000);
  if (!v || !only(v, ['store_id', 'entry_id', 'reason', 'replacement']) || !isUuid(v.store_id)
    || !Object.hasOwn(v, 'replacement') || !isUuid(v.entry_id) || !reason) return null;
  const replacement = v.replacement == null ? null : settlementCommand(v.replacement);
  if (v.replacement != null && (!replacement || replacement.store_id !== v.store_id)) return null;
  return { store_id: v.store_id, entry_id: v.entry_id, reason, replacement };
}
export function parseSettlementReport(value: unknown): SettlementReport | null {
  const v = record(value);
  if (!v || !isUuid(v.store_id) || !settlementDate(v.date_from) || !settlementDate(v.date_to)
    || v.effect !== 'read_only' || v.evidence_basis !== 'owner_entered_statements'
    || !strings(v.forbidden_claims, ['cash_reconciled', 'operating_profit', 'settlement_complete'])
    || !strings(v.warnings, Object.keys(SETTLEMENT_WARNINGS)) || !Array.isArray(v.lines)
    || !Array.isArray(v.totals) || !Array.isArray(v.unlinked_deposits)) return null;
  for (const raw of v.lines) {
    const line = record(raw);
    if (!line || !isUuid(line.expectation_id) || !boundedText(line.source_label, 64) || !boundedText(line.source_ref, 200)
      || !currency(line.currency) || !instant(line.period_start_at) || !instant(line.period_end_at)
      || !settlementDate(line.first_business_date) || !settlementDate(line.last_business_date)
      || !amount(line.gross_minor) || !amount(line.cancel_minor) || !amount(line.fee_minor)
      || !amount(line.expected_net_minor) || !integer(line.deposited_minor) || line.deposited_minor < 0
      || !integer(line.difference_minor) || !hour(line.business_day_cutoff_hour)
      || (line.expected_deposit_on !== null && !settlementDate(line.expected_deposit_on))
      || typeof line.status !== 'string' || !Object.hasOwn(SETTLEMENT_STATUS, line.status)
      || !strings(line.warnings, Object.keys(SETTLEMENT_WARNINGS)) || !strings(line.confirmed_claims, ['deposit_confirmed'])
      || !Array.isArray(line.deposits)) return null;
    for (const rawDeposit of line.deposits) {
      const d = record(rawDeposit);
      if (!d || !isUuid(d.id) || !boundedText(d.source_label, 64) || !boundedText(d.source_ref, 200)
        || !amount(d.amount_minor) || !currency(d.currency) || !instant(d.deposited_at)
        || !settlementDate(d.deposited_on) || typeof d.counted !== 'boolean') return null;
    }
  }
  for (const raw of v.totals) {
    const t = record(raw);
    if (!t || !currency(t.currency) || !integer(t.expected_net_minor) || !integer(t.deposited_minor) || !integer(t.difference_minor)) return null;
  }
  for (const raw of v.unlinked_deposits) {
    const d = record(raw);
    if (!d || !isUuid(d.id) || !amount(d.amount_minor) || !currency(d.currency) || !settlementDate(d.deposited_on)
      || !instant(d.deposited_at) || ((d.settles_label == null) !== (d.settles_ref == null))
      || (d.settles_label != null && (!boundedText(d.settles_label, 64) || !boundedText(d.settles_ref, 200)))
      || !boundedText(d.source_label, 64) || !boundedText(d.source_ref, 200)
      || typeof d.reason !== 'string' || !['no_settlement_reference', 'settlement_not_found'].includes(d.reason)) return null;
  }
  if (v.corrections !== undefined) {
    if (!Array.isArray(v.corrections)) return null;
    for (const raw of v.corrections) {
      const c = record(raw);
      if (!c || !isUuid(c.entry_id) || !isUuid(c.replaces_entry_id) || typeof c.is_void !== 'boolean'
        || typeof c.entry_kind !== 'string' || !['expected_settlement', 'deposit'].includes(c.entry_kind)
        || !boundedText(c.reason, 1000) || !boundedText(c.created_by, 200) || !instant(c.created_at)
        || !boundedText(c.source_label, 64) || !boundedText(c.source_ref, 200)
        || !currency(c.currency) || !amount(c.amount_minor) || !amount(c.previous_amount_minor)) return null;
    }
  }
  return v as SettlementReport;
}
