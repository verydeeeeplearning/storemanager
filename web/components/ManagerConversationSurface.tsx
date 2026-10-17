'use client';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';

import type { components } from '@/lib/api/generated';
import { displayDateTime, displayDateWeekday } from '@/lib/display-date';
import { isInAppLeave, registerLeaveGuard } from '@/lib/leave-guard';
import {
  DISMISSED_LABEL,
  INTENT_KIND_LABELS,
  PROCESSING_DELAYED_NOTICE,
  completionCriterion,
  confirmLabel,
  conversationTimeline,
  hasItems,
  intentCardLabel,
  intentConfirmationItems,
  intentReviewDrafts,
  intentReviewGroups,
  managerSurfaceError,
  mergeMessagePages,
  messageIsWorking,
  newPendingMessage,
  pageReportsDelay,
  restoredIntentOutcomes,
  sendFailureState,
  type ConversationMessage,
  type IntentDraft,
  type IntentOutcome,
  type ManagerConversationsLoad,
  type ManagerSurfaceError,
  type PendingMessage,
} from '@/lib/manager-conversation-view';
import { useUnsavedGuard } from '@/lib/use-unsaved-guard';
import { ManagerQuestionsPanel } from '@/components/ManagerQuestionsPanel';

type Conversation = components['schemas']['ManagerConversationDetailDTO'];
type Store = { id: string; name: string };
type CallResult = { ok: boolean; status: number; payload: unknown };

type Review = {
  drafts: IntentDraft[] | null;
  loadError: ManagerSurfaceError | null;
  confirmError: ManagerSurfaceError | null;
  outcomes: Record<string, IntentOutcome>;
  /** 이 화면에서 방금 '접수하지 않음' 을 고른 초안. 새로고침 뒤에는 서버 `review_state` 가 정본이다. */
  dismissed: Record<string, true>;
  busy: boolean;
};

const POLL_MS = 3000;
const MAX_POLLS = 60;
/** 이력은 페이지당 100건이고, 화면 한 번에 최대 10페이지(1,000건)까지 이어 읽는다. */
const PAGE_LIMIT = 100;
const MAX_PAGES = 10;
/** 한글 1자는 UTF-8 3바이트다. 600자 × 3 = 1,800바이트로 BFF 상한(2,000바이트) 안이다. */
const MAX_MESSAGE_CHARS = 600;

async function call(path: string, init?: RequestInit): Promise<CallResult> {
  try {
    const response = await fetch(path, { cache: 'no-store', ...init });
    const payload: unknown = await response.json().catch(() => null);
    return { ok: response.ok, status: response.status, payload };
  } catch {
    // 응답을 받지 못했다. 서버가 접수했는지 알 수 없는 상태다.
    return { ok: false, status: 0, payload: null };
  }
}

function postJson(path: string, body: unknown): Promise<CallResult> {
  return call(path, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
  });
}

type History =
  | { messages: ConversationMessage[]; delayed: boolean }
  | { error: ManagerSurfaceError };

/** 대화 이력 전체를 커서로 이어 읽는다. 상류는 sequence 오름차순으로 준다. */
async function loadHistory(conversationId: string): Promise<History> {
  const pages: ConversationMessage[][] = [];
  let delayed = false;
  let cursor: string | null = null;
  for (let page = 0; page < MAX_PAGES; page += 1) {
    const query = new URLSearchParams({ limit: String(PAGE_LIMIT) });
    if (cursor) query.set('cursor', cursor);
    const result = await call(`/api/manager/conversations/${conversationId}/messages?${query}`);
    if (!result.ok || !hasItems<ConversationMessage>(result.payload)) {
      return { error: managerSurfaceError(result.status, result.payload) };
    }
    pages.push(result.payload.items);
    delayed ||= pageReportsDelay(result.payload);
    cursor = result.payload.next_cursor ?? null;
    // 마지막 페이지가 빈 목록일 수 있다. 빈 페이지에서 멈춘다.
    if (!cursor || result.payload.items.length === 0) break;
  }
  return { messages: mergeMessagePages(pages), delayed };
}

