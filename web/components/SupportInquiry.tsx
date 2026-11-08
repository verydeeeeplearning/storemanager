'use client';

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';

import { pickDefaultStore } from '@/lib/staff-store';
import {
  MESSAGE_MAX,
  SUBJECT_MAX,
  inquiryDestination,
  inquiryDraftIssues,
  inquiryOutcome,
  inquiryOutcomeCopy,
  parseInquiryDetail,
  parseInquiryList,
  roleLabel,
  type InquiryDetail,
  type InquiryOutcome,
  type InquiryThread,
} from '@/lib/support-inquiry';

/**
 * `G3` 고객지원·문의 본문 — 점주(`/support`)와 직원(`/work/support`)이 **같은 코드**를 쓴다.
 *
 * 🔒 **두 벌로 쓰지 않는다.** 같은 값을 만드는 경로가 둘이면 테스트는 대개 한쪽만 타고,
 *    그중 하나는 반드시 403 을 빈 목록으로 접는다([[upsert-tests-half-the-code]]).
 *    다른 것은 **매장을 고르는 방식뿐**이라 그것만 주입받는다.
 *
 * 🔒 **수신자 선택 UI 를 만들지 않는다.** 백엔드 `inquiry_target_for` 가 역할로 정한다 —
 *    고르게 해 놓고 서버가 무시하면 사용자는 고른 적 없는 곳으로 갔다고 느낀다.
 *    대신 **어디로 가는지 알려만 준다.**
 */

type Load =
  | { kind: 'loading' }
  | { kind: 'nostore' }
  | { kind: 'failed' }
  | { kind: 'denied' }
  | { kind: 'ok'; threads: InquiryThread[] };

const STATUS_LABEL: Readonly<Record<string, string>> = {
  received: '접수',
  assigned: '담당 배정',
  answered: '답변 완료 · 고객 확인 대기',
  customer_confirmed: '고객 확인 · 종결 대기',
  closed: '종결',
  reopened: '재오픈 · 담당 배정 대기',
};

function newIdempotencyKey(): string {
  try {
    return `support:${crypto.randomUUID()}`;
  } catch {
    return `support:${Date.now()}`;
  }
}

type SupportInquiryProps = {
  role: string;
  actorId: string | null;
  storeId?: string | null;
};

export function SupportInquiry(props: SupportInquiryProps) {
  if (props.storeId === undefined) {
    return <SupportInquiryAutoStore key={`${props.actorId ?? 'unknown'}:${props.role}`} role={props.role} actorId={props.actorId} />;
  }
  if (props.storeId === null) {
    return <p className="shell-warn">선택된 매장이 없어 문의를 작성할 수 없습니다. 문의할 매장을 먼저 선택해 주세요.</p>;
  }
  return (
    <SupportInquirySession
      key={`${props.actorId ?? 'unknown'}:${props.role}:${props.storeId}`}
      role={props.role}
      actorId={props.actorId}
      storeId={props.storeId}
    />
  );
}

function SupportInquiryAutoStore(props: Omit<SupportInquiryProps, 'storeId'>) {
  const [scope, setScope] = useState<{ kind: 'loading' } | { kind: 'failed' } | { kind: 'nostore' } | { kind: 'ready'; storeId: string }>({ kind: 'loading' });
  useEffect(() => {
    const controller = new AbortController();
    void fetch('/api/stores', { cache: 'no-store', signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error('stores');
        const payload: unknown = await response.json();
        if (!payload || typeof payload !== 'object' || !Array.isArray((payload as { items?: unknown }).items)) throw new Error('stores');
        if (controller.signal.aborted) return;
        const storeId = pickDefaultStore(payload);
        setScope(storeId ? { kind: 'ready', storeId } : { kind: 'nostore' });
      })
      .catch(() => { if (!controller.signal.aborted) setScope({ kind: 'failed' }); });
    return () => controller.abort();
  }, []);
  if (scope.kind === 'loading') return <p role="status" aria-busy="true">문의할 매장을 확인하고 있습니다.</p>;
  if (scope.kind === 'failed') return <p className="shell-warn">소속 매장을 확인하지 못했습니다. 연결 상태를 확인한 뒤 화면을 다시 열어 주세요.</p>;
  if (scope.kind === 'nostore') return <p className="shell-warn">소속된 매장이 없어 문의를 작성할 수 없습니다. 매장 배정 후 이용할 수 있습니다.</p>;
  return <SupportInquirySession key={`${props.actorId ?? 'unknown'}:${props.role}:${scope.storeId}`} {...props} storeId={scope.storeId} />;
}

