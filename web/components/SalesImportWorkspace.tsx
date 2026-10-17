'use client';

import { useCallback, useEffect, useId, useMemo, useState } from 'react';

import { seoulDate } from '@/lib/business-date';
import { displayDateTime } from '@/lib/display-date';
import { NEEDED } from '@/lib/hint-glyph';
import {
  SALES_AMOUNT_STATUS_LABELS,
  SALES_IMPORT_FIELDS,
  SALES_IMPORT_FIELD_LABELS,
  SALES_IMPORT_FORMAT_STATUS_LABELS,
  SALES_IMPORT_REQUIRED_FIELDS,
  SALES_IMPORT_ROW_RESULT_LABELS,
  SALES_RECONCILIATION_STATUS_LABELS,
  SALES_SOURCE_KIND_LABELS,
  bytesToBase64,
  describeFileError,
  describeRowError,
  kindLabel,
  parseBatch,
  parseBatchDetail,
  parseHistory,
  parsePreview,
  parseReconciliation,
  salesImportFailureMessage,
  shiftDate,
  unitsByKind,
  type SalesDayReconciliation,
  type SalesImportBatch,
  type SalesImportBatchRow,
  type SalesImportField,
  type SalesImportPreview,
  type SalesReconciliation,
  type SalesSourceKind,
} from '@/lib/sales-import';
import styles from './SalesImportWorkspace.module.css';

const API = '/api/finance/sales-imports';
const RECON_API = '/api/finance/sales-reconciliation';
const PREVIEW_ROW_LIMIT = 10;
const ERROR_ROW_LIMIT = 100;

type Mapping = Partial<Record<SalesImportField, string>>;
type Outcome<T> = { ok: true; data: T } | { ok: false; message: string };

async function call<T>(
  url: string,
  parse: (value: unknown) => T | null,
  body?: unknown,
): Promise<Outcome<T>> {
  try {
    const response = await fetch(url, {
      cache: 'no-store',
      ...(body === undefined
        ? {}
        : { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }),
    });
    const payload: unknown = await response.json().catch(() => null);
    if (!response.ok) return { ok: false, message: salesImportFailureMessage(response.status, payload) };
    const data = parse(payload);
    return data === null
      ? { ok: false, message: '응답을 확인할 수 없습니다. 잠시 후 다시 시도해 주세요.' }
      : { ok: true, data };
  } catch {
    return { ok: false, message: '서버에 연결할 수 없습니다. 네트워크를 확인한 뒤 다시 시도해 주세요.' };
  }
}

async function readBytes(file: File): Promise<Uint8Array> {
  if (typeof file.arrayBuffer === 'function') return new Uint8Array(await file.arrayBuffer());
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(new Uint8Array(reader.result as ArrayBuffer));
    reader.onerror = () => reject(reader.error);
    reader.readAsArrayBuffer(file);
  });
}

function badgeTone(status: string): string {
  if (status === 'match') return 'done';
  if (status === 'difference') return 'error';
  if (status === 'missing_source' || status === 'missing_in_source') return 'wait';
  return 'sys';
}

function importSummary(batch: SalesImportBatch): string {
  if (batch.deduplicated) return '이미 같은 파일을 가져왔습니다. 새로 추가된 행은 없습니다.';
  const parts = [`${batch.row_applied}행을 가져왔습니다.`];
  if (batch.row_skipped_existing) parts.push(`이미 있던 ${batch.row_skipped_existing}행은 건너뛰었습니다.`);
  if (batch.row_invalid) parts.push(`오류 ${batch.row_invalid}행은 제외했습니다.`);
  return parts.join(' ');
}