type Snapshot = { detail: CallResult; history: History };

async function loadSnapshot(conversationId: string): Promise<Snapshot> {
  const [detail, history] = await Promise.all([
    call(`/api/manager/conversations/${conversationId}`),
    loadHistory(conversationId),
  ]);
  return { detail, history };
}

function ErrorNotice({ error }: { error: ManagerSurfaceError }) {
  return (
    <p className="mgr-notice" role="alert" data-kind={error.kind}>
      {error.message}
    </p>
  );
}

const DRAFT_LEAVE_NOTICE =
  '보내지 않은 메시지가 있어요. 이 화면을 떠나거나 매장을 바꾸면 이 내용은 사라지고 다른 대화로 옮겨지지 않아요. 계속할까요?';
const PENDING_LEAVE_NOTICE =
  '접수 여부를 아직 확인하지 못한 메시지가 있어요. 이 화면을 떠나거나 매장을 바꾸면 여기서 다시 확인할 수 없어요. 계속할까요?';
const REFUSED_LEAVE_NOTICE =
  '접수되지 않은 메시지가 있어요. 이 화면을 떠나거나 매장을 바꾸면 그 내용을 여기서 다시 보낼 수 없어요. 계속할까요?';

/** 이 화면을 떠나면 잃는 것을 설명하는 문장. 잃을 것이 없으면 `null`. */
export function leaveNotice(
  draft: string,
  pending: readonly Pick<PendingMessage, 'state'>[],
): string | null {
  if (draft.trim()) return DRAFT_LEAVE_NOTICE;
  if (pending.some((item) => item.state !== 'not_received')) return PENDING_LEAVE_NOTICE;
  return pending.length > 0 ? REFUSED_LEAVE_NOTICE : null;
}

