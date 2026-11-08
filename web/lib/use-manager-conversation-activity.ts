'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { mergeConversationActivity, readConversationActivity, type ConversationActivityPage } from './manager-conversation-activity';

type Reading = { conversationId: string; page: ConversationActivityPage | null; error: string; denied?: boolean };
export function useManagerConversationActivity(conversationId: string | undefined, stores: readonly string[], replyRevision: number | string,
  onPage?: (page: ConversationActivityPage) => void) {
  const [reading, setReading] = useState<Reading>();
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [polls, setPolls] = useState(0);
  const controller = useRef<AbortController | null>(null);
  const storesKey = stores.join(',');
  const current = reading?.conversationId === conversationId ? reading : undefined;
  const refresh = useCallback(() => { setPolls(0); setRevision((value) => value + 1); }, []);
  const fetchPage = useCallback(async (id: string, cursor: string | null, signal: AbortSignal) => {
    try {
      const query = new URLSearchParams({ limit: '50' });
      if (cursor) query.set('cursor', cursor);
      const response = await fetch(`/api/manager/conversations/${id}/activity?${query}`, { cache: 'no-store', signal });
      const payload: unknown = await response.json();
      return { page: response.ok ? readConversationActivity(payload, storesKey.split(',')) : null,
        denied: [401, 403, 404].includes(response.status) };
    } catch { return { page: null, denied: false }; }
  }, [storesKey]);
  useEffect(() => {
    if (!conversationId) return;
    const abort = new AbortController();
    controller.current = abort;
    void fetchPage(conversationId, null, abort.signal).then(({ page, denied }) => {
      if (abort.signal.aborted) return;
      if (denied) window.dispatchEvent(new Event('manager-access-denied'));
      if (page) onPage?.(page);
      setBusy(false);
      setReading((previous) => {
        const retained = previous?.conversationId === conversationId ? previous.page : null;
        return { conversationId, page: page ? { ...page, items: mergeConversationActivity(retained?.items ?? [], page.items) }
          : denied ? null : retained, denied: page ? false : denied || previous?.denied === true,
          error: page ? '' : '업무 기록의 최신 상태를 확인하지 못했습니다. 다시 확인해 주세요.' };
      });
    });
    const visible = () => { if (document.visibilityState === 'visible') refresh(); };
    window.addEventListener('focus', refresh);
    window.addEventListener('online', refresh);
    document.addEventListener('visibilitychange', visible);
    return () => { abort.abort(); window.removeEventListener('focus', refresh);
      window.removeEventListener('online', refresh); document.removeEventListener('visibilitychange', visible); };
  }, [conversationId, revision, replyRevision, fetchPage, refresh, onPage]);
  useEffect(() => {
    if (!current?.page || busy || polls >= 20) return;
    const timer = setTimeout(() => {
      if (document.visibilityState === 'visible') { setPolls((count) => count + 1); setRevision((value) => value + 1); }
    }, 15000);
    return () => clearTimeout(timer);
  }, [current, busy, polls]);
  useEffect(() => {
    if (!current?.page?.items.length) return;
    const expiry = Math.min(...current.page.items.map((item) => Date.parse(item.expires_at)));
    const timer = setTimeout(() => setReading((value) => value?.page ? { ...value,
      page: { ...value.page, items: value.page.items.filter((item) => Date.parse(item.expires_at) > Date.now()) } } : value),
    Math.min(2147483647, Math.max(0, expiry - Date.now())));
    return () => clearTimeout(timer);
  }, [current]);
  async function loadOlder() {
    const cursor = current?.page?.next_cursor;
    const abort = controller.current;
    if (!conversationId || !cursor || busy || !abort || abort.signal.aborted) return;
    setBusy(true);
    const { page, denied } = await fetchPage(conversationId, cursor, abort.signal);
    if (abort.signal.aborted) return;
    setBusy(false);
    if (denied) window.dispatchEvent(new Event('manager-access-denied'));
    if (page) onPage?.(page);
    if (page) setReading((value) => value?.page && value.conversationId === conversationId
      ? { ...value, error: '', page: { ...page, items: mergeConversationActivity(value.page.items, page.items) } } : value);
    else setReading((value) => value && value.conversationId === conversationId
      ? { ...value, page: denied ? null : value.page, denied, error: '이전 업무 기록을 불러오지 못했습니다. 다시 확인해 주세요.' } : value);
  }
  return { page: current?.page, error: current?.error, ready: Boolean(current), busy,
    paused: polls >= 20, denied: current?.denied === true, refresh, loadOlder };
}