type InquiryCommand = { storeId: string; subject: string; message: string; idempotencyKey: string };

const HYDRATING = Symbol('support-storage-hydrating');
const UNAVAILABLE = Symbol('support-storage-unavailable');
const STORAGE_CHANGED = 'storeos:support-storage-changed';

function subscribeStorage(listener: () => void): () => void {
  window.addEventListener('storage', listener);
  window.addEventListener(STORAGE_CHANGED, listener);
  return () => {
    window.removeEventListener('storage', listener);
    window.removeEventListener(STORAGE_CHANGED, listener);
  };
}
function readStorage(key: string): string | null | typeof UNAVAILABLE {
  try { return sessionStorage.getItem(key); } catch { return UNAVAILABLE; }
}
function writeStorage(key: string, value: string | null) {
  if (value === null) sessionStorage.removeItem(key);
  else sessionStorage.setItem(key, value);
  // Browser storage events do not notify their own tab.
  window.dispatchEvent(new Event(STORAGE_CHANGED));
}
function useStoredValue(key: string) {
  return useSyncExternalStore<string | null | typeof UNAVAILABLE | typeof HYDRATING>(
    subscribeStorage, () => readStorage(key), () => HYDRATING,
  );
}

function restoreCommand(raw: string | null, storeId: string): InquiryCommand | null {
  if (raw === null) return null;
  const value: unknown = JSON.parse(raw);
  if (!value || typeof value !== 'object') throw new Error('invalid saved inquiry');
  const saved = value as Record<string, unknown>;
  if (saved.storeId !== storeId || typeof saved.subject !== 'string' || typeof saved.message !== 'string'
    || typeof saved.idempotencyKey !== 'string' || !saved.idempotencyKey.trim() || saved.idempotencyKey.length > 200
    || inquiryDraftIssues({ subject: saved.subject, message: saved.message }).length > 0) throw new Error('invalid saved inquiry');
  return { storeId, subject: saved.subject, message: saved.message, idempotencyKey: saved.idempotencyKey };
}

