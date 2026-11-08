'use client';

import { useEffect, useRef, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import { workflowRequest, type WorkflowChange } from '@/lib/store-workflow';

const TITLE: Record<WorkflowChange['status'], string> = {
  applied: '매니저가 바꾼 내용', blocked: '저장하지 않은 변경', cancelled: '그대로 둔 변경', undone: '되돌린 변경', save_failed: '저장하지 못한 변경',
};
const STATUS: Record<WorkflowChange['status'], string> = {
  applied: '초안에 저장했습니다.', blocked: '표준 점검에서 막혀 업무 방식을 바꾸지 않았습니다.', cancelled: '변경하지 않고 그대로 두었습니다.',
  undone: '이전 내용으로 되돌렸습니다.', save_failed: '화면에서 먼저 바뀐 내용이 있어 저장하지 않았습니다.',
};
const CHECK = { passed: '표준 점검 통과', warning: '표준 점검 통과(확인할 점 있음)', blocked: '표준 점검에서 막힘' };

/** Recent change sets with the two owner actions the ledger allows: undo applied, leave blocked. */
export function StoreWorkflowChanges({ storeId, workflowId, draftRevision, disabled, onChanged }: {
  storeId: string; workflowId: string; draftRevision: number; disabled: boolean; onChanged: () => void;
}) {
  const [changes, setChanges] = useState<WorkflowChange[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const command = useRef<{ key: string; id: string } | null>(null);
  useEffect(() => {
    const abort = new AbortController();
    void workflowRequest<{ changes: WorkflowChange[] }>(storeId, `/${workflowId}/changes`, undefined, 'GET', abort.signal)
      .then((value) => { if (!abort.signal.aborted) { setChanges(value.changes.slice(0, 5)); setError(''); } })
      .catch((e: Error) => { if (!abort.signal.aborted) setError(e.message); });
    return () => abort.abort();
  }, [storeId, workflowId, draftRevision]);

  async function close(change: WorkflowChange, action: 'undo' | 'cancel') {
    const key = `${change.change_id}:${action}`;
    if (command.current?.key !== key) command.current = { key, id: crypto.randomUUID() };
    setBusy(true); setError('');
    try {
      const closed = await workflowRequest<WorkflowChange>(storeId, `/${workflowId}/changes/${change.change_id}/${action}`, { command_id: command.current.id });
      command.current = null;
      setChanges((items) => items.map((item) => item.change_id === closed.change_id ? closed : item));
      onChanged();
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  if (!changes.length && !error) return null;
  return <section className="store-workflow-review" aria-label="최근 변경 내용" data-companion-obstacle>
    <h3>최근 변경 내용</h3>
    {error && <p role="alert">{error}</p>}
    {changes.map((change) => {
      const titleId = `workflow-change-${change.change_id}`;
      const undoable = change.status === 'applied' && change.result_revision === draftRevision;
      const issues = change.check.blocking.length ? change.check.blocking : change.check.warnings;
      return <article className="store-workflow-run" key={change.change_id} aria-labelledby={titleId}>
        <div className="store-workflow-toolbar"><b id={titleId}>{TITLE[change.status]}</b>
          <time dateTime={change.created_at}>{displayDateTime(change.created_at)}</time></div>
        <p>{change.origin === 'manager' ? '매니저 대화에서 요청한 변경입니다. ' : '화면에서 요청한 변경입니다. '}{STATUS[change.status]}</p>
        <ul>{change.summary.map((line, index) => <li key={`${index}:${line}`}>{line}</li>)}</ul>
        <p><b>{CHECK[change.check.status]}</b> · 기준 초안 {change.base_draft_revision}차{change.result_revision ? ` → ${change.result_revision}차` : ''}</p>
        {issues.length > 0 && <ul>{issues.map((issue, index) => <li key={`${issue.code}:${index}`}>{issue.message}</li>)}</ul>}
        {change.status === 'applied' && !undoable && <p>이 변경 뒤에 업무 방식이 다시 바뀌어 여기서 되돌릴 수 없습니다.</p>}
        <div className="store-workflow-toolbar">
          {undoable && <button type="button" className="button secondary" disabled={disabled || busy} onClick={() => void close(change, 'undo')}>이 변경 되돌리기</button>}
          {change.status === 'blocked' && <button type="button" className="button secondary" disabled={disabled || busy} onClick={() => void close(change, 'cancel')}>그대로 두기</button>}
        </div>
      </article>;
    })}
  </section>;
}
