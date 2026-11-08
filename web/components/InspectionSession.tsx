'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { ManualCheckPhoto } from '@/components/ManualCheckPhoto';
import { OperationInstructionPreview } from '@/components/OperationInstructionPreview';
import { OperationSessionTransitions } from '@/components/OperationSessionTransitions';
import { displayDateTime } from '@/lib/display-date';
import { parseMyManualChecks, type MyManualCheck } from '@/lib/manual-check-mine';
import styles from './InspectionSession.module.css';

import {
  acceptsSessionEvidence,
  allowsKind,
  canCloseSession,
  blockedReason,
  canCompleteHere,
  canWaive,
  decidablePhotoCheckId,
  isSessionMutable,
  itemStatusLabel,
  parseSession,
  orderedSessionItems,
  sessionDependencyMessage,
  sessionLifecycleLabel,
  STORED_PHOTO_PREFIX,
  type OperationItem,
  type OperationSession,
} from '@/lib/operation-session';

/**
 * 점검 세션 — **면제·재배정** (PLAN_54 C5 Phase 3 · F02).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * F02 백엔드는 완비돼 있고 BFF 도 7경로를 연결해 뒀는데 **그것을 쓰는 화면이 0장**이었다.
 * `/ops/checklist-status` 는 다른 서비스를 읽는 읽기 전용 보드이고, 화면에
 * *"예외 판정과 면제는 점주가 승인해야 반영됩니다"* 라고 적어 두고도 면제할 자리가 없었다.
 *
 * ## 🔒 사유는 **문장이 아니라 참조**다
 *
 * 백엔드 `reasonRef` 는 `^[A-Za-z][\w.-]*:[\w.:/-]+$` 다 — 사람이 쓴 문장은 이 패턴을
 * 통과하지 못한다(공백·한글). 자유 입력 칸을 주면 **누른 사람이 100% 422 를 본다.**
 * 그래서 정해진 사유를 고르게 하고, 화면은 그 참조를 보낸다.
 *
 * ⚠️ 자유 서술 사유는 지금 담을 곳이 없다 — 그 공백은 아래 `FREE_TEXT_REASON_NOTE` 가
 *    화면에서 직접 말한다. 없는 칸을 만들어 놓고 조용히 버리지 않는다.
 *
 * 🔒 **재배정 대상은 이 점검에 이미 배정된 사람들**이다.
 *
 *    처음엔 명부(`/api/members`)에서 고르게 하려다 **직접 만든 버그를 발견했다**: 명부의
 *    `id` 는 멤버십 행 id 이고 `assigneeId` 는 인증 주체 id 라 **서로 다른 값**이다.
 *    그대로 뒀으면 이름 대조는 영원히 빗나가고, 재배정은 존재하지 않는 담당자를 심었을
 *    것이다 — 둘 다 오류 없이 조용히.
 *
 *    그리고 명부에 actor id 를 실으면 **C4 Phase 6 이 고정한 privacy 단언**
 *    (*"응답에 인증 actor_id 를 싣지 않는다"*)을 내가 깨는 셈이 된다.
 *
 * ⚠️ 그래서 **이 점검 밖의 사람에게는 아직 넘길 수 없다.** 그 공백은 화면이 직접 말하고
 *    `test/harness/test_reassign_target_source.py` 가 단언으로 등재한다.
 */

const WAIVE_REASONS: ReadonlyArray<{ ref: string; label: string }> = [
  { ref: 'waive:equipment-unavailable', label: '설비 고장으로 점검할 수 없었음' },
  { ref: 'waive:not-applicable', label: '오늘은 해당 없음(미운영·휴무)' },
  { ref: 'waive:verified-otherwise', label: '다른 방법으로 확인함' },
];

const REASSIGN_REASONS: ReadonlyArray<{ ref: string; label: string }> = [
  { ref: 'reassign:assignee-absent', label: '담당자가 결근' },
  { ref: 'reassign:workload-rebalance', label: '업무 재분배' },
];

const FREE_TEXT_REASON_NOTE =
  '사유는 정해진 항목 중에서만 고를 수 있습니다. 더 자세한 사정은 문의하기로 알려 주세요.';

/** 지금 열어 둔 항목의 담당자 — 자기 자신에게 넘기는 선택지를 지운다. */
function currentAssignee(session: OperationSession, itemId: string | null): string | null {
  return session.items.find((entry) => entry.itemId === itemId)?.assigneeId ?? null;
}

