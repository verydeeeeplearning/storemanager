'use client';
import type {MotionMode} from '@/lib/manager-motion-director';

import Link from 'next/link';
import { ManagerPresence } from './ManagerPresence';
import { projectManagerIntentWork } from '@/lib/manager-conversation-contract';
import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react';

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
import { ManagerTaskFeedbackPanel } from '@/components/ManagerTaskFeedbackPanel';
import { ElementScrollMemory } from '@/components/ScrollMemory';
import { INTERACTION_LABEL, interactionId, interactionMode, readInteractionDefault, type InteractionDefault, type InteractionMode } from '@/lib/manager-interaction';
import { draftWire, parseReplyTarget, type DraftContent, type PendingReply, type ReplyTarget } from '@/lib/manager-conversation-draft';
import { useManagerConversationDraft } from '@/lib/use-manager-conversation-draft';
import { parseQuestionReply, type ManagerQuestion } from '@/lib/manager-questions';
import type { TaskFeedback } from '@/lib/manager-task-feedback';
import { conversationWithActivity, type ConversationActivityPage } from '@/lib/manager-conversation-activity';
import { useManagerConversationActivity } from '@/lib/use-manager-conversation-activity';
import { LIFECYCLE_LABEL } from '@/lib/case-labels';
import { managerReturnHref, readConversationTask } from '@/lib/manager-return-context';
import type { ManagerWorkflowContext } from './ManagerConversationPanel';
import { STORE_WORKFLOWS_PATH } from '@/lib/store-workflow';

type Conversation = components['schemas']['ManagerConversationDetailDTO'];
type Store = { id: string; name: string };
type CallResult = { ok: boolean; status: number; payload: unknown };

