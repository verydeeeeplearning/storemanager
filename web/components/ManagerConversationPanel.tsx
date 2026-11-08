'use client';

import Link from 'next/link';
import { createContext, lazy, Suspense, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState, type ComponentProps, type ReactNode } from 'react';
import type { ManagerConversationsLoad } from '@/lib/manager-conversation-view';
import type { ManagerConversationLocation } from '@/lib/manager-return-context';
import { ManagerCompanion, ManagerAvatarSlot } from './ManagerCompanion';

import {MANAGER_MOTION_PREFERENCE,motionPreference as readMotionPreference} from '@/lib/manager-motion-preference';
import type {MotionMode} from '@/lib/manager-motion-director';

const Conversation = lazy(() => import('./ManagerConversationSurface')
  .then(({ ManagerConversationSurface }) => ({ default: ManagerConversationSurface })));
const Panel = createContext<{ open: boolean; show: (opener: HTMLElement) => void } | null>(null);
type Store = { id: string; name: string };
export type ManagerPanelRequest = { initial: ManagerConversationsLoad; store: Store | null; location: ManagerConversationLocation | null };
type Scope = { scopeKey: string; store: Store | null; stores: readonly Store[]; enabled: boolean; request?: ManagerPanelRequest };
const WorkspaceScope = createContext<((scope: Scope) => () => void) | null>(null);
export type PreparedManagerWorkflow = { storeId: string; workflowId: string; draftRevision: number };
export type ManagerWorkflowContext = { storeId: string; workflowId: string | null; draftRevision: number | null;
  prepare?: () => Promise<PreparedManagerWorkflow | null>; onChanged: () => void };
type WorkflowRegistration = { storeId: string; read: () => ManagerWorkflowContext };
const WorkflowScope = createContext<((context: WorkflowRegistration) => () => void) | null>(null);

/** The existing panel owns chat; a workflow page contributes only scoped context. */
export function useManagerWorkflowContext(context: ManagerWorkflowContext) {
  const register = useContext(WorkflowScope);
  const latest = useRef(context);
  useLayoutEffect(() => { latest.current = context; });
  const read = useCallback(() => latest.current, []);
  useLayoutEffect(() => register?.({ storeId: context.storeId, read }), [register, context.storeId, context.workflowId, context.draftRevision, read]);
}

/** The layout owns the conversation; pages supply only their verified scope. */
export function ManagerWorkspace({ children }: { children: ReactNode }) {
  const [scope, setScope] = useState<Scope | null>(null);
  const register = useCallback((next: Scope) => {
    setScope(next);
    return () => setScope((current) => current === next ? null : current);
  }, []);
  return <WorkspaceScope.Provider value={register}>
    <ManagerConversationPanel store={scope?.store ?? null} stores={scope?.stores ?? []}
      enabled={scope?.enabled ?? false} scopeKey={scope?.scopeKey ?? ''} request={scope?.request} persistent>
      {children}
    </ManagerConversationPanel>
  </WorkspaceScope.Provider>;
}

export function ManagerPanelScope({ children, ...scope }: Scope & { children: ReactNode }) {
  const register = useContext(WorkspaceScope);
  const { scopeKey, store, stores, enabled, request } = scope;
  useLayoutEffect(() => register?.({ scopeKey, store, stores, enabled, request }), [register, scopeKey, store, stores, enabled, request]);
  return children;
}

