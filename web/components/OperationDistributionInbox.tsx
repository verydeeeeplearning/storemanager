'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import { operationKindLabel } from '@/lib/operation-session';
import { ROLE_LABEL } from '@/lib/role-label';
import type { StoreOption } from '@/lib/staff-store';
import {
  canConfirmDistribution, canReadDistributionOverview, canReadDistributions, deliveryLabel, distributionFailure,
  distributionRequest, isDistributionId, parseDistributionAck, parseDistributionDetail, parseDistributionInbox, parseDistributionPage, parseDistributionStores, receiptLabel,
  type AcknowledgeCommand, type DistributionAck, type DistributionDetail, type DistributionFailure, type DistributionHeader,
  type DistributionInboxPage, type DistributionPage, type DistributionTarget,
} from '@/lib/operation-distributions';
import styles from './OperationDistributionInbox.module.css';

type Props = {
  mode: 'overview' | 'store'; actorId: string; role: string; basePath: string;
  initialStoreId?: string | null; distributionId?: string | null; storeNames?: readonly StoreOption[];
};
type Load<T> = { kind: 'loading' } | { kind: 'failed'; failure: DistributionFailure } | { kind: 'ok'; data: T };
const time = (value: string) => displayDateTime(value, { year: 'always' }) ?? '시각 확인 불가';
const noStoreNames: readonly StoreOption[] = [];
const scopeCopy = (header: DistributionHeader) => header.applicationScope === 'all_tenant_stores'
  ? '브랜드 전체 매장 적용 · 매장별 예외 기준이 우선할 수 있습니다.' : '매장 전용 기준 적용';
function href(basePath: string, distributionId?: string | null, storeId?: string | null): string {
  const query = new URLSearchParams();
  if (distributionId) query.set('distribution', distributionId);
  if (storeId) query.set('storeId', storeId);
  return `${basePath}${query.size ? `?${query}` : ''}`;
}
function HeaderFacts({ header }: { header: DistributionHeader }) {
  return <div className={styles.facts}>
    <p>{scopeCopy(header)}</p>
    <p>{header.effectivity === 'scheduled' ? '효력 시작 예약' : '효력 시작됨'} · {time(header.effectiveFrom)} (한국 표준시)</p>
    <p>배포 기록 · {time(header.distributedAt)}</p>
  </div>;
}
function Failure({ failure, retry }: { failure: DistributionFailure; retry: () => void }) {
  return <div role="alert" className={styles.notice}>
    <p>{failure.message}</p>
    {failure.status === 401 ? <Link href="/login">다시 로그인</Link> : null}
    {failure.retryable ? <button className="button secondary" type="button" onClick={retry}>다시 조회</button> : null}
  </div>;
}
function Loading() { return <p role="status" aria-busy="true">기준 수신 기록을 불러오고 있습니다.</p>; }