/**
 * 확인 증빙 하나를 만든다 (PLAN_54 C5 Phase 4).
 *
 * 🔒 **`retentionUntil` 을 보내지 않는다.** 보존 기간(1년)은 서버 정책이다 — 화면이 적어
 *    보내면 그 화면이 개인정보 보존 정책의 출처가 된다.
 *
 * 🔒 `contentSha256` 은 **실제로 보낸 문장의 해시**다. 아무 값이나 채우면 그 필드는
 *    "무결성 증거" 라는 이름만 남고 아무것도 증명하지 않는다.
 */
async function acknowledgmentBody(
  session: OperationSession,
  item: OperationItem,
): Promise<Record<string, unknown>> {
  const statement = `${session.sessionId}:${item.itemId}:acknowledged`;
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(statement));
  const contentSha256 = [...new Uint8Array(digest)]
    .map((byte) => byte.toString(16).padStart(2, '0'))
    .join('');
  return {
    expectedVersion: session.version,
    // `scheme:path` — 사람이 쓴 문장은 이 패턴을 통과하지 못한다.
    evidenceRef: `ack:${session.sessionId}:${item.itemId}`,
    kind: 'acknowledgment',
    observedAt: new Date().toISOString(),
    contentSha256,
    // 🔒 사진이 함께 필요한 항목은 직원이 완료로 보낼 수 없다. 완료는 점주 판정이 정한다.
    targetStatus: allowsKind(item, 'photo') ? 'uncertain' : 'done',
    deterministicCheckRefs: [],
    purpose: 'operation_evidence',
  };
}

/** 직원이 항목에 연결할 수 있는 본인 사진 목록의 불러오기 상태. */
type PhotoPicker =
  | { itemId: string; kind: 'loading' }
  | { itemId: string; kind: 'failed' }
  | { itemId: string; kind: 'ok'; checks: readonly MyManualCheck[] };

/** 재확인·불합격이 된 사진은 다시 낼 수 없으므로 고르는 목록에서 뺀다. */
const UNUSABLE_PHOTO_STATUS = new Set(['INVALID', 'FAIL']);

/** 이 항목에 낼 수 있는 사진: 이미 낸 사진과 쓸 수 없는 상태의 사진을 뺀다. */
function photoChoices(checks: readonly MyManualCheck[], item: OperationItem): MyManualCheck[] {
  const attachedRefs = new Set(item.evidence.map((entry) => entry.ref));
  return checks.filter(
    (check) => !UNUSABLE_PHOTO_STATUS.has(check.status)
      && !attachedRefs.has(`${STORED_PHOTO_PREFIX}${check.id}`),
  );
}

type Load =
  | { kind: 'loading' }
  | { kind: 'failed' }
  | { kind: 'forbidden' }
  | { kind: 'ok'; session: OperationSession };

