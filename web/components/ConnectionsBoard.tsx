'use client';

import { useCallback, useEffect, useState } from 'react';
import {
  FAILURE_TEXT,
  addConnection,
  editConnection,
  revokeConnection,
  successText,
  type SettingsFailure,
  type SettingsResult,
} from '@/lib/connection-settings';
import { PublishingChannelsNotice } from '@/components/PublishingChannelsNotice';
import { displayDateTime } from '@/lib/display-date';
import {
  alternativePath,
  connectionStatusLabel,
  connectorLabel,
  nextActionLabel,
  parseConnections,
  providerLabel,
  providerOptions,
  type ConnectionRow,
  type ConnectorKind,
} from '@/lib/manager-connections';

/**
 * 연결 현황과 설정 (`W-CONNECTIONS` · P71-F049).
 *
 * 🔒 **원장에 있는 사실만 보여 준다.** 저장된 연결 기록, 서명 검증을 통과한 수신 기록의 마지막
 *    시각과 건수, 품질 기준에 못 미쳐 집계에서 제외된 건수가 전부다. 공급자 계정이 지금 연결되어
 *    있는지, 어떤 권한 범위인지는 이 화면이 알지 못하므로 '연결됨' 같은 문장을 쓰지 않고,
 *    확인하지 않는다는 사실을 화면에 적는다.
 *
 * 🔒 **점주가 추가한 연결은 '연결 대기' 다.** 공급자 승인과 자격 확인은 이 화면 밖의 일이고,
 *    그 전에는 자료를 받지 않는다. 입력 칸에 키, 비밀번호, 토큰은 없다. 공급자가 발급한 번호만
 *    (선택으로) 받는다.
 *
 * 🔒 **해제는 이 서비스의 수신만 멈춘다.** 공급자 쪽 권한은 이 화면이 회수하지 못하므로 해제
 *    확인 문구가 그 사실을 말한다.
 *
 * 🔒 **답글과 게시물 올리기는 연결 목록과 별개다.** 구글 리뷰 답글과 Meta 게시는 공급자 승인 대기
 *    중이고 이 서비스가 대신 올리지 않으므로, 목록 상태와 상관없이 '직접 게시' 안내를 항상 보인다
 *    (`PublishingChannelsNotice`).
 *
 * 🔒 **실패, 권한 없음, 빈 목록은 서로 다른 문장이다.** 셋을 같은 빈 화면으로 접으면 장애가
 *    '연결이 없다' 로 읽힌다.
 *
 * 추가, 수정, 해제 버튼은 `canManage`(owner, hq_admin)일 때만 보인다. 서버가 역할을 다시
 * 확인하므로 이 값은 화면 안내일 뿐 권한 근거가 아니다.
 */

type Store = { readonly id: string; readonly name: string };

type Loaded =
  | { kind: 'loading' }
  | { kind: 'ready'; rows: ConnectionRow[] }
  | { kind: 'denied' }
  | { kind: 'failed' };

type Notice = { kind: 'ok' | 'error'; text: string };
type Prefill = { key: number; storeId: string; connector: ConnectorKind; provider: string };

const UNKNOWN_STORE = '이름을 확인할 수 없는 매장';
const STALE_LIST_FAILURES: readonly SettingsFailure[] = ['already_exists', 'state_conflict', 'not_found'];

async function readConnections(): Promise<Loaded> {
  try {
    const response = await fetch('/api/manager/connections', { cache: 'no-store' });
    if (response.status === 401 || response.status === 403) return { kind: 'denied' };
    if (!response.ok) return { kind: 'failed' };
    const parsed = parseConnections(await response.json().catch(() => null));
    return parsed ? { kind: 'ready', rows: parsed.rows } : { kind: 'failed' };
  } catch {
    return { kind: 'failed' };
  }
}

function groupByStore(rows: readonly ConnectionRow[]): Map<string, ConnectionRow[]> {
  const groups = new Map<string, ConnectionRow[]>();
  for (const row of rows) groups.set(row.storeId, [...(groups.get(row.storeId) ?? []), row]);
  return groups;
}