export function ManagerConversationSurface({
  initial,
  store,
  stores,
}: {
  initial: ManagerConversationsLoad;
  store: Store | null;
  stores?: readonly Store[];
}) {
  const initialConversation =
    initial.ok && hasItems<Conversation>(initial.page)
      ? (initial.page.items.find((item) => store && item.store_ids.includes(store.id)) ?? null)
      : null;
  const loadError = initial.ok ? null : managerSurfaceError(initial.status, initial.payload);
  const [conversation, setConversation] = useState<Conversation | null>(initialConversation);
  const [startError, setStartError] = useState<ManagerSurfaceError | null>(null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [historyError, setHistoryError] = useState<ManagerSurfaceError | null>(null);
  const [delayed, setDelayed] = useState(false);
  const [pending, setPending] = useState<PendingMessage[]>([]);
  const [draft, setDraft] = useState('');
  const [showOlder, setShowOlder] = useState(false);
  // The display store may be a cookie fallback. Only this blank-first selector
  // represents an explicit choice for a conversation spanning several stores.
  const [selectedStoreId, setSelectedStoreId] = useState('');
  const [sendError, setSendError] = useState<ManagerSurfaceError | null>(null);
  const [starting, setStarting] = useState(false);
  const [reviews, setReviews] = useState<Record<string, Review>>({});
  const [polls, setPolls] = useState(0);
  // 대화 시작 응답이 유실돼도 다시 누르면 같은 요청으로 수렴한다.
  const startKey = useRef<string | null>(null);
  // Canonical exact reviews keep their first key after a lost acceptance response.
  const confirmKeys = useRef(new Map<string, string>());
  const input = useRef<HTMLTextAreaElement | null>(null);

  const apply = useCallback((snapshot: Snapshot) => {
    if (snapshot.detail.ok) setConversation(snapshot.detail.payload as Conversation);
    if ('messages' in snapshot.history) {
      setMessages(snapshot.history.messages);
      setDelayed(snapshot.history.delayed);
      setHistoryError(null);
    } else {
      setHistoryError(snapshot.history.error);
    }
  }, []);

  const refresh = useCallback(
    async (conversationId: string) => apply(await loadSnapshot(conversationId)),
    [apply],
  );

  const conversationId = conversation?.conversation_id ?? null;
  useEffect(() => {
    if (!conversationId) return undefined;
    let alive = true;
    void loadSnapshot(conversationId).then((snapshot) => {
      if (alive) apply(snapshot);
    });
    return () => {
      alive = false;
    };
  }, [conversationId, apply]);

  const working = messages.some(messageIsWorking);
  // 회차(polls)가 바뀔 때마다 다음 확인을 예약한다. 조회가 실패해도 회차는 오르므로 멈추지 않는다.
  useEffect(() => {
    if (!conversationId || !working || polls >= MAX_POLLS) return undefined;
    let alive = true;
    const timer = setTimeout(() => {
      void loadSnapshot(conversationId).then((snapshot) => {
        if (!alive) return;
        apply(snapshot);
        setPolls((count) => count + 1);
      });
    }, POLL_MS);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [conversationId, working, polls, apply]);

  async function startConversation() {
    if (!store || starting) return;
    startKey.current ??= `manager-conversation-${crypto.randomUUID()}`;
    setStarting(true);
    const result = await postJson('/api/manager/conversations', {
      store_ids: [store.id],
      idempotency_key: startKey.current,
    });
    setStarting(false);
    if (!result.ok) {
      setStartError(managerSurfaceError(result.status, result.payload));
      return;
    }
    setStartError(null);
    await refresh((result.payload as { conversation_id: string }).conversation_id);
  }

  function updatePending(clientMessageId: string, next: PendingMessage | null) {
    setPending((items) =>
      next === null
        ? items.filter((item) => item.clientMessageId !== clientMessageId)
        : items.map((item) => (item.clientMessageId === clientMessageId ? next : item)),
    );
  }

  async function deliver(message: PendingMessage) {
    if (!conversation) return;
    updatePending(message.clientMessageId, { ...message, state: 'sending' });
    const result = await postJson(
      `/api/manager/conversations/${conversation.conversation_id}/messages`,
      {
        client_message_id: message.clientMessageId,
        message: message.text,
        expected_version: message.expectedVersion,
        idempotency_key: message.idempotencyKey,
        ...(message.selectedStoreId ? { selected_store_id: message.selectedStoreId } : {}),
      },
    );
    if (result.ok) {
      setSendError(null);
      updatePending(message.clientMessageId, null);
      setPolls(0);
      await refresh(conversation.conversation_id);
      return;
    }
    const error = managerSurfaceError(result.status, result.payload);
    setSendError(error);
    updatePending(message.clientMessageId, { ...message, state: sendFailureState(error) });
    if (result.status === 409) await refresh(conversation.conversation_id);
  }

  function retry(message: PendingMessage) {
    if (!conversation) return;
    if (message.state === 'unknown') {
      // 같은 ID, 같은 키, 같은 버전으로 다시 확인한다. 이미 접수됐다면 같은 영수증이 온다.
      void deliver(message);
      return;
    }
    // 접수되지 않은 메시지는 최신 대화 버전으로 새 요청을 만든다.
    const renewed = newPendingMessage(message.text, conversation.version, message.selectedStoreId);
    setPending((items) =>
      items.map((item) => (item.clientMessageId === message.clientMessageId ? renewed : item)),
    );
    void deliver(renewed);
  }

  const sending = pending.some((item) => item.state === 'sending');
  // PLAN68 U03: 매장을 바꾸거나 새로고침하면 이 화면의 미전송 초안과 접수 확인 대기가 사라진다.
  // 다른 매장의 대화로 옮기지 않으므로, 잃는 것이 있을 때만 먼저 묻는다.
  const leaveRisk = leaveNotice(draft, pending);
  useEffect(() => {
    if (!leaveRisk) return undefined;
    const release = registerLeaveGuard(() => leaveRisk);
    // 셸의 목적지 링크와 '오늘 화면' 링크도 이 화면을 떠나게 한다. 셸은 서버 컴포넌트라
    // 여기서 문서 단위로 링크 클릭을 먼저 받아 묻는다. 거절하면 이동하지 않는다.
    const onLinkClick = (event: MouseEvent) => {
      if (!isInAppLeave(event, new URL(window.location.href))) return;
      if (globalThis.confirm(leaveRisk)) return;
      event.preventDefault();
      event.stopPropagation();
    };
    document.addEventListener('click', onLinkClick, true);
    return () => {
      release();
      document.removeEventListener('click', onLinkClick, true);
    };
  }, [leaveRisk]);
  useUnsavedGuard(leaveRisk !== null);

  function send() {
    const text = draft.trim();
    if (!text || !conversation || sending) return;
    const message = newPendingMessage(text, conversation.version,
      conversation.store_ids.length > 1 && conversation.store_ids.includes(selectedStoreId)
        ? selectedStoreId : undefined);
    setPending((items) => [...items, message]);
    setDraft('');
    void deliver(message);
  }

  async function openReview(messageId: string) {
    setReviews((current) => ({
      ...current,
      [messageId]: {
        drafts: current[messageId]?.drafts ?? null,
        loadError: null,
        confirmError: null,
        outcomes: current[messageId]?.outcomes ?? {},
        dismissed: current[messageId]?.dismissed ?? {},
        busy: true,
      },
    }));
    const query = new URLSearchParams({ message_id: messageId });
    const result = await call(`/api/manager/intents?${query}`);
    const drafts = result.ok ? intentReviewDrafts(result.payload) : null;
    setReviews((current) => ({
      ...current,
      [messageId]: {
        ...current[messageId],
        drafts,
        outcomes: drafts ? restoredIntentOutcomes(result.payload, drafts) : {},
        loadError: result.ok && drafts !== null ? null
          : managerSurfaceError(result.ok ? 502 : result.status, result.payload),
        busy: false,
      },
    }));
  }

  async function confirm(messageId: string, drafts: IntentDraft[]) {
    if (drafts.length === 0 || reviews[messageId]?.busy) return;
    const items = intentConfirmationItems(drafts);
    const goalId = drafts[0].goal_id;
    const signature = `${messageId}:${JSON.stringify(items)}`;
    let key = confirmKeys.current.get(signature);
    if (!key) {
      key = goalId ? `manager-confirm-goal-${goalId}-${crypto.randomUUID()}`
        : `manager-confirm-${drafts[0].intent_id}-v${drafts[0].draft_version}`;
      confirmKeys.current.set(signature, key);
    }
    setReviews((current) => ({
      ...current,
      [messageId]: { ...current[messageId], busy: true, confirmError: null },
    }));
    const result = await postJson('/api/manager/intents/confirm', {
      items,
      idempotency_key: key,
    });
    setReviews((current) => {
      const review = current[messageId];
      if (!result.ok) {
        return {
          ...current,
          [messageId]: {
            ...review,
            busy: false,
            confirmError: managerSurfaceError(result.status, result.payload),
          },
        };
      }
      const outcomes = { ...review.outcomes };
      const received = (result.payload as { outcomes?: unknown } | null)?.outcomes;
      for (const outcome of Array.isArray(received) ? (received as IntentOutcome[]) : []) {
        outcomes[outcome.intent_id] = outcome;
      }
      return { ...current, [messageId]: { ...review, busy: false, confirmError: null, outcomes } };
    });
  }

  /**
   * U04 '접수하지 않음'. 다른 초안은 바꾸지 않는다. `edit` 이면 취소가 성공한 뒤에만 요약을
   * 입력창에 옮긴다(자동 전송하지 않는다). 원요청을 조용히 바꾸지 않고 새 발화로 고치기 위해서다.
   */
  async function dismiss(messageId: string, item: IntentDraft, edit: boolean) {
    setReviews((current) => ({
      ...current,
      [messageId]: { ...current[messageId], busy: true, confirmError: null },
    }));
    const result = await postJson('/api/manager/intents/dismiss', {
      intent_id: item.intent_id,
      draft_version: item.draft_version,
      expected_version: item.draft_version,
      preview_hash: item.preview_hash,
      // 같은 초안 버전의 재시도는 같은 키로 수렴한다.
      idempotency_key: `manager-dismiss-${item.intent_id}-v${item.draft_version}`,
    });
    if (!result.ok) {
      const error = managerSurfaceError(result.status, result.payload);
      setReviews((current) => ({
        ...current,
        [messageId]: { ...current[messageId], busy: false, confirmError: error },
      }));
      if (error.kind === 'conflict') {
        // 다른 변경이 먼저 반영됐다. 서버 상태를 다시 읽은 뒤, 화면이 바뀐 이유를 남긴다.
        await openReview(messageId);
        setReviews((current) => ({
          ...current,
          [messageId]: { ...current[messageId], confirmError: error },
        }));
      }
      return;
    }
    setReviews((current) => {
      const review = current[messageId];
      return {
        ...current,
        [messageId]: {
          ...review,
          busy: false,
          confirmError: null,
          dismissed: { ...review.dismissed, [item.intent_id]: true },
        },
      };
    });
    if (edit) {
      setDraft((current) => (current.trim() ? current : item.work_summary));
      input.current?.focus();
    }
  }

  if (!store) {
    return (
      <section className="mgr-panel" aria-labelledby="mgr-store-title">
        <h2 id="mgr-store-title">매장을 먼저 선택해 주세요</h2>
        <p className="reg-hint">매니저 대화는 매장 하나를 기준으로 시작해요.</p>
      </section>
    );
  }

  if (loadError) {
    return (
      <section className="mgr-panel" aria-labelledby="mgr-error-title">
        <h2 id="mgr-error-title">매니저 대화</h2>
        <ErrorNotice error={loadError} />
        <p className="actions">
          <Link className="button secondary" href="/today">
            오늘 화면으로 가기
          </Link>
        </p>
      </section>
    );
  }

  if (!conversation) {
    return (
      <section className="mgr-panel" aria-labelledby="mgr-start-title">
        <h2 id="mgr-start-title">{store.name} 매니저와 아직 대화한 적이 없어요</h2>
        <p className="reg-hint">
          대화를 시작하면 메시지가 서버에 저장되고, 다시 열어도 이어서 볼 수 있어요.
        </p>
        <ManagerQuestionsPanel store={store} />
        {startError ? <ErrorNotice error={startError} /> : null}
        <p className="actions">
          <button
            className="button"
            type="button"
            onClick={startConversation}
            disabled={starting}
            aria-busy={starting}
          >
            {starting
              ? '대화를 만드는 중이에요'
              : startError
                ? '대화 시작 다시 시도하기'
                : '대화 시작하기'}
          </button>
        </p>
      </section>
    );
  }

  const rows = conversationTimeline(messages, pending);
  const recentRows = rows.filter((row, index) => index >= rows.length - 6 || row.pending
    || (row.reviewMessageId && reviews[row.reviewMessageId]));
  const olderCount = rows.length - recentRows.length;
  const stoppedPolling = working && polls >= MAX_POLLS;

  return (
    <section className="mgr-panel" aria-labelledby="mgr-conversation-title">
      <h2 id="mgr-conversation-title">{conversation.store_ids.length > 1 ? '여러 매장의' : store.name} 매니저 대화</h2>
      <a className="button secondary" href="#mgr-input" onClick={() => input.current?.focus()}>메시지 쓰기</a>
      <ManagerQuestionsPanel store={store} />
      {historyError ? <ErrorNotice error={historyError} /> : null}
      {working && delayed ? (
        <p className="mgr-notice" role="status" data-kind="processing_delayed">
          {PROCESSING_DELAYED_NOTICE}
        </p>
      ) : null}
      {!historyError && rows.length === 0 ? (
        <p className="reg-hint">아직 보낸 메시지가 없어요. 맡기고 싶은 일을 적어 주세요.</p>
      ) : null}
      <form
        className="mgr-composer"
        onSubmit={(event) => {
          event.preventDefault();
          send();
        }}
      >
        {conversation.store_ids.length > 1 ? (
          <div className="field">
            <label htmlFor="mgr-message-store">이번 메시지의 매장</label>
            <select id="mgr-message-store" value={selectedStoreId}
              style={{ minWidth: 0, fontSize: '16px' }}
              onChange={(event) => setSelectedStoreId(event.target.value)}>
              <option value="">매장을 선택해 주세요</option>
              {(stores ?? [store]).filter((option) => conversation.store_ids.includes(option.id)).map((option) => (
                <option key={option.id} value={option.id}>{option.name}</option>
              ))}
            </select>
            <p className="reg-hint">매장을 고르지 않으면 매니저가 어느 매장인지 다시 확인합니다.</p>
          </div>
        ) : null}
        <label htmlFor="mgr-input">매니저에게 보낼 메시지</label>
        {/* Enter 는 줄바꿈이다. 전송은 이름 있는 버튼으로만 한다. */}
        <textarea
          ref={input}
          id="mgr-input"
          value={draft}
          maxLength={MAX_MESSAGE_CHARS}
          rows={3}
          onChange={(event) => setDraft(event.target.value)}
          placeholder="예: 오늘 상품별 마진 확인해 줘"
        />
        <button
          className="button"
          type="submit"
          disabled={sending || !draft.trim()}
          aria-busy={sending}
        >
          {sending ? '보내는 중이에요' : '보내기'}
        </button>
      </form>
      {olderCount > 0 && <button className="button secondary" type="button" aria-expanded={showOlder}
        aria-controls="mgr-history" onClick={() => setShowOlder(!showOlder)}>
        {showOlder ? '이전 대화 접기' : `이전 대화 ${olderCount}개 보기`}
      </button>}
      <ol id="mgr-history" className="mgr-timeline" aria-live="polite">
        {(showOlder ? rows : recentRows).map((row) => {
          const { pending: rowPending, reviewMessageId } = row;
          const review = reviewMessageId ? reviews[reviewMessageId] : undefined;
          const at = displayDateTime(row.at);
          return (
            <li key={row.key} className="mgr-message" data-role={row.role}>
              <p className="mgr-text">{row.text}</p>
              {at ? <p className="mgr-time">{at}</p> : null}
              {row.label ? (
                <p className="mgr-status" data-status={row.status ?? undefined}>
                  {row.label}
                </p>
              ) : null}
              {rowPending && rowPending.state !== 'sending' ? (
                <button className="button secondary" type="button" onClick={() => retry(rowPending)}>
                  {rowPending.state === 'unknown' ? '접수 여부 다시 확인하기' : '다시 보내기'}
                </button>
              ) : null}
              {reviewMessageId && !review?.drafts && !review?.busy ? (
                <button
                  className="button secondary"
                  type="button"
                  onClick={() => openReview(reviewMessageId)}
                >
                  {review?.loadError ? '맡길 내용 다시 불러오기' : '맡길 내용 확인하기'}
                </button>
              ) : null}
              {reviewMessageId && review ? (
                <IntentReviewList
                  review={review}
                  store={store}
                  stores={stores}
                  onConfirm={(item) => confirm(reviewMessageId, item)}
                  onDismiss={(item, edit) => dismiss(reviewMessageId, item, edit)}
                />
              ) : null}
            </li>
          );
        })}
      </ol>
      {rows.length > 0 && <a className="button secondary" href="#mgr-input" onClick={() => input.current?.focus()}>메시지 입력으로 돌아가기</a>}
      {stoppedPolling ? (
        <div className="mgr-notice" role="status">
          <p>자동 확인을 멈췄어요.</p>
          <button className="button secondary" type="button" onClick={() => setPolls(0)}>
            처리 상태 다시 확인하기
          </button>
        </div>
      ) : null}
      {sendError ? <ErrorNotice error={sendError} /> : null}
    </section>
  );
}

function IntentAction({
  item,
  outcome,
  dismissed,
  busy,
  grouped = false,
  onConfirm,
  onDismiss,
}: {
  item: IntentDraft;
  outcome: IntentOutcome | undefined;
  dismissed: boolean;
  busy: boolean;
  grouped?: boolean;
  onConfirm: (items: IntentDraft[]) => void;
  onDismiss: (item: IntentDraft, edit: boolean) => void;
}) {
  if (dismissed || item.review_state === 'dismissed') {
    return (
      <p className="mgr-status" data-status="dismissed">
        {DISMISSED_LABEL}
      </p>
    );
  }
  if (outcome) {
    const caseId = outcome.status === 'accepted' ? outcome.case_ids[0] : undefined;
    return (
      <p className="mgr-status" data-status={outcome.status}>
        {intentCardLabel(outcome)}
        {caseId ? (
          <>
            {' '}
            <Link href={`/cases/${encodeURIComponent(caseId)}`}>업무 보기</Link>
          </>
        ) : null}
      </p>
    );
  }
  if (item.kind === 'question') return <p className="mgr-status">질문은 업무로 맡기지 않아요.</p>;
  const ambiguous = item.ambiguity_codes.length > 0;
  return (
    <div className="mgr-intent-actions">
      {ambiguous ? (
        <p className="mgr-status">
          확인이 필요한 부분이 있어 바로 맡길 수 없어요. 내용을 고쳐 다시 보내 주세요.
        </p>
      ) : grouped ? null : (
        <button
          className="button"
          type="button"
          disabled={busy}
          aria-busy={busy}
          onClick={() => onConfirm([item])}
        >
          {confirmLabel(item.kind)}
        </button>
      )}
      <button
        className="button secondary"
        type="button"
        disabled={busy}
        onClick={() => onDismiss(item, false)}
      >
        접수하지 않기
      </button>
      {/* 이 항목을 먼저 접수하지 않음으로 표시한 뒤, 고쳐 쓸 내용을 입력창에 옮긴다. */}
      <button
        className="button secondary"
        type="button"
        disabled={busy}
        onClick={() => onDismiss(item, true)}
      >
        이 항목 빼고 고쳐서 다시 말하기
      </button>
    </div>
  );
}

/** 초안의 매장. 매장을 정하지 못한 초안을 다른 매장으로 부르지 않는다. */
function storeLabel(storeId: string | null, store: Store, stores?: readonly Store[]): string {
  if (storeId === null) return '매장을 정하지 않았어요';
  return storeId === store.id ? store.name : stores?.find((item) => item.id === storeId)?.name ?? '다른 매장';
}

/** 검토한 반복 조건만 표시한다. 누락된 조건을 임의로 채우지 않는다. */
function RecurringReviewFacts({ schedule }: { schedule: IntentDraft['schedule'] }) {
  const start = schedule && displayDateTime(schedule.starts_at, { precision: 'exact' });
  const end = schedule && displayDateTime(schedule.ends_at, { precision: 'exact' });
  if (
    !schedule || !start || !end || schedule.restart_mode !== 'latest_only'
    || !Number.isInteger(schedule.recurrence_seconds) || schedule.recurrence_seconds < 300
    || schedule.recurrence_seconds > 31622400
    || new Date(schedule.ends_at).valueOf() <= new Date(schedule.starts_at).valueOf()
  ) {
    return (
      <><dt>반복 조건</dt><dd>반복 조건을 확인하지 못했어요</dd></>
    );
  }
  const seconds = schedule.recurrence_seconds;
  const cadence = seconds % 3600 === 0 ? `${seconds / 3600}시간마다`
    : seconds % 60 === 0 ? `${seconds / 60}분마다` : `${seconds}초마다`;
  return (
    <>
      <dt>살피기 시작</dt><dd>{start}</dd>
      <dt>살피기 종료</dt><dd>{end}</dd>
      <dt>확인 주기</dt><dd>{cadence}</dd>
      <dt>다시 시작할 때</dt><dd>놓친 확인은 최신 회차 하나로 합쳐요</dd>
    </>
  );
}

function IntentReviewList({
  review,
  store,
  stores,
  onConfirm,
  onDismiss,
}: {
  review: Review;
  store: Store;
  stores?: readonly Store[];
  onConfirm: (items: IntentDraft[]) => void;
  onDismiss: (item: IntentDraft, edit: boolean) => void;
}) {
  if (review.loadError) return <ErrorNotice error={review.loadError} />;
  if (review.drafts === null) {
    return (
      <p className="mgr-status" role="status" aria-busy="true">
        맡길 내용을 불러오는 중이에요.
      </p>
    );
  }
  if (review.drafts.length === 0) {
    return <p className="mgr-status">이 답변에는 맡길 업무가 없어요.</p>;
  }
  const renderItem = (item: IntentDraft, grouped = false) => (
    <li key={item.intent_id} className="mgr-intent">
      <p className="mgr-intent-kind">{INTENT_KIND_LABELS[item.kind]}</p>
      <p className="mgr-intent-summary">{item.work_summary}</p>
      <dl className="mgr-intent-facts">
        <dt>매장</dt><dd>{storeLabel(item.store_id, store, stores)}</dd>
        <dt>영업일</dt><dd>{displayDateWeekday(item.business_date) ?? '영업일을 정하지 않았어요'}</dd>
        <dt>완료 기준</dt>
        <dd>{completionCriterion(item.completion_contract) ?? '완료 기준을 확인하지 못했어요'}</dd>
        {item.declared_completion_conditions ? (
          <>
            <dt>추가 완료 조건</dt>
            <dd>{item.declared_completion_conditions.length ? (
              <ul>{item.declared_completion_conditions.map((condition, index) => (
                <li key={index}>{condition}</li>
              ))}</ul>
            ) : '추가로 정한 조건이 없어요'}</dd>
          </>
        ) : null}
        {item.kind === 'responsibility' ? <RecurringReviewFacts schedule={item.schedule} /> : (
          <><dt>기한</dt><dd>{displayDateTime(item.due_at) ?? '정하지 않았어요'}</dd></>
        )}
        <dt>확인 대상</dt><dd>{item.target_refs.length}개</dd>
        <dt>확인 기한</dt><dd>{displayDateTime(item.expires_at) ?? '알 수 없어요'}</dd>
      </dl>
      <IntentAction item={item} outcome={review.outcomes[item.intent_id]}
        dismissed={review.dismissed?.[item.intent_id] === true} busy={review.busy}
        grouped={grouped} onConfirm={onConfirm} onDismiss={onDismiss} />
    </li>
  );
  return (
    <>
      {/* 확정이 실패해도 초안과 받은 결과는 그대로 두고, 같은 버튼으로 다시 시도한다. */}
      {review.confirmError ? <ErrorNotice error={review.confirmError} /> : null}
      <ul className="mgr-intents">
        {intentReviewGroups(review.drafts).map((group) => {
          if (!group.goalId) return renderItem(group.items[0]);
          const accepted = group.items.every((item) => review.outcomes[item.intent_id]?.status === 'accepted');
          const blocked = group.items.some((item) => item.kind === 'question'
            || item.ambiguity_codes.length > 0 || item.review_state === 'dismissed'
            || review.dismissed[item.intent_id] === true || review.outcomes[item.intent_id]?.status === 'accepted');
          return (
            <li key={group.goalId} className="mgr-goal">
              <h3 className="mgr-intent-summary">{group.title}</h3>
              <p className="reg-hint">이 목표의 {group.items.length}개 내용을 함께 검토하고 맡겨요.</p>
              <ul className="mgr-intents">{group.items.map((item) => renderItem(item, true))}</ul>
              {!accepted && !blocked ? (
                <button className="button" type="button" disabled={review.busy}
                  aria-busy={review.busy} onClick={() => onConfirm(group.items)}>
                  이 목표 함께 맡기기
                </button>
              ) : !accepted ? (
                <p className="mgr-status">이 목표의 일부 내용을 접수할 수 없어 함께 맡길 수 없어요. 고쳐서 다시 말씀해 주세요.</p>
              ) : null}
            </li>
          );
        })}
      </ul>
    </>
  );
}
