'use client';

import { useState, type FormEvent } from 'react';
import { seoulDate } from '@/lib/business-date';
import { displayTime } from '@/lib/display-date';
import { amountMinor, settlementCommand, type SettlementEntryInput } from '@/lib/settlement';
import styles from './TaxHandoffWorkspace.module.css';

export function SettlementCorrectionForm({ entryId, initial, busy, onSubmit }: {
  entryId: string; initial: SettlementEntryInput; busy: boolean;
  onSubmit: (entryId: string, reason: string, replacement: unknown) => Promise<string | undefined>;
}) {
  const [mode, setMode] = useState('replace');
  const [opened, setOpened] = useState(false);
  const [error, setError] = useState('');
  const scale = ['KRW', 'JPY'].includes(initial.currency) ? 1 : 100;
  const local = (value: string) => `${seoulDate(new Date(value))}T${displayTime(value)}`;
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setError('');
    const fields = new FormData(event.currentTarget);
    const moment = (name: string, original: string) => fields.get(name) === local(original)
      ? original : `${fields.get(name)}:00+09:00`;
    let replacement = null;
    if (mode === 'replace') {
      const number = (name: string) => amountMinor(String(fields.get(name)), initial.currency);
      if (initial.entry_kind === 'deposit') {
        replacement = settlementCommand({ ...initial, amount_minor: number('amount'),
          deposited_at: moment('deposited_at', initial.deposited_at),
          settles_label: fields.get('settles_label') || null, settles_ref: fields.get('settles_ref') || null });
      } else {
        const gross = number('gross'), cancel = number('cancel'), fee = number('fee');
        replacement = settlementCommand({ ...initial, gross_minor: gross, cancel_minor: cancel, fee_minor: fee,
          expected_net_minor: gross !== null && cancel !== null && fee !== null ? gross - cancel - fee : null,
          period_start_at: moment('period_start_at', initial.period_start_at),
          period_end_at: moment('period_end_at', initial.period_end_at),
          expected_deposit_on: fields.get('expected_deposit_on') || null });
      }
      if (!replacement) { setError('금액·기간·정산서 연결을 확인해 주세요.'); return; }
    }
    const message = await onSubmit(entryId, String(fields.get('reason')).trim(), replacement);
    if (message) setError(message);
  }
  return <details onToggle={(event) => { if (event.currentTarget.open) setOpened(true); }}><summary>기록 정정·철회</summary>
    {opened && <form onSubmit={submit}><fieldset className={styles.wrap} disabled={busy}>
      <legend>{initial.source_label} · {initial.source_ref} 정정·철회</legend>
      <p>원본을 보존하고 새 기록을 남깁니다. 원천 참조와 통화({initial.currency})는 유지합니다. 철회하면 대사 합계에서 제외합니다.</p>
      <div className={styles.fields}>
        <label className={styles.field}>처리 방식<select value={mode} onChange={(event) => setMode(event.target.value)}>
          <option value="replace">정정</option><option value="void">철회</option>
        </select></label>
        <label className={styles.field}>정정·철회 사유<input name="reason" required maxLength={1000} /></label>
        {mode === 'replace' && (initial.entry_kind === 'deposit' ? <>
          <label className={styles.field}>정정 입금액<input name="amount" inputMode="decimal" required defaultValue={initial.amount_minor / scale} /></label>
          <label className={styles.field}>정정 입금 시각(서울)<input name="deposited_at" type="datetime-local" required defaultValue={local(initial.deposited_at)} /></label>
          <label className={styles.field}>연결할 정산서 원천<input name="settles_label" maxLength={64} defaultValue={initial.settles_label ?? ''} /></label>
          <label className={styles.field}>연결할 정산서 참조<input name="settles_ref" maxLength={200} defaultValue={initial.settles_ref ?? ''} /></label>
        </> : <>
          <label className={styles.field}>정정 총액<input name="gross" inputMode="decimal" required defaultValue={initial.gross_minor / scale} /></label>
          <label className={styles.field}>정정 취소 금액<input name="cancel" inputMode="decimal" required defaultValue={initial.cancel_minor / scale} /></label>
          <label className={styles.field}>정정 수수료<input name="fee" inputMode="decimal" required defaultValue={initial.fee_minor / scale} /></label>
          <label className={styles.field}>정정 기간 시작(서울)<input name="period_start_at" type="datetime-local" required defaultValue={local(initial.period_start_at)} /></label>
          <label className={styles.field}>정정 기간 끝(서울)<input name="period_end_at" type="datetime-local" required defaultValue={local(initial.period_end_at)} /></label>
          <label className={styles.field}>정정 예정 입금일<input name="expected_deposit_on" type="date" defaultValue={initial.expected_deposit_on ?? ''} /></label>
        </>)}
      </div>{error && <p role="alert">{error}</p>}
      <button className="button secondary" type="submit">{mode === 'void' ? '기록 철회' : '정정 기록'}</button>
    </fieldset></form>}
  </details>;
}