export function InspectionSession({ sessionId, storeId, canManage = false, canSubmitEvidence = false }: { sessionId: string; storeId: string; canManage?: boolean; canSubmitEvidence?: boolean }) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [pending, setPending] = useState(false);
  const mutating = useRef(false);
  const [uncertainTransition, setUncertainTransition] = useState<'open' | 'close' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [openItem, setOpenItem] = useState<string | null>(null);
  const [picker, setPicker] = useState<PhotoPicker | null>(null);
  const [pickedCheck, setPickedCheck] = useState('');
  const [notes, setNotes] = useState<Record<string, string>>({});

  const scope = `?storeId=${encodeURIComponent(storeId)}`;

  const requestSession = useCallback(async (signal?: AbortSignal): Promise<Load | null> => {
    try {
      const response = await fetch(`/api/operations/sessions/${encodeURIComponent(sessionId)}${scope}`, { cache: 'no-store', signal });
      if (signal?.aborted) return null;
      if (response.status === 403) return { kind: 'forbidden' };
      if (!response.ok) return { kind: 'failed' };
      const session = parseSession(await response.json().catch(() => null));
      if (signal?.aborted) return null;
      return session && session.sessionId === sessionId && session.storeId === storeId
        ? { kind: 'ok', session } : { kind: 'failed' };
    } catch { return signal?.aborted ? null : { kind: 'failed' }; }
  }, [scope, sessionId, storeId]);

  const refresh = useCallback(async () => {
    const next = await requestSession();
    if (next) setLoad(next);
  }, [requestSession]);

  useEffect(() => {
    const controller = new AbortController();
    void requestSession(controller.signal).then((next) => {
      if (next && !controller.signal.aborted) setLoad(next);
    });
    return () => controller.abort();
  }, [requestSession]);

  async function send(path: string, body: Record<string, unknown>, failure: string) {
    if (mutating.current || uncertainTransition || load.kind !== 'ok' || !acceptsSessionEvidence(load.session)) return;
    if (path.endsWith('/evidence') ? !canSubmitEvidence : !canManage) return;
    mutating.current = true;
    setPending(true);
    setError(null);
    try {
      const response = await fetch(`/api/operations/sessions/${sessionId}/${path}${scope}`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (response.ok) {
        setOpenItem(null);
        await refresh();
        return;
      }
      // 🔒 409 는 **누가 먼저 바꿨다** 는 뜻이다. 일반 실패로 접으면 사용자는 자기 입력이
      //    잘못된 줄 알고 같은 것을 다시 넣는다.
      setError(
        response.status === 409
          ? '선행 항목 또는 점검 상태가 바뀌었습니다. 새로 불러온 항목 상태를 확인한 뒤 다시 시도해 주세요.'
          : failure,
      );
      await refresh();
    } catch {
      setError(failure);
    } finally {
      mutating.current = false;
      setPending(false);
    }
  }

  async function openPhotoPicker(itemId: string) {
    if (picker?.itemId === itemId) { setPicker(null); return; }
    setPickedCheck('');
    setPicker({ itemId, kind: 'loading' });
    try {
      const response = await fetch('/api/manual-checks/mine', { cache: 'no-store' });
      const checks = response.ok ? parseMyManualChecks(await response.json().catch(() => null)) : null;
      setPicker(checks ? { itemId, kind: 'ok', checks } : { itemId, kind: 'failed' });
    } catch {
      setPicker({ itemId, kind: 'failed' });
    }
  }

  function submitPhoto(session: OperationSession, item: OperationItem) {
    if (!pickedCheck) return;
    void send(
      `items/${encodeURIComponent(item.itemId)}/evidence`,
      {
        expectedVersion: session.version,
        // 🔒 서버가 보관한 사진의 참조만 보낸다. 해시·촬영 시각·판정 근거는 서버가 정한다.
        evidenceRef: `${STORED_PHOTO_PREFIX}${pickedCheck}`,
        kind: 'photo',
        targetStatus: 'uncertain',
        deterministicCheckRefs: [],
        purpose: 'operation_evidence',
      },
      '사진을 제출하지 못했습니다. 잠시 후 다시 시도해 주세요.',
    ).then(() => setPicker(null));
  }

  function decidePhoto(session: OperationSession, item: OperationItem, decision: 'pass' | 'fail') {
    const checkId = decidablePhotoCheckId(item);
    if (!checkId) return;
    const note = (notes[item.itemId] ?? '').trim();
    if (decision === 'fail' && note === '') {
      setError('불합격 사유를 입력해 주세요. 입력한 사유가 직원 화면에 그대로 표시됩니다.');
      return;
    }
    void send(
      `items/${encodeURIComponent(item.itemId)}/evidence-decisions`,
      {
        expectedVersion: session.version,
        evidenceRef: `${STORED_PHOTO_PREFIX}${checkId}`,
        decision,
        // 🔒 키는 행동의 이름이다. 같은 사진에 같은 판정을 두 번 보내도 서버가 한 번만 기록한다.
        idempotencyKey: `decide-${session.sessionId}-${item.itemId}-${checkId}-${decision}`,
        ...(note === '' ? {} : { note }),
      },
      '판정을 기록하지 못했습니다. 잠시 후 다시 시도해 주세요.',
    );
  }

  async function reconcileTransition(action: 'open' | 'close', status?: number) {
    const next = await requestSession();
    if (next?.kind === 'forbidden') { setLoad(next); setUncertainTransition(null); return; }
    if (next?.kind !== 'ok') {
      setUncertainTransition(action);
      setError('요청 결과를 확인하지 못했습니다. 상태를 다시 확인하기 전에는 점검을 변경할 수 없습니다.');
      return;
    }
    setLoad(next); setOpenItem(null);
    const phase = next.session.lifecycle;
    const observed = action === 'close' ? phase === 'closed'
      : ['open', 'collecting', 'assessing', 'exception', 'closed'].includes(phase);
    if (observed || phase === 'cancelled') {
      setUncertainTransition(null); setError(null); return;
    }
    if (action === 'close' && acceptsSessionEvidence(next.session) && !canCloseSession(next.session)) {
      // A fresh server read can show that work remains. Keep that actual state
      // usable (writes still carry its CAS); do not label the old POST successful.
      setUncertainTransition(null);
      setError('종료 조건 또는 점검 상태가 바뀌었습니다. 새로 조회한 항목과 상태를 확인해 주세요.');
      return;
    }
    // An HTTP error is not proof of non-commit. Re-read before offering only the
    // same guarded transition; never create another session or change its pin.
    if (status === undefined || status === 0 || status >= 500 || (status >= 200 && status < 300)) {
      setUncertainTransition(action);
      setError('요청 결과를 확인하지 못했습니다. 상태를 다시 확인하기 전에는 점검을 변경할 수 없습니다.');
      return;
    }
    setUncertainTransition(null);
    setError(status === 403 || status === 401
      ? '점검을 관리할 권한을 확인해 주세요.'
      : action === 'close'
        ? '종료 조건 또는 점검 상태가 바뀌었습니다. 새로 조회한 항목과 상태를 확인해 주세요.'
        : '시작 조건 또는 점검 상태가 바뀌었습니다. 새로 조회한 상태를 확인해 주세요.');
  }

  async function transition(action: 'open' | 'close') {
    if (!canManage || mutating.current || load.kind !== 'ok') return;
    if (uncertainTransition && uncertainTransition !== action) return;
    if (action === 'open' ? load.session.lifecycle !== 'scheduled' : !canCloseSession(load.session)) return;
    mutating.current = true; setPending(true); setError(null);
    let status = 0;
    try {
      const response = await fetch(`/api/operations/sessions/${encodeURIComponent(sessionId)}/${action}${scope}`, {
        method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}',
      });
      status = response.status;
    } catch { /* The following GET establishes current state after response loss. */ }
    try { await reconcileTransition(action, status); }
    finally { mutating.current = false; setPending(false); }
  }

  async function reloadState() {
    if (mutating.current) return;
    mutating.current = true; setPending(true);
    try {
      if (uncertainTransition) await reconcileTransition(uncertainTransition);
      else await refresh();
    } finally { mutating.current = false; setPending(false); }
  }

  if (load.kind === 'loading') {
    return (
      <p className="surface-state--busy" role="status" aria-busy="true">
        점검을 불러오는 중입니다.
      </p>
    );
  }
  if (load.kind === 'forbidden') {
    return <p className="shell-warn">이 매장의 점검을 볼 권한이 없습니다.</p>;
  }
  if (load.kind === 'failed') {
    return <div>
      <p className="shell-warn">점검을 불러오지 못했습니다. 점검이 없는 것이 아니라 확인하지 못한 것입니다.</p>
      <button className="button secondary" type="button" disabled={pending} onClick={() => void reloadState()}>점검 상태 새로 확인</button>
    </div>;
  }

  const { session } = load;
  const mutable = isSessionMutable(session);
  const accepting = acceptsSessionEvidence(session);
  const locked = pending || uncertainTransition !== null;
  // 🔒 넘길 수 있는 대상 = **이 점검의 다른 담당자**. 화면 밖에서 id 를 만들지 않는다.
  const others = [
    ...new Set(
      session.items
        .map((entry) => entry.assigneeId)
        .filter((id): id is string => id !== null && id !== currentAssignee(session, openItem)),
    ),
  ];

  return (
    <section className="staff-card" aria-labelledby="inspection-session-heading">
      <h2 className="staff-card-title" id="inspection-session-heading">
        점검 항목
      </h2>
      <p className="reg-hint" role="status">
        {session.businessDate} · {sessionLifecycleLabel(session.lifecycle)} · 항목{' '}
        {session.items.length}개
      </p>

      {session.transitions?.length ? <OperationSessionTransitions sessionId={sessionId} storeId={storeId} transitions={session.transitions} /> : null}

      {session.lifecycle === 'scheduled' ? <p>{canSubmitEvidence ? '관리자가 점검을 시작하면 확인을 제출할 수 있습니다.' : '아직 시작되지 않은 점검입니다.'}</p> : null}
      {accepting && !canSubmitEvidence ? <p className="reg-hint">현재 역할에서는 증빙을 제출할 수 없습니다.</p> : null}
      {session.lifecycle === 'closed' ? <p className="reg-hint">마감된 점검입니다. 기록은 그대로 남고 더 고칠 수 없습니다.</p>
        : session.lifecycle === 'cancelled' ? <p className="reg-hint">취소된 점검입니다. 기록은 그대로 남고 더 고칠 수 없습니다.</p>
          : !mutable ? <p className="reg-hint">현재 점검 상태를 확인할 수 없어 변경 기능을 제공하지 않습니다.</p> : null}
      {canManage && session.lifecycle === 'scheduled' ? <button className="button" type="button" disabled={locked} onClick={() => void transition('open')}>점검 시작</button> : null}
      {canManage && accepting ? <div className={styles.actions}>
        <button className="button" type="button" disabled={locked || !canCloseSession(session)} onClick={() => void transition('close')}>점검 종료</button>
        {!canCloseSession(session) ? <p className="reg-hint">모든 항목의 완료 또는 면제와 종료 가능한 단계를 확인해야 종료할 수 있습니다.</p> : null}
      </div> : null}
      {uncertainTransition ? <div className={styles.actions}>
        <button className="button secondary" type="button" disabled={pending} onClick={() => void reloadState()}>요청 결과 다시 조회</button>
        {canManage && (uncertainTransition === 'open' ? session.lifecycle === 'scheduled' : canCloseSession(session))
          ? <button className="button secondary" type="button" disabled={pending} onClick={() => void transition(uncertainTransition)}>같은 {uncertainTransition === 'open' ? '시작' : '종료'} 요청 다시 확인</button> : null}
      </div> : <button className="button secondary" type="button" disabled={locked} onClick={() => void reloadState()}>점검 상태 새로 확인</button>}

      {session.dueAt ? <p>마감 시각: {displayDateTime(session.dueAt) ?? '확인할 수 없음'} (한국 표준시)</p> : null}
      {session.declaration ? <OperationInstructionPreview declaration={session.declaration} title="이 점검에 고정된 기준" /> : <p className="reg-hint">이전 점검에는 전체 기준 본문이 기록되어 있지 않습니다.</p>}
      <ul className="gate-list">
        {orderedSessionItems(session).map((item) => (
          <li className={`gate-row ${styles.item}`} key={item.itemId}>
            <div className="support-thread">
              <b>{item.label}</b>
              <span>
                {itemStatusLabel(item.status)}
                {item.assigneeId ? ' · 담당 배정됨' : ' · 담당 없음'}
              </span>
            </div>
            {accepting && canWaive(item) && (canManage || canSubmitEvidence) ? (
              <p className={styles.actions}>
                {/* 🔴 여기가 C5 Phase 4 — 그 전에는 증빙을 낼 자리가 아예 없었다.
                    🔒 낼 수 있는 항목에만 버튼을 준다. 사진이 필요한 항목에 확인 버튼을
                       주면 "제출했다" 고 믿게 되는데 그 항목은 끝나지 않는다. */}
                {canSubmitEvidence && (sessionDependencyMessage(session, item) ? <span className="reg-hint">{sessionDependencyMessage(session, item)}</span> : canCompleteHere(item) ? (
                  <>
                    {allowsKind(item, 'acknowledgment') ? (
                      <button
                        className="button"
                        type="button"
                        disabled={locked}
                        onClick={() =>
                          void acknowledgmentBody(session, item).then((body) =>
                            send(
                              `items/${encodeURIComponent(item.itemId)}/evidence`,
                              body,
                              '확인을 기록하지 못했습니다. 잠시 후 다시 시도해 주세요.',
                            ),
                          )
                        }
                      >
                        확인했습니다
                      </button>
                    ) : null}
                    {allowsKind(item, 'photo') ? (
                      <button
                        className="button secondary"
                        type="button"
                        disabled={locked}
                        onClick={() => void openPhotoPicker(item.itemId)}
                      >
                        내 사진에서 고르기
                      </button>
                    ) : null}
                  </>
                ) : (
                  <span className="reg-hint">{blockedReason(item)}</span>
                ))}
                {canManage ? (
                <button
                  className="button secondary"
                  type="button"
                  disabled={locked}
                  onClick={() => setOpenItem(openItem === item.itemId ? null : item.itemId)}
                >
                  면제 · 재배정
                </button>
                ) : null}
              </p>
            ) : null}
            {canSubmitEvidence && accepting && picker?.itemId === item.itemId ? (
              <div className="support-form">
                {picker.kind === 'loading' ? <p className="reg-hint" role="status" aria-busy="true">사진 목록을 불러오는 중입니다.</p> : null}
                {picker.kind === 'failed' ? <p className="shell-warn" role="status">사진 목록을 불러오지 못했습니다. 올린 사진이 없는 것이 아니라 확인하지 못한 것입니다.</p> : null}
                {picker.kind === 'ok' && photoChoices(picker.checks, item).length === 0 ? (
                  <p className="reg-hint">이 항목에 낼 수 있는 사진이 없습니다. 점검 사진 제출 화면에서 먼저 사진을 올려 주세요.</p>
                ) : null}
                {picker.kind === 'ok' && photoChoices(picker.checks, item).length > 0 ? (
                  <>
                    <label htmlFor={`photo-pick-${item.itemId}`}>제출할 사진</label>
                    <select
                      id={`photo-pick-${item.itemId}`}
                      disabled={locked}
                      value={pickedCheck}
                      onChange={(event) => setPickedCheck(event.target.value)}
                    >
                      <option value="">사진을 고르세요</option>
                      {photoChoices(picker.checks, item).map((check, index) => (
                        <option key={check.id} value={check.id}>
                          {`${index + 1}번째 사진${check.capturedAt ? ` · ${displayDateTime(check.capturedAt) ?? ''}` : ''}`}
                        </option>
                      ))}
                    </select>
                    <button className="button" type="button" disabled={locked || pickedCheck === ''} onClick={() => submitPhoto(session, item)}>
                      사진 제출
                    </button>
                  </>
                ) : null}
              </div>
            ) : null}
            {canManage && accepting && decidablePhotoCheckId(item) ? (
              <div className="support-form">
                <ManualCheckPhoto checkId={decidablePhotoCheckId(item) ?? ''} label={item.label} />
                <label htmlFor={`photo-note-${item.itemId}`}>직원에게 보이는 사유</label>
                <textarea
                  id={`photo-note-${item.itemId}`}
                  maxLength={500}
                  rows={2}
                  value={notes[item.itemId] ?? ''}
                  onChange={(event) => setNotes({ ...notes, [item.itemId]: event.target.value })}
                />
                <p className={styles.actions}>
                  <button className="button" type="button" disabled={locked} onClick={() => decidePhoto(session, item, 'pass')}>통과</button>
                  <button className="button secondary" type="button" disabled={locked} onClick={() => decidePhoto(session, item, 'fail')}>불합격</button>
                </p>
              </div>
            ) : null}
          </li>
        ))}
      </ul>

      {canManage && accepting && !uncertainTransition && openItem ? (
        <div className="support-form">
          <p className="reg-hint">{FREE_TEXT_REASON_NOTE}</p>

          <p className="reg-hint">면제 사유를 고르면 그 항목을 이번 점검에서 제외합니다.</p>
          <div className={styles.actions}>
            {WAIVE_REASONS.map((reason) => (
              <button
                key={reason.ref}
                className="button secondary"
                type="button"
                disabled={locked}
                onClick={() =>
                  void send(
                    `items/${encodeURIComponent(openItem)}/waive`,
                    { expectedVersion: session.version, reasonRef: reason.ref },
                    '면제하지 못했습니다. 잠시 후 다시 시도해 주세요.',
                  )
                }
              >
                {reason.label}
              </button>
            ))}
          </div>

          {others.length > 0 ? (
            <>
              <label htmlFor="reassign-to">다른 담당자에게 넘기기</label>
              <select
                id="reassign-to"
                disabled={locked}
                defaultValue=""
                onChange={(event) => {
                  const assigneeId = event.target.value;
                  if (!assigneeId) return;
                  void send(
                    'reassign',
                    {
                      expectedVersion: session.version,
                      itemId: openItem,
                      assigneeId,
                      reasonRef: REASSIGN_REASONS[0].ref,
                    },
                    '재배정하지 못했습니다. 잠시 후 다시 시도해 주세요.',
                  );
                }}
              >
                <option value="">받을 사람을 고르세요</option>
                {others.map((assigneeId, index) => (
                  <option key={assigneeId} value={assigneeId}>
                    {`이 점검의 담당자 ${index + 1}`}
                  </option>
                ))}
              </select>
            </>
          ) : (
            /* 🔒 넘길 사람이 없으면 칸을 **그리지 않는다.** 고를 수 없는 선택기 앞에서
                사용자가 멈춘다. 그리고 왜 없는지를 말한다. */
            <p className="reg-hint">
              이 점검에 배정된 사람이 한 명뿐이라 넘길 대상이 없습니다. 다른 직원에게 넘기는
              기능은 아직 없습니다.
            </p>
          )}
        </div>
      ) : null}

      {error ? <p className="shell-warn" role="alert">{error}</p> : null}
    </section>
  );
}