export function ManagerPanelLink({ children, href, ...props }: Omit<ComponentProps<typeof Link>, 'onClick'>) {
  const panel = useContext(Panel);
  const opensPanel = panel !== null && href === '/manager';
  return <Link {...props} href={href} data-manager-panel-trigger={opensPanel ? 'true' : undefined}
    aria-haspopup={opensPanel ? 'dialog' : undefined} aria-expanded={opensPanel ? panel.open : undefined}
    aria-controls={opensPanel ? 'manager-conversation-panel' : undefined}
    onClick={(event) => {
      if (!opensPanel || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault(); panel.show(event.currentTarget);
    }}>{children}</Link>;
}

/** Closing retains the mounted conversation so an unsaved draft is not lost. */
export function ManagerConversationPanel({ children, store, stores, enabled = true, scopeKey = '', persistent = false, request }: {
  children: ReactNode; store: Store | null; stores: readonly Store[]; enabled?: boolean; scopeKey?: string;
  persistent?: boolean; request?: ManagerPanelRequest;
}) {
  const [open, setOpen] = useState(false);
  const [mounted, setMounted] = useState(false);
  const [compact, setCompact] = useState(false);
  const [initial, setInitial] = useState<ManagerConversationsLoad | null>(null);
  const [revision, setRevision] = useState(0);
  const [selection, setSelection] = useState<ManagerPanelRequest | null>(null);
  const [wide, setWide] = useState(false);
  const [workflow, setWorkflow] = useState<WorkflowRegistration | null>(null);
  const registerWorkflow = useCallback((next: WorkflowRegistration) => {
    if (!enabled || next.storeId !== store?.id) return () => {};
    setWorkflow(next);
    if (window.matchMedia('(min-width: 1100px)').matches) { setMounted(true); setOpen(true); }
    return () => setWorkflow((current) => current === next ? null : current);
  }, [enabled, store?.id]);
  const [motionMode,setMotionMode]=useState<MotionMode>('lively');
  const reducedMotion=motionMode==='reduced';
  useEffect(()=>{const timer=setTimeout(()=>{try{setMotionMode(readMotionPreference(localStorage.getItem(MANAGER_MOTION_PREFERENCE)));}catch{/* Keep the session preference if storage is unavailable. */}},0);return()=>clearTimeout(timer);},[]);
  const changeMotionMode=useCallback((value:MotionMode)=>{setMotionMode(value);try{localStorage.setItem(MANAGER_MOTION_PREFERENCE,value);}catch{/* The session remains usable without persistence. */}},[]);
  const [bound, setBound] = useState({ scopeKey, enabled, request });
  const dialog = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  if (bound.scopeKey !== scopeKey || bound.enabled !== enabled) {
    setBound({ scopeKey, enabled, request });
    setOpen(enabled && Boolean(request)); setMounted(enabled && Boolean(request));
    setInitial(enabled ? request?.initial ?? null : null); setSelection(enabled ? request ?? null : null);
    setWide(false); setRevision(0);
  } else if (bound.request !== request) {
    setBound({ scopeKey, enabled, request });
    if (request && enabled) {
      setSelection(request); setInitial(request.initial); setRevision(0); setMounted(true); setOpen(true);
    }
  }

  useEffect(() => {
    if (!mounted || !enabled || selection && revision === 0) return;
    const controller = new AbortController();
    void (async () => {
      setInitial(null);
      try {
        const conversationId = selection?.location?.conversation_id;
        const response = await fetch(conversationId ? `/api/manager/conversations/${conversationId}` : '/api/manager/conversations', { cache: 'no-store', signal: controller.signal });
        const payload: unknown = await response.json();
        if (!controller.signal.aborted) setInitial(response.ok ? { ok: true, page: conversationId ? { items: [payload], next_cursor: null } : payload }
          : { ok: false, status: response.status, payload });
      } catch {
        if (!controller.signal.aborted) setInitial({ ok: false, status: 0, payload: null });
      }
    })();
    return () => controller.abort();
  }, [mounted, revision, enabled, scopeKey, selection]);

  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (!open) {
      if (element.open) {
        element.close();
        requestAnimationFrame(() => {
          const target = opener.current?.isConnected ? opener.current : document.querySelector<HTMLElement>('[data-manager-panel-trigger="true"]');
          target?.focus({ preventScroll: true });
        });
      }
      return;
    }
    const media = window.matchMedia('(max-width: 1099px)');
    let frame = 0;
    let live = true;
    const show = () => {
      if (!live || !dialog.current?.isConnected) return;
      setCompact(media.matches);
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const current = dialog.current;
        if (!live || !current?.isConnected) return;
        if (current.open) current.close();
        if (media.matches) current.showModal(); else current.show();
        heading.current?.focus({ preventScroll: true });
      });
    };
    show(); media.addEventListener('change', show);
    return () => { live = false; media.removeEventListener('change', show); cancelAnimationFrame(frame); };
  }, [open, scopeKey, enabled]);

  return <WorkflowScope.Provider value={registerWorkflow}><Panel.Provider value={enabled ? { open, show: (element) => { opener.current = element; setMounted(true); setOpen(true);
    if (open) heading.current?.focus({ preventScroll: true }); } } : null}>
    <ManagerCompanion enabled={enabled} open={open} reduced={reducedMotion} mode={motionMode} dialog={dialog} scopeKey={scopeKey} storeId={(selection?selection.store:store)?.id}
      onOpen={element=>{opener.current=element;setMounted(true);setOpen(true);}} onClose={()=>setOpen(false)}>
    <div className="manager-panel-host" data-panel-open={enabled && open} data-panel-wide={wide} data-companion={enabled}>
      {children}
      {enabled && <dialog ref={dialog} id="manager-conversation-panel" className="manager-chat-panel workspace-shell"
        aria-labelledby="manager-panel-title" aria-modal={compact && open ? true : undefined}
        onCancel={(event) => { event.preventDefault(); setOpen(false); }}
        onKeyDown={(event) => { if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); setOpen(false); } }}>
        <header className="manager-chat-panel-head">
          <h2 id="manager-panel-title" ref={heading} tabIndex={-1}>매니저 대화</h2>
          <button type="button" className="manager-panel-expand" aria-pressed={wide} onClick={() => setWide((value) => !value)}>{wide ? '폭 줄이기' : '넓게 보기'}</button>
          <button type="button" className="button secondary" onClick={() => setOpen(false)} aria-label="대화 패널 닫기">닫기</button>
        </header>
        <div className="manager-chat-panel-body">
          {mounted && (initial ? <>
            {!initial.ok && <button type="button" className="button secondary" onClick={() => setRevision((value) => value + 1)}>대화 다시 불러오기</button>}
            <Suspense fallback={<><ManagerAvatarSlot state="idle" event="" visible={open} reduced={reducedMotion}/><p role="status" aria-busy="true">대화를 불러오고 있습니다.</p></>}>
              <Conversation key={`${scopeKey}:${selection?.location?.conversation_id ?? ''}:${selection?.location?.message_id ?? ''}:${selection?.location?.target_case_id ?? ''}`}
                initial={initial} store={selection ? selection.store : store} stores={stores} persistent={persistent} visible={open}
                motionPreference={{reduced:reducedMotion,change:value=>changeMotionMode(value?'reduced':'lively'),mode:motionMode,changeMode:changeMotionMode}}
                anchorMessageId={selection?.location?.message_id} requestedTaskId={workflow ? undefined : selection?.location?.target_case_id}
                workflowContext={workflow && workflow.storeId === store?.id ? workflow.read : undefined} />
            </Suspense>
          </> : <><ManagerAvatarSlot state="idle" event="" visible={open} reduced={reducedMotion}/><p role="status" aria-busy="true">대화를 불러오고 있습니다.</p></>)}
        </div>
      </dialog>}
    </div>
    </ManagerCompanion>
  </Panel.Provider></WorkflowScope.Provider>;
}