export function SalesImportWorkspace({
  canImport,
  stores,
}: {
  canImport: boolean;
  stores: readonly { id: string; name: string }[];
}) {
  const ids = useId();
  const [storeId, setStoreId] = useState(stores[0]?.id ?? '');
  const [label, setLabel] = useState('');
  const [file, setFile] = useState<{ name: string; base64: string } | null>(null);
  const [fileKey, setFileKey] = useState(0);
  const [preview, setPreview] = useState<{ data: SalesImportPreview; mapping: Mapping | null } | null>(null);
  const [draft, setDraft] = useState<Mapping>({});
  const [skipInvalid, setSkipInvalid] = useState(false);
  const [history, setHistory] = useState<SalesImportBatch[] | null>(null);
  const [opened, setOpened] = useState<{ batchId: string; rows: SalesImportBatchRow[] } | null>(null);
  const [recon, setRecon] = useState<SalesReconciliation | null>(null);
  const [dateTo, setDateTo] = useState(() => seoulDate(new Date()));
  const [dateFrom, setDateFrom] = useState(() => shiftDate(seoulDate(new Date()), -6));
  const [busy, setBusy] = useState(false);
  const [reconBusy, setReconBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const historyUrl = `${API}?store_id=${encodeURIComponent(storeId)}&limit=20`;
  const loadHistory = useCallback(async () => {
    if (!storeId) return;
    const result = await call(historyUrl, parseHistory);
    if (result.ok) setHistory(result.data);
    else setError(result.message);
  }, [storeId, historyUrl]);

  useEffect(() => {
    if (!storeId) return;
    let stale = false;
    void call(historyUrl, parseHistory).then((result) => {
      if (stale) return;
      if (result.ok) setHistory(result.data);
      else setError(result.message);
    });
    return () => {
      stale = true;
    };
  }, [storeId, historyUrl]);

  const labelSuggestions = useMemo(
    () => Array.from(new Set((history ?? []).map((batch) => batch.source_label))),
    [history],
  );

  const blockers = useMemo(() => {
    const list: string[] = [];
    if (!storeId) list.push('매장을 선택해 주세요.');
    if (!label.trim()) list.push('원천 이름을 입력해 주세요. 같은 이름으로 올린 파일끼리 중복 행을 판단합니다.');
    if (!file) list.push('CSV 파일을 선택해 주세요.');
    return list;
  }, [storeId, label, file]);

  function resetPreview() {
    setPreview(null);
    setSkipInvalid(false);
    setOpened(null);
  }

  async function chooseFile(selected: File | undefined) {
    resetPreview();
    setError('');
    setNotice('');
    if (!selected) {
      setFile(null);
      return;
    }
    try {
      const bytes = await readBytes(selected);
      setFile({ name: selected.name, base64: bytesToBase64(bytes) });
    } catch {
      setFile(null);
      setError('파일을 읽을 수 없습니다. 다른 파일을 선택해 주세요.');
    }
  }

  async function runPreview(mapping: Mapping | null) {
    if (!file) return;
    setBusy(true);
    setError('');
    setNotice('');
    const result = await call(`${API}/preview`, parsePreview, {
      store_id: storeId,
      source_label: label.trim(),
      file_name: file.name,
      content_base64: file.base64,
      ...(mapping ? { column_mapping: mapping } : {}),
    });
    setBusy(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    setPreview({ data: result.data, mapping });
    setSkipInvalid(false);
    setDraft(mapping ?? (result.data.file_errors.includes('mapping_required') ? result.data.suggested_mapping : {}));
  }

  async function confirm() {
    if (!file || !preview) return;
    setBusy(true);
    setError('');
    const result = await call(API, parseBatch, {
      store_id: storeId,
      source_label: label.trim(),
      file_name: file.name,
      content_base64: file.base64,
      ...(preview.mapping ? { column_mapping: preview.mapping } : {}),
      approval_digest: preview.data.approval_digest,
      accept_invalid_rows: skipInvalid && preview.data.counts.invalid > 0,
    });
    setBusy(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    setNotice(importSummary(result.data));
    resetPreview();
    setFile(null);
    setFileKey((value) => value + 1);
    await loadHistory();
  }

  async function openBatch(batchId: string) {
    if (opened?.batchId === batchId) {
      setOpened(null);
      return;
    }
    const result = await call(`${API}/${batchId}`, parseBatchDetail);
    if (result.ok) setOpened({ batchId, rows: result.data.rows });
    else setError(result.message);
  }

  async function loadReconciliation() {
    setReconBusy(true);
    setError('');
    const query = `store_id=${encodeURIComponent(storeId)}&date_from=${dateFrom}&date_to=${dateTo}`;
    const result = await call(`${RECON_API}?${query}`, parseReconciliation);
    setReconBusy(false);
    if (result.ok) setRecon(result.data);
    else setError(result.message);
  }

  const data = preview?.data ?? null;
  const missingRequired = SALES_IMPORT_REQUIRED_FIELDS.filter((field) => !draft[field]);
  const chosen = Object.values(draft).filter(Boolean);
  const mappingValid = missingRequired.length === 0 && new Set(chosen).size === chosen.length;
  const showMapping = data !== null && data.headers.length > 0 && data.file_errors.includes('mapping_required');
  const invalidRows = data?.rows.filter((row) => row.state === 'invalid') ?? [];
  const goodRows = data?.rows.filter((row) => row.state !== 'invalid').slice(0, PREVIEW_ROW_LIMIT) ?? [];
  const confirmable =
    data !== null &&
    canImport &&
    !busy &&
    data.file_errors.length === 0 &&
    (data.can_confirm || (skipInvalid && data.can_confirm_valid_rows_only));

  return (
    <div className={styles.layout}>
      <p>
        매장 POS나 판매 채널에서 내려받은 매출 CSV 파일을 올려 매출 자료로 가져옵니다. 파일은 먼저 미리보기로
        확인하고, 확정한 뒤에만 저장합니다. 같은 파일을 다시 올려도 같은 행은 한 번만 반영됩니다.
      </p>
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}

      <label className={styles.field}>
        대상 매장
        <select
          value={storeId}
          disabled={busy}
          onChange={(event) => {
            setStoreId(event.target.value);
            resetPreview();
            setHistory(null);
            setRecon(null);
          }}
        >
          {stores.map((store) => (
            <option key={store.id} value={store.id}>
              {store.name}
            </option>
          ))}
        </select>
      </label>

      <section className="staff-card" aria-labelledby={`${ids}-upload`}>
        <h2 id={`${ids}-upload`}>1. 파일 올리기</h2>
        {!canImport ? (
          <p>점주, 본사 관리자, 매장 관리자만 매출 파일을 가져올 수 있습니다. 이력과 대사는 아래에서 볼 수 있습니다.</p>
        ) : (
          <>
            <div className={styles.fields}>
              <div className={styles.field}>
                <label htmlFor={`${ids}-label`}>원천 이름(예: 토스플레이스 10월)</label>
                <input
                  id={`${ids}-label`}
                  list={`${ids}-labels`}
                  value={label}
                  maxLength={64}
                  disabled={busy}
                  onChange={(event) => {
                    setLabel(event.target.value);
                    resetPreview();
                  }}
                />
                <datalist id={`${ids}-labels`}>
                  {labelSuggestions.map((item) => (
                    <option key={item} value={item} />
                  ))}
                </datalist>
              </div>
              <div className={styles.field}>
                <label htmlFor={`${ids}-file`}>매출 파일(CSV, 1MiB 이하)</label>
                <input
                  key={fileKey}
                  id={`${ids}-file`}
                  type="file"
                  accept=".csv,text/csv"
                  disabled={busy}
                  onChange={(event) => void chooseFile(event.target.files?.[0])}
                />
              </div>
            </div>
            {blockers.length > 0 && (
              <ul className="gate-list" id={`${ids}-blockers`}>
                {blockers.map((reason) => (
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
                disabled={busy || blockers.length > 0}
                aria-describedby={blockers.length ? `${ids}-blockers` : undefined}
                onClick={() => void runPreview(null)}
              >
                미리보기
              </button>
            </div>
          </>
        )}
      </section>

      {data && (
        <section className="staff-card" aria-labelledby={`${ids}-preview`}>
          <h2 id={`${ids}-preview`}>2. 미리보기</h2>
          {data.format && (
            <p className={styles.wrap}>
              <strong>{data.format.label}</strong>{' '}
              <span className={`state-badge state-badge--${data.format.status === 'verified' ? 'done' : 'wait'}`}>
                {SALES_IMPORT_FORMAT_STATUS_LABELS[data.format.status]}
              </span>
            </p>
          )}
          {data.previous_batch && (
            <p>
              이미 가져온 파일입니다. {displayDateTime(data.previous_batch.created_at, { year: 'always' })}에{' '}
              {data.previous_batch.row_applied}행을 반영했습니다. 다시 확정해도 새로 추가되는 행은 없습니다.
            </p>
          )}
          {data.file_errors.length > 0 && (
            <ul className={styles.list} aria-label="파일 오류">
              {data.file_errors.map((code) => (
                <li key={code} className={styles.item}>
                  {describeFileError(code)}
                </li>
              ))}
            </ul>
          )}
          {showMapping && (
            <div className={styles.mapping}>
              {SALES_IMPORT_FIELDS.map((field) => (
                <div key={field} className={styles.mappingRow}>
                  <label htmlFor={`${ids}-map-${field}`}>{SALES_IMPORT_FIELD_LABELS[field]}</label>
                  <select
                    id={`${ids}-map-${field}`}
                    value={draft[field] ?? ''}
                    disabled={busy}
                    onChange={(event) => setDraft({ ...draft, [field]: event.target.value || undefined })}
                  >
                    <option value="">선택 안 함</option>
                    {data.headers.filter(Boolean).map((header) => (
                      <option key={header} value={header}>
                        {header}
                      </option>
                    ))}
                  </select>
                  <span className={styles.hint}>
                    {SALES_IMPORT_REQUIRED_FIELDS.includes(field)
                      ? '필수'
                      : field === 'source_row_id'
                        ? '선택(없으면 행 내용으로 중복을 판단합니다)'
                        : '선택'}
                  </span>
                </div>
              ))}
              <div className={styles.actions}>
                <button
                  type="button"
                  className="button secondary"
                  disabled={busy || !mappingValid}
                  onClick={() => void runPreview(Object.fromEntries(Object.entries(draft).filter(([, v]) => v)) as Mapping)}
                >
                  열 지정 적용
                </button>
              </div>
            </div>
          )}
          {data.file_errors.length === 0 && (
            <>
              <p>
                총 {data.counts.total}행 · 새 행 {data.counts.new} · 이미 가져온 행 {data.counts.already_imported} ·
                오류 행 {data.counts.invalid}
              </p>
              {data.identity_basis === 'content' && (
                <p className={styles.hint}>
                  행 식별 번호 열이 없어 행 내용(영업일, 메뉴, 수량, 금액)으로 중복을 판단합니다. 같은 원천 이름으로
                  겹치는 기간의 파일을 올려도 같은 행은 한 번만 반영됩니다.
                </p>
              )}
              {data.other_source_pair_count > 0 && (
                <p>
                  {data.other_source_pair_count}건은 이미 POS 또는 직접 입력 매출이 있습니다. 같은 날짜·메뉴는 POS,
                  파일, 직접 입력 순서로 우선하는 한 원천만 집계에 쓰이고, 나머지는 지우지 않고 아래 원천별 대사에
                  남깁니다.
                </p>
              )}
              {invalidRows.length > 0 && (
                <ul className={styles.list} aria-label="오류 행">
                  {invalidRows.slice(0, ERROR_ROW_LIMIT).map((row) => (
                    <li key={row.row_no} className={styles.item}>
                      {`${row.row_no}행: ${row.error_codes.map(describeRowError).join(' ')}`}
                    </li>
                  ))}
                  {invalidRows.length > ERROR_ROW_LIMIT && (
                    <li className={styles.item}>{`외 ${invalidRows.length - ERROR_ROW_LIMIT}행에도 오류가 있습니다.`}</li>
                  )}
                </ul>
              )}
              {goodRows.length > 0 && (
                <ul className={styles.list} aria-label="미리보기 행">
                  {goodRows.map((row) => (
                    <li key={row.row_no} className={styles.item}>
                      {`${row.row_no}행 · ${row.business_date} · ${row.menu_id} · ${row.units_sold}개${
                        row.amount_krw === null ? '' : ` · ${row.amount_krw.toLocaleString('ko-KR')}원`
                      } · ${row.state === 'already_imported' ? '이미 가져온 행' : '새 행'}`}
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
          {data.counts.invalid > 0 && data.can_confirm_valid_rows_only && (
            <label className={styles.check}>
              <input
                type="checkbox"
                checked={skipInvalid}
                disabled={busy}
                onChange={(event) => setSkipInvalid(event.target.checked)}
              />
              오류 행은 제외하고 가져오기
            </label>
          )}
          <div className={styles.actions}>
            <button type="button" className="button primary" disabled={!confirmable} onClick={() => void confirm()}>
              가져오기 확정
            </button>
          </div>
        </section>
      )}

      <section className="staff-card" aria-labelledby={`${ids}-history`}>
        <h2 id={`${ids}-history`}>3. 가져오기 이력</h2>
        {history === null && <p role="status" aria-busy="true">이력을 불러오는 중입니다.</p>}
        {history?.length === 0 && <p>아직 가져온 파일이 없습니다.</p>}
        {history && history.length > 0 && (
          <ul className={styles.list}>
            {history.map((batch) => (
              <li key={batch.batch_id} className={styles.item}>
                <div className={styles.itemHead}>
                  <strong>{batch.source_label}</strong>
                  <span className={styles.muted}>{displayDateTime(batch.created_at, { year: 'always' })}</span>
                </div>
                <p className={styles.units}>
                  반영 {batch.row_applied}행 · 이미 있어 건너뜀 {batch.row_skipped_existing}행 · 오류 제외{' '}
                  {batch.row_invalid}행
                </p>
                <div className={styles.actions}>
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => void openBatch(batch.batch_id)}
                    aria-expanded={opened?.batchId === batch.batch_id}
                  >
                    {`${batch.source_label} 행별 결과 보기`}
                  </button>
                </div>
                {opened?.batchId === batch.batch_id && (
                  <ul className={styles.list} aria-label="행별 결과">
                    {opened.rows.map((row) => (
                      <li key={row.row_no} className={styles.item}>
                        {`${row.row_no}행 · ${row.business_date ?? '영업일 없음'} · ${row.menu_id ?? '메뉴 없음'} · `}
                        <span>{SALES_IMPORT_ROW_RESULT_LABELS[row.status]}</span>
                        {row.error_codes.length > 0 && ` · ${row.error_codes.map(describeRowError).join(' ')}`}
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="staff-card" aria-labelledby={`${ids}-recon`}>
        <h2 id={`${ids}-recon`}>4. 원천별 매출 대사</h2>
        <p>
          같은 날짜·메뉴를 POS, 파일, 직접 입력이 어떻게 말하는지 비교합니다. 집계에는 우선순위가 가장 높은 원천
          하나만 쓰입니다(POS, 파일, 직접 입력 순). 쓰이지 않은 원천의 행은 지우지 않고 여기에 남습니다.
        </p>
        <div className={styles.fields}>
          <div className={styles.field}>
            <label htmlFor={`${ids}-from`}>시작일</label>
            <input id={`${ids}-from`} type="date" value={dateFrom} max={dateTo} onChange={(e) => setDateFrom(e.target.value)} />
          </div>
          <div className={styles.field}>
            <label htmlFor={`${ids}-to`}>종료일</label>
            <input id={`${ids}-to`} type="date" value={dateTo} min={dateFrom} onChange={(e) => setDateTo(e.target.value)} />
          </div>
        </div>
        <div className={styles.actions}>
          <button
            type="button"
            className="button secondary"
            disabled={reconBusy || !storeId || !dateFrom || !dateTo}
            onClick={() => void loadReconciliation()}
          >
            대사 보기
          </button>
        </div>
        {recon?.days.length === 0 && <p>이 기간에는 비교할 매출 자료가 없습니다.</p>}
        {recon?.days.map((day) => <ReconciliationDay key={day.business_date} day={day} />)}
      </section>
    </div>
  );
}

function ReconciliationDay({ day }: { day: SalesDayReconciliation }) {
  return (
    <section className="staff-card" aria-label={`${day.business_date} 대사`}>
      <div className={styles.itemHead}>
        <strong>{day.business_date}</strong>
        <span className={`state-badge state-badge--${badgeTone(day.status)}`}>
          {SALES_RECONCILIATION_STATUS_LABELS[day.status]}
        </span>
        {day.amount_status !== 'not_comparable' && (
          <span className={styles.muted}>{SALES_AMOUNT_STATUS_LABELS[day.amount_status]}</span>
        )}
      </div>
      <p className={styles.hint}>
        비교한 원천: {day.kinds_present.length ? day.kinds_present.map(kindLabel).join(', ') : '없음'}
        {day.blocked_row_count > 0 && ` · 품질 검증을 통과하지 못해 제외한 POS 행 ${day.blocked_row_count}건`}
      </p>
      <ul className={styles.list}>
        {day.menus.map((menu) => {
          const units = unitsByKind(menu);
          const kinds = (['pos', 'file_import', 'manual_entry', 'correction'] as SalesSourceKind[]).filter(
            (kind) => units[kind] !== null || menu.missing_kinds.includes(kind),
          );
          return (
            <li key={menu.menu_id} className={styles.item}>
              <div className={styles.itemHead}>
                <strong>{menu.menu_id}</strong>
                <span className={`state-badge state-badge--${badgeTone(menu.status)}`}>
                  {SALES_RECONCILIATION_STATUS_LABELS[menu.status]}
                </span>
              </div>
              <p className={styles.units}>
                {kinds
                  .map((kind) =>
                    units[kind] === null
                      ? `${SALES_SOURCE_KIND_LABELS[kind]}에 없음`
                      : `${SALES_SOURCE_KIND_LABELS[kind]} ${units[kind]}`,
                  )
                  .join(' · ')}
              </p>
              <p className={styles.hint}>
                집계에 쓴 원천: {kindLabel(menu.counted_kind)} ({menu.counted_units}개)
                {menu.status === 'difference' && ` · 수량 차이 ${menu.units_spread}개`}
              </p>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
