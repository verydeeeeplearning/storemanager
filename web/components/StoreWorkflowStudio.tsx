'use client';

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type DragEvent } from 'react';
import { ManagerPanelLink, useManagerWorkflowContext } from './ManagerConversationPanel';
import { StoreWorkflowChanges } from './StoreWorkflowChanges';
import { StoreWorkflowRunResult } from './StoreWorkflowRunResult';
import { StoreWorkflowSimulation } from './StoreWorkflowSimulation';
import { seoulToday } from '@/lib/business-date';
import { displayDateTime, displayZonedDateTime } from '@/lib/display-date';
import { useUnsavedGuard } from '@/lib/use-unsaved-guard';
import {
  WORKFLOW_BLOCKS, connectWorkflow, initialWorkflow, newWorkflowNode, workflowRequest, WorkflowRequestError,
  type StoreWorkflow, type WorkflowCapabilities, type WorkflowDefinition, type WorkflowEdge,
  type WorkflowCheckReport, type WorkflowLayout, type WorkflowNode, type WorkflowNodeType, type WorkflowRun, type WorkflowValidation,
  workflowBranches,
} from '@/lib/store-workflow';

const STATE = { draft: '작성 중', active: '사용 중', paused: '잠시 멈춤', stopped: '중지됨' };
const BRANCH = { next: '다음 단계', yes: '조건에 맞으면', no: '그 외에는' };
const DECISION_BRANCH = { next: '다음 단계', yes: 'Decision이 예라고 하면', no: 'Decision이 아니요라고 하면' };
const branchLabel = (type: WorkflowNodeType, branch: keyof typeof BRANCH) => (type === 'decide' ? DECISION_BRANCH : BRANCH)[branch];
const CHECK_RESULT = { passed: '표준 사례를 모두 통과했습니다.', warning: '표준 사례는 통과했지만 확인할 점이 있습니다.',
  blocked: '표준 사례에서 막힌 문제가 있습니다. 이대로 적용하지 않습니다.' };
const WORKER = { running: '자동 실행 대기 중', busy: '업무 처리 중', stale: '연결 확인 필요', stopped: '자동 실행 중단', unconfigured: '자동 실행 연결 전', offline: '연결 확인 필요' };