export function OperationDistributionInbox(props: Props) {
  if ((props.initialStoreId != null && !isDistributionId(props.initialStoreId)) || (props.distributionId != null && !isDistributionId(props.distributionId))) return <p role="alert">수신함 주소를 확인해 주세요.</p>;
  const scope = { ...props, initialStoreId: props.initialStoreId?.toLowerCase() ?? props.initialStoreId,
    distributionId: props.distributionId?.toLowerCase() ?? props.distributionId };
  // Scope changes discard old requests, pending acknowledgements and stale visible data.
  return <InboxScope key={`${scope.actorId}:${scope.role}:${scope.mode}:${scope.initialStoreId === undefined ? 'auto' : scope.initialStoreId ?? 'none'}:${scope.distributionId ?? 'list'}`} {...scope} />;
}
function InboxScope(props: Props) {
  const [stores, setStores] = useState<Load<{ items: StoreOption[]; selected: string | null }>>({ kind: 'loading' });
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    if (props.mode === 'overview' || !canReadDistributions(props.role)) return;
    const controller = new AbortController();
    void fetch('/api/stores', { cache: 'no-store', signal: controller.signal }).then(async (response) => {
      const payload: unknown = await response.json().catch(() => null);
      if (controller.signal.aborted) return;
      if (!response.ok) return setStores({ kind: 'failed', failure: distributionFailure(response.status, payload) });
      const options = parseDistributionStores(payload);
      if (!options) return setStores({ kind: 'failed', failure: { status: 502, retryable: true, message: '매장 목록 응답을 확인하지 못했습니다.' } });
      const selected = props.initialStoreId === undefined ? options.preferred : props.initialStoreId;
      setStores({ kind: 'ok', data: { items: options.items, selected } });
    }).catch(() => { if (!controller.signal.aborted) setStores({ kind: 'failed', failure: distributionFailure(502) }); });
    return () => controller.abort();
  }, [props.mode, props.role, props.initialStoreId, retry]);
  if (!canReadDistributions(props.role) || (props.mode === 'overview' && !canReadDistributionOverview(props.role))) return <p role="alert">이 기준 수신함을 볼 권한이 없습니다.</p>;
  if (props.mode === 'overview') return <DistributionContent {...props} storeId={null} />;
  if (stores.kind === 'loading') return <p role="status" aria-busy="true">수신함을 열 매장을 확인하고 있습니다.</p>;
  if (stores.kind === 'failed') return <Failure failure={stores.failure} retry={() => setRetry((value) => value + 1)} />;
  const selected = stores.data.selected;
  if (selected !== null && !stores.data.items.some((store) => store.id === selected)) return <p role="alert">선택한 매장에 접근할 수 없습니다. 소속과 매장 주소를 확인해 주세요.</p>;
  return <div className={styles.layout}>
    <nav aria-label="기준 수신함 매장" className={styles.storeLinks}>
      {stores.data.items.map((store) => <Link key={store.id} href={href(props.basePath, null, store.id)} aria-current={store.id === selected ? 'page' : undefined}>{store.name}</Link>)}
    </nav>
    {selected ? <DistributionContent key={selected} {...props} storeId={selected} storeNames={stores.data.items} />
      : <p role="status">{stores.data.items.length ? '수신함을 열 매장을 선택해 주세요.' : '접근 가능한 매장이 없습니다. 소속 매장 배정을 확인해 주세요.'}</p>}
  </div>;
}
function DistributionContent({ storeId, storeNames = noStoreNames, ...props }: Props & { storeId: string | null }) {
  const [cursor, setCursor] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [load, setLoad] = useState<Load<DistributionDetail | DistributionPage | DistributionInboxPage>>({ kind: 'loading' });
  const [loadingAgain, setLoadingAgain] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    const query = new URLSearchParams();
    if (storeId) query.set('storeId', storeId);
    if (cursor && !props.distributionId) query.set('cursor', cursor);
    const path = `${props.distributionId ? `/${props.distributionId}` : props.mode === 'store' ? '/inbox' : ''}${query.size ? `?${query}` : ''}`;
    const parser = (value: unknown) => {
      if (props.distributionId) {
        const detail = parseDistributionDetail(value);
        if (!detail || detail.distribution.distributionId !== props.distributionId
          || (storeId !== null && (detail.targets.length !== 1 || detail.targets[0].storeId !== storeId))
          || detail.targets.some((target) => target.myConfirmation !== null && target.myConfirmation.actorId !== props.actorId)) return null;
        return detail;
      }
      if (props.mode === 'overview') return parseDistributionPage(value);
      const page = parseDistributionInbox(value);
      return page && page.storeId === storeId && page.items.every((item) => !item.receipt.myConfirmation || item.receipt.myConfirmation.actorId === props.actorId) ? page : null;
    };
    void distributionRequest(path, parser, { signal: controller.signal }).then((result) => {
      if (!controller.signal.aborted) {
        setLoad(result.ok ? { kind: 'ok', data: result.data } : { kind: 'failed', failure: result.failure });
        setLoadingAgain(false);
      }
    });
    return () => controller.abort();
  }, [cursor, refresh, props.distributionId, props.mode, props.actorId, storeId]);
  function reload() { setLoadingAgain(true); setRefresh((value) => value + 1); }
  if (load.kind === 'loading' || loadingAgain) return <Loading />;
  if (load.kind === 'failed') return <Failure failure={load.failure} retry={reload} />;
  const storeName = storeNames.find((store) => store.id === storeId)?.name ?? storeId;
  if ('declaration' in load.data) return <DistributionDetailPanel key={refresh} detail={load.data} actorId={props.actorId} role={props.role} storeId={storeId}
    storeNames={storeNames} basePath={props.basePath} reload={reload} />;
  const page = load.data;
  return <section className={`staff-card ${styles.layout}`} aria-label="배포 목록">
    <h2 className="section-title">{storeId ? `${storeName} 기준 수신함` : '본사 배포 목록'}</h2>
    <p className="reg-hint">조회 시각 {time(page.observedAt)} (한국 표준시)</p>
    <p className={styles.notice}>통지 대상은 알림을 받도록 지정된 매장입니다. 브랜드 기준의 적용 범위는 전체 매장이며 매장별 예외 기준이 우선할 수 있습니다.</p>
    {page.items.length === 0 ? <p>배포된 기준이 없습니다.</p> : <ul className={styles.cards}>
      {page.items.map((item) => {
        const header = 'distribution' in item ? item.distribution : item;
        return <li key={header.distributionId}>
          <h3>{operationKindLabel(header.operationKind)} · 기준 v{header.templateVersion}</h3>
          <HeaderFacts header={header} />
          {'receipt' in item ? <p>{receiptLabel(item.receipt)}</p> : <>
            <p>{deliveryLabel(item)}</p>
            <p>통지 대상 {item.recipientStoreCount}곳 · 수신 확인 {item.confirmedStoreCount}곳 · 미확인 {item.unconfirmedStoreCount}곳</p>
            {item.legacyUnattributedCount > 0 ? <p>미확인 중 과거 도달 시각만 있는 매장 {item.legacyUnattributedCount}곳 · 확인자 미상</p> : null}
          </>}
          <Link href={href(props.basePath, header.distributionId, storeId)}>배포 내용과 수신 현황 보기</Link>
        </li>;
      })}
    </ul>}
    <div className={styles.actions}>
      {page.nextCursor ? <button className="button secondary" type="button" onClick={() => { setLoadingAgain(true); setCursor(page.nextCursor); }}>다음 배포 목록</button> : null}
      {cursor ? <button className="button secondary" type="button" onClick={() => { setLoadingAgain(true); setCursor(null); }}>처음 목록</button> : null}
      <button className="button secondary" type="button" onClick={reload}>목록 새로 조회</button>
    </div>
  </section>;
}
function TargetFacts({ target }: { target: DistributionTarget }) {
  return <div className={styles.facts}>
    <p>{receiptLabel(target)}</p>
    {target.legacyReachedAt ? <p>과거 도달 시각 {time(target.legacyReachedAt)} · 당시 확인자 정보 없음</p> : null}
    {target.firstConfirmation ? <p>최초 수신 확인 {time(target.firstConfirmation.confirmedAt)} · {ROLE_LABEL[target.firstConfirmation.actorRole]} · 확인 기록 {target.confirmationCount}건</p> : null}
    {target.myConfirmation ? <p>내 확인 시각 {time(target.myConfirmation.confirmedAt)} · 당시 역할 {ROLE_LABEL[target.myConfirmation.actorRole]}</p> : null}
  </div>;
}
function DistributionDetailPanel({ detail, actorId, role, storeId, storeNames, basePath, reload }: {
  detail: DistributionDetail; actorId: string; role: string; storeId: string | null; storeNames: readonly StoreOption[]; basePath: string; reload: () => void;
}) {
  const [read, setRead] = useState(false);
  const [pending, setPending] = useState(false);
  const pendingRef = useRef(false);
  const [uncertain, setUncertain] = useState<AcknowledgeCommand | null>(null);
  const [failure, setFailure] = useState<DistributionFailure | null>(null);
  const [receipt, setReceipt] = useState<DistributionAck | null>(null);
  const target = detail.targets.find((entry) => entry.storeId === storeId);
  const own = receipt ?? target?.myConfirmation;
  const canAcknowledge = storeId !== null && canConfirmDistribution(role) && !!target?.canAcknowledge && !own;
  const blocked = failure !== null && !failure.retryable;
  async function confirm() {
    if (pendingRef.current || !canAcknowledge || (!read && !uncertain) || blocked) return;
    const command = uncertain ?? { storeId: storeId!, expectedContentSha256: detail.distribution.contentSha256 };
    pendingRef.current = true; setPending(true); setFailure(null); setUncertain(command);
    const result = await distributionRequest(`/${detail.distribution.distributionId}/acknowledgements`, (value) => {
      const parsed = parseDistributionAck(value);
      return parsed && parsed.distributionId === detail.distribution.distributionId && parsed.storeId === command.storeId
        && parsed.contentSha256 === command.expectedContentSha256 && parsed.actorId === actorId ? parsed : null;
    }, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(command) });
    pendingRef.current = false; setPending(false);
    if (result.ok) { setReceipt(result.data); setUncertain(null); }
    else { setFailure(result.failure); if (!result.failure.retryable) setUncertain(null); }
  }
  return <div className={styles.layout}>
    <Link href={href(basePath, null, storeId)}>기준 수신 목록으로</Link>
    <section className={`staff-card ${styles.layout}`} aria-labelledby="distribution-body-heading">
      <h2 id="distribution-body-heading" className="section-title">{operationKindLabel(detail.distribution.operationKind)} · 기준 v{detail.distribution.templateVersion}</h2>
      <HeaderFacts header={detail.distribution} />
      <p className={styles.notice}>수신 확인은 이 배포 내용을 읽었다는 기록입니다. 수행 결과와 기준 승인 상태는 별도로 관리하며 자동 차단 권한은 바뀌지 않습니다.</p>
      <ol className={styles.items} aria-label="배포된 기준 내용">
        {detail.declaration.items.map((item) => <li key={item.itemId}>
          <h3>{item.label}</h3>
          <p className={styles.bodyText}>{item.standardText ?? '추가 기준 설명이 없습니다.'}</p>
          <p>담당 역할 {ROLE_LABEL[item.requiredRole] ?? item.requiredRole} · 시작 {item.dueOffsetMinutes < 0 ? '전' : '후'} {Math.abs(item.dueOffsetMinutes)}분</p>
          <p>필요 증빙 {item.evidenceRule.minimumCount}개 · {item.evidenceRule.allowedKinds.map((kind) => ({ photo: '사진', check: '체크', text: '텍스트', acknowledgment: '확인 기록' })[kind]).join(', ') || '허용 종류 없음'}</p>
          <p>미제출 중요도 {({ info: '정보', warning: '주의', critical: '긴급' })[item.severityOnMiss]} · 정보 분류 {({ public: '공개', internal: '내부', personal: '개인정보', restricted: '제한 정보' })[item.privacyClass]}</p>
          {item.evidenceRule.acknowledgmentRequired ? <p>업무 증빙에 확인 기록이 필요합니다.</p> : null}
          {item.dependsOn.length > 0 ? <p>먼저 필요한 항목: {item.dependsOn.map((id) => detail.declaration.items.find((entry) => entry.itemId === id)?.label ?? id).join(', ')}</p> : null}
          {item.provisional ? <p>임시 기준으로 등록된 항목입니다.</p> : null}
          {item.defaultSource ? <p>기본값 출처 {item.defaultSource}</p> : null}
        </li>)}
      </ol>
      <details className={styles.identifiers}><summary>기준의 일정과 식별 정보</summary>
        <p>일정 규칙 {detail.declaration.calendarRule} · {detail.declaration.timezone}</p>
        <p>시작 조건 {({ schedule: '예약 일정', deadline: '기한', manual: '직접 시작', event: '연동 사건' })[detail.declaration.triggerKind]} · {detail.declaration.anchor === 'forward' ? '시작일 기준 순산' : '목표일 기준 역산'}</p>
        {detail.declaration.recurrence ? <p>반복 주기 {({ daily: '매일', weekly: '매주', monthly: '매월', quarterly: '매분기', yearly: '매년', cron: '지정 일정식' })[detail.declaration.recurrence]}{detail.declaration.recurrenceExpr ? ` · ${detail.declaration.recurrenceExpr}` : ''}</p> : null}
        {detail.declaration.leadDays.length > 0 ? <p>기한 전 예고 {detail.declaration.leadDays.join(', ')}일</p> : null}
        <p>배포 번호 {detail.distribution.distributionId}</p>
        <p>기준 참조 {detail.declaration.declarationRef}</p>
        <p>내용 식별값 {detail.distribution.contentSha256}</p>
        {detail.declaration.gates.map((gate) => <p key={gate.gateId}>{gate.condition} · 위반 시 요청 {gate.onViolation === 'block' ? '차단' : '경고'}</p>)}
      </details>
    </section>
    <section className={`staff-card ${styles.layout}`} aria-labelledby="distribution-receipt-heading">
      <h2 id="distribution-receipt-heading" className="section-title">통지 대상과 수신 확인</h2>
      <p>아래 목록은 통지 대상입니다. 브랜드 전체 적용 범위는 이 목록으로 제한되지 않습니다.</p>
      <p className="reg-hint">조회 시각 {time(detail.observedAt)} (한국 표준시)</p>
      {detail.targets.length === 0 ? <p>지정된 통지 대상이 없습니다.</p> : <ul className={styles.cards}>
        {detail.targets.map((entry) => <li key={entry.storeId}>
          <h3>{storeNames.find((store) => store.id === entry.storeId)?.name ?? `매장 ${entry.storeId}`}</h3>
          {receipt?.storeId === entry.storeId ? <p>내 수신 확인 기록 있음 · {time(receipt.confirmedAt)} · 당시 역할 {ROLE_LABEL[receipt.actorRole]}</p> : <TargetFacts target={entry} />}
          {storeId === null ? <Link href={href('/notifications/standards', detail.distribution.distributionId, entry.storeId)}>이 매장 기준과 수신 확인 열기</Link> : null}
        </li>)}
      </ul>}
      {role === 'auditor' ? <p>감사 역할은 수신 기록을 조회할 수 있습니다.</p> : null}
      {receipt ? <p role="status">내 수신 확인을 기록했습니다. {time(receipt.confirmedAt)} · 당시 역할 {ROLE_LABEL[receipt.actorRole]}</p> : null}
      {canAcknowledge ? <div className={styles.confirm}>
        <label className={styles.check}><input type="checkbox" checked={read} disabled={pending || uncertain !== null || blocked} onChange={(event) => setRead(event.target.checked)} />이 매장에 배포된 기준 내용을 읽었습니다.</label>
        <button className="button" type="button" disabled={pending || !read || blocked} onClick={() => void confirm()}>
          {pending ? '수신 확인 기록 중' : uncertain ? '같은 수신 확인 요청 다시 확인' : '내 수신 확인 기록'}
        </button>
        {uncertain && !pending ? <p>응답을 확인할 때까지 같은 배포·매장·내용으로 요청합니다. 새로 열면 서버의 내 확인 기록을 다시 조회합니다.</p> : null}
      </div> : null}
      {failure ? <div role="alert"><p>{failure.message}</p>{failure.status === 401 ? <Link href="/login">다시 로그인</Link> : null}</div> : null}
      {failure?.status === 409 ? <button className="button secondary" type="button" onClick={reload}>최신 배포 내용 다시 열기</button> : null}
      <button className="button secondary" type="button" disabled={pending} onClick={reload}>수신 상태 새로 조회</button>
    </section>
  </div>;
}
