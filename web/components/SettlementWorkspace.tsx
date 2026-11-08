'use client';

import { useEffect, useId, useState, type FormEvent } from 'react';
import { seoulDate } from '@/lib/business-date';
import { displayDateTime } from '@/lib/display-date';
import { previousMonthPeriod, periodProblems } from '@/lib/tax-handoff';
import { amountMinor, formatSettlementMoney, parseSettlementReport, parseSettlementSettings,
  settlementCommand, settlementCorrectionCommand, SETTLEMENT_CURRENCIES, SETTLEMENT_STATUS, SETTLEMENT_WARNINGS,
  type SettlementReport, type SettlementSettings } from '@/lib/settlement';
import styles from './TaxHandoffWorkspace.module.css';
import { SettlementCorrectionForm } from './SettlementCorrectionForm';

function failure(status: number, reason?: unknown): string {
  if (status === 403) return '이 매장의 정산 기록을 조회하거나 변경할 권한이 없습니다.';
  if (status === 409) return '같은 참조의 내용이나 마감 설정이 바뀌었습니다. 저장된 내역을 확인한 뒤 다시 시도해 주세요.';
  if (status === 422 && reason === 'read_limit_exceeded') return '자료가 많아 전체 내역을 확인하지 못했습니다. 합계와 정산 완료 여부를 표시하지 않습니다. 조회 기간을 줄여 다시 시도해 주세요.';
  if (status === 422) return '기간·금액·통화를 확인해 주세요. 정산서는 끝난 영업일만 기록할 수 있습니다.';
  if (status === 503) return '정산 기능이 아직 연결되지 않았습니다.';
  return '요청을 처리하지 못했습니다. 입력을 유지한 채 다시 시도해 주세요.';
}
async function request<T>(path: string, parse: (value: unknown) => T | null, body?: unknown, method = 'GET', signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, { method, cache: 'no-store', signal,
    ...(body === undefined ? {} : { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }) });
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw new Error(failure(response.status, problem?.detail?.reason));
  }
  const result = parse(await response.json());
  if (result === null) throw new Error('응답을 확인할 수 없습니다. 입력을 유지한 채 다시 시도해 주세요.');
  return result;
}