export function StoreWorkflowStudio({ storeId, storeName, initialWorkflowId }: { storeId: string; storeName: string; initialWorkflowId?: string }) {
  const [items, setItems] = useState<StoreWorkflow[]>([]);
  const [capabilities, setCapabilities] = useState<WorkflowCapabilities | null>(null);
  const [saved, setSaved] = useState<StoreWorkflow | null>(null);
  const [definition, setDefinition] = useState<WorkflowDefinition | null>(null);
  const [layout, setLayout] = useState<WorkflowLayout>({ positions: [] });
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [conflict, setConflict] = useState<StoreWorkflow | null>(null);
  const [validation, setValidation] = useState<WorkflowValidation | null>(null);
  const [checkReport, setCheckReport] = useState<WorkflowCheckReport | null>(null);
  const [runs, setRuns] = useState<WorkflowRun[]>([]);
  const [runError, setRunError] = useState('');
  const [runPolls, setRunPolls] = useState(0);
  const [pageVisible, setPageVisible] = useState(true);
  const [retryLoad, setRetryLoad] = useState(0);
  const [mobileGraph, setMobileGraph] = useState(false);
  const [connecting, setConnecting] = useState<{ source: string; branch: WorkflowEdge['branch'] } | null>(null);
  const [dragged, setDragged] = useState<{ nodeId?: string; type?: WorkflowNodeType; offsetX: number; offsetY: number } | null>(null);
  const command = useRef<{ key: string; id: string } | null>(null);
  const writeGeneration = useRef(0);
  const creation = useRef<{ template: boolean; content: ReturnType<typeof initialWorkflow> } | null>(null);
  const creationFlight = useRef<Promise<StoreWorkflow | null> | null>(null);
  const creationScope = useRef<{ active: boolean }>({ active: false });
  useLayoutEffect(() => {
    const scope = { active: true }; creationScope.current = scope;
    return () => { scope.active = false; };
  }, [storeId]);
  const dirty = Boolean(definition && saved && JSON.stringify(definition) !== JSON.stringify(saved.definition));
  const layoutDirty = Boolean(saved && JSON.stringify(layout) !== JSON.stringify(saved.layout));
  useUnsavedGuard(dirty || layoutDirty);
  const current = definition?.nodes.find((node) => node.id === selected);
  const positions = definition?.nodes.map((node, index) => layout.positions.find((point) => point.node_id === node.id)
    ?? { node_id: node.id, x: 32, y: 32 + index * 160 }) ?? [];
  const workflowId = saved?.workflow_id;
  const savedRevision = saved?.draft_revision; const savedLayoutRevision = saved?.layout_revision; const savedState = saved?.state;
  const executionConfigured = capabilities?.execution_configured === true;
  const workerCoversWorkflow = capabilities?.execution_worker?.workflow_ids === null || Boolean(workflowId && capabilities?.execution_worker?.workflow_ids?.includes(workflowId));
  const runsPending = runs.some((run) => ['queued', 'pending', 'running'].includes(run.status ?? ''));

  useEffect(() => {
    const changed = () => setPageVisible(document.visibilityState !== 'hidden'); changed();
    document.addEventListener('visibilitychange', changed);
    return () => document.removeEventListener('visibilitychange', changed);
  }, []);
  useEffect(() => {
    if (!workflowId || !capabilities?.execution_configured) return;
    const abort = new AbortController();
    void workflowRequest<{ runs: WorkflowRun[] }>(storeId, `/${workflowId}/runs`, undefined, 'GET', abort.signal)
      .then((value) => { if (!abort.signal.aborted) { setRuns(value.runs); setRunPolls(0); setRunError(''); } })
      .catch((e: Error) => { if (!abort.signal.aborted) setRunError(e.message); });
    return () => abort.abort();
  }, [storeId, workflowId, capabilities?.execution_configured]);
  useEffect(() => {
    if (!workflowId || !pageVisible || !runsPending || runPolls >= 20 || runError) return;
    const abort = new AbortController();
    const timer = setTimeout(() => {
      void workflowRequest<{ runs: WorkflowRun[] }>(storeId, `/${workflowId}/runs`, undefined, 'GET', abort.signal)
        .then((value) => { if (!abort.signal.aborted) { setRuns(value.runs); setRunPolls((count) => count + 1); } })
        .catch((e: Error) => { if (!abort.signal.aborted) setRunError(e.message); });
    }, 3000);
    return () => { clearTimeout(timer); abort.abort(); };
  }, [storeId, workflowId, pageVisible, runsPending, runPolls, runError]);

  const accept = useCallback((value: StoreWorkflow) => {
    setSaved(value); setDefinition(value.definition); setLayout(value.layout); setValidation(value.validation);
    setCheckReport((report) => report?.draft_revision === value.draft_revision ? report : null);
    setSelected((id) => value.definition.nodes.some((node) => node.id === id) ? id : value.definition.nodes[0]?.id ?? null);
    setItems((list) => [value, ...list.filter((item) => item.workflow_id !== value.workflow_id)]);
    setConflict(null); setConnecting(null);
  }, []);

  useEffect(() => {
    if (!workflowId || !pageVisible || busy) return;
    const abort = new AbortController(); let inFlight = false;
    async function refresh() {
      if (inFlight) return; inFlight = true;
      const generation = writeGeneration.current;
      try {
        const [latest, catalog, history] = await Promise.all([
          workflowRequest<StoreWorkflow>(storeId, `/${workflowId}`, undefined, 'GET', abort.signal),
          workflowRequest<WorkflowCapabilities>(storeId, 'capabilities', undefined, 'GET', abort.signal),
          executionConfigured ? workflowRequest<{ runs: WorkflowRun[] }>(storeId, `/${workflowId}/runs`, undefined, 'GET', abort.signal) : Promise.resolve({ runs: [] }),
        ]);
        if (abort.signal.aborted || generation !== writeGeneration.current) return;
        setCapabilities(catalog); setRuns(history.runs); setRunError('');
        if (!dirty && !layoutDirty) accept(latest);
        else if (latest.draft_revision !== savedRevision || latest.layout_revision !== savedLayoutRevision) setConflict(latest);
        else setSaved(latest);
      } catch (e) { if (!abort.signal.aborted) setRunError((e as Error).message); }
      finally { inFlight = false; }
    }
    void refresh();
    const timer = savedState === 'active' ? setInterval(() => void refresh(), 15000) : undefined;
    return () => { abort.abort(); if (timer) clearInterval(timer); };
  }, [storeId, workflowId, pageVisible, busy, savedState, savedRevision, savedLayoutRevision, dirty, layoutDirty, executionConfigured, accept]);

  useEffect(() => {
    const abort = new AbortController();
    void Promise.all([
      workflowRequest<{ workflows: StoreWorkflow[] }>(storeId, '', undefined, 'GET', abort.signal),
      workflowRequest<WorkflowCapabilities>(storeId, 'capabilities', undefined, 'GET', abort.signal),
    ]).then(async ([list, catalog]) => {
      if (abort.signal.aborted) return;
      setItems(list.workflows); setCapabilities(catalog);
      if (initialWorkflowId) accept(await workflowRequest<StoreWorkflow>(storeId, `/${initialWorkflowId}`, undefined, 'GET', abort.signal));
    }).catch((e: Error) => { if (!abort.signal.aborted) setError(e.message); })
      .finally(() => { if (!abort.signal.aborted) setLoading(false); });
    return () => abort.abort();
  }, [storeId, initialWorkflowId, retryLoad, accept]);

  const refreshAfterConversation = useCallback(() => {
    void (async () => {
      try {
        const knownIds = new Set(items.map((item) => item.workflow_id));
        const list = await workflowRequest<{ workflows: StoreWorkflow[] }>(storeId);
        setItems(list.workflows);
        const id = saved?.workflow_id ?? list.workflows.find((item) => !knownIds.has(item.workflow_id))?.workflow_id;
        if (!id) return;
        const latest = await workflowRequest<StoreWorkflow>(storeId, `/${id}`);
        if (dirty || layoutDirty) {
          if (latest.draft_revision !== saved?.draft_revision || latest.layout_revision !== saved?.layout_revision) {
            setConflict(latest); setNotice('대화에서 바뀐 내용이 있습니다. 작성 중인 내용은 비교할 때까지 유지합니다.');
          }
        }
        else { accept(latest); setNotice('매니저가 저장한 최신 업무 방식을 불러왔습니다.'); }
      } catch (e) { setError((e as Error).message); }
    })();
  }, [storeId, saved, items, dirty, layoutDirty, accept]);
  useManagerWorkflowContext({ storeId, workflowId: saved?.workflow_id ?? null, draftRevision: saved?.draft_revision ?? null,
    prepare: async () => {
      const value = saved ?? await create(false);
      return value ? { storeId: value.store_id, workflowId: value.workflow_id, draftRevision: value.draft_revision } : null;
    },
    onChanged: refreshAfterConversation });

  async function selectWorkflow(id: string) {
    if ((dirty || layoutDirty) && !window.confirm('아직 저장하지 않은 내용이 있습니다. 이 내용을 버리고 다른 업무를 열까요?')) return;
    setBusy(true); setError(''); setNotice(''); setRuns([]); setRunError('');
    try { accept(await workflowRequest<StoreWorkflow>(storeId, `/${id}`)); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function write<T>(action: string, body: Record<string, unknown>, method = 'POST'): Promise<T> {
    writeGeneration.current += 1;
    const key = `${saved?.workflow_id ?? 'new'}:${action}:${JSON.stringify(body)}`;
    if (command.current?.key !== key) command.current = { key, id: crypto.randomUUID() };
    const result = await workflowRequest<T>(storeId, action, { ...body, command_id: command.current.id }, method);
    command.current = null;
    return result;
  }

  async function handleFailure(e: unknown) {
    setError((e as Error).message);
    if (e instanceof WorkflowRequestError && e.status === 409 && saved) {
      try { setConflict(await workflowRequest<StoreWorkflow>(storeId, `/${saved.workflow_id}`)); }
      catch { setNotice('최신본도 불러오지 못했습니다. 작성 중인 내용은 이 화면에 유지됩니다.'); }
    }
  }

  function create(template: boolean): Promise<StoreWorkflow | null> {
    if (creationFlight.current) return creationFlight.current;
    if ((dirty || layoutDirty) && !window.confirm('저장하지 않은 내용을 버리고 새 업무를 만들까요?')) return Promise.resolve(null);
    const scope = creationScope.current;
    const flight = (async () => {
      setBusy(true); setError(''); setNotice('');
      try {
        if (!creation.current || creation.current.template !== template) creation.current = { template, content: initialWorkflow(template) };
        const value = await write<StoreWorkflow>('', creation.current.content);
        if (!scope.active || creationScope.current !== scope) return null;
        accept(value); creation.current = null;
        setRuns([]); setRunError(''); setNotice('새 초안을 매장에 저장했습니다. 설정을 채워 주세요.');
        return value;
      } catch (e) {
        if (scope.active && creationScope.current === scope) await handleFailure(e);
        return null;
      } finally { if (scope.active && creationScope.current === scope) setBusy(false); }
    })();
    creationFlight.current = flight;
    void flight.finally(() => { if (creationFlight.current === flight) creationFlight.current = null; });
    return flight;
  }

  async function save() {
    if (!saved || !definition) return;
    const missingAmount = definition.nodes.find((node) => node.type === 'condition' && node.parameters.predicate === 'amount_below'
      && (!Number.isSafeInteger(node.parameters.threshold) || Number(node.parameters.threshold) < 0));
    if (missingAmount) { setSelected(missingAmount.id); setError('조건의 기준 금액을 0 이상의 정수로 입력해 주세요.'); return; }
    const missingCount = definition.nodes.find((node) => node.type === 'condition' && node.parameters.predicate === 'count_above'
      && (!Number.isSafeInteger(node.parameters.threshold) || Number(node.parameters.threshold) < 0 || Number(node.parameters.threshold) > 1000));
    if (missingCount) { setSelected(missingCount.id); setError('부족 품목 기준을 0~1,000개의 정수로 입력해 주세요.'); return; }
    const blankQuestion = definition.nodes.find((node) => node.type === 'decide'
      && (!String(node.parameters.question ?? '').trim() || String(node.parameters.question).length > 200));
    if (blankQuestion) { setSelected(blankQuestion.id); setError('Decision 질문을 1~200자로 입력해 주세요.'); return; }
    if (!definition.title.trim() || definition.nodes.some((node) => !node.label.trim())) { setError('업무 이름과 단계 이름을 입력해 주세요.'); return; }
    setBusy(true); setError(''); setNotice('');
    try {
      let value = saved;
      if (dirty) {
        value = await write<StoreWorkflow>(`/${saved.workflow_id}/draft`, { expected_revision: saved.draft_revision, definition }, 'PATCH');
        setSaved(value); setDefinition(value.definition); setValidation(value.validation);
        setItems((list) => [value, ...list.filter((item) => item.workflow_id !== value.workflow_id)]);
      }
      if (layoutDirty) value = await write<StoreWorkflow>(`/${saved.workflow_id}/layout`, { expected_revision: value.layout_revision, layout }, 'PATCH');
      accept(value); setNotice('초안과 배치를 서버에 저장했습니다. 운영에 적용하는 단계는 별도입니다.');
    } catch (e) { await handleFailure(e); }
    finally { setBusy(false); }
  }

  async function operate(action: 'validate' | 'check' | 'activate' | 'runs' | 'pause' | 'resume' | 'stop') {
    if (!saved) return;
    setBusy(true); setError(''); setNotice('');
    try {
      if (action === 'check') {
        const report = await workflowRequest<WorkflowCheckReport>(storeId, `/${saved.workflow_id}/check`,
          { draft_revision: saved.draft_revision, business_date: seoulToday() });
        setCheckReport(report); setNotice('서버가 정한 표준 사례로 저장한 초안을 점검했습니다. 실제 자료와 운영 기록은 바뀌지 않습니다.');
      } else if (action === 'validate') {
        const result = await workflowRequest<WorkflowValidation>(storeId, `/${saved.workflow_id}/validate`, { draft_revision: saved.draft_revision });
        setValidation(result); setNotice(result.valid ? '저장한 설정을 확인했습니다. 실제 자료를 사용하는 실행 결과는 아직 없습니다.' : '아래 설정을 보완해 주세요.');
      } else if (action === 'runs') {
        const result = await write<WorkflowRun>(`/${saved.workflow_id}/runs`, { draft_revision: saved.draft_revision });
        setRuns((previous) => [result, ...previous.filter((run) => run.run_id !== result.run_id)]);
        setRunPolls(0); setRunError('');
        setNotice('실행 요청의 서버 응답을 받았습니다. 아래 기록에서 실제 진행과 결과를 확인해 주세요.');
      } else {
        const suffix = action === 'activate' ? 'activate' : 'control';
        const body = action === 'activate' ? { draft_revision: saved.draft_revision, expected_active_revision: saved.active_revision, expected_control_version: saved.control_version }
          : { expected_active_revision: saved.active_revision, expected_draft_revision: saved.draft_revision, expected_control_version: saved.control_version, action };
        const result = await write<StoreWorkflow>(`/${saved.workflow_id}/${suffix}`, body);
        if (action === 'activate' || !dirty && !layoutDirty) accept(result);
        else {
          setSaved({ ...saved, state: result.state, active_revision: result.active_revision, updated_at: result.updated_at,
            control_version: result.control_version, cancellation_epoch: result.cancellation_epoch, schedule: result.schedule });
          setItems((list) => [result, ...list.filter((item) => item.workflow_id !== result.workflow_id)]);
          if (result.draft_revision !== saved.draft_revision || result.layout_revision !== saved.layout_revision) setConflict(result);
        }
        setNotice(action === 'activate' ? '저장한 방식을 적용했습니다. 실제 실행 결과는 아래 기록에서 확인합니다.'
          : '서버가 반환한 현재 운영 상태를 표시합니다. 이미 시작한 업무의 결과는 실행 기록에서 확인해 주세요.');
      }
    } catch (e) { await handleFailure(e); }
    finally { setBusy(false); }
  }

  async function reloadAfterChange() {
    if (!saved) return;
    try { accept(await workflowRequest<StoreWorkflow>(storeId, `/${saved.workflow_id}`)); setNotice('변경 처리 결과를 반영한 최신 업무 방식을 불러왔습니다.'); }
    catch (e) { setError((e as Error).message); }
  }

  async function refreshRuns() {
    if (!saved) return;
    setRunError(''); setRunPolls(0);
    try {
      const [result, catalog, latest] = await Promise.all([
        workflowRequest<{ runs: WorkflowRun[] }>(storeId, `/${saved.workflow_id}/runs`),
        workflowRequest<WorkflowCapabilities>(storeId, 'capabilities'),
        workflowRequest<StoreWorkflow>(storeId, `/${saved.workflow_id}`),
      ]);
      setRuns(result.runs); setCapabilities(catalog);
      if (!dirty && !layoutDirty) accept(latest);
      else if (latest.draft_revision !== saved.draft_revision || latest.layout_revision !== saved.layout_revision) setConflict(latest);
      else setSaved(latest);
    }
    catch (e) { setRunError((e as Error).message); }
  }

  function edit(next: WorkflowDefinition) { setDefinition(next); setValidation(null); setNotice(''); }
  function patchNode(patch: Partial<WorkflowNode>) {
    if (definition && current) edit({ ...definition, nodes: definition.nodes.map((node) => node.id === current.id ? { ...node, ...patch } : node) });
  }
  function position(nodeId: string, x: number, y: number) {
    const next = { node_id: nodeId, x: Math.max(0, Math.min(2000, Math.round(x))), y: Math.max(0, Math.min(2000, Math.round(y))) };
    setLayout((value) => ({ positions: [...value.positions.filter((p) => p.node_id !== nodeId), next] }));
  }
  function add(type: WorkflowNodeType, x = 32, y?: number) {
    if (!definition) return;
    const node = newWorkflowNode(type);
    edit({ ...definition, nodes: [...definition.nodes, node] }); setSelected(node.id);
    position(node.id, x, y ?? definition.nodes.length * 160 + 32);
  }
  function connect(source: string, target: string, branch: WorkflowEdge['branch']) {
    if (!definition) return;
    try { edit(connectWorkflow(definition, source, target, branch)); setConnecting(null); setError(''); }
    catch (e) { setError((e as Error).message); }
  }
  function drop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    if (!dragged || busy) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const x = event.clientX - rect.left - dragged.offsetX; const y = event.clientY - rect.top - dragged.offsetY;
    if (dragged.nodeId) position(dragged.nodeId, x, y);
    else if (dragged.type) add(dragged.type, x, y);
    setDragged(null);
  }

  return <div className="store-workflow-studio">
    <div className="store-workflow-intro" data-companion-obstacle><div>
      <h2>{storeName}의 업무 흐름</h2><p>직접 연결하거나 매니저에게 말해 주세요. 같은 업무 방식에 이어서 저장합니다.</p></div>
      <ManagerPanelLink className="button secondary" href="/manager">매니저와 대화</ManagerPanelLink></div>
    {error && <div className="store-workflow-error" role="alert" data-companion-obstacle><p>{error}</p>
      {!saved && <button className="button secondary" onClick={() => { setLoading(true); setError(''); setRetryLoad((v) => v + 1); }}>다시 조회</button>}</div>}
    {notice && <p className="store-workflow-notice" role="status" data-companion-obstacle>{notice}</p>}
    {loading ? <p role="status">저장한 업무 방식과 연결 가능한 기능을 불러옵니다.</p> : <>
      <section className="store-workflow-library" aria-label="업무 방식 목록">
        <div className="store-workflow-toolbar"><label>저장한 업무<select value={saved?.workflow_id ?? ''} disabled={busy}
          onChange={(event) => { if (event.target.value) void selectWorkflow(event.target.value); }}>
          <option value="">업무를 선택해 주세요</option>{items.map((item) => <option key={item.workflow_id} value={item.workflow_id}>{item.title} · {STATE[item.state]}</option>)}
        </select></label><button className="button" disabled={busy || !capabilities} onClick={() => void create(false)}>직접 만들기</button>
          <button className="button secondary" disabled={busy || !capabilities} onClick={() => void create(true)}>매출·원가 템플릿</button></div>
        {!items.length && <p>아직 저장한 업무 방식이 없습니다. 빈 화면이나 템플릿으로 시작할 수 있습니다.</p>}
      </section>
      {saved && definition && <>
        <div className="store-workflow-toolbar store-workflow-head"><div><span className="state-badge">{STATE[saved.state]}</span>
          <span> 초안 {saved.draft_revision}차 · {saved.active_revision === null ? '아직 적용하지 않음' : `적용 ${saved.active_revision}차`}</span>
          {(dirty || layoutDirty) && <b> · 저장하지 않은 변경</b>}</div>
          <button className="button" disabled={busy || (!dirty && !layoutDirty) || Boolean(conflict)} onClick={() => void save()}>{busy ? '서버 확인 중…' : '초안 저장'}</button></div>
        {conflict && <section className="store-workflow-conflict" aria-label="저장 충돌 비교" data-companion-obstacle>
          <h3>최신 내용과 비교해 주세요</h3><p>작성 중인 내용은 유지했습니다. 덮어쓰지 않았습니다.</p>
          <dl><dt>내가 편집한 기준</dt><dd>{saved.draft_revision}차 · {definition.title} · {definition.nodes.length}단계</dd>
            <dt>서버의 최신본</dt><dd>{conflict.draft_revision}차 · {conflict.title} · {conflict.definition.nodes.length}단계</dd>
            <dt>배치 변경</dt><dd>내 기준 {saved.layout_revision}차 · 서버 {conflict.layout_revision}차</dd></dl>
          <ul>{conflict.definition.nodes.filter((node) => JSON.stringify(node) !== JSON.stringify(definition.nodes.find((n) => n.id === node.id)))
            .map((node) => <li key={node.id}>최신본에서 바뀐 단계: {node.label}</li>)}</ul>
          <button className="button secondary" onClick={() => { accept(conflict); setError(''); setNotice('최신본을 기준으로 다시 편집합니다.'); }}>내 변경을 버리고 최신본으로 편집</button>
        </section>}
        <fieldset className="store-workflow-editor" disabled={busy || Boolean(conflict)}>
          <legend className="sr-only">업무 방식 편집</legend>
          <div className="store-workflow-settings"><label>업무 이름<input maxLength={120} value={definition.title} onChange={(e) => edit({ ...definition, title: e.target.value })} /></label>
            <label>시작 조건<select value={definition.trigger.kind} onChange={(e) => edit({ ...definition, trigger: e.target.value === 'manual' ? { kind: 'manual' }
              : { kind: 'daily', time: '18:00', timezone: 'Asia/Seoul', weekdays: [0, 1, 2, 3, 4, 5, 6] } })}>
              <option value="manual">내가 시작할 때</option><option value="daily">정해진 시간</option></select></label>
            {definition.trigger.kind === 'daily' && <><label>시작 시간<input type="time" required value={definition.trigger.time ?? ''}
              onChange={(e) => edit({ ...definition, trigger: { ...definition.trigger, time: e.target.value } })} /></label>
              <label>금요일만 다른 시간<input type="time" value={definition.trigger.friday_time ?? ''}
                onChange={(e) => { const trigger = { ...definition.trigger }; if (e.target.value) trigger.friday_time = e.target.value; else delete trigger.friday_time; edit({ ...definition, trigger }); }} /></label>
              <div className="store-workflow-days" role="group" aria-label="진행 요일">{['월', '화', '수', '목', '금', '토', '일'].map((day, index) => <label key={day}>
                <input type="checkbox" checked={definition.trigger.weekdays?.includes(index) ?? false} onChange={(e) => edit({ ...definition, trigger: { ...definition.trigger,
                  weekdays: e.target.checked ? [...(definition.trigger.weekdays ?? []), index].sort() : (definition.trigger.weekdays ?? []).filter((d) => d !== index) } })} />{day}</label>)}</div></>}
          </div>
          <p className="store-workflow-hint">{definition.trigger.kind === 'manual' ? '실행을 요청할 때 시작합니다.' : `${definition.trigger.time || '시각 미설정'} · ${definition.trigger.timezone ?? 'Asia/Seoul'} 기준입니다. 적용한 버전의 시간에 자동 실행합니다.`}</p>
          <section className="store-workflow-palette" aria-label="업무 블록 보관함"><h3>업무 블록</h3><div>
            {capabilities?.node_types.filter((item) => item.type !== 'start' && WORKFLOW_BLOCKS[item.type]).map((item) => <button key={item.type} type="button"
              className="button secondary" draggable onDragStart={(e) => { e.dataTransfer.setData('text/plain', item.type); setDragged({ type: item.type, offsetX: 80, offsetY: 24 }); }}
              onDragEnd={() => setDragged(null)} onClick={() => add(item.type)} title={WORKFLOW_BLOCKS[item.type].description}>{WORKFLOW_BLOCKS[item.type].label} 추가</button>)}
          </div><p>블록을 누르거나 아래 흐름에 끌어 넣습니다. 지원 범위는 매출·직접원가 확인과 재고 부족 확인입니다. 발주·결제·외부 발송은 하지 않습니다.</p></section>
          <div className="store-workflow-mobile-view"><button type="button" className="button secondary" aria-pressed={mobileGraph} onClick={() => setMobileGraph((v) => !v)}>{mobileGraph ? '업무 카드로 보기' : '흐름 그림으로 보기'}</button></div>
          <div className="store-workflow-canvas-scroll" data-mobile-graph={mobileGraph}>
            <div className="store-workflow-canvas" aria-label="업무 흐름" onDragOver={(event) => event.preventDefault()} onDrop={drop}
              style={{ minHeight: Math.max(360, ...positions.map((p) => p.y + 150)), minWidth: Math.max(570, ...positions.map((p) => p.x + 260)) }}>
              <svg aria-hidden="true" className="store-workflow-connections"><defs><marker id="workflow-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" /></marker></defs>
                {definition.edges.map((edge) => { const a = positions.find((p) => p.node_id === edge.source); const b = positions.find((p) => p.node_id === edge.target);
                  return a && b ? <g key={edge.id}><path d={`M ${a.x + 120} ${a.y + 112} C ${a.x + 120} ${a.y + 145}, ${b.x + 120} ${b.y - 35}, ${b.x + 120} ${b.y}`} markerEnd="url(#workflow-arrow)" />
                    {edge.branch !== 'next' && <text x={(a.x + b.x) / 2 + 132} y={(a.y + b.y) / 2 + 50}>{BRANCH[edge.branch]}</text>}</g> : null; })}
              </svg>
              {definition.nodes.map((node, index) => { const p = positions[index];
                return <article key={node.id} className="store-workflow-node" data-selected={selected === node.id} style={{ left: p.x, top: p.y }} data-companion-obstacle
                  aria-label={`${node.label} 단계`}>
                  <button className="store-workflow-input" type="button" aria-label={`${node.label}에 연결`} disabled={!connecting}
                    onClick={() => connecting && connect(connecting.source, node.id, connecting.branch)}
                    onDragOver={(e) => e.preventDefault()} onDrop={(e) => { if (connecting) { e.preventDefault(); e.stopPropagation(); connect(connecting.source, node.id, connecting.branch); } }} />
                  <button className="store-workflow-node-main" type="button" draggable onDragStart={(event) => {
                    const box = event.currentTarget.parentElement!.getBoundingClientRect(); event.dataTransfer.setData('text/plain', node.id);
                    setDragged({ nodeId: node.id, offsetX: event.clientX - box.left, offsetY: event.clientY - box.top });
                  }} onDragEnd={() => setDragged(null)} onClick={() => setSelected(node.id)} aria-pressed={selected === node.id}>
                    <span>{String(index + 1).padStart(2, '0')} · {WORKFLOW_BLOCKS[node.type].label}</span><strong>{node.label}</strong></button>
                  <div className="store-workflow-ports">{workflowBranches(node.type).map((branch) => <button type="button" key={branch}
                    draggable aria-label={`${node.label}: ${branchLabel(node.type, branch)} 연결`} aria-pressed={connecting?.source === node.id && connecting.branch === branch}
                    onClick={() => { setSelected(node.id); setConnecting({ source: node.id, branch }); }}
                    onDragStart={(event) => { event.dataTransfer.setData('text/plain', node.id); setConnecting({ source: node.id, branch }); setDragged(null); }}
                    onDragEnd={() => setConnecting(null)}>{branchLabel(node.type, branch)} · {definition.nodes.find((next) => next.id === definition.edges.find((edge) => edge.source === node.id && edge.branch === branch)?.target)?.label ?? '연결 선택'}</button>)}</div>
                </article>; })}
            </div>
          </div>
          {connecting && <p role="status">연결할 블록의 위쪽 연결점을 누르거나 아래 설정에서 대상을 선택해 주세요. <button className="button secondary" onClick={() => setConnecting(null)}>연결 취소</button></p>}
          {current && <section className="store-workflow-block-settings" aria-label="선택한 블록 설정" data-companion-obstacle>
            <h3>{WORKFLOW_BLOCKS[current.type].label} 설정</h3><div className="store-workflow-settings"><label>단계 이름<input maxLength={120} value={current.label} onChange={(e) => patchNode({ label: e.target.value })} /></label>
              {current.type === 'read' && <label>확인할 자료<select value={current.parameters.source} onChange={(e) => patchNode({ parameters: { source: e.target.value } })}>
                <option value="store_margin">이 매장의 매출·직접원가</option><option value="store_inventory">이 매장의 재고 현황</option></select></label>}
              {current.type === 'calculate' && <label>계산 기준<select value={current.parameters.operation} onChange={(e) => patchNode({ parameters: { operation: e.target.value } })}>
                <option value="direct_cost_margin">매출에서 직접원가 빼기</option><option value="inventory_shortage">재주문 시점이 된 품목 세기</option></select></label>}
              {current.type === 'condition' && <><label>나눌 조건<select value={current.parameters.predicate} onChange={(e) => patchNode({ parameters: e.target.value === 'data_complete' ? { predicate: 'data_complete' } : { predicate: e.target.value, threshold: 0 } })}>
                <option value="data_complete">자료가 모두 있으면</option><option value="amount_below">직접원가 마진이 기준 금액보다 작으면</option>
                <option value="count_above">재주문 시점이 된 품목이 기준 개수보다 많으면</option></select></label>
                {current.parameters.predicate === 'count_above' && <label>기준 개수(개)<input type="number" min="0" max="1000" step="1" value={current.parameters.threshold ?? ''}
                  onChange={(e) => { const value = e.target.value; patchNode({ parameters: value === '' ? { predicate: 'count_above' } : { predicate: 'count_above', threshold: Number(value) } }); }} /></label>}
                {current.parameters.predicate === 'amount_below' && <label>기준 금액(원)<input type="number" min="0" max={Number.MAX_SAFE_INTEGER} step="1" value={current.parameters.threshold ?? ''}
                  onChange={(e) => { const value = e.target.value; patchNode({ parameters: value === '' ? { predicate: 'amount_below' } : { predicate: 'amount_below', threshold: Number(value) } }); }} /></label>}</>}
              {current.type === 'decide' && <><label>Decision 질문<input maxLength={200} value={String(current.parameters.question ?? '')}
                onChange={(e) => patchNode({ parameters: { question: e.target.value } })} /></label>
                <p>Decision 답은 이 앱 안의 다음 단계만 고릅니다. 답을 받지 못하거나 확실하지 않으면 &apos;아니요&apos; 경로로 이어지고 결과는 보류됩니다.</p></>}
              {current.type === 'verify' && <p>확인한 원천 자료와 계산 결과를 다시 대조합니다.</p>}
              {current.type === 'notify' && <p>허용된 앱 안의 결과 기록을 사용합니다. 외부 메시지 발송은 하지 않습니다.</p>}
            </div>
            <div className="store-workflow-settings">{workflowBranches(current.type).map((branch) => <label key={branch}>{branchLabel(current.type, branch)} 연결 대상
              <select value={definition.edges.find((edge) => edge.source === current.id && edge.branch === branch)?.target ?? ''}
                onChange={(e) => e.target.value ? connect(current.id, e.target.value, branch)
                  : edit({ ...definition, edges: definition.edges.filter((edge) => edge.source !== current.id || edge.branch !== branch) })}>
                <option value="">연결하지 않음</option>{definition.nodes.filter((node) => node.id !== current.id && node.type !== 'start').map((node) => <option key={node.id} value={node.id}>{node.label}</option>)}
              </select></label>)}</div>
            <div className="store-workflow-toolbar"><span>배치 이동</span>{([{ label: '왼쪽으로', x: -40, y: 0 }, { label: '위로', x: 0, y: -40 }, { label: '아래로', x: 0, y: 40 }, { label: '오른쪽으로', x: 40, y: 0 }]).map((direction) => <button className="button secondary" type="button" key={direction.label}
              onClick={() => { const p = positions.find((point) => point.node_id === current.id)!; position(current.id, p.x + direction.x, p.y + direction.y); }}>{direction.label} 이동</button>)}
              {current.type !== 'start' && <><button type="button" className="button secondary" onClick={() => {
                const node = { ...current, id: newWorkflowNode(current.type).id, parameters: { ...current.parameters }, label: `${current.label} 복사` };
                edit({ ...definition, nodes: [...definition.nodes, node] }); position(node.id, 304, definition.nodes.length * 160 + 32); setSelected(node.id);
              }}>단계 복제</button><button type="button" className="button secondary" onClick={() => {
                edit({ ...definition, nodes: definition.nodes.filter((node) => node.id !== current.id), edges: definition.edges.filter((edge) => edge.source !== current.id && edge.target !== current.id) });
                setLayout({ positions: layout.positions.filter((point) => point.node_id !== current.id) }); setSelected(definition.nodes[0]?.id ?? null);
              }}>단계 삭제</button></>}</div>
          </section>}
        </fieldset>
        {capabilities?.change_sets_configured && <StoreWorkflowChanges storeId={storeId} workflowId={saved.workflow_id} draftRevision={saved.draft_revision}
          disabled={busy || dirty || layoutDirty || Boolean(conflict)} onChanged={() => void reloadAfterChange()} />}
        {capabilities?.trials_configured && <StoreWorkflowSimulation key={saved.workflow_id} storeId={storeId} workflowId={saved.workflow_id}
          revision={saved.draft_revision} disabled={busy || dirty || layoutDirty || !validation?.valid || Boolean(conflict)}
          source={String(saved.definition.nodes.find((node) => node.type === 'read')?.parameters.source ?? 'store_margin')}
          decides={saved.definition.nodes.some((node) => node.type === 'decide')} />}
        <section className="store-workflow-review" aria-label="설정 확인과 운영 적용" data-companion-obstacle><h3>설정 확인과 적용</h3>
          <p>저장한 초안의 연결·자료·지원 범위를 확인합니다. 실제 자료가 없으면 결과를 만들어 내지 않습니다.</p>
          {validation && <div role="status">{validation.valid ? <p>저장한 설정에 구조상 문제가 없습니다. 실제 업무 결과는 실행 기록에서 확인해 주세요.</p>
            : <ul>{validation.issues.map((issue, index) => { const nodeId = issue.path.startsWith('nodes.') ? issue.path.split('.')[1] : null;
              return <li key={`${issue.code}:${index}`}>{issue.message} {nodeId && definition.nodes.some((node) => node.id === nodeId) && <button type="button" className="button secondary"
                onClick={() => { setSelected(nodeId); document.querySelector('.store-workflow-block-settings')?.scrollIntoView({ block: 'nearest' }); }}>이 단계 설정</button>}</li>; })}</ul>}</div>}
          {(dirty || layoutDirty) && <p>변경한 내용을 먼저 저장해 주세요. 저장 전 정의는 실행하거나 적용하지 않습니다.</p>}
          {checkReport && <div role="status" aria-label="표준 점검 결과"><p><b>{CHECK_RESULT[checkReport.status]}</b></p>
            <ul>{checkReport.cases.map((item) => <li key={item.case_id}>{item.label}: {item.passed ? '예상대로 처리' : '확인 필요'}</li>)}</ul>
            {[...checkReport.blocking, ...checkReport.warnings].length > 0 && <ul>{[...checkReport.blocking, ...checkReport.warnings]
              .map((issue, index) => <li key={`${issue.code}:${index}`}>{issue.message}</li>)}</ul>}</div>}
          {capabilities?.decision_available === false && definition.nodes.some((node) => node.type === 'decide') && <p className="store-workflow-notice" role="note" aria-label="Decision 사용 안내">
            지금 이 서버에서는 Decision 판단을 업무 흐름에 쓸 수 없습니다. {saved.active_revision === null
              ? '운영에 적용할 수는 있지만, 적용한 뒤 실행하면 Decision 분기에서 결과가 보류됩니다.'
              : '따라서 적용한 업무를 실행하면 Decision 분기에서 결과가 보류됩니다.'}</p>}
          <div className="store-workflow-toolbar"><button className="button secondary" disabled={busy || dirty || layoutDirty || Boolean(conflict)} onClick={() => void operate('validate')}>저장한 설정 확인</button>
            {capabilities?.checks_configured && <button className="button secondary" disabled={busy || dirty || layoutDirty || Boolean(conflict)} onClick={() => void operate('check')}>표준 사례로 점검</button>}
            <button className="button secondary" disabled={busy || dirty || layoutDirty || !validation?.valid || !capabilities?.execution_configured || Boolean(conflict) || saved.state === 'paused' || saved.state === 'stopped'} onClick={() => void operate('runs')}>실제 자료로 실행 요청</button>
            <button className="button" disabled={busy || dirty || layoutDirty || !validation?.valid || Boolean(conflict) || definition.trigger.kind === 'daily' && !capabilities?.scheduling_configured} onClick={() => void operate('activate')}>{saved.active_revision === null ? '이 방식으로 맡기기' : '변경 반영'}</button>
            {saved.state === 'active' && <button className="button secondary" disabled={busy} onClick={() => void operate('pause')}>잠시 멈추기</button>}
            {saved.state === 'paused' && <button className="button secondary" disabled={busy} onClick={() => void operate('resume')}>다시 이어가기</button>}
            {saved.active_revision !== null && saved.state !== 'stopped' && <button className="button secondary" disabled={busy} onClick={() => void operate('stop')}>새 업무 중지</button>}</div>
          {!capabilities?.execution_configured && <p>실제 업무 실행 연결이 준비되지 않았습니다. 초안 저장과 설정 확인은 가능합니다.</p>}
          {definition.trigger.kind === 'daily' && !capabilities?.scheduling_configured && <p>정해진 시간의 자동 실행이 아직 연결되지 않아 이 초안을 운영에 적용할 수 없습니다.</p>}
          <div aria-label="자동 실행 상태">
            <h4>{['running', 'busy'].includes(capabilities?.execution_worker?.status ?? '') && !workerCoversWorkflow ? '이 업무의 자동 실행 연결 필요' : WORKER[capabilities?.execution_worker?.status ?? 'unconfigured']}</h4>
            <p>브라우저를 닫아도 서버가 켜져 있으면 적용한 업무를 실행합니다.</p>
            {saved.schedule.next_due_at && <p>다음 예약: {displayZonedDateTime(saved.schedule.next_due_at, saved.schedule.timezone ?? 'Asia/Seoul') ?? '시각 확인 필요'} · {saved.schedule.timezone ?? 'Asia/Seoul'}</p>}
            {saved.active_revision !== null && saved.active_revision !== saved.draft_revision && <p>예약은 적용한 {saved.active_revision}차로 진행합니다. 초안 변경은 반영하기 전까지 예약에 영향을 주지 않습니다.</p>}
            {saved.schedule.last_error && <p role="alert">{saved.schedule.last_error === 'activation_membership_revoked' ? '이 예약을 맡긴 계정의 현재 권한을 확인할 수 없습니다. 권한이 있는 계정으로 다시 적용해 주세요.' : '예약 접수 중 문제가 발생했습니다. 다음 확인에서 다시 시도합니다.'}</p>}
            {capabilities?.execution_worker?.last_poll_at && <p>서버 확인: {displayDateTime(capabilities.execution_worker.last_poll_at)}</p>}
            {['running', 'busy'].includes(capabilities?.execution_worker?.status ?? '') && !workerCoversWorkflow && <p>연결된 자동 실행 서버의 처리 범위에 이 업무가 없습니다.</p>}
            {['stopped', 'stale', 'offline'].includes(capabilities?.execution_worker?.status ?? '') && <p>현재 자동 실행을 확인할 수 없습니다. 서버 연결을 복구하면 밀린 예약 중 가장 최근 회차를 확인합니다.</p>}
          </div>
        </section>
        <section className="store-workflow-results" aria-label="실행 기록" data-companion-obstacle><div className="store-workflow-toolbar"><h3>실제 실행 기록</h3><button className="button secondary" disabled={busy} onClick={() => void refreshRuns()}>실행 기록 새로 조회</button></div>
          {runError && <p role="alert">{runError}</p>}{!runs.length && <p>아직 이 화면에서 조회한 실행 기록이 없습니다. 실행 접수와 실제 결과를 구분해 확인합니다.</p>}
          {runsPending && !runError && <p role="status">{runPolls >= 20 ? '자동 조회를 잠시 멈췄습니다. 실행 기록을 새로 조회해 주세요.' : '실행의 진행과 결과를 3초마다 확인합니다.'}</p>}
          <div>{runs.map((run, index) => <StoreWorkflowRunResult key={run.run_id ?? String(index)} run={run} />)}</div>
        </section>
      </>}
    </>}
  </div>;
}