export function ConnectionsBoard({
  stores,
  canManage = false,
}: {
  stores: readonly Store[];
  canManage?: boolean;
}) {
  const [state, setState] = useState<Loaded>({ kind: 'loading' });
  const [notice, setNotice] = useState<Notice | null>(null);
  const [prefill, setPrefill] = useState<Prefill | null>(null);
  const reload = useCallback(() => {
    setState({ kind: 'loading' });
    void readConnections().then(setState);
  }, []);

  useEffect(() => {
    let cancelled = false;
    void readConnections().then((next) => {
      if (!cancelled) setState(next);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  /** 호출 결과를 안내 문장으로 바꾸고, 성공이면 목록을 다시 읽는다. 성공 여부를 돌려준다. */
  const act = useCallback(
    async (run: () => Promise<SettingsResult>): Promise<boolean> => {
      const result = await run();
      setNotice(
        result.ok
          ? { kind: 'ok', text: successText(result.outcome) }
          : { kind: 'error', text: FAILURE_TEXT[result.reason] },
      );
      // 성공뿐 아니라 '이미 있음', '상태가 바뀜', '찾을 수 없음' 도 화면의 목록이 낡았다는 신호다.
      if (result.ok || STALE_LIST_FAILURES.includes(result.reason)) reload();
      return result.ok;
    },
    [reload],
  );

  const names = new Map(stores.map((store) => [store.id, store.name]));

  return (
    <section className="reg-board" aria-labelledby="connections-title">
      <h2 id="connections-title">외부 서비스 연결</h2>
      <p className="reg-hint">
        이 화면은 저장된 연결 기록과 서명 검증을 통과한 수신 기록만 보여 줍니다. 공급자 계정이 지금
        연결되어 있는지는 확인하지 않습니다.
      </p>

      {notice ? (
        <p role={notice.kind === 'error' ? 'alert' : 'status'}>{notice.text}</p>
      ) : null}

      <PublishingChannelsNotice />

      {canManage ? (
        <AddConnectionForm
          key={prefill?.key ?? 0}
          stores={stores}
          prefill={prefill}
          onSubmit={(input) => act(() => addConnection(input))}
        />
      ) : (
        <p className="reg-hint">연결 추가와 해제는 점주나 본사 관리자 계정만 할 수 있습니다.</p>
      )}

      {state.kind === 'loading' ? (
        <p role="status" aria-busy="true" className="reg-hint">
          연결 현황을 불러오고 있습니다.
        </p>
      ) : null}

      {state.kind === 'denied' ? (
        <p role="alert">
          이 계정으로는 연결 현황을 볼 수 없습니다. 점주나 본사 관리자 계정으로 확인해 주세요.
        </p>
      ) : null}

      {state.kind === 'failed' ? (
        <div role="alert">
          <p>연결 현황을 불러오지 못했습니다. 비어 있는 것이 아니라 확인하지 못한 상태입니다.</p>
          <button type="button" onClick={reload}>
            다시 불러오기
          </button>
        </div>
      ) : null}

      {state.kind === 'ready' && state.rows.length === 0 ? (
        <p className="reg-hint">등록된 연결 기록이 없습니다.</p>
      ) : null}

      {state.kind === 'ready'
        ? [...groupByStore(state.rows)].map(([storeId, rows]) => (
            <section key={storeId} aria-label={names.get(storeId) ?? UNKNOWN_STORE}>
              <h3>{names.get(storeId) ?? UNKNOWN_STORE}</h3>
              <ul className="reg-list">
                {rows.map((row) => (
                  <ConnectionCard
                    key={row.connectionId}
                    row={row}
                    canManage={canManage}
                    onEdit={(ref) => act(() => editConnection(row.connector, row.connectionId, ref))}
                    onRevoke={() => act(() => revokeConnection(row.connector, row.connectionId))}
                    onReconnect={() =>
                      setPrefill({
                        key: (prefill?.key ?? 0) + 1,
                        storeId: row.storeId,
                        connector: row.connector,
                        provider: row.provider,
                      })
                    }
                  />
                ))}
              </ul>
            </section>
          ))
        : null}
    </section>
  );
}

function AddConnectionForm({
  stores,
  prefill,
  onSubmit,
}: {
  stores: readonly Store[];
  prefill: Prefill | null;
  onSubmit: (input: {
    storeId: string;
    connector: ConnectorKind;
    provider: string;
    externalRef: string;
    consentAcknowledged: boolean;
  }) => Promise<boolean>;
}) {
  const [storeId, setStoreId] = useState(prefill?.storeId ?? stores[0]?.id ?? '');
  const [connector, setConnector] = useState<ConnectorKind>(prefill?.connector ?? 'pos');
  const [provider, setProvider] = useState(
    prefill?.provider ?? providerOptions(prefill?.connector ?? 'pos')[0].value,
  );
  const [externalRef, setExternalRef] = useState('');
  const [consent, setConsent] = useState(false);
  const [pending, setPending] = useState(false);

  if (stores.length === 0) {
    return (
      <p className="reg-hint">연결을 추가할 매장이 없습니다. 먼저 매장을 등록해 주세요.</p>
    );
  }

  const refLabel =
    connector === 'pos' ? '가맹점 번호 (선택)' : '계정 또는 위치 번호 (선택)';

  return (
    <form
      className="reg-form"
      aria-labelledby="connection-add-title"
      onSubmit={async (event) => {
        event.preventDefault();
        if (!consent || pending || !storeId) return;
        setPending(true);
        const ok = await onSubmit({
          storeId,
          connector,
          provider,
          externalRef,
          consentAcknowledged: consent,
        });
        setPending(false);
        if (ok) {
          setExternalRef('');
          setConsent(false);
        }
      }}
    >
      <h3 id="connection-add-title">연결 추가</h3>
      <p className="reg-hint">
        요청하면 &lsquo;연결 대기&rsquo; 상태로 기록됩니다. 공급자 승인과 자격 확인이 끝나야 자료를
        받습니다.
      </p>

      <div className="field">
        <label htmlFor="connection-store">매장</label>
        <select id="connection-store" value={storeId} onChange={(e) => setStoreId(e.target.value)}>
          {stores.map((store) => (
            <option key={store.id} value={store.id}>
              {store.name}
            </option>
          ))}
        </select>
      </div>

      <div className="field">
        <label htmlFor="connection-kind">연결 종류</label>
        <select
          id="connection-kind"
          value={connector}
          onChange={(e) => {
            const next = e.target.value as ConnectorKind;
            setConnector(next);
            setProvider(providerOptions(next)[0].value);
          }}
        >
          <option value="pos">{connectorLabel('pos')}</option>
          <option value="review">{connectorLabel('review')}</option>
        </select>
      </div>

      <div className="field">
        <label htmlFor="connection-provider">공급자</label>
        <select
          id="connection-provider"
          value={provider}
          onChange={(e) => setProvider(e.target.value)}
        >
          {providerOptions(connector).map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      </div>

      <div className="field">
        <label htmlFor="connection-ref">{refLabel}</label>
        <input
          id="connection-ref"
          type="text"
          value={externalRef}
          maxLength={120}
          autoComplete="off"
          onChange={(e) => setExternalRef(e.target.value)}
        />
        <small>
          공급자가 발급한 번호만 적습니다. 키, 비밀번호, 토큰은 입력하지 않습니다. 비워 둘 수
          있습니다.
        </small>
      </div>

      <div className="field">
        <label htmlFor="connection-consent">
          <input
            id="connection-consent"
            type="checkbox"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
          />
          <span>
            이 매장의 {connector === 'pos' ? '판매' : '리뷰'} 자료를 연결 확인 뒤 수집하는 데
            동의합니다.
          </span>
        </label>
      </div>

      <button type="submit" className="button primary" disabled={!consent || pending || !storeId}>
        {pending ? '요청하는 중' : '연결 요청'}
      </button>
    </form>
  );
}

function ConnectionCard({
  row,
  canManage,
  onEdit,
  onRevoke,
  onReconnect,
}: {
  row: ConnectionRow;
  canManage: boolean;
  onEdit: (externalRef: string) => Promise<boolean>;
  onRevoke: () => Promise<boolean>;
  onReconnect: () => void;
}) {
  const [panel, setPanel] = useState<'none' | 'edit' | 'revoke'>('none');
  const [draft, setDraft] = useState('');
  const [pending, setPending] = useState(false);
  const active = row.status === 'active';
  const badge =
    row.status === 'active'
      ? 'done'
      : row.status === 'error'
        ? 'error'
        : row.status === 'revoked'
          ? 'sys'
          : 'wait';
  const lastReceived = row.lastReceivedAt ? displayDateTime(row.lastReceivedAt) : null;
  const revoked = row.revokedAt ? displayDateTime(row.revokedAt) : null;
  const alternative =
    row.nextAction === 'wait_for_provider' || row.nextAction === 'fix_or_use_alternative'
      ? alternativePath(row.connector)
      : null;

  return (
    <li className="reg-row">
      <div className="reg-row-head">
        <div>
          <b>{providerLabel(row.provider, row.connector)}</b>
          <span className="reg-hint">{connectorLabel(row.connector)}</span>
        </div>
        <span className={`state-badge state-badge--${badge}`}>
          {connectionStatusLabel(row.status)}
        </span>
      </div>

      {row.nextAction !== 'none' ? (
        <p className="reg-hint">{nextActionLabel(row.nextAction)}</p>
      ) : null}
      {alternative ? (
        <p className="reg-hint">
          {alternative.text}
          {alternative.href ? <a href={alternative.href}> 파일 가져오기 열기</a> : null}
        </p>
      ) : null}
      {row.status === 'error' && row.statusReason ? (
        <p className="reg-hint">오류 코드 · {row.statusReason}</p>
      ) : null}
      {row.status === 'revoked' && revoked ? (
        <p className="reg-hint">해제한 시각 · {revoked}. 이전 수신 기록은 남아 있습니다.</p>
      ) : null}
      <p className="reg-hint">{row.externalRefSet ? '외부 번호 등록됨' : '외부 번호 미등록'}</p>

      {/* 🔒 시각을 못 읽으면(형식 오류) '수신 기록 없음' 이 아니라 '시각 확인 불가' 다. 두 사실은 다르다. */}
      {row.lastReceivedAt ? (
        <p className="reg-hint">마지막 수신 · {lastReceived ?? '시각 확인 불가'}</p>
      ) : (
        <p className="reg-hint">수신 기록 없음</p>
      )}
      {row.receivedEventCount > 0 ? (
        <p className="reg-hint">
          수신 {row.receivedEventCount}건
          {row.quarantinedEventCount > 0
            ? ` · 집계 제외 ${row.quarantinedEventCount}건 (품질 기준에 못 미쳐 마진 집계에서 뺀 수신)`
            : ''}
        </p>
      ) : null}

      {canManage && panel === 'none' ? (
        <div className="reg-row-commit">
          {row.status === 'revoked' ? (
            <button type="button" className="button secondary" onClick={onReconnect}>
              다시 연결
            </button>
          ) : (
            <>
              <button
                type="button"
                className="button secondary"
                onClick={() => {
                  setDraft('');
                  setPanel('edit');
                }}
              >
                번호 수정
              </button>
              <button type="button" className="button secondary" onClick={() => setPanel('revoke')}>
                연결 해제
              </button>
            </>
          )}
        </div>
      ) : null}

      {canManage && panel === 'edit' ? (
        <form
          onSubmit={async (event) => {
            event.preventDefault();
            if (pending) return;
            setPending(true);
            const ok = await onEdit(draft);
            setPending(false);
            if (ok) setPanel('none');
          }}
        >
          <div className="field">
            <label htmlFor={`edit-${row.connectionId}`}>
              {row.connector === 'pos' ? '가맹점 번호' : '계정 또는 위치 번호'}
            </label>
            <input
              id={`edit-${row.connectionId}`}
              type="text"
              value={draft}
              maxLength={120}
              autoComplete="off"
              onChange={(e) => setDraft(e.target.value)}
            />
            <small>
              저장하면 기존 번호를 바꿉니다. 비워서 저장하면 번호를 지웁니다.
              {active
                ? ' 확인이 끝난 연결은 다시 확인할 때까지 자료를 받지 않습니다.'
                : ''}
            </small>
          </div>
          <div className="reg-row-commit">
            <button type="submit" className="button primary" disabled={pending}>
              저장
            </button>
            <button type="button" className="button secondary" onClick={() => setPanel('none')}>
              취소
            </button>
          </div>
        </form>
      ) : null}

      {canManage && panel === 'revoke' ? (
        <div role="group" aria-label="연결 해제 확인">
          <p>
            해제하면 이 연결로는 더 이상 자료를 받지 않습니다. 이미 받은 자료와 기록은 남습니다.
            공급자 쪽 권한은 이 화면에서 회수되지 않으므로, 공급자 설정에서도 이 서비스의 접근을
            해제해 주세요.
          </p>
          <div className="reg-row-commit">
            <button
              type="button"
              className="button primary"
              disabled={pending}
              onClick={async () => {
                if (pending) return;
                setPending(true);
                const ok = await onRevoke();
                setPending(false);
                if (ok) setPanel('none');
              }}
            >
              해제 확인
            </button>
            <button type="button" className="button secondary" onClick={() => setPanel('none')}>
              취소
            </button>
          </div>
        </div>
      ) : null}
    </li>
  );
}