type Review = {
  automatic?: boolean;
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
/** 최근·이전·복귀 위치를 100건씩 읽는다. */
const PAGE_LIMIT = 100;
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
  | { messages: ConversationMessage[]; delayed: boolean; hasOlder: boolean }
  | { error: ManagerSurfaceError };

async function loadHistory(conversationId: string, anchorMessageId?: string, beforeSequence?: number): Promise<History> {
  const pages: ConversationMessage[][] = [];
  let delayed = false;
  let cursor: string | null = null;
  let hasOlder = false;
  const cursors = new Set<string>();
  let pageCount = 0;
  do {
    if (pageCount++ === 10 || cursor && cursors.has(cursor)) return { error: managerSurfaceError(503, null) };
    if (cursor) cursors.add(cursor);
    const query = new URLSearchParams({ limit: String(PAGE_LIMIT) });
    if (cursor) query.set('cursor', cursor);
    else if (anchorMessageId) query.set('anchor_message_id', anchorMessageId);
    else if (beforeSequence !== undefined) query.set('before_sequence', String(beforeSequence));
    else query.set('latest', '1');
    const result = await call(`/api/manager/conversations/${conversationId}/messages?${query}`);
    if (!result.ok || !hasItems<ConversationMessage>(result.payload)) {
      return { error: managerSurfaceError(result.status, result.payload) };
    }
    pages.push(result.payload.items);
    hasOlder ||= (result.payload as { has_previous?: boolean }).has_previous === true;
    delayed ||= pageReportsDelay(result.payload);
    cursor = result.payload.next_cursor ?? null;
    // 마지막 페이지가 빈 목록일 수 있다. 빈 페이지에서 멈춘다.
    if (result.payload.items.length === 0) break;
  } while (cursor);
  return { messages: mergeMessagePages(pages), delayed, hasOlder };
}

type Snapshot = { detail: CallResult; history: History };

async function loadSnapshot(conversationId: string, anchorMessageId?: string): Promise<Snapshot> {
  const [detail, history] = await Promise.all([
    call(`/api/manager/conversations/${conversationId}`),
    loadHistory(conversationId, anchorMessageId),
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
  anchorMessageId,
  requestedTaskId,
  persistent = false,
  visible = true,
  motionPreference,
  workflowContext,
}: {
  initial: ManagerConversationsLoad;
  store: Store | null;
  stores?: readonly Store[];
  anchorMessageId?: string;
  requestedTaskId?: string;
  persistent?: boolean;
  visible?: boolean;
  motionPreference?: { reduced: boolean; change: (value: boolean) => void; mode?:MotionMode; changeMode?:(value:MotionMode)=>void };
  workflowContext?: () => ManagerWorkflowContext;
}) {
  const initialConversation =
    initial.ok && hasItems<Conversation>(initial.page)
      ? (initial.page.items.find((item) => store && item.store_ids.includes(store.id)) ?? null)
      : null;
  const loadError = initial.ok ? null : managerSurfaceError(initial.status, initial.payload);
  const [conversation, setConversation] = useState<Conversation | null>(initialConversation);
  const [startError, setStartError] = useState<ManagerSurfaceError | null>(null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [observedAt, setObservedAt] = useState(0);
  const [observedMessages, setObservedMessages] = useState<ConversationMessage[]>([]);
  const [historyError, setHistoryError] = useState<ManagerSurfaceError | null>(null);
  const [delayed, setDelayed] = useState(false);
  const [pending, setPending] = useState<PendingMessage[]>([]);
  const [preparation, setPreparation] = useState<{ storeId: string | undefined; context: typeof workflowContext; conversationId: string | undefined } | null>(null);
  const preparingWorkflow = preparation !== null && preparation.storeId === store?.id && preparation.context === workflowContext
    && preparation.conversationId === conversation?.conversation_id;
  const sendFlight = useRef<object | null>(null);
  const sendScope = useRef<{ active: boolean }>({ active: false });
  useLayoutEffect(() => {
    const scope = { active: true }; sendScope.current = scope;
    return () => { scope.active = false; };
  }, [store?.id, workflowContext, conversation?.conversation_id]);
  const receivedClientIds = useRef(new Set<string>());
  const receivedReplyCommands = useRef(new Set<string>());
  const [draft, setDraft] = useState('');
  const [showOlder, setShowOlder] = useState(Boolean(anchorMessageId));
  const [hasOlder, setHasOlder] = useState(false);
  const [loadingOlder, setLoadingOlder] = useState(false);
  // The display store may be a cookie fallback. Only this blank-first selector
  // represents an explicit choice for a conversation spanning several stores.
  const [selectedStoreId, setSelectedStoreId] = useState('');
  const [selectedMode, setSelectedMode] = useState<InteractionMode | ''>('');
  const [storedTargetCaseId, setTargetCaseId] = useState<string>();
  const targetCaseId = workflowContext ? undefined : storedTargetCaseId;
  const [restoredWorkflow, setRestoredWorkflow] = useState<{ selectedWorkflowId: string; expectedWorkflowRevision: number } | null>(null);
  const [dismissedTaskRequest, setDismissedTaskRequest] = useState(false);
  const taskCandidate = targetCaseId ?? (dismissedTaskRequest ? undefined : requestedTaskId);
  const taskConversationId = conversation?.conversation_id;
  const taskStoreIds = conversation?.store_ids.join('|') ?? '';
  const taskScope = `${taskConversationId}:${taskStoreIds}:${taskCandidate}`;
  const [taskReading, setTaskReading] = useState<{ scope: string; item: ReturnType<typeof readConversationTask> }>();
  const selectedTask = taskReading?.scope === taskScope ? taskReading.item : undefined;
  useEffect(() => {
    if (!taskConversationId || !taskCandidate) return;
    const controller = new AbortController();
    let generation = 0;
    const reload = async () => {
      const own = ++generation;
      setTaskReading(undefined);
      const result = await call(`/api/manager/cases/${encodeURIComponent(taskCandidate)}`, { signal: controller.signal });
      if (!controller.signal.aborted && own === generation) setTaskReading({ scope: taskScope,
        item: result.ok ? readConversationTask(result.payload, taskCandidate, taskConversationId, taskStoreIds.split('|')) : null });
    };
    void reload();
    window.addEventListener('focus', reload); window.addEventListener('online', reload);
    return () => { controller.abort(); window.removeEventListener('focus', reload); window.removeEventListener('online', reload); };
  }, [taskScope, taskCandidate, taskConversationId, taskStoreIds]);
  const defaultStoreId = conversation?.store_ids.length === 1 ? conversation.store_ids[0]
    : conversation?.store_ids.includes(selectedStoreId) ? selectedStoreId : null;
  const [defaultReading, setDefaultReading] = useState<{ storeId: string; item: InteractionDefault | null | undefined }>();
  const currentDefault = defaultReading?.storeId === defaultStoreId ? defaultReading.item : undefined;
  const defaultFailed = defaultReading?.storeId === defaultStoreId && currentDefault === undefined;
  useEffect(() => {
    if (!defaultStoreId) return;
    const controller = new AbortController();
    let generation = 0;
    const reload = async () => {
      const request = ++generation;
      const result = await call(`/api/manager/interaction-default?store_id=${defaultStoreId}`, { signal: controller.signal });
      if (!controller.signal.aborted && request === generation) setDefaultReading({ storeId: defaultStoreId,
        item: result.ok ? readInteractionDefault(result.payload, defaultStoreId) : undefined });
    };
    const changed = (event: Event) => { if ((event as CustomEvent).detail === defaultStoreId) void reload(); };
    void reload();
    window.addEventListener('manager-interaction-default-changed', changed);
    return () => { controller.abort(); window.removeEventListener('manager-interaction-default-changed', changed); };
  }, [defaultStoreId]);
  const [replyTarget, setReplyTarget] = useState<ReplyTarget | null>(null);
  const [pendingReply, setPendingReply] = useState<PendingReply | null>(null);
  const pageWorkflow = workflowContext?.();
  const selectedWorkflow = !targetCaseId && !replyTarget && pageWorkflow?.workflowId && pageWorkflow.draftRevision
    && conversation?.store_ids.includes(pageWorkflow.storeId)
    ? { selectedWorkflowId: pageWorkflow.workflowId, expectedWorkflowRevision: pageWorkflow.draftRevision } : null;
  const orphanedWorkflow = !selectedWorkflow && !targetCaseId && !replyTarget && (draft.trim() || pending.length) ? restoredWorkflow : null;
  const resultAnchorId = messages.find((message) => message.message_id === anchorMessageId && message.workflow_run_id)
    ?.processing?.result_message_id ?? anchorMessageId;
  const [replyBusy, setReplyBusy] = useState(false);
  const [replyBlocked, setReplyBlocked] = useState(false);
  const [replyError, setReplyError] = useState<string | null>(null);
  const [replyNotice, setReplyNotice] = useState('');
  const [questionItems, setQuestionItems] = useState<ManagerQuestion[]>([]);
  const [feedbackItems, setFeedbackItems] = useState<TaskFeedback[]>([]);
  const [questionsAt,setQuestionsAt]=useState(0),[feedbackAt,setFeedbackAt]=useState(0);
  const receiveQuestions=useCallback((items:ManagerQuestion[])=>{setQuestionItems(items);setQuestionsAt(Date.now());},[]);
  const receiveFeedback=useCallback((items:TaskFeedback[])=>{setFeedbackItems(items);setFeedbackAt(Date.now());},[]);
  const replyPrompt = replyTarget && (replyTarget.kind === 'facts' ? questionItems : feedbackItems)
    .find((item) => item.note_id === replyTarget.note_id)?.body;
  const [questionRevision, setQuestionRevision] = useState(0);
  const receiveActivity = useCallback((page: ConversationActivityPage) => {
    if (!pendingReply) return;
    const target = pendingReply.target;
    const key = `${target.note_id}:${pendingReply.idempotency_key}`;
    if (receivedReplyCommands.current.has(key)) return;
    if (page.items.some((item) => item.kind === 'reply' && item.note_id === target.note_id
      && item.case_id === target.case_id && item.store_id === target.store_id && item.body === pendingReply.body
      && item.reply_idempotency_key === pendingReply.idempotency_key)) {
      receivedReplyCommands.current.add(key);
      setPendingReply(null); setReplyTarget(null); setReplyError(null); setReplyBlocked(false);
      setReplyNotice('답변이 같은 업무에 저장된 것을 확인했습니다.');
      setQuestionRevision((value) => value + 1);
    }
  }, [pendingReply]);
  const activity = useManagerConversationActivity(conversation?.conversation_id, conversation?.store_ids ?? [], `${questionRevision}:${conversation?.version}`, receiveActivity);
  const activityRevision = activity.page?.items.map((item) => `${item.activity_id}:${item.case_version}`).join('|');
  const restoreDraft = useCallback((content: DraftContent) => {
    setDraft(content.text); setPending(content.pending.filter((item) => !receivedClientIds.current.has(item.clientMessageId))); setSelectedStoreId(content.selectedStoreId);
    setSelectedMode(content.interactionMode);
    setTargetCaseId(content.targetCaseId);
    setRestoredWorkflow(content.selectedWorkflowId && content.expectedWorkflowRevision
      ? { selectedWorkflowId: content.selectedWorkflowId, expectedWorkflowRevision: content.expectedWorkflowRevision } : null);
    const confirmed = content.pendingReply && receivedReplyCommands.current.has(`${content.pendingReply.target.note_id}:${content.pendingReply.idempotency_key}`);
    setReplyTarget(confirmed ? null : content.replyTarget); setPendingReply(confirmed ? null : content.pendingReply); setReplyBlocked(false);
  }, []);
  const draftStore = useManagerConversationDraft(conversation?.conversation_id, restoreDraft);
  const draftStoreId = selectedWorkflow ? pageWorkflow!.storeId : selectedStoreId;
  const draftMode = targetCaseId || selectedWorkflow || orphanedWorkflow ? '' as const : selectedMode;
  const draftWorkflowId = (selectedWorkflow || orphanedWorkflow)?.selectedWorkflowId;
  const draftWorkflowRevision = (selectedWorkflow || orphanedWorkflow)?.expectedWorkflowRevision;
  const draftContent = useMemo<DraftContent>(() => ({ text: draft, pending, selectedStoreId: draftStoreId,
    interactionMode: draftMode, replyTarget, pendingReply, targetCaseId,
    ...(draftWorkflowId ? { selectedWorkflowId: draftWorkflowId, expectedWorkflowRevision: draftWorkflowRevision } : {}) }),
  [draft, pending, draftStoreId, draftMode, replyTarget, pendingReply, targetCaseId, draftWorkflowId, draftWorkflowRevision]);
  const draftFingerprint = JSON.stringify(draftWire(draftContent));
  const saveDraft = draftStore.save;
  useEffect(() => {
    if (!draftStore.ready || draftStore.conflict || draftStore.savedFingerprint === draftFingerprint) return;
    const timer = setTimeout(() => { void saveDraft(draftContent); }, 750);
    return () => clearTimeout(timer);
  }, [draftFingerprint, draftStore.ready,
    draftStore.conflict, draftStore.savedFingerprint, saveDraft, draftContent]);
  const [sendError, setSendError] = useState<ManagerSurfaceError | null>(null);
  const [starting, setStarting] = useState(false);
  const [reviews, setReviews] = useState<Record<string, Review>>({});
  const [polls, setPolls] = useState(0);
  // 대화 시작 응답이 유실돼도 다시 누르면 같은 요청으로 수렴한다.
  const startKey = useRef<string | null>(null);
  // Canonical exact reviews keep their first key after a lost acceptance response.
  const confirmKeys = useRef(new Map<string, string>());
  const input = useRef<HTMLTextAreaElement | null>(null);
  const replyContext = useRef<HTMLDivElement | null>(null);
  const automaticReviews = useRef(new Set<string>());
  const reviewRequests = useRef(new Map<string, number>());
  const snapshotGeneration = useRef(0);
  const oldestSequence = useRef<number | null>(null);
  const prependPosition = useRef<{ height: number; top: number } | null>(null);
  useLayoutEffect(() => {
    const position = prependPosition.current;
    const body = document.getElementById('mgr-conversation-body');
    if (position && body) {
      body.scrollTop = position.top + body.scrollHeight - position.height;
      prependPosition.current = null;
    }
  }, [messages]);

  const apply = useCallback((snapshot: Snapshot) => {
    if (snapshot.detail.ok) setConversation(snapshot.detail.payload as Conversation);
    if ('messages' in snapshot.history) {
      const history = snapshot.history;
      setObservedAt(Date.now());
      setObservedMessages(history.messages);
      setMessages((current) => mergeMessagePages([current, history.messages]));
      const received = new Set(history.messages.filter((item) => item.role === 'user').map((item) => item.client_message_id));
      for (const id of received) if (id) receivedClientIds.current.add(id);
      setPending((current) => current.filter((item) => !received.has(item.clientMessageId)));
      const first = history.messages[0]?.sequence;
      if (oldestSequence.current === null || first !== undefined && first < oldestSequence.current) {
        setHasOlder(history.hasOlder);
        oldestSequence.current = first ?? null;
      }
      setDelayed(snapshot.history.delayed);
      setHistoryError(null);
    } else {
      setHistoryError(snapshot.history.error);
      if (['session', 'forbidden', 'not_found'].includes(snapshot.history.error.kind)) {
        setMessages([]); setDraft(''); setPending([]); setPendingReply(null); setReplyTarget(null); setReviews({});
        setTargetCaseId(undefined); setTaskReading(undefined); setDismissedTaskRequest(true);
        setRestoredWorkflow(null);
        oldestSequence.current = null;
        receivedClientIds.current.clear(); receivedReplyCommands.current.clear();
      }
    }
  }, []);

  const refresh = useCallback(
    async (conversationId: string, anchor?: string, signal?: AbortSignal) => {
      const generation = ++snapshotGeneration.current;
      const snapshot = await loadSnapshot(conversationId, anchor);
      if (!signal?.aborted && snapshotGeneration.current === generation) apply(snapshot);
    },
    [apply],
  );
  async function loadOlder() {
    if (!conversation || loadingOlder || !messages.length) return;
    setLoadingOlder(true);
    const history = await loadHistory(conversation.conversation_id, undefined, messages[0].sequence);
    if ('error' in history) setHistoryError(history.error);
    else {
      const body = document.getElementById('mgr-conversation-body');
      if (body) prependPosition.current = { height: body.scrollHeight, top: body.scrollTop };
      setShowOlder(true);
      setMessages((current) => mergeMessagePages([history.messages, current]));
      setHasOlder(history.hasOlder && history.messages.length > 0);
      oldestSequence.current = history.messages[0]?.sequence ?? oldestSequence.current;
    }
    setLoadingOlder(false);
  }

  const conversationId = conversation?.conversation_id ?? null;
  useEffect(() => {
    if (!conversationId) return undefined;
    const controller = new AbortController();
    void refresh(conversationId, anchorMessageId, controller.signal);
    return () => controller.abort();
  }, [conversationId, refresh, anchorMessageId]);
  useEffect(() => {
    if (!conversationId) return;
    const controller = new AbortController();
    const reconnect = () => { void refresh(conversationId, undefined, controller.signal); };
    window.addEventListener('focus', reconnect); window.addEventListener('online', reconnect);
    return () => { controller.abort(); window.removeEventListener('focus', reconnect); window.removeEventListener('online', reconnect); };
  }, [conversationId, refresh]);

  const [pageVisible,setPageVisible]=useState(true);
  useEffect(()=>{const update=()=>setPageVisible(document.visibilityState!=='hidden');update();document.addEventListener('visibilitychange',update);return()=>document.removeEventListener('visibilitychange',update);},[]);
  const working = messages.some(messageIsWorking);
  const workflowReplyBaseline = useRef<{ scope: string; sequence: number } | null>(null);
  const workflowReplies = useRef(new Set<string>());
  useEffect(() => {
    if (!observedAt) return;
    const context = workflowContext?.();
    const scope = context ? `${context.storeId}:${context.workflowId ?? 'new'}` : 'none';
    const settled = messages.filter((message) => message.role === 'user' && message.agent_running !== true
      && (message.processing?.result_message_id && (message.processing.status === 'completed' || message.processing.status === 'failed')
        && messages.some((reply) => reply.message_id === message.processing?.result_message_id && reply.role === 'assistant')
        || message.processing?.status === 'failed' && context !== undefined
          && (context.workflowId === null ? message.selected_workflow_id == null : message.selected_workflow_id === context.workflowId)
          && conversation?.store_ids.includes(context.storeId) === true));
    if (!workflowReplyBaseline.current || workflowReplyBaseline.current.scope !== scope) {
      for (const message of settled) workflowReplies.current.add(message.message_id);
      workflowReplyBaseline.current = { scope, sequence: Math.max(0, ...messages.map((message) => message.sequence)) };
      return;
    }
    let changed = false;
    for (const message of settled) if (!workflowReplies.current.has(message.message_id)) {
      workflowReplies.current.add(message.message_id);
      if (message.sequence > workflowReplyBaseline.current.sequence) changed = true;
    }
    if (changed) workflowContext?.().onChanged();
  }, [messages, observedAt, workflowContext, pageWorkflow?.storeId, pageWorkflow?.workflowId, conversation?.store_ids]);
  // 회차(polls)가 바뀔 때마다 다음 확인을 예약한다. 조회가 실패해도 회차는 오르므로 멈추지 않는다.
  useEffect(() => {
    if (!pageVisible || !conversationId || !working || polls >= MAX_POLLS) return undefined;
    let alive = true;
    const timer = setTimeout(() => {
      void refresh(conversationId).then(() => {
        if (!alive) return;
        setPolls((count) => count + 1);
      });
    }, POLL_MS);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [conversationId, working, polls, refresh, pageVisible]);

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
        ...(message.interactionMode ? { interaction_mode: message.interactionMode } : {}),
        ...(message.interactionChoiceRequired ? { interaction_choice_required: true } : {}),
        ...(message.targetCaseId ? { target_case_id: message.targetCaseId } : {}),
        ...(message.selectedWorkflowId ? { selected_workflow_id: message.selectedWorkflowId, expected_workflow_revision: message.expectedWorkflowRevision } : {}),
      },
    );
    if (result.ok) {
      setSendError(null);
      setPolls(0);
      await refresh(conversation.conversation_id);
      updatePending(message.clientMessageId, null);
      return;
    }
    const error = managerSurfaceError(result.status, result.payload);
    setSendError(error);
    updatePending(message.clientMessageId, { ...message, state: sendFailureState(error) });
    if (result.status === 409) await refresh(conversation.conversation_id);
  }

  async function retry(message: PendingMessage) {
    if (!conversation) return;
    // 접수 불명은 원래 봉투를 재확인하고, 거절이 확정된 경우만 새 요청을 만든다.
    const renewed = message.state === 'unknown' ? message
      : newPendingMessage(message.text, conversation.version, message.selectedStoreId, message.interactionMode, message.interactionChoiceRequired, message.targetCaseId,
        message.selectedWorkflowId && message.expectedWorkflowRevision ? { selectedWorkflowId: message.selectedWorkflowId, expectedWorkflowRevision: message.expectedWorkflowRevision } : undefined);
    const next = pending.map((item) => item.clientMessageId === message.clientMessageId ? renewed : item);
    setPending(next);
    if (await draftStore.save({ ...draftContent, pending: next })) {
      void deliver(renewed);
    }
  }

  const sending = preparingWorkflow || pending.some((item) => item.state === 'sending');
  const replySelectionDisabled = !draftStore.ready || draftStore.conflict || Boolean(pendingReply) || replyBusy || sending;
  // PLAN68 U03: 매장을 바꾸거나 새로고침하면 이 화면의 미전송 초안과 접수 확인 대기가 사라진다.
  // 다른 매장의 대화로 옮기지 않으므로, 잃는 것이 있을 때만 먼저 묻는다.
  const leaveRisk = draftStore.savedFingerprint === draftFingerprint ? null
    : pendingReply ? '답변의 접수 확인 정보가 아직 저장되지 않았습니다. 나가면 복원하지 못할 수 있습니다.' : leaveNotice(draft, pending);
  useEffect(() => {
    if (!leaveRisk) return undefined;
    const release = registerLeaveGuard(() => leaveRisk);
    // 셸의 목적지 링크와 '오늘 화면' 링크도 이 화면을 떠나게 한다. 셸은 서버 컴포넌트라
    // 여기서 문서 단위로 링크 클릭을 먼저 받아 묻는다. 거절하면 이동하지 않는다.
    const onLinkClick = (event: MouseEvent) => {
      if (!isInAppLeave(event, new URL(window.location.href))) return;
      if (persistent && event.target instanceof Element && event.target.closest('[data-workspace-shell]')) return;
      if (globalThis.confirm(leaveRisk)) return;
      event.preventDefault();
      event.stopPropagation();
    };
    document.addEventListener('click', onLinkClick, true);
    return () => {
      release();
      document.removeEventListener('click', onLinkClick, true);
    };
  }, [leaveRisk, persistent]);
  useUnsavedGuard(leaveRisk !== null);

  async function send() {
    const text = draft.trim();
    if (!text || !conversation || sendFlight.current === sendScope.current || sending || !draftStore.ready || draftStore.conflict || replyTarget || pendingReply
      || targetCaseId && !selectedTask || orphanedWorkflow) return;
    const scope = sendScope.current;
    sendFlight.current = scope;
    try {
      let workflow = targetCaseId ? null : selectedWorkflow;
      let workflowStore = targetCaseId ? undefined : pageWorkflow?.storeId;
      const context = targetCaseId ? undefined : workflowContext?.();
      if (context && !workflow) {
        setPreparation({ storeId: store?.id, context: workflowContext, conversationId: conversation.conversation_id });
        const prepared = await context.prepare?.();
        if (!scope.active || sendScope.current !== scope) return;
        const current = workflowContext?.();
        if (!prepared || !interactionId(prepared.workflowId) || !Number.isInteger(prepared.draftRevision) || prepared.draftRevision < 1
          || prepared.storeId !== context.storeId || current?.storeId !== prepared.storeId
          || !conversation.store_ids.includes(prepared.storeId)
          || current.workflowId !== null && current.workflowId !== prepared.workflowId) {
          setSendError({ kind: 'unavailable', message: '업무 초안을 준비하지 못했습니다. 작성한 내용은 유지했습니다. 연결 상태를 확인한 뒤 다시 보내 주세요.' });
          return;
        }
        workflow = { selectedWorkflowId: prepared.workflowId, expectedWorkflowRevision: prepared.draftRevision };
        workflowStore = prepared.storeId;
      }
      if (!scope.active || sendScope.current !== scope) return;
      const message = targetCaseId && selectedTask
        ? newPendingMessage(text, conversation.version, selectedTask.storeId, undefined, false, targetCaseId)
        : workflow && workflowStore ? newPendingMessage(text, conversation.version, workflowStore, undefined, false, undefined, workflow)
        : newPendingMessage(text, conversation.version,
          conversation.store_ids.length > 1 && conversation.store_ids.includes(selectedStoreId)
            ? selectedStoreId : undefined, selectedMode || undefined, true);
      setPending((items) => [...items, message]); setDraft('');
      const durable = await draftStore.save({ ...draftContent, text: '', pending: [...pending, message],
        ...(!targetCaseId && workflow ? { ...workflow, selectedStoreId: workflowStore!, interactionMode: '' as const } : {}) });
      if (!scope.active || sendScope.current !== scope) return;
      if (durable) await deliver(message);
      else updatePending(message.clientMessageId, { ...message, state: 'not_received' });
    } catch {
      if (scope.active && sendScope.current === scope) setSendError({ kind: 'unavailable', message: '업무 초안을 준비하지 못했습니다. 작성한 내용은 유지했습니다. 연결 상태를 확인한 뒤 다시 보내 주세요.' });
    } finally {
      if (sendFlight.current === scope) sendFlight.current = null;
      if (scope.active && sendScope.current === scope) setPreparation(null);
    }
  }

  function selectReply(target: ReplyTarget | null) {
    if (!target || replySelectionDisabled) return;
    if (replyTarget?.note_id === target.note_id && replyTarget.kind === target.kind) {
      input.current?.focus(); return;
    }
    if (draft.trim() && !globalThis.confirm('작성 중인 내용을 지우고 선택한 업무에 답변할까요?')) return;
    setTargetCaseId(undefined); setDismissedTaskRequest(true);
    setRestoredWorkflow(null);
    setDraft(''); setReplyTarget(target); setReplyBlocked(false); setReplyError(null); setReplyNotice('');
    requestAnimationFrame(() => { replyContext.current?.scrollIntoView({ block: 'end' }); input.current?.focus({ preventScroll: true }); });
  }

  async function sendReply() {
    if (!conversation || !replyTarget || replyBusy || replyBlocked || !draftStore.ready || draftStore.conflict) return;
    const command = pendingReply ?? { target: replyTarget, body: draft.trim(), idempotency_key: `reply-${crypto.randomUUID()}` };
    if (!command.body || new TextEncoder().encode(command.body).length > 2000) {
      setReplyError('답변은 한글 약 660자 이내로 작성해 주세요.'); return;
    }
    setReplyBusy(true); setReplyError(null); setPendingReply(command); setDraft('');
    const durable = await draftStore.save({ ...draftContent, text: '', replyTarget: command.target, pendingReply: command });
    if (!durable) { setReplyBusy(false); setReplyError('답변 복구 정보를 저장하지 못해 아직 전송하지 않았습니다. 같은 답변으로 다시 확인해 주세요.'); return; }
    const result = await postJson(`/api/manager/${command.target.kind === 'feedback' ? 'feedback' : 'questions'}/${command.target.note_id}/reply`, {
      store_id: command.target.store_id, body: command.body, idempotency_key: command.idempotency_key,
      conversation_id: conversation.conversation_id,
      ...(command.target.kind === 'feedback' ? { artifact_ref: command.target.artifact_ref,
        expected_interaction_version: command.target.interaction_version } : {}),
    });
    if (result.ok && parseQuestionReply(result.payload, command.target)) {
      setPendingReply(null); setReplyTarget(null); setReplyNotice('답변을 같은 업무에 기록하고 다음 확인을 요청했습니다.');
      setQuestionRevision((value) => value + 1);
    } else if (result.status === 401 || result.status === 403) {
      setDraft(''); setPendingReply(null); setReplyTarget(null); setQuestionItems([]); setFeedbackItems([]);
      setReplyError('답변 권한을 다시 확인해 주세요.');
    } else if (result.status === 409 || result.status === 404) {
      setReplyBlocked(true); setReplyError('답변 대상이나 진행 방식이 바뀌었습니다. 현재 내용을 복사해 두고 답변 대상을 다시 확인해 주세요.');
    } else if (result.status === 400 || result.status === 422) {
      setPendingReply(null); setDraft(command.body); setReplyError('답변이 접수되지 않았습니다. 내용을 고친 뒤 다시 보내 주세요.');
    } else { setReplyError('답변 접수 여부를 확인하지 못했습니다. 같은 답변으로 다시 확인해 주세요.'); }
    setReplyBusy(false);
  }

  const openReview = useCallback(async (messageId: string, automatic = false) => {
    const requestId = (reviewRequests.current.get(messageId) ?? 0) + 1;
    reviewRequests.current.set(messageId, requestId);
    setReviews((current) => ({
      ...current,
      [messageId]: {
        automatic,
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
    if (reviewRequests.current.get(messageId) !== requestId) return;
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
  }, []);

  useEffect(() => { automaticReviews.current.clear(); }, [conversation?.conversation_id]);
  useEffect(() => {
    if (workflowContext) return;
    const finished = messages.filter((message) => message.role === 'user' && !message.target_case_id && !message.selected_workflow_id && message.agent_running !== true
      && (message.processing?.status === 'completed' || message.processing?.status === 'failed')).slice(-3);
    for (const message of finished) {
      if (automaticReviews.current.has(message.message_id)) continue;
      automaticReviews.current.add(message.message_id);
      void openReview(message.message_id, true);
    }
  }, [messages, openReview, workflowContext]);

  async function confirm(messageId: string, drafts: IntentDraft[]) {
    if (drafts.length === 0 || reviews[messageId]?.busy) return;
    const items = intentConfirmationItems(drafts).map((item) => ({ ...item,
      ...(selectedMode ? { interaction_mode: selectedMode } : {}) }));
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
    if (edit && (!draftStore.ready || draftStore.conflict)) {
      setReplyError('저장된 초안을 먼저 확인한 뒤 요청을 수정해 주세요.'); return;
    }
    if (edit && (pendingReply || replyBusy)) {
      setReplyError('답변의 접수 여부를 먼저 확인한 뒤 새 요청을 수정해 주세요.'); return;
    }
    if (edit && replyTarget && draft.trim() && !globalThis.confirm('작성 중인 답변을 지우고 새 요청을 수정할까요?')) return;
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
      setTargetCaseId(undefined); setDismissedTaskRequest(true);
      if (replyTarget) { setReplyTarget(null); setDraft(item.work_summary); }
      else setDraft((current) => (current.trim() ? current : item.work_summary));
      input.current?.focus();
    }
  }

  if (!store) {
    return (
      <section className="mgr-panel mgr-welcome" aria-labelledby="mgr-store-title">
        <h2 id="mgr-store-title">매장을 먼저 선택해 주세요</h2>
        <p className="reg-hint">매니저 대화는 매장 하나를 기준으로 시작해요.</p>
      </section>
    );
  }

  if (loadError) {
    return (
      <section className="mgr-panel mgr-welcome" aria-labelledby="mgr-error-title">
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
      <section className="mgr-panel mgr-conversation mgr-welcome" aria-labelledby="mgr-start-title">
        <ManagerPresence store={store} visible={visible} motionPreference={motionPreference} messages={[]} pending={[]} questions={0} observedAt={1} empty />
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

  if (activity.denied || historyError && ['session', 'forbidden', 'not_found'].includes(historyError.kind)) {
    return <section className="mgr-panel mgr-welcome" aria-label="대화 접근 상태">
      <ErrorNotice error={historyError ?? managerSurfaceError(403, null)} />
      <button type="button" className="button secondary" onClick={() => { void refresh(conversation.conversation_id); activity.refresh(); }}>대화 접근 다시 확인</button>
    </section>;
  }

  const rows = conversationWithActivity(conversationTimeline(messages, pending), activity.page?.items ?? []);
  const recentRows = rows.filter((row, index) => index >= rows.length - 6 || row.pending
    || (row.reviewMessageId && reviews[row.reviewMessageId]));
  const olderCount = rows.length - recentRows.length;
  const stoppedPolling = working && polls >= MAX_POLLS;
  const acceptedWork=Object.values(reviews[observedMessages.filter(item => item.role === 'user').at(-1)?.message_id ?? '']?.outcomes ?? {})
    .map(projectManagerIntentWork).find(item => item.state === 'accepted');

  return (
    <section className="mgr-panel mgr-conversation" aria-labelledby="mgr-conversation-title">
      <ManagerPresence store={store} visible={visible} motionPreference={motionPreference} messages={observedMessages}
        pending={pendingReply ? [...pending,{state:replyBusy?'sending':'unknown',clientMessageId:pendingReply.idempotency_key}] : pending}
        accepted={acceptedWork} conversationId={conversation.conversation_id}
        questionEvents={[...questionItems.map(item=>({id:item.note_id,observedAt:questionsAt})),...feedbackItems.map(item=>({id:item.note_id,observedAt:feedbackAt,expiresAt:Date.parse(item.expires_at)}))]}
        observedAt={observedAt} unavailable={Boolean(historyError || activity.error || stoppedPolling)}
        questions={questionItems.length + feedbackItems.filter(item => Date.parse(item.expires_at) > observedAt).length}
        empty={observedAt > 0 && activity.ready && !historyError && !activity.error && rows.length === 0}
        caseId={selectedTask ? taskCandidate : acceptedWork?.caseIds[0] ?? activity.page?.items.find(item => item.store_id === store.id)?.case_id}
        caseRevision={activity.page?.as_of}
        refresh={() => { void refresh(conversation.conversation_id); activity.refresh(); }} compose={() => input.current?.focus()} />
      <h2 id="mgr-conversation-title" className="sr-only">{conversation.store_ids.length > 1 ? '여러 매장의' : store.name} 매니저 대화</h2>
      <ElementScrollMemory containerId="mgr-conversation-body" storageKey={`mgr-scroll:${conversation.conversation_id}`}
        ready={messages.length > 0 || conversation.last_sequence === 0} followLatest
        anchorId={resultAnchorId ? `mgr-message-${resultAnchorId}` : undefined} />
      <div className="mgr-conversation-body" id="mgr-conversation-body"><div className="mgr-conversation-content">
      {historyError ? <ErrorNotice error={historyError} /> : null}
      <div className="mgr-activity-state">
        {activity.error && <p role="status">{activity.error}</p>}
        {activity.paused && <p role="status">자동 조회를 잠시 멈췄습니다. 업무 기록을 새로 확인할 수 있습니다.</p>}
        <button type="button" className="button secondary" disabled={activity.busy}
          onClick={activity.refresh}>업무 기록 새로 확인</button>
        {activity.page?.next_cursor && <button type="button" className="button secondary" disabled={activity.busy}
          onClick={() => void activity.loadOlder()}>앞선 업무 기록 더 보기</button>}
      </div>
      {working && delayed ? (
        <p className="mgr-notice" role="status" data-kind="processing_delayed">
          {PROCESSING_DELAYED_NOTICE}
        </p>
      ) : null}
      {!historyError && rows.length === 0 ? (
        <p className="reg-hint">아직 보낸 메시지가 없어요. 맡기고 싶은 일을 적어 주세요.</p>
      ) : null}
      {olderCount > 0 && <button className="button secondary" type="button" aria-expanded={showOlder}
        aria-controls="mgr-history" onClick={() => setShowOlder(!showOlder)}>
        {showOlder ? '이전 대화 접기' : `이전 대화 ${olderCount}개 보기`}
      </button>}
      {hasOlder && <button className="button secondary" type="button" disabled={loadingOlder} aria-busy={loadingOlder}
        onClick={() => void loadOlder()}>{loadingOlder ? '이전 기록을 불러오는 중' : '앞선 대화 더 불러오기'}</button>}
      {anchorMessageId && <button className="button secondary" type="button" onClick={() => void refresh(conversation.conversation_id)}>최근 대화도 불러오기</button>}
      <ol id="mgr-history" className="mgr-timeline" aria-live="polite">
        {(showOlder ? rows : recentRows).map((row) => {
          const { pending: rowPending } = row;
          const reviewMessageId = workflowContext ? null : row.reviewMessageId;
          const review = reviewMessageId ? reviews[reviewMessageId] : undefined;
          const at = displayDateTime(row.at);
          return (
            <li key={row.key} id={`mgr-message-${row.key}`} tabIndex={-1} className="mgr-message" data-role={row.role}>
              {row.activity ? <>
                <p className="mgr-intent-kind">{row.activity.kind === 'artifact' ? '기록된 산출물' : row.activity.kind === 'feedback' ? '산출물에 대한 의견 요청' : row.activity.kind === 'reply' ? '저장된 답변' : '업무를 이어갈 질문'}</p>
                {row.activity.kind === 'artifact' ? <details><summary>산출물 내용 보기</summary><div className="mgr-reply-preview" tabIndex={0} role="region" aria-label="기록된 산출물">{row.text}</div></details>
                  : <p className="mgr-text">{row.text}</p>}
                <p className="reg-hint">{storeLabel(row.activity.store_id, store, stores)} · 조회한 상태: {row.activity.case_state === 'needs_takeover' ? '응답·확인 대기' : LIFECYCLE_LABEL[row.activity.case_state] ?? '상태 확인 필요'}</p>
                <p className="mgr-time">상태 조회 {displayDateTime(row.activity.observed_at)}</p>
                <div className="mgr-activity-actions"><Link className="button secondary" href={`/cases/${encodeURIComponent(row.activity.case_id)}?from=manager`}>이 업무의 현재 상태</Link>
                {row.activity.store_id !== store.id && (row.activity.kind === 'question' || row.activity.kind === 'feedback') && <Link className="button" href={managerReturnHref({
                  conversation_id: conversation.conversation_id, store_id: row.activity.store_id,
                  ...(row.activity.source_message_id ? { message_id: row.activity.source_message_id } : {}),
                })}>{storeLabel(row.activity.store_id, store, stores)}에서 답변 열기</Link>}
                {row.activity.kind === 'question' && questionItems.some((item) => item.note_id === row.activity?.note_id) && <button type="button" className="button" disabled={replySelectionDisabled}
                  onClick={() => selectReply(parseReplyTarget({ kind: 'facts', note_id: row.activity?.note_id,
                    case_id: row.activity?.case_id, store_id: row.activity?.store_id }))}>이 질문에 답변</button>}
                {row.activity.kind === 'feedback' && feedbackItems.some((item) => item.note_id === row.activity?.note_id) && <button type="button" className="button" disabled={replySelectionDisabled} onClick={() => {
                  const item = feedbackItems.find((value) => value.note_id === row.activity?.note_id);
                  if (item) selectReply(parseReplyTarget({ kind: 'feedback', note_id: item.note_id, case_id: item.case_id,
                    store_id: item.store_id, artifact_ref: item.artifact_ref, interaction_version: item.interaction_version }));
                }}>이 산출물에 의견 남기기</button>}</div>
              </> : <p className="mgr-text">{row.text}</p>}
              {row.targetCaseId && <Link className="mgr-status" href={`/cases/${encodeURIComponent(row.targetCaseId)}?from=manager`}>이 대화의 업무 보기</Link>}
              {row.selectedWorkflowId && <Link className="mgr-status" href={`${STORE_WORKFLOWS_PATH}?workflow_id=${encodeURIComponent(row.selectedWorkflowId)}`}>이 대화의 업무 방식 보기</Link>}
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
              {reviewMessageId && !review?.busy && (!review?.drafts || review.automatic) ? (
                <button
                  className="button secondary"
                  type="button"
                  onClick={() => openReview(reviewMessageId)}
                >
                  {review?.loadError ? '맡길 내용 다시 불러오기' : '맡길 내용 확인하기'}
                </button>
              ) : null}
              {reviewMessageId && review && (!review.automatic || review.loadError || Boolean(review.drafts?.length)) ? (
                <IntentReviewList
                  review={review}
                  store={store}
                  stores={stores}
                  mode={selectedMode}
                  onModeChange={setSelectedMode}
                  onConfirm={(item) => confirm(reviewMessageId, item)}
                  onDismiss={(item, edit) => dismiss(reviewMessageId, item, edit)}
                />
              ) : null}
            </li>
          );
        })}
      </ol>
      <ManagerQuestionsPanel key={`questions-${questionRevision}-${activityRevision}`} store={store} onItems={receiveQuestions} hideWhenEmpty
        selectionDisabled={replySelectionDisabled}
        excludeNoteIds={activity.page?.items.filter((item) => item.kind === 'question').map((item) => item.note_id)}
        onSelect={(question) => selectReply(parseReplyTarget({ kind: 'facts', note_id: question.note_id,
          case_id: question.case_id, store_id: question.store_id }))} />
      {stoppedPolling ? (
        <div className="mgr-notice" role="status">
          <p>자동 확인을 멈췄어요.</p>
          <button className="button secondary" type="button" onClick={() => setPolls(0)}>
            처리 상태 다시 확인하기
          </button>
        </div>
      ) : null}
      <ManagerTaskFeedbackPanel key={`feedback-${questionRevision}-${activityRevision}`} store={store} onItems={receiveFeedback}
        selectionDisabled={replySelectionDisabled}
        excludeNoteIds={activity.page?.items.filter((item) => item.kind === 'feedback').map((item) => item.note_id)}
        onSelect={(item) => selectReply(parseReplyTarget({ kind: 'feedback', note_id: item.note_id,
          case_id: item.case_id, store_id: item.store_id, artifact_ref: item.artifact_ref,
          interaction_version: item.interaction_version }))} />
      {replyNotice && <p role="status">{replyNotice}</p>}
      {replyTarget && <div ref={replyContext} className="manager-panel" role="region" aria-label="선택한 답변 대상">
        <h3>{replyTarget.kind === 'feedback' ? '의견을 남길 산출물' : '답변할 질문'}</h3>
        <blockquote className="mgr-reply-preview" tabIndex={0} aria-label="답변 대상 질문">{replyPrompt
          ?? '저장된 답변 대상을 확인하고 있습니다. 접수 확인 대기 답변은 원래 요청으로 확인합니다.'}</blockquote>
        {replyTarget.kind === 'feedback' && feedbackItems.some((item) => item.note_id === replyTarget.note_id) && <details open>
          <summary>선택한 산출물</summary><div className="mgr-reply-preview" tabIndex={0} role="region" aria-label="선택한 산출물">
            {feedbackItems.find((item) => item.note_id === replyTarget.note_id)?.artifact_body}
          </div></details>}
      </div>}
      {sendError ? <ErrorNotice error={sendError} /> : null}
      </div>
      </div>
      <form
        className="mgr-composer"
        onSubmit={(event) => {
          event.preventDefault();
          if (replyTarget) void sendReply(); else void send();
        }}
      >
        {(draftStore.notice || !draftStore.ready || draftStore.savedFingerprint !== draftFingerprint) && <div className="field">
          <p className="reg-hint" role="status">{!draftStore.ready ? draftStore.notice || '저장된 초안을 확인하고 있습니다.'
            : draftStore.saving ? '초안 저장 중' : draftStore.conflict || draftStore.saveFailed ? draftStore.notice
              : draftStore.savedFingerprint !== draftFingerprint ? '작성 중 · 잠시 후 초안을 저장합니다.' : draftStore.notice}</p>
          {!draftStore.ready && draftStore.notice && <button type="button" className="button secondary" onClick={() => void draftStore.reload()}>초안 다시 확인</button>}
          {draftStore.conflict && <button type="button" className="button secondary" onClick={() => void draftStore.reload()}>서버 초안으로 바꾸기</button>}
          {draftStore.ready && draftStore.saveFailed && !draftStore.saving && !draftStore.conflict && draftStore.savedFingerprint !== draftFingerprint && <button type="button" className="button secondary"
            onClick={() => void draftStore.save(draftContent)}>초안 저장 다시 확인</button>}
        </div>}
        {replyTarget && <div className="mgr-reply-target field" data-reply-kind={replyTarget.kind}>
          <Link href={`/cases/${encodeURIComponent(replyTarget.case_id)}?from=manager`}>
            <span>{(stores ?? [store]).find((item) => item.id === replyTarget.store_id)?.name ?? '매장 이름 확인 필요'} · {replyTarget.kind === 'feedback' ? '산출물 의견' : '질문 답변'}</span>
            <span className="mgr-reply-target-summary">{replyPrompt || '질문 내용을 다시 확인해 주세요.'}</span>
          </Link>
          <button type="button" className="button secondary mgr-reply-cancel" aria-label="답변 대상 해제하고 새 요청으로 작성하기" title="새 요청으로 작성하기" disabled={replyBusy || Boolean(pendingReply) && !replyBlocked}
            onClick={() => { if (pendingReply) setDraft(pendingReply.body); setPendingReply(null);
              setReplyTarget(null); setReplyBlocked(false); setReplyError(null);
              requestAnimationFrame(() => input.current?.focus({ preventScroll: true })); }}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18" /></svg>
          </button>
        </div>}
        {replyError && <p className="field" role="alert">{replyError}</p>}
        {taskCandidate && !replyTarget && <div className="mgr-reply-target field" role="region" aria-label="선택한 업무">
          <div>
            <span>{targetCaseId ? '이 업무에 대한 대화' : '대화 대상으로 선택할 업무'}</span>
            {selectedTask ? <>
              <Link className="mgr-reply-target-summary" href={`/cases/${encodeURIComponent(taskCandidate)}?from=manager`}>{selectedTask.title}</Link>
              <p className="reg-hint">{(stores ?? [store]).find((item) => item.id === selectedTask.storeId)?.name ?? '매장 이름 확인 필요'} · “이 업무는 알아서 진행해 줘”처럼 적어 주세요.</p>
              {!targetCaseId && <button type="button" className="button secondary" disabled={replySelectionDisabled}
                onClick={() => { setTargetCaseId(taskCandidate); setSelectedMode(''); setReplyTarget(null);
                  requestAnimationFrame(() => input.current?.focus({ preventScroll: true })); }}>이 업무에 대해 쓰기</button>}
            </> : <p role="status">{selectedTask === undefined ? '업무와 원래 대화를 확인하고 있습니다.'
              : '이 대화에서 해당 업무를 확인하지 못했습니다. 업무 상세에서 다시 선택해 주세요.'}</p>}
          </div>
          <button type="button" className="button secondary mgr-reply-cancel" aria-label="업무 선택 해제하고 새 요청으로 작성하기"
            disabled={sending || replyBusy} onClick={() => { setTargetCaseId(undefined); setDismissedTaskRequest(true);
              requestAnimationFrame(() => input.current?.focus({ preventScroll: true })); }}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18" /></svg>
          </button>
        </div>}
        {selectedWorkflow && <div className="mgr-reply-target field" role="region" aria-label="선택한 업무 방식">
          <Link href={`${STORE_WORKFLOWS_PATH}?workflow_id=${encodeURIComponent(selectedWorkflow.selectedWorkflowId)}`}>
            업무 방식 초안 {selectedWorkflow.expectedWorkflowRevision}차를 보고 대화합니다
          </Link><p className="reg-hint">대화에서 저장한 변경은 같은 업무 흐름에 표시합니다.</p>
        </div>}
        {orphanedWorkflow && <div className="field" role="status"><p>다른 업무 방식에 대해 작성하던 초안입니다. 해당 업무를 열거나 새 요청으로 바꿔 주세요.</p>
          <Link className="button secondary" href={`${STORE_WORKFLOWS_PATH}?workflow_id=${encodeURIComponent(orphanedWorkflow.selectedWorkflowId)}`}>작성하던 업무 방식 열기</Link>
          <button type="button" className="button secondary" onClick={() => setRestoredWorkflow(null)}>내용을 유지하고 새 요청으로 작성</button></div>}
        {!replyTarget && !targetCaseId && !selectedWorkflow && !orphanedWorkflow && <div className="mgr-composer-mode field">
          <label htmlFor="mgr-interaction-mode">이번 업무의 진행 방식</label>
          <select id="mgr-interaction-mode" value={selectedMode} onChange={(event) => {
            if (event.target.value === '' || interactionMode(event.target.value)) setSelectedMode(event.target.value);
          }}>
            <option value="">{currentDefault ? `기본값 · ${INTERACTION_LABEL[currentDefault.mode]}` : '진행 방식 선택'}</option>
            <option value="autonomous">알아서 진행</option>
            <option value="collaborative">대화하며 진행</option>
          </select>
          {!selectedMode && <p className="reg-hint">{currentDefault ? '새 업무에 개인 기본값을 적용합니다. 일반 질문은 바로 답변합니다.'
            : defaultFailed ? '개인 기본값을 불러오지 못했습니다. 이번 요청의 방식을 직접 골라 주세요.'
              : currentDefault === null ? '업무를 맡길 때 방식을 고릅니다. 일반 질문은 선택 없이 보낼 수 있습니다.'
                : !defaultStoreId ? '매장을 고르면 해당 매장의 개인 기본값을 확인합니다.'
              : '개인 기본값을 확인하고 있습니다. 이번 요청의 방식을 직접 고를 수도 있습니다.'}</p>}
        </div>}
        {!replyTarget && !targetCaseId && !selectedWorkflow && !orphanedWorkflow && conversation.store_ids.length > 1 ? (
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
        <label className="sr-only" htmlFor="mgr-input">{replyTarget ? replyTarget.kind === 'feedback' ? '산출물에 대한 의견' : '질문에 대한 답변' : '매니저에게 보낼 메시지'}</label>
        {/* Enter 는 줄바꿈이다. 전송은 이름 있는 버튼으로만 한다. */}
        <textarea
          ref={input}
          id="mgr-input"
          value={pendingReply?.body ?? draft}
          maxLength={MAX_MESSAGE_CHARS}
          rows={2}
          disabled={!draftStore.ready || preparingWorkflow || replyBusy || Boolean(pendingReply)}
          onChange={(event) => setDraft(event.target.value)}
          placeholder={replyTarget ? '선택한 업무에 답변을 적어 주세요' : targetCaseId ? '이 업무의 진행 방식 변경이나 질문을 적어 주세요' : '매니저에게 맡길 일을 적어 주세요'}
        />
        <button
          className="button mgr-send"
          type="submit"
          disabled={sending || replyBusy || (!pendingReply && !draft.trim()) || !draftStore.ready || draftStore.conflict || replyBlocked
            || Boolean(targetCaseId && !selectedTask) || Boolean(orphanedWorkflow)
            || Boolean(replyTarget && !pendingReply && !(replyTarget.kind === 'facts' ? questionItems : feedbackItems).some((item) => item.note_id === replyTarget.note_id))}
          aria-busy={sending || replyBusy}
        >
          {preparingWorkflow ? '업무 초안 준비 중' : sending || replyBusy ? '보내는 중이에요' : pendingReply ? '같은 답변으로 접수 확인' : replyTarget ? replyTarget.kind === 'feedback' ? '의견 보내기' : '답변 보내기' : '보내기'}
        </button>
      </form>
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
            <Link href={`/cases/${encodeURIComponent(caseId)}?from=manager`}>업무 보기</Link>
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
  mode,
  onModeChange,
  onConfirm,
  onDismiss,
}: {
  review: Review;
  store: Store;
  stores?: readonly Store[];
  mode: InteractionMode | '';
  onModeChange: (mode: InteractionMode) => void;
  onConfirm: (items: IntentDraft[]) => void;
  onDismiss: (item: IntentDraft, edit: boolean) => void;
}) {
  const modeId = useId();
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
      {review.drafts.some((item) => item.kind !== 'question' && !review.outcomes[item.intent_id]) && <div className="field">
        <label htmlFor={modeId}>접수할 업무의 진행 방식</label>
        <select id={modeId} value={mode} disabled={review.busy}
          onChange={(event) => { if (interactionMode(event.target.value)) onModeChange(event.target.value); }}>
          <option value="">요청의 선택 또는 개인 기본값 사용</option>
          <option value="autonomous">알아서 진행</option><option value="collaborative">대화하며 진행</option>
        </select><p className="reg-hint">처음 맡기는 업무에 선택이나 기본값이 없다면 여기서 골라 주세요. 일반 질문은 바로 답변합니다.</p>
      </div>}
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
