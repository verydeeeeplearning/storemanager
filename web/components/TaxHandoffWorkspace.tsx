'use client';

import { useId, useMemo, useState } from 'react';

import {
  TAX_HANDOFF_MAX_DAYS,
  describeGap,
  formatKrw,
  parseTaxHandoff,
  periodProblems,
  previousMonthPeriod,
  taxHandoffFailureMessage,
  taxHandoffQuery,
  type TaxHandoffPreview,
} from '@/lib/tax-handoff';
import { NEEDED } from '@/lib/hint-glyph';
import styles from './TaxHandoffWorkspace.module.css';
import { TaxHandoffPacketsPanel } from './TaxHandoffPacketsPanel';

const API = '/api/finance/tax-handoff';
const ROW_LIMIT = 30;

type Outcome = { ok: true; data: TaxHandoffPreview } | { ok: false; message: string };

async function loadPreview(storeId: string, start: string, end: string): Promise<Outcome> {
  try {
    const response = await fetch(`${API}?${taxHandoffQuery(storeId, start, end)}`, { cache: 'no-store' });
    const payload: unknown = await response.json().catch(() => null);
    if (!response.ok) return { ok: false, message: taxHandoffFailureMessage(response.status) };
    const data = parseTaxHandoff(payload);
    return data === null
      ? { ok: false, message: '응답을 확인할 수 없습니다. 잠시 후 다시 시도해 주세요.' }
      : { ok: true, data };
  } catch {
    return { ok: false, message: '서버에 연결할 수 없습니다. 네트워크를 확인한 뒤 다시 시도해 주세요.' };
  }
}

/**
 * 세무 담당자 전달 파일 (P71-F027). 연동 없이 기간의 매출·매입·비용 자료를 CSV로 만든다.
 * CSV 조회와 별도로 준비본·승인·점주 전달 기록을 보관한다. 전달은 점주가 직접 한다.
 */