export function SettlementWorkspace({ stores, selectedStoreId, today, canWrite }: {
  stores: readonly { id: string; name: string }[]; selectedStoreId: string | null; today: string; canWrite: boolean;
}) {
  const id = useId();
  const initial = previousMonthPeriod(today);
  const [storeId, setStoreId] = useState(stores.find((store) => store.id === selectedStoreId)?.id ?? stores[0]?.id ?? '');
  const [from, setFrom] = useState(initial.start);
  const [to, setTo] = useState(initial.end);
  const [settings, setSettings] = useState<SettlementSettings | null>(null);
  const [cutoff, setCutoff] = useState(0);
  const [report, setReport] = useState<SettlementReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const problems = periodProblems(from, to, today);

  useEffect(() => {
    if (!storeId) return;
    const controller = new AbortController();
    void request(`/api/finance/settlement-settings?${new URLSearchParams({ store_id: storeId })}`, parseSettlementSettings, undefined, 'GET', controller.signal)
      .then((value) => {
        if (controller.signal.aborted) return;
        if (value.store_id !== storeId) throw new Error('다른 매장의 설정을 받았습니다. 다시 불러와 주세요.');
        setSettings(value); setCutoff(value.business_day_cutoff_hour);
      }).catch((e) => { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : '설정을 불러올 수 없습니다.'); });
    return () => controller.abort();
  }, [storeId]);

  async function act(action: () => Promise<void>) {
    setBusy(true); setError(''); setNotice('');
    try { await action(); }
    catch (e) { setError(e instanceof Error ? e.message : '서버에 연결할 수 없습니다.'); }
    finally { setBusy(false); }
  }
  async function loadReport() {
    try {
      const data = await request(`/api/finance/settlement-reconciliation?${new URLSearchParams({ store_id: storeId, date_from: from, date_to: to })}`, parseSettlementReport);
      if (data.store_id !== storeId || data.date_from !== from || data.date_to !== to) throw new Error('선택한 매장·기간과 응답이 다릅니다. 다시 조회해 주세요.');
      setReport(data);
    } catch (e) {
      setReport(null);
      setError(e instanceof Error ? e.message : '서버에 연결할 수 없습니다.');
      throw e;
    }
  }
  async function saveCutoff() {
    if (!settings) return;
    const data = await request('/api/finance/settlement-settings', parseSettlementSettings,
      { store_id: storeId, business_day_cutoff_hour: cutoff, expected_cutoff_hour: settings.business_day_cutoff_hour }, 'PATCH');
    if (data.store_id !== storeId) throw new Error('설정 응답의 매장 범위가 다릅니다.');
    setSettings(data); setCutoff(data.business_day_cutoff_hour); setNotice('마감 시각을 저장했습니다. 과거 정산 내역은 바뀌지 않습니다.');
  }
  function submit(event: FormEvent<HTMLFormElement>, kind: 'expected_settlement' | 'deposit') {
    event.preventDefault();
    if (problems.length || !settings) { setError('매장·기간·마감 설정을 확인해 주세요.'); return; }
    const form = event.currentTarget;
    const fields = new FormData(form);
    const code = String(fields.get('currency'));
    const common = { entry_kind: kind, store_id: storeId, source_label: fields.get('source_label'), source_ref: fields.get('source_ref'), currency: code };
    const endDate = new Date(`${to}T12:00:00Z`); endDate.setUTCDate(endDate.getUTCDate() + 1);
    const at = String(settings?.business_day_cutoff_hour ?? 0).padStart(2, '0');
    const linked = report?.lines.find((line) => line.expectation_id === fields.get('expectation_id'));
    const gross = amountMinor(String(fields.get('gross')), code);
    const cancel = amountMinor(String(fields.get('cancel')), code);
    const fee = amountMinor(String(fields.get('fee')), code);
    const body = settlementCommand(kind === 'expected_settlement' ? { ...common,
      gross_minor: gross, cancel_minor: cancel, fee_minor: fee,
      expected_net_minor: gross !== null && cancel !== null && fee !== null ? gross - cancel - fee : null,
      period_start_at: `${from}T${at}:00:00+09:00`, period_end_at: `${seoulDate(endDate)}T${at}:00:00+09:00`,
      business_day_cutoff_hour: settings?.business_day_cutoff_hour,
      expected_deposit_on: fields.get('expected_deposit_on') || null,
    } : { ...common, amount_minor: amountMinor(String(fields.get('amount')), code),
      deposited_at: `${fields.get('deposited_at')}:00+09:00`, settles_label: linked?.source_label ?? null, settles_ref: linked?.source_ref ?? null });
    if (!body) { setError('금액·참조·기간을 확인해 주세요. 취소와 수수료는 총액을 넘을 수 없습니다.'); return; }
    void act(async () => {
      const response = await fetch('/api/finance/settlement-entries', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
      if (!response.ok) throw new Error(failure(response.status));
      // 성공 응답 뒤에도 입력을 유지해 응답 유실 재전송에 같은 원천 참조를 씁니다.
      await loadReport(); setNotice('기록했습니다. 같은 원천 참조를 다시 보내도 중복 합산하지 않습니다.');
    });
  }
  async function correct(entryId: string, reason: string, replacement: unknown) {
    const body = settlementCorrectionCommand({ store_id: storeId, entry_id: entryId, reason, replacement });
    setError(''); setNotice('');
    if (!body) return '정정 대상·사유·입력 내용을 확인해 주세요.';
    setBusy(true);
    try {
      const response = await fetch('/api/finance/settlement-corrections', { method: 'POST',
        headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
      if (!response.ok) throw new Error(failure(response.status));
      await loadReport(); setNotice('정정·철회를 기록했습니다. 원본은 이력에 보존합니다.');
    } catch (e) { return e instanceof Error ? e.message : '서버에 연결할 수 없습니다.'; }
    finally { setBusy(false); }
  }
  const blocked = busy || !storeId || problems.length > 0;
  function changeStore(value: string) { setStoreId(value); setSettings(null); setReport(null); setError(''); setNotice(''); }
  return <div className={styles.layout}>
    <p>점주가 직접 기록한 정산 예정액과 확인한 은행 입금의 차이를 비교합니다. 은행·결제사 자동 연동 내역은 아직 제공하지 않습니다.</p>
    {error && <p role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
    <section className="staff-card" aria-labelledby={`${id}-period`}><h2 id={`${id}-period`}>매장과 영업일 기간</h2>
      <div className={styles.fields}>
        <label className={styles.field}>대상 매장<select value={storeId} disabled={busy} onChange={(e) => changeStore(e.target.value)}>{stores.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        <label className={styles.field}>시작 영업일<input type="date" value={from} max={today} disabled={busy} onChange={(e) => { setFrom(e.target.value); setReport(null); }} /></label>
        <label className={styles.field}>종료 영업일<input type="date" value={to} max={today} disabled={busy} onChange={(e) => { setTo(e.target.value); setReport(null); }} /></label>
      </div>{problems.map((problem) => <p key={problem}>{problem}</p>)}
      {!stores.length && <p>조회할 매장이 없습니다.</p>}
      <button className="button primary" disabled={blocked} onClick={() => void act(loadReport)}>정산·입금 비교</button>
    </section>
    <section className="staff-card"><h2>영업일 마감 설정</h2>
      <p>저장한 서울 시각을 새 정산서에 적용합니다. 과거 기록은 기록 당시의 시각을 유지합니다.</p>
      <label className={styles.field}>새 영업일 시작 시각<select value={cutoff} disabled={busy || !settings || !canWrite} onChange={(e) => setCutoff(Number(e.target.value))}>{Array.from({ length: 12 }, (_, h) => <option key={h} value={h}>{String(h).padStart(2, '0')}:00</option>)}</select></label>
      {!settings && !error && <p className="surface-state--busy" role="status" aria-busy="true">마감 설정을 불러오는 중입니다.</p>}
      {canWrite && <button className="button secondary" disabled={busy || !settings || cutoff === settings.business_day_cutoff_hour} onClick={() => void act(saveCutoff)}>마감 시각 저장</button>}
    </section>
    {canWrite && <section className="staff-card"><h2>정산서·입금 기록</h2><p>원천 참조에는 정산서나 은행 거래의 식별값을 적습니다. 저장한 내역은 임의로 덮어쓰지 않습니다.</p>
      {(['expected_settlement', 'deposit'] as const).map((kind) => <form key={kind} onSubmit={(e) => submit(e, kind)}>
        <fieldset className={styles.wrap} disabled={blocked || !settings}><legend>{kind === 'expected_settlement' ? '정산 예정액' : '확인한 은행 입금'}</legend>
          <div className={styles.fields}>
            <label className={styles.field}>원천 이름<input name="source_label" required maxLength={64} placeholder={kind === 'deposit' ? '은행 이름' : '카드사·배달 앱 이름'} /></label>
            <label className={styles.field}>원천 참조<input name="source_ref" required maxLength={200} /></label>
            <label className={styles.field}>통화<select name="currency">{SETTLEMENT_CURRENCIES.map((c) => <option key={c}>{c}</option>)}</select></label>
            {kind === 'expected_settlement' ? <>
              <label className={styles.field}>총액<input name="gross" inputMode="decimal" required /></label>
              <label className={styles.field}>취소 금액<input name="cancel" inputMode="decimal" required defaultValue="0" /></label>
              <label className={styles.field}>수수료<input name="fee" inputMode="decimal" required defaultValue="0" /></label>
              <label className={styles.field}>예정 입금일<input name="expected_deposit_on" type="date" /></label>
            </> : <>
              <label className={styles.field}>입금액<input name="amount" inputMode="decimal" required /></label>
              <label className={styles.field}>입금 시각(서울)<input name="deposited_at" type="datetime-local" required /></label>
              <label className={styles.field}>정산서 연결<select name="expectation_id"><option value="">연결하지 않음</option>{report?.lines.map((line) => <option key={line.expectation_id} value={line.expectation_id}>{line.source_label} · {line.source_ref}</option>)}</select></label>
            </>}
          </div><button className="button primary" type="submit">{kind === 'expected_settlement' ? '정산서 기록' : '입금 기록'}</button>
        </fieldset>
      </form>)}
    </section>}
    {report && <section className={styles.wrap} aria-labelledby={`${id}-result`} aria-busy={busy}><h2 id={`${id}-result`}>정산 예정액과 확인 입금</h2>
      <p>차이는 정산 예정액에서 확인한 입금액을 뺀 값입니다. 통화가 다른 금액은 더하지 않습니다.</p>
      {report.warnings.map((w) => <p key={w}>{SETTLEMENT_WARNINGS[w]}</p>)}
      <div className={styles.totals}>{report.totals.map((t) => <dl key={t.currency}><dt>{t.currency} 정산 예정액</dt><dd>{formatSettlementMoney(t.expected_net_minor, t.currency)}</dd><dt>확인 입금</dt><dd>{formatSettlementMoney(t.deposited_minor, t.currency)}</dd><dt>차이</dt><dd>{formatSettlementMoney(t.difference_minor, t.currency)}</dd></dl>)}</div>
      {report.lines.length === 0 && <p>선택한 기간의 정산서가 없습니다.</p>}
      {report.lines.map((line) => <article className={`staff-card ${styles.wrap}`} key={line.expectation_id}>
        <h3>{line.source_label} · {line.source_ref}</h3><p>{SETTLEMENT_STATUS[line.status]}</p>
        <p>{line.first_business_date} ~ {line.last_business_date} · 영업일 시작 {String(line.business_day_cutoff_hour).padStart(2, '0')}:00</p>
        <p>정산 예정 {formatSettlementMoney(line.expected_net_minor, line.currency)} · 확인 입금 {formatSettlementMoney(line.deposited_minor, line.currency)} · 차이 {formatSettlementMoney(line.difference_minor, line.currency)}</p>
        {line.warnings.map((w) => <p key={w}>{SETTLEMENT_WARNINGS[w]}</p>)}
        {canWrite && <SettlementCorrectionForm entryId={line.expectation_id} busy={busy} onSubmit={correct} initial={{
          entry_kind: 'expected_settlement', store_id: storeId, source_label: line.source_label,
          source_ref: line.source_ref, currency: line.currency, gross_minor: line.gross_minor,
          cancel_minor: line.cancel_minor, fee_minor: line.fee_minor, expected_net_minor: line.expected_net_minor,
          period_start_at: line.period_start_at, period_end_at: line.period_end_at,
          business_day_cutoff_hour: line.business_day_cutoff_hour, expected_deposit_on: line.expected_deposit_on,
        }} />}
        <details><summary>정산서와 입금 근거</summary><p>총액 {formatSettlementMoney(line.gross_minor, line.currency)} · 취소 {formatSettlementMoney(line.cancel_minor, line.currency)} · 수수료 {formatSettlementMoney(line.fee_minor, line.currency)}</p>
          {line.expected_deposit_on && <p>예정 입금일: {line.expected_deposit_on}</p>}
          {line.deposits.map((d) => <div key={d.id}><p>{d.source_label} · {d.source_ref} · {displayDateTime(d.deposited_at, { year: 'always' })} · {formatSettlementMoney(d.amount_minor, d.currency)}{!d.counted && ' · 합계에서 제외(통화 불일치)'}</p>
            {canWrite && <SettlementCorrectionForm entryId={d.id} busy={busy} onSubmit={correct} initial={{
              entry_kind: 'deposit', store_id: storeId, source_label: d.source_label, source_ref: d.source_ref,
              currency: d.currency, amount_minor: d.amount_minor, deposited_at: d.deposited_at,
              settles_label: line.source_label, settles_ref: line.source_ref,
            }} />}
          </div>)}
        </details>
      </article>)}
      {report.unlinked_deposits.length > 0 && <><h3>정산서와 연결하지 못한 입금</h3>{report.unlinked_deposits.map((d) => <div key={d.id}><p>{d.source_label} · {d.source_ref} · {d.deposited_on} · {formatSettlementMoney(d.amount_minor, d.currency)} · {d.reason === 'settlement_not_found' ? '해당 정산서를 찾지 못했습니다.' : '정산서 참조가 없습니다.'}</p>
        {canWrite && <SettlementCorrectionForm entryId={d.id} busy={busy} onSubmit={correct} initial={{
          entry_kind: 'deposit', store_id: storeId, source_label: d.source_label, source_ref: d.source_ref,
          currency: d.currency, amount_minor: d.amount_minor, deposited_at: d.deposited_at,
          settles_label: d.settles_label, settles_ref: d.settles_ref,
        }} />}
      </div>)}</>}
      {(report.corrections?.length ?? 0) > 0 && <details><summary>정정·철회 이력</summary>{report.corrections?.map((c) => <article key={c.entry_id}>
        <h3>{c.source_label} · {c.source_ref}</h3><p>{c.is_void ? '철회하여 합계에서 제외했습니다.'
          : `이전 ${formatSettlementMoney(c.previous_amount_minor, c.currency)} · 정정 ${formatSettlementMoney(c.amount_minor, c.currency)}`}</p>
        <p>사유: {c.reason}</p><p>기록자: {c.created_by} · {displayDateTime(c.created_at, { year: 'always' })}</p>
      </article>)}</details>}
    </section>}
  </div>;
}
