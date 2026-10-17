'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import {
  MORNING_BASIS_STATEMENT, buildSubmission, checkTimeOptions, draftState, failureMessage, formatDay, formatWon,
  initialDraft, parseMorningCheck, savedMessage, type MorningCheck, type MorningDraft,
  type MorningCheckSubmission,
} from '@/lib/manager-morning-check';
import { ROLE_LABEL } from '@/lib/role-label';

/**
 * 아침 점검 설정 (PLAN_70 7.8 · 사용자 결정 D2-10).
 *
 * 🔒 켜기, 점검 시각, 매장 월 비용 한도는 운영자가 정한 값이 아니라 점주가 이 화면에서 정하는 값이다.
 *    기본은 꺼짐이고, 시각과 한도 칸은 점주가 고르기 전까지 비어 있다. 화면이 값을 지어내지 않는다.
 * 🔒 켤 때는 '근거와 동의를 확인했습니다' 체크가 필요하고, 확인한 사람과 시각이 서버에 기록된다.
 * 🔒 전역 기능이 꺼져 있으면(`feature_available` 거짓) 켜기를 막고 이유를 적는다. 끄기는 언제나 된다.
 * 🔒 권한이 없는 계정은 입력 칸 없이 안내만 본다. 점장은 현재 상태를 읽을 수 있고 바꿀 수는 없다.
 */

type Store = { readonly id: string; readonly name: string };
type Loaded =
  | { kind: 'loading' }
  | { kind: 'ready'; view: MorningCheck }
  | { kind: 'denied' }
  | { kind: 'closed' }
  | { kind: 'failed' };
type CallResult = { ok: boolean; status: number; payload: unknown };

async function call(path: string, init?: RequestInit): Promise<CallResult> {
  try {
    const response = await fetch(path, { cache: 'no-store', ...init });
    return { ok: response.ok, status: response.status, payload: await response.json().catch(() => null) };
  } catch { return { ok: false, status: 0, payload: null }; }
}
function detailOf(payload: unknown): string | null {
  if (typeof payload !== 'object' || payload === null) return null;
  const detail = (payload as Record<string, unknown>).detail;
  return typeof detail === 'string' ? detail : null;
}
function isFeatureClosed(payload: unknown): boolean {
  return typeof payload === 'object' && payload !== null
    && (payload as Record<string, unknown>).code === 'manager_upstream_feature_disabled';
}
const roleName = (role: string | null) => (role ? (ROLE_LABEL[role] ?? role) : '알 수 없음');

