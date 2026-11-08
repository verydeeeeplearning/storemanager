'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { draftMutation, draftWire, readDraft, type DraftContent, type DraftWire } from './manager-conversation-draft';

type Command = DraftWire & { expected_version: number; idempotency_key: string };
export const EMPTY_DRAFT: DraftContent = { text: '', pending: [], selectedStoreId: '', interactionMode: '',
  replyTarget: null, pendingReply: null };
async function readSnapshot(path: string, conversationId: string, signal?: AbortSignal) {
  try {
    const response = await fetch(path, { cache: 'no-store', signal });
    return response.ok ? readDraft(await response.json(), conversationId) : undefined;
  } catch { return undefined; }
}

export function useManagerConversationDraft(conversationId: string | undefined,
  onRestore: (content: DraftContent) => void) {
  const [ready, setReady] = useState(false);
  const [notice, setNotice] = useState('');
  const [savedFingerprint, setSavedFingerprint] = useState('');
  const [conflict, setConflict] = useState(false);
  const [loadedId, setLoadedId] = useState<string>();
  const [saving, setSaving] = useState(false);
  const [saveFailed, setSaveFailed] = useState(false);
  const version = useRef(0);
  const command = useRef<Command | null>(null);
  const chain = useRef<Promise<boolean>>(Promise.resolve(true));
  const generation = useRef(0);
  const restore = useRef(onRestore);
  const lastSaved = useRef('');
  useEffect(() => { restore.current = onRestore; }, [onRestore]);
  const path = conversationId ? `/api/manager/conversations/${encodeURIComponent(conversationId)}/draft` : null;
  const applyRead = useCallback((parsed: Awaited<ReturnType<typeof readSnapshot>>, own: number, signal?: AbortSignal) => {
      if (own !== generation.current || signal?.aborted) return;
      setLoadedId(conversationId);
      if (parsed === undefined) { setReady(false); setNotice('저장된 초안을 확인하지 못했습니다. 다시 확인해 주세요.'); return; }
      const content = parsed?.content ?? EMPTY_DRAFT;
      version.current = parsed?.version ?? 0; command.current = null;
      const fingerprint = JSON.stringify(draftWire(content));
      lastSaved.current = fingerprint; setSavedFingerprint(fingerprint);
      restore.current(content); setConflict(false); setReady(true);
      setSaving(false); setSaveFailed(false);
      setNotice(parsed ? `초안을 복원했습니다${parsed.content.pending.length ? ` · 접수 확인 대기 ${parsed.content.pending.length}건` : ''}.` : '');
  }, [conversationId]);
  const reload = useCallback(async () => {
    if (!path || !conversationId) return;
    const own = ++generation.current;
    setReady(false); chain.current = Promise.resolve(true);
    applyRead(await readSnapshot(path, conversationId), own);
  }, [path, conversationId, applyRead]);
  useEffect(() => {
    const own = ++generation.current;
    version.current = 0; command.current = null;
    lastSaved.current = ''; chain.current = Promise.resolve(true);
    const controller = new AbortController();
    if (path && conversationId) void readSnapshot(path, conversationId, controller.signal)
      .then((parsed) => applyRead(parsed, own, controller.signal));
    return () => { generation.current += 1; controller.abort(); };
  }, [path, conversationId, applyRead]);
  const save = useCallback((content: DraftContent): Promise<boolean> => {
    const snapshot = draftWire(content);
    const fingerprint = JSON.stringify(snapshot);
    const own = generation.current;
    const job = async (): Promise<boolean> => {
      if (!path || !conversationId || loadedId !== conversationId || !ready || conflict || own !== generation.current) return false;
      async function write(value: Command): Promise<boolean> {
        if (!draftMutation(value)) { setSaveFailed(true); setNotice('초안은 UTF-8 2,000바이트 안에서 저장할 수 있습니다.'); return false; }
        command.current = value;
        setSaving(true);
        try {
          const response = await fetch(path!, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(value) });
          const parsed = response.ok ? readDraft(await response.json(), conversationId!) : undefined;
          if (own !== generation.current) return false;
          if (parsed) {
            version.current = parsed.version; command.current = null;
            lastSaved.current = JSON.stringify(draftWire(parsed.content)); setSavedFingerprint(lastSaved.current);
            setNotice('초안 저장됨 · 최대 하루 보관');
            setSaveFailed(false);
            return true;
          }
          if (response.status === 409) {
            command.current = null; setConflict(true);
            setNotice('다른 창에서 초안이 바뀌었습니다. 현재 내용은 유지했습니다. 서버 초안을 불러오거나 현재 내용을 복사해 보관해 주세요.');
          } else {
            setNotice('초안 저장 여부를 확인하지 못했습니다. 현재 내용을 유지하고 같은 요청으로 다시 확인합니다.');
          }
        } catch { if (own === generation.current) setNotice('초안 연결을 확인하지 못했습니다. 현재 내용을 유지했습니다.'); }
        finally { if (own === generation.current) setSaving(false); }
        if (own === generation.current) setSaveFailed(true);
        return false;
      }
      if (command.current && !(await write(command.current))) return false;
      if (lastSaved.current === fingerprint) return true;
      return write({ ...snapshot, expected_version: version.current,
        idempotency_key: `draft-${crypto.randomUUID()}` });
    };
    const result = chain.current.then(job, job);
    chain.current = result;
    return result;
  }, [path, conversationId, loadedId, ready, conflict]);
  const active = loadedId === conversationId;
  return { ready: active && ready, notice: active ? notice : '',
    savedFingerprint: active ? savedFingerprint : '', conflict: active && conflict,
    saving: active && saving, saveFailed: active && saveFailed, save, reload };
}