export function TaxHandoffWorkspace({
  stores,
  today,
  canPrepare = true,
}: {
  stores: readonly { id: string; name: string }[];
  /** 서울 기준 오늘(`YYYY-MM-DD`). 서버에서 만들어 넘긴다. */
  today: string;
  canPrepare?: boolean;
}) {
  const ids = useId();
  const initial = useMemo(() => previousMonthPeriod(today), [today]);
  const [storeId, setStoreId] = useState(stores[0]?.id ?? '');
  const [start, setStart] = useState(initial.start);
  const [end, setEnd] = useState(initial.end);
  const [data, setData] = useState<TaxHandoffPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const problems = periodProblems(start, end, today);
  const blocked = !storeId || problems.length > 0;

  function changed(update: () => void) {
    // 매장이나 기간이 바뀌면 이전 미리보기는 더 이상 이 선택의 파일이 아니다.
    update();
    setData(null);
    setError('');
  }

  async function preview() {
    setBusy(true);
    setError('');
    const result = await loadPreview(storeId, start, end);
    setBusy(false);
    if (result.ok) setData(result.data);
    else {
      setData(null);
      setError(result.message);
    }
  }

  const fileUrl = data ? `${API}/file?${taxHandoffQuery(data.store_id, data.period_start, data.period_end)}` : '';

  return (
    <div className={styles.layout}>
      <p>
        이 파일은 참고 자료이며 세무 신고서나 확정 금액이 아닙니다. 세무 담당자의 전문가 검토 전 자료입니다.
        Store OS는 이 파일을 어디에도 보내지 않습니다. 내려받은 뒤 직접 전달해 주십시오.
      </p>
      {error && <p role="alert">{error}</p>}

      <section className="staff-card" aria-labelledby={`${ids}-period`}>
        <h2 id={`${ids}-period`}>1. 기간 선택</h2>
        <div className={styles.fields}>
          <label className={styles.field}>
            대상 매장
            <select
              value={storeId}
              disabled={busy}
              onChange={(event) => changed(() => setStoreId(event.target.value))}
            >
              {stores.map((store) => (
                <option key={store.id} value={store.id}>
                  {store.name}
                </option>
              ))}
            </select>
          </label>
          <label className={styles.field}>
            시작일
            <input
              type="date"
              value={start}
              max={today}
              disabled={busy}
              onChange={(event) => changed(() => setStart(event.target.value))}
            />
          </label>
          <label className={styles.field}>
            종료일
            <input
              type="date"
              value={end}
              max={today}
              disabled={busy}
              onChange={(event) => changed(() => setEnd(event.target.value))}
            />
          </label>
        </div>
        <p className={styles.hint}>기간은 최대 {TAX_HANDOFF_MAX_DAYS}일이며 오늘까지 지정할 수 있습니다.</p>
        {problems.length > 0 && (
          <ul className="gate-list" id={`${ids}-problems`}>
            {problems.map((reason) => (
              <li key={reason} className="gate-row" data-unlocked={false}>
                <span className="reg-hint">
                  {NEEDED} {reason}
                </span>
              </li>
            ))}
          </ul>
        )}
        <div className={styles.actions}>
          <button
            type="button"
            className="button primary"
            disabled={busy || blocked}
            aria-describedby={problems.length ? `${ids}-problems` : undefined}
            onClick={() => void preview()}
          >
            미리보기
          </button>
        </div>
      </section>

      {busy && (
        <p role="status" aria-busy="true">
          자료를 계산하는 중입니다.
        </p>
      )}

      {data && (
        <>
          <section className="staff-card" aria-labelledby={`${ids}-totals`}>
            <h2 id={`${ids}-totals`}>2. 기간 합계</h2>
            <dl className={styles.totals}>
              <div>
                <dt>매출(판매가 기준)</dt>
                <dd>{formatKrw(data.totals.sales_krw)}</dd>
              </div>
              <div>
                <dt>직접 재료비(설정 기반 추정)</dt>
                <dd>{formatKrw(data.totals.direct_ingredient_cost_krw)}</dd>
              </div>
              <div>
                <dt>변동비(설정 기반 추정)</dt>
                <dd>{formatKrw(data.totals.variable_cost_krw)}</dd>
              </div>
              <div>
                <dt>매입(입고 수량 x 발주 제안 단가)</dt>
                <dd>{formatKrw(data.totals.purchase_krw)}</dd>
              </div>
              {data.totals.observed_amount_krw !== null && (
                <div>
                  <dt>기록된 결제 금액 합계</dt>
                  <dd>{formatKrw(data.totals.observed_amount_krw)}</dd>
                  <dd className={styles.hint}>다른 기준의 참고 값이므로 매출과 합산하지 마십시오.</dd>
                </div>
              )}
            </dl>
            <p className={styles.hint}>
              {data.totals.day_count}일 중 {data.totals.days_with_sales}일에 매출이 있습니다. 매출과 직접
              재료비는 마진 화면과 같은 계산입니다. 매입은 공급자 청구서나 세금계산서 금액이 아닙니다.
            </p>
          </section>

          <section className="staff-card" aria-labelledby={`${ids}-gaps`}>
            <h2 id={`${ids}-gaps`}>3. 점검할 항목</h2>
            {data.gaps.length === 0 ? (
              <p>빠진 자료가 발견되지 않았습니다.</p>
            ) : (
              <ul className={styles.list} aria-label="점검할 항목">
                {data.gaps.map((gap) => (
                  <li key={gap.code} className={styles.item}>
                    {describeGap(gap)}
                  </li>
                ))}
              </ul>
            )}
            <p className={styles.hint}>빠진 자료는 0원으로 채우지 않고 파일의 점검 행으로 남깁니다.</p>
          </section>

          <section className="staff-card" aria-labelledby={`${ids}-file`}>
            <h2 id={`${ids}-file`}>4. 파일 내려받기</h2>
            <div className={styles.tableWrap}>
              <table className={styles.table}>
                <caption>
                  미리보기 ({data.rows.length}행{data.row_count > data.rows.length ? ` / 전체 ${data.row_count}행` : ''})
                </caption>
                <thead>
                  <tr>
                    <th scope="col">일자</th>
                    <th scope="col">구분</th>
                    <th scope="col">항목</th>
                    <th scope="col">수량</th>
                    <th scope="col">금액</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.slice(0, ROW_LIMIT).map((row, index) => (
                    <tr key={`${row.business_date}-${row.section}-${row.item}-${index}`}>
                      <td>{row.business_date}</td>
                      <td>{row.section}</td>
                      <td>{row.item}</td>
                      <td>{row.quantity ?? ''}</td>
                      <td>{formatKrw(row.amount_krw ?? row.compare_amount_krw)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className={styles.hint}>
              파일 {data.file_name} · {data.byte_size.toLocaleString('ko-KR')}바이트 · 확인 값{' '}
              <span className={styles.wrap}>{data.content_sha256.slice(0, 12)}</span>
            </p>
            <div className={styles.actions}>
              <a className="button primary" href={fileUrl} download={data.file_name}>
                CSV 내려받기
              </a>
            </div>
          </section>
        </>
      )}
      {canPrepare && <TaxHandoffPacketsPanel key={`${storeId}:${start}:${end}`} storeId={storeId} start={start} end={end} blocked={blocked} />}
    </div>
  );
}