export function MorningCheckSettings({ stores }: { stores: readonly Store[] }) {
  const [selected, setSelected] = useState(stores[0]?.id ?? '');
  const store = stores.find((item) => item.id === selected) ?? stores[0];
  return (
    <section className="reg-board" aria-labelledby="morning-check-title">
      <h2 id="morning-check-title">아침 점검</h2>
      <p className="reg-hint">
        정해 둔 시각에 하루 한 번, 매장의 상황을 읽고 결과를 앱 안에 남깁니다. 필요하면 점주에게 앱 안에서 묻습니다.
        고객이나 직원에게 연락하거나 외부로 보내는 일은 하지 않습니다.
      </p>
      <p className="reg-hint">
        기본은 꺼져 있습니다. 켤지 여부, 점검 시각, 매장 월 비용 한도는 점주나 본사 관리자가 직접 정합니다.
      </p>
      {!store ? (
        <p className="reg-hint">설정할 매장이 없습니다. 매장을 등록하고 운영을 시작한 뒤 다시 확인해 주세요.</p>
      ) : (
        <>
          {stores.length > 1 && (
            <div className="field">
              <label htmlFor="morning-check-store">매장</label>
              <select id="morning-check-store" value={store.id} onChange={(event) => setSelected(event.target.value)}>
                {stores.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            </div>
          )}
          <StoreMorningCheck key={store.id} store={store} />
        </>
      )}
    </section>
  );
}

function StoreMorningCheck({ store }: { store: Store }) {
  const [state, setState] = useState<Loaded>({ kind: 'loading' });
  // 안내 문구는 화면을 다시 불러와도 남긴다. 충돌 뒤에 '그 사이 바뀌었다' 는 말이 사라지면 안 된다.
  const [message, setMessage] = useState<string | null>(null);
  const requestId = useRef(0);
  const path = `/api/manager/morning-check?store_id=${encodeURIComponent(store.id)}`;
  const apply = useCallback((result: CallResult, current: number) => {
    if (current !== requestId.current) return;
    if (result.ok) {
      const view = parseMorningCheck(result.payload, store.id);
      setState(view ? { kind: 'ready', view } : { kind: 'failed' });
    } else if (result.status === 401 || result.status === 403) setState({ kind: 'denied' });
    else if (isFeatureClosed(result.payload)) setState({ kind: 'closed' });
    else setState({ kind: 'failed' });
  }, [store.id]);
  const reload = useCallback(() => {
    const current = ++requestId.current;
    setState({ kind: 'loading' });
    void call(path).then((result) => apply(result, current));
  }, [apply, path]);
  useEffect(() => {
    const current = ++requestId.current;
    void call(path).then((result) => apply(result, current));
    return () => { requestId.current += 1; };
  }, [apply, path]);

  return (
    <div aria-label={`${store.name} 아침 점검`} aria-busy={state.kind === 'loading'}
      style={{ minWidth: 0, overflowWrap: 'anywhere' }}>
      <h3>{store.name}</h3>
      {state.kind === 'loading' && <p role="status" aria-busy="true" className="reg-hint">아침 점검 설정을 불러오고 있습니다.</p>}
      {state.kind === 'denied' && (
        <p role="alert">
          이 계정으로는 아침 점검 설정을 볼 수 없습니다. 점주, 본사 관리자, 점장 계정으로 확인해 주세요.
        </p>
      )}
      {state.kind === 'closed' && (
        <p role="status" className="case-notice">
          이 환경에서는 아침 점검 기능을 아직 열지 않았습니다. 지금은 설정할 수 없습니다.
        </p>
      )}
      {state.kind === 'failed' && (
        <div role="alert">
          <p>아침 점검 설정을 불러오지 못했습니다. 꺼져 있다는 뜻이 아니라 확인하지 못한 상태입니다.</p>
          <button type="button" className="button secondary" onClick={reload}>다시 불러오기</button>
        </div>
      )}
      {state.kind === 'ready' && <MorningCheckPanel view={state.view} onReload={reload} message={message}
        onMessage={setMessage} onSaved={(view) => setState({ kind: 'ready', view })} />}
    </div>
  );
}

function MorningCheckPanel({ view, message, onMessage, onSaved, onReload }: {
  view: MorningCheck; message: string | null; onMessage: (text: string | null) => void;
  onSaved: (view: MorningCheck) => void; onReload: () => void;
}) {
  const [draft, setDraft] = useState<MorningDraft>(() => initialDraft(view));
  const [pending, setPending] = useState<MorningCheckSubmission | null>(null);
  const [busy, setBusy] = useState(false);
  const setMessage = onMessage;
  // 저장되거나 다시 불러온 설정이 오면 입력 초안을 그 값으로 맞춘다(렌더 중 상태 맞춤).
  const [seen, setSeen] = useState(view);
  if (seen !== view) { setSeen(view); setDraft(initialDraft(view)); setPending(null); }
  const check = draftState(view, draft);
  const on = view.state === 'on';
  const edit = (change: Partial<MorningDraft>) => {
    // 입력이 바뀌면 이전 요청의 키를 버린다. 같은 키로 다른 내용을 보내지 않기 위해서다.
    setPending(null); setMessage(null); setDraft((prior) => ({ ...prior, ...change }));
  };

  async function save() {
    if (!check.canSave) return;
    const submission = pending ?? buildSubmission(view, draft, `morning-check-${crypto.randomUUID()}`);
    setPending(submission); setBusy(true); setMessage(null);
    const result = await call('/api/manager/morning-check', { method: 'POST',
      headers: { 'content-type': 'application/json' }, body: JSON.stringify(submission) });
    setBusy(false);
    if (result.status === 409 && detailOf(result.payload) === 'morning_check_conflict') {
      setPending(null); setMessage('그 사이 설정이 바뀌었습니다. 최신 상태를 다시 불러옵니다.'); onReload();
      return;
    }
    if (!result.ok) {
      // 서버가 분명히 거절한 경우(4xx)는 새 키로 다시 시도하게 하고, 연결 문제는 같은 키로 다시 보낸다.
      if (result.status >= 400 && result.status < 500) setPending(null);
      setMessage(failureMessage(result.status, detailOf(result.payload)));
      return;
    }
    const next = parseMorningCheck(result.payload, view.store_id);
    if (!next) { setMessage('저장 응답을 확인하지 못했습니다. 같은 내용을 다시 보내 주세요.'); return; }
    setPending(null);
    onSaved(next);
    setMessage(savedMessage(next, check.kind));
  }

  const options = checkTimeOptions(view.limits);
  const maxBudget = formatWon(view.limits.max_monthly_budget_krw);
  const lastCheck = view.last_check;
  const lastLine = !lastCheck ? '아직 점검한 기록이 없습니다.'
    : `${formatDay(lastCheck.business_date)} · ${lastCheck.outcome === 'opened' ? '점검을 열었습니다.'
      : '월 비용 한도에 닿아 점검을 열지 않았습니다.'}`;

  return (
    <div>
      <p>
        <span className={`state-badge state-badge--${on ? 'done' : 'wait'}`}>{on ? '켜짐' : '꺼짐'}</span>{' '}
        {!view.configured && <span className="reg-hint">아직 설정한 적이 없습니다.</span>}
      </p>
      {!view.feature_available && (
        <p role="note" className="case-notice">
          지금 이 환경에서는 아침 점검 기능을 제공하지 않습니다.{' '}
          {on ? '이미 켜져 있어도 점검은 열리지 않으며, 끄는 것만 할 수 있습니다.' : '켤 수 없고, 값만 미리 저장할 수 있습니다.'}
        </p>
      )}

      <ul className="reg-list" aria-label="현재 설정">
        <li className="reg-row">점검 시각 · {view.check_time ?? '아직 정하지 않았습니다'}</li>
        {view.next_check_time && view.next_check_from && (
          <li className="reg-row">
            바꾼 점검 시각 {view.next_check_time}은 {formatDay(view.next_check_from)}부터 적용됩니다. 오늘은 위 시각대로 점검합니다.
          </li>
        )}
        {view.starts_on && (
          <li className="reg-row">
            오늘 점검 시각이 이미 지나서 {formatDay(view.starts_on)}부터 시작합니다.
          </li>
        )}
        <li className="reg-row">
          매장 월 비용 한도 · {view.monthly_budget_krw === null ? '아직 정하지 않았습니다' : formatWon(view.monthly_budget_krw)}
          {view.monthly_budget_krw !== null && ` (이번 달 사용 ${formatWon(view.spent_krw)})`}
        </li>
        <li className="reg-row">마지막 점검 · {lastLine}</li>
        {view.changed_at && (
          <li className="reg-row">
            마지막 변경 · {displayDateTime(view.changed_at) ?? '시각 확인 불가'} ·{' '}
            {view.changed_by_self ? '내가 변경' : `${roleName(view.changed_by_role)}가 변경`}
          </li>
        )}
        <li className="reg-row">
          근거·동의 확인 ·{' '}
          {view.basis_confirmed_at
            ? `${displayDateTime(view.basis_confirmed_at) ?? '시각 확인 불가'} · ${view.basis_confirmed_by_self ? '내가 확인' : `${roleName(view.basis_confirmed_role)}가 확인`}`
            : '아직 확인한 기록이 없습니다.'}
        </li>
      </ul>

      {!view.can_change ? (
        <p role="note" className="reg-hint">
          점주나 본사 관리자만 바꿀 수 있습니다. 이 계정은 현재 상태를 볼 수만 있습니다.
        </p>
      ) : (
        <form onSubmit={(event) => { event.preventDefault(); void save(); }} noValidate aria-label="아침 점검 설정 바꾸기">
          <div className="field">
            <label>
              <input type="checkbox" checked={draft.enabled} disabled={busy || (!view.feature_available && !on)}
                onChange={(event) => edit({ enabled: event.target.checked })} />
              아침 점검 사용
            </label>
            {!view.feature_available && !on && <small>지금은 기능을 제공하지 않아 켤 수 없습니다.</small>}
          </div>
          <div className="field">
            <label htmlFor={`morning-time-${view.store_id}`}>점검 시각</label>
            <select id={`morning-time-${view.store_id}`} value={draft.checkTime} disabled={busy}
              aria-invalid={check.errors.time ? true : undefined}
              onChange={(event) => edit({ checkTime: event.target.value })}>
              <option value="">시각을 골라 주세요</option>
              {options.map((option) => <option key={option} value={option}>{option}</option>)}
            </select>
            <small>
              {view.limits.earliest_time}부터 {view.limits.latest_time}까지 {view.limits.step_minutes}분 단위로 고릅니다.
              {on && ' 켜져 있는 동안 바꾸면 내일부터 적용됩니다.'}
            </small>
            {check.errors.time && <small role="alert">{check.errors.time}</small>}
          </div>
          <div className="field">
            <label htmlFor={`morning-budget-${view.store_id}`}>매장 월 비용 한도 (원)</label>
            <input id={`morning-budget-${view.store_id}`} type="text" inputMode="numeric" autoComplete="off"
              value={draft.budgetText} disabled={busy} aria-invalid={check.errors.budget ? true : undefined}
              onChange={(event) => edit({ budgetText: event.target.value })} />
            <small>이 매장의 아침 점검이 한 달에 쓸 수 있는 모델 비용입니다. 최대 {maxBudget}까지 정할 수 있고, 한도에 닿으면 점검을 열지 않습니다.</small>
            {check.errors.budget && <small role="alert">{check.errors.budget}</small>}
          </div>
          {check.kind === 'turn_on' && (
            <div className="field">
              <label>
                <input type="checkbox" checked={draft.basisConfirmed} disabled={busy}
                  onChange={(event) => edit({ basisConfirmed: event.target.checked })} />
                {MORNING_BASIS_STATEMENT}
              </label>
              <small>확인한 사람과 시각이 기록됩니다. 켤 때마다 다시 확인합니다.</small>
              {check.errors.basis && <small role="alert">{check.errors.basis}</small>}
            </div>
          )}
          <button type="submit" className={`button ${check.kind === 'turn_off' ? 'secondary' : 'primary'}`}
            disabled={busy || !check.canSave}>
            {check.kind === 'turn_on' ? '아침 점검 켜기' : check.kind === 'turn_off' ? '아침 점검 끄기' : '변경 저장'}
          </button>
        </form>
      )}
      {busy && <p role="status">저장하고 있습니다.</p>}
      {message && <p role="status">{message}</p>}
    </div>
  );
}