function SupportInquirySession({
  role,
  actorId,
  storeId,
}: {
  role: string;
  /** 검증된 세션의 actor. 🔒 목록에서 "내 것"을 가르는 유일한 근거다. */
  actorId: string | null;
  /** Resolve store selection before mounting this scoped editor. */
  storeId: string;
}) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  /*
    🔴 **적던 문의가 새로고침·뒤로가기에 아무 경고 없이 사라졌다** (리뷰 A-16).
       본문은 자유 서술이라 길게 적은 것을 통째로 잃는다. 나가기 전 확인도 없었다.
    🔒 묻지 않고 **잃지 않게** 만든다 — `beforeunload` 는 SPA 뒤로가기에 걸리지도 않고,
       띄우는 문구도 브라우저가 정한다.
  */
  const draftScope = `support:${actorId ?? 'unknown'}:${role}:${storeId}`;
  const commandStorageKey = `${draftScope}:command`;
  const subjectKey = `draft:${draftScope}:subject`;
  const messageKey = `draft:${draftScope}:message`;
  const subjectSnapshot = useStoredValue(subjectKey);
  const messageSnapshot = useStoredValue(messageKey);
  const commandSnapshot = useStoredValue(commandStorageKey);
  const subject = typeof subjectSnapshot === 'string' ? subjectSnapshot : '';
  const message = typeof messageSnapshot === 'string' ? messageSnapshot : '';
  const setSubject = (value: string) => writeStorage(subjectKey, value || null);
  const setMessage = (value: string) => writeStorage(messageKey, value || null);
  const clearSubject = () => writeStorage(subjectKey, null);
  const clearMessage = () => writeStorage(messageKey, null);
  const [sending, setSending] = useState(false);
  const sendGuard = useRef(false);
  const [storageWriteProblem, setStorageProblem] = useState(false);
  let pendingCommand: InquiryCommand | null = null;
  let corruptCommand = false;
  if (typeof commandSnapshot === 'string') {
    try { pendingCommand = restoreCommand(commandSnapshot, storeId); }
    catch { corruptCommand = true; }
  }
  const snapshots = [subjectSnapshot, messageSnapshot, commandSnapshot];
  const commandReady = !snapshots.includes(HYDRATING);
  const storageProblem = storageWriteProblem || corruptCommand || snapshots.includes(UNAVAILABLE);
  const [outcome, setOutcome] = useState<InquiryOutcome | null>(null);
  const [detail, setDetail] = useState<InquiryDetail | null>(null);
  const [detailState, setDetailState] = useState<'idle' | 'loading' | 'failed'>('idle');
  const [reply, setReply] = useState('');
  const [actionBusy, setActionBusy] = useState(false);
  const actionKeys = useRef(new Map<string, string>());

  const destination = inquiryDestination(role);

  async function loadDetail(thread: InquiryThread) {
    if (!storeId) return;
    setDetailState('loading');
    const reference = thread.caseNumber ?? thread.id;
    try {
      const response = await fetch(
        `/api/inquiries/${encodeURIComponent(reference)}?storeId=${encodeURIComponent(storeId)}`,
        { cache: 'no-store' },
      );
      const parsed = parseInquiryDetail(await response.json().catch(() => null), actorId);
      if (!response.ok || !parsed) throw new Error('inquiry-detail');
      setDetail(parsed);
      setDetailState('idle');
    } catch {
      setDetail(null);
      setDetailState('failed');
    }
  }

  async function mutateDetail(action: 'assign' | 'reply' | 'confirm' | 'close' | 'reopen') {
    if (!storeId || !detail || detail.thread.version === null || actionBusy) return;
    const message = reply.trim();
    if ((action === 'reply' || action === 'reopen') && !message) return;
    setActionBusy(true);
    try {
      const reference = detail.thread.caseNumber ?? detail.thread.id;
      const commandFingerprint = `${detail.thread.id}:${action}:${detail.thread.version}:${message}`;
      const commandKey = actionKeys.current.get(commandFingerprint) ?? newIdempotencyKey();
      actionKeys.current.set(commandFingerprint, commandKey);
      const body = {
        expectedVersion: detail.thread.version,
        idempotencyKey: commandKey,
        ...(action === 'reply' || action === 'reopen' ? { message } : {}),
      };
      const response = await fetch(
        `/api/inquiries/${encodeURIComponent(reference)}/${action}?storeId=${encodeURIComponent(storeId)}`,
        {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(body),
        },
      );
      const parsed = parseInquiryDetail(await response.json().catch(() => null), actorId);
      if (!response.ok || !parsed) throw new Error('inquiry-mutation');
      setDetail(parsed);
      setReply('');
      actionKeys.current.delete(commandFingerprint);
      await loadThreads(storeId);
    } catch {
      setOutcome({ kind: 'failed' });
    } finally {
      setActionBusy(false);
    }
  }

  const loadThreads = useCallback(
    async (store: string, signal?: AbortSignal) => {
      try {
        const response = await fetch(
          `/api/inquiries?storeId=${encodeURIComponent(store)}`,
          { cache: 'no-store', signal },
        );
        if (signal?.aborted) return;
        // 🔒 403 은 "문의가 없다" 가 아니다 — 이 매장에서 쓸 수 없다는 뜻이다.
        if (response.status === 403) {
          setLoad({ kind: 'denied' });
          return;
        }
        if (!response.ok) {
          setLoad({ kind: 'failed' });
          return;
        }
        const threads = parseInquiryList(await response.json().catch(() => null), actorId);
        if (signal?.aborted) return;
        setLoad(threads === null ? { kind: 'failed' } : { kind: 'ok', threads });
      } catch {
        if (!signal?.aborted) setLoad({ kind: 'failed' });
      }
    },
    [actorId],
  );

  useEffect(() => {
    if (!storeId) return;
    const controller = new AbortController();
    void loadThreads(storeId, controller.signal);
    return () => controller.abort();
  }, [loadThreads, storeId]);

  const visibleDraft = pendingCommand ?? { subject, message };
  const issues = inquiryDraftIssues(visibleDraft);
  const formLocked = sending || pendingCommand !== null || !commandReady || storageProblem;
  const canSend = Boolean(actorId) && commandReady && !storageProblem && issues.length === 0 && !sending;

  async function send() {
    if (!canSend || sendGuard.current) return;
    sendGuard.current = true;
    setSending(true);
    setOutcome(null);
    let command: InquiryCommand;
    try {
      command = restoreCommand(sessionStorage.getItem(commandStorageKey), storeId) ?? {
        storeId, subject: subject.trim(), message: message.trim(), idempotencyKey: newIdempotencyKey(),
      };
      // Persist exact request bytes before transport, including across refresh.
      writeStorage(commandStorageKey, JSON.stringify(command));
    } catch {
      setStorageProblem(true);
      setOutcome({ kind: 'storage_unavailable' });
      sendGuard.current = false;
      setSending(false);
      return;
    }
    try {
      const response = await fetch('/api/inquiries', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(command),
      });
      const result = inquiryOutcome(
        response.status,
        await response.json().catch(() => null),
      );
      setOutcome(result.kind === 'failed' ? { kind: 'unconfirmed' } : result);
      if (result.kind === 'sent' || result.kind === 'unassigned') {
        // 🔒 보낸 글은 임시 보관에서도 지운다 — 안 지우면 다음 방문에 되살아나
        //    두 번 보낸 것처럼 보인다.
        try {
          clearSubject();
          clearMessage();
          writeStorage(commandStorageKey, null);
        } catch { setStorageProblem(true); }
        await loadThreads(storeId);
      } else if (['invalid', 'denied', 'signed_out', 'gated'].includes(result.kind)) {
        // These responses reject this request before intake. Keep its text editable.
        try {
          setSubject(command.subject); setMessage(command.message);
          writeStorage(commandStorageKey, null);
        } catch { setStorageProblem(true); }
      }
    } catch {
      setOutcome({ kind: 'unconfirmed' });
    } finally {
      sendGuard.current = false;
      setSending(false);
    }
  }

  const displayedOutcome = outcome ?? (storageProblem ? { kind: 'storage_unavailable' } as const
    : pendingCommand ? { kind: 'unconfirmed' } as const : null);
  const copy = displayedOutcome ? inquiryOutcomeCopy(displayedOutcome) : null;
  const canAssign = Boolean(
    detail && detail.thread.toRole === role && detail.thread.toRole !== 'platform',
  );

  return (
    <>
      <section className="staff-card">
        <h2 className="staff-card-title">문의하기</h2>
        {role === 'hq_admin' ? (
          <p className="shell-warn">
            플랫폼 지원 담당자가 아직 연결되지 않았습니다. 문의를 저장할 수 있지만 답변 일정은 확정되지 않았습니다.
          </p>
        ) : destination ? (
          <p className="reg-hint">
            보낸 문의는 <strong>{destination}</strong>에게 전달됩니다.
          </p>
        ) : (
          /* 🔒 목적지를 모를 때는 지어내지 않는다 — 틀린 안내가 안내 없음보다 나쁘다. */
          <p className="reg-hint">문의는 담당자에게 전달됩니다.</p>
        )}

        {load.kind === 'nostore' ? (
          <p className="shell-warn">
            소속된 매장이 없어 문의를 보낼 수 없습니다. 매장에 배정된 뒤 다시 시도해 주세요.
          </p>
        ) : (
          <div className="support-form">
            <label htmlFor="inquiry-subject">제목</label>
            <input
              id="inquiry-subject"
              value={visibleDraft.subject}
              disabled={formLocked}
              maxLength={SUBJECT_MAX}
              onChange={(event) => {
                if (formLocked) return;
                try { setSubject(event.target.value); } catch { setStorageProblem(true); setOutcome({ kind: 'storage_unavailable' }); }
              }}
              placeholder="예) 근태 정정이 반영되지 않습니다"
            />

            <label htmlFor="inquiry-message">문의 내용</label>
            <textarea
              id="inquiry-message"
              rows={6}
              value={visibleDraft.message}
              disabled={formLocked}
              maxLength={MESSAGE_MAX}
              onChange={(event) => {
                if (formLocked) return;
                try { setMessage(event.target.value); } catch { setStorageProblem(true); setOutcome({ kind: 'storage_unavailable' }); }
              }}
              placeholder="언제, 어느 화면에서, 무엇을 하려 했는지 적어 주시면 빠르게 확인할 수 있습니다."
            />

            {/*
              🔒 무엇이 부족한지 말한다. 버튼만 잠그면 사용자는 이유를 모른다.
              🔴 **그런데 `subject + message !== ''` 조건이 그 말을 처음에만 감췄다** —
                 폼을 막 연 사람은 버튼이 비활성인 것만 보고 사유는 못 봤다. 리뷰 A-12 가
                 잰 것이 정확히 그 순간이다(*"빈 폼 → disabled, 제목만 → disabled, 두 단계의
                 안내가 동일"*). 사용자가 가장 모르는 시점에 안내가 없었다.
              🔒 그리고 `aria-describedby` 로 **버튼에 잇는다** — 옆에 글자가 있는 것과
                 그 글자가 이 버튼의 설명인 것은 다른 사실이고, 낭독기는 후자만 읽는다.
            */}
            {issues.length > 0 ? (
              <ul className="support-issues" id="support-send-issues">
                {issues.map((issue) => (
                  <li key={issue}>{issue}</li>
                ))}
              </ul>
            ) : null}

            <div className="support-actions">
              <button
                className="button"
                type="button"
                disabled={!canSend}
                aria-describedby={issues.length > 0 ? 'support-send-issues' : undefined}
                data-busy={sending ? 'true' : undefined}
                onClick={() => void send()}
              >
                {sending ? '보내는 중…' : pendingCommand ? '원래 문의 접수 결과 확인' : '문의 보내기'}
              </button>
            </div>

            {pendingCommand && <p className="reg-hint">접수 결과를 확인한 뒤 새 문의를 작성할 수 있습니다. 확인 전에는 제출한 내용을 그대로 보관합니다.</p>}
            {storageProblem && copy?.tone === 'good' && <p className="shell-warn">접수는 확인됐지만 임시 기록을 정리하지 못했습니다. 문의 내역에서 사건번호를 확인해 주세요.</p>}

            {copy ? (
              <p className={copy.tone === 'good' ? 'reg-hint' : 'shell-warn'} role="status">
                {copy.text}
              </p>
            ) : null}
          </div>
        )}
      </section>

      <section className="staff-card">
        <h2 className="staff-card-title">문의 내역</h2>
        {load.kind === 'loading' ? (
          <p className="surface-state--busy" role="status" aria-busy="true">문의 내역을 불러오는 중입니다.</p>
        ) : load.kind === 'denied' ? (
          <p className="shell-warn">
            이 매장의 문의를 볼 권한이 없습니다. 선택한 매장을 확인해 주세요.
          </p>
        ) : load.kind === 'failed' ? (
          /* 🔒 "못 읽음"과 "없음"을 같게 그리지 않는다 — 보낸 문의가 사라진 것으로 보인다. */
          <p className="shell-warn">
            문의 내역을 불러오지 못했습니다. 내역이 없는 것이 아니라 확인하지 못한 것입니다.
          </p>
        ) : load.kind === 'nostore' ? (
          <p className="reg-hint">매장 배정 후 이용할 수 있습니다.</p>
        ) : load.threads.length === 0 ? (
          <p className="reg-hint">아직 보낸 문의가 없습니다.</p>
        ) : (
          <ul className="gate-list">
            {load.threads.map((thread) => (
              <li className="gate-row" key={thread.id}>
                <div className="support-thread">
                  <button
                    className="link-button"
                    type="button"
                    onClick={() => void loadDetail(thread)}
                  >
                    {thread.caseNumber ?? thread.id}: {thread.subject}
                  </button>
                  {/* 🔒 목록에는 **내 역할 앞으로 온 남의 문의도** 섞여 온다
                      (`list_inquiries` 가 `actor_id=나 OR to_role=내 역할`). 방향을 안
                      적으면 점주가 자기가 쓴 적 없는 문의를 보고 혼란스러워한다. */}
                  <span>
                    {thread.mine
                      ? `내가 보냄 → ${roleLabel(thread.toRole)}`
                      : `${roleLabel(thread.fromRole)} 문의`}
                    {` · ${STATUS_LABEL[thread.status] ?? '상태 확인 필요'}`}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        )}
        {detailState === 'loading' ? (
          <p className="surface-state--busy" role="status" aria-busy="true">사건 내역을 불러오는 중입니다.</p>
        ) : detailState === 'failed' ? (
          <p className="shell-warn" role="status">사건 내역을 확인하지 못했습니다. 목록에서 다시 선택해 주세요.</p>
        ) : detail ? (
          <section className="support-detail" aria-label="문의 상세">
            <h3>{detail.thread.caseNumber ?? detail.thread.id}</h3>
            <p className="reg-hint">
              현재 상태: {STATUS_LABEL[detail.thread.status] ?? detail.thread.status}
            </p>
            <ul className="gate-list">
              {detail.messages.map((item) => (
                <li className="gate-row" key={item.id}>
                  <div className="support-thread">
                    <span>{roleLabel(item.actorRole)}</span>
                    <p>{item.body}</p>
                  </div>
                </li>
              ))}
            </ul>
            {canAssign && (detail.thread.status === 'received' || detail.thread.status === 'reopened') ? (
              <button className="button" type="button" disabled={actionBusy} onClick={() => void mutateDetail('assign')}>
                {actionBusy ? '처리 중…' : '내게 배정'}
              </button>
            ) : null}
            {detail.thread.status === 'assigned' && detail.thread.assignedActorId === actorId ? (
              <div className="support-form">
                <label htmlFor="inquiry-reply">답변</label>
                <textarea
                  id="inquiry-reply"
                  rows={4}
                  value={reply}
                  maxLength={MESSAGE_MAX}
                  onChange={(event) => setReply(event.target.value)}
                  placeholder="확인한 내용과 다음 조치를 적어 주세요."
                />
                <button className="button" type="button" disabled={actionBusy || !reply.trim()} onClick={() => void mutateDetail('reply')}>
                  {actionBusy ? '처리 중…' : '답변 등록'}
                </button>
              </div>
            ) : null}
            {detail.thread.mine && detail.thread.status === 'answered' ? (
              <button className="button" type="button" disabled={actionBusy} onClick={() => void mutateDetail('confirm')}>
                {actionBusy ? '처리 중…' : '답변 확인'}
              </button>
            ) : null}
            {detail.thread.mine && detail.thread.status === 'closed' ? (
              <div className="support-form">
                <label htmlFor="inquiry-reopen">다시 여는 이유</label>
                <textarea
                  id="inquiry-reopen"
                  rows={3}
                  value={reply}
                  maxLength={MESSAGE_MAX}
                  onChange={(event) => setReply(event.target.value)}
                  placeholder="아직 해결되지 않은 내용을 적어 주세요. 담당자가 다시 배정됩니다."
                />
                <button className="button secondary" type="button" disabled={actionBusy || !reply.trim()} onClick={() => void mutateDetail('reopen')}>
                  {actionBusy ? '처리 중…' : '다시 열기'}
                </button>
              </div>
            ) : null}
            {detail.thread.status === 'customer_confirmed' && detail.thread.assignedActorId === actorId ? (
              <button className="button" type="button" disabled={actionBusy} onClick={() => void mutateDetail('close')}>
                {actionBusy ? '처리 중…' : '문의 종결'}
              </button>
            ) : null}
          </section>
        ) : (
          <p className="reg-hint">사건번호를 선택하면 답변과 처리 상태를 확인할 수 있습니다.</p>
        )}
      </section>
    </>
  );
}
