'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import { AlertDialogSection } from '@/components/AlertDialogSection';
import { SurfaceState } from '@/components/SurfaceState';
import { DataTable } from '@/components/ui/primitives';
import { loadSurface } from '@/lib/surface-load';
import { useWriteAction } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';
import {
  joinedLabel,
  memberDisplayName,
  memberRoleLabel,
  memberScopeLabel,
  needsNameExplanation,
  NO_NAME_REASON,
  parseRoster,
  type Member,
  type RosterLoad,
} from '@/lib/member-roster';

function endedMember(payload: unknown, id: string): boolean {
  if (typeof payload !== 'object' || payload === null) return false;
  const result = payload as Record<string, unknown>;
  const item = result.item;
  return typeof item === 'object' && item !== null
    && (item as Record<string, unknown>).id === id
    && (item as Record<string, unknown>).status === 'inactive'
    && typeof result.changed === 'boolean'
    && Number.isInteger(result.affected_memberships)
    && (result.changed ? Number(result.affected_memberships) >= 1 : result.affected_memberships === 0);
}

function terminationScope(member: Member): string {
  return member.role === 'owner' || member.role === 'hq_admin' ? '전 매장' : memberScopeLabel(member);
}

function roleChoiceLabel(role: string): string {
  return memberRoleLabel(role) + (role === 'owner' ? ' (소유자)' : '');
}

function roleChangedMember(payload: unknown, target: Member, role: string): boolean {
  if (typeof payload !== 'object' || payload === null) return false;
  const result = payload as Record<string, unknown>;
  const item = result.item;
  return typeof item === 'object' && item !== null
    && (item as Record<string, unknown>).id === target.id
    && (item as Record<string, unknown>).role === role
    && (item as Record<string, unknown>).status === 'active'
    && typeof result.changed === 'boolean'
    && Number.isInteger(result.affected_memberships)
    && (result.changed ? Number(result.affected_memberships) >= 1 : result.affected_memberships === 0);
}

function roleConflictCopy(payload: unknown): string {
  const code = typeof payload === 'object' && payload !== null
    ? (payload as Record<string, unknown>).code : null;
  switch (code) {
    case 'membership_role_conflict': return '현재 역할이 바뀌었습니다. 명부를 다시 불러와 확인해 주세요.';
    case 'membership_not_active': return '현재 소속 상태에서는 역할을 변경할 수 없습니다. 명부를 다시 불러와 확인해 주세요.';
    case 'membership_scope_change_requires_explicit_grant': return '소속 범위를 바꾸는 역할 변경은 지원하지 않습니다. 현재 범위를 확인해 주세요.';
    case 'membership_role_already_granted': return '이미 같은 범위에 새 역할의 소속이 있습니다. 명부에서 기존 소속을 확인해 주세요.';
    case 'last_tenant_owner': return '마지막 소유자의 역할은 변경할 수 없습니다. 다른 소유자 소속을 먼저 확인해 주세요.';
    default: return '현재 소속과 역할에 변경을 적용할 수 없습니다. 명부를 다시 불러와 확인해 주세요.';
  }
}

/** Current role comes from verified server identity; visible rows are never authority. */
export function MemberRoster({ currentRole }: { currentRole?: string }) {
  const [load, setLoad] = useState<RosterLoad>({ kind: 'loading' });
  const [selected, setSelected] = useState<Member | null>(null);
  const [action, setAction] = useState<'end' | 'role'>('end');
  const [newRole, setNewRole] = useState('');
  const [reason, setReason] = useState('');
  const inFlight = useRef(false);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const heading = useRef<HTMLHeadingElement | null>(null);
  const write = useWriteAction({ envelope: 'item', subject: WRITE_SUBJECTS.member });

  const refresh = useCallback(async (signal?: AbortSignal) => {
    const next = await loadSurface('/api/members', parseRoster, signal);
    if (next) setLoad(next);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadSurface('/api/members', parseRoster, controller.signal).then((next) => {
      if (next) setLoad(next);
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (selected === null) trigger.current?.focus();
  }, [selected]);

  const members = load.kind === 'ok' ? load.data : [];
  const ownGrants = members.filter((member) => member.isSelf
    && member.role === currentRole && member.status === 'active');
  const canEnd = (member: Member): boolean => {
    if (!['active', 'suspended'].includes(member.status) || ownGrants.length === 0) return false;
    if (currentRole === 'owner') return true;
    if (currentRole === 'hq_admin') return member.role !== 'owner';
    return currentRole === 'store_manager' && member.role === 'staff'
      && member.storeId !== null && ownGrants.some((grant) => grant.storeId === member.storeId);
  };
  const roleOptions = (member: Member): string[] => {
    if (member.status !== 'active' || ownGrants.length === 0
      || !['owner', 'hq_admin'].includes(currentRole ?? '')) return [];
    if (['owner', 'hq_admin'].includes(member.role)) {
      return currentRole === 'owner' ? [member.role === 'owner' ? 'hq_admin' : 'owner'] : [];
    }
    if (!member.storeId || !['store_manager', 'staff', 'auditor'].includes(member.role)) return [];
    return ['store_manager', 'staff', 'auditor'].filter((role) => role !== member.role);
  };

  function dismiss() {
    if (inFlight.current) return;
    setSelected(null);
    setNewRole('');
    setReason('');
    write.reset();
  }

  function reload() {
    if (inFlight.current) return;
    dismiss();
    setLoad({ kind: 'loading' });
    void refresh().then(() => heading.current?.focus());
  }

  async function endMembership() {
    if (!selected || !reason.trim() || reason.trim().length > 500
      || inFlight.current || write.phase.kind === 'blocked') return;
    inFlight.current = true;
    const target = selected;
    try {
      const result = await write.send({
        url: `/api/members/${encodeURIComponent(target.id)}/end`,
        action: target.id,
        body: { reason: reason.trim() },
      });
      if (result.outcome.kind === 'conflict') {
        write.block('마지막 점주 또는 관리자는 내보낼 수 없습니다. 남아 있는 관리자를 확인해 주세요.');
        return;
      }
      if (result.outcome.kind === 'failed') {
        write.block('종료 결과를 확인하지 못했습니다. 명부를 다시 불러와 현재 소속을 확인해 주세요.');
        return;
      }
      if (result.outcome.kind !== 'applied') return;
      if (!endedMember(result.payload, target.id)) {
        write.block('종료 결과를 확인하지 못했습니다. 명부를 다시 불러와 현재 소속을 확인해 주세요.');
        return;
      }
      trigger.current = null;
      setSelected(null);
      setReason('');
      write.finish(`${memberDisplayName(target)}님의 소속 종료가 확인되었습니다.`);
      setLoad({ kind: 'loading' });
      await refresh();
      heading.current?.focus();
    } finally {
      inFlight.current = false;
    }
  }

  async function changeRole() {
    if (!selected || !roleOptions(selected).includes(newRole) || !reason.trim()
      || reason.trim().length > 500 || inFlight.current || write.phase.kind === 'blocked') return;
    inFlight.current = true;
    const target = selected;
    const role = newRole;
    try {
      const result = await write.send({
        url: `/api/members/${encodeURIComponent(target.id)}/role`,
        action: target.id,
        body: { expectedRole: target.role, role, reason: reason.trim() },
      });
      if (result.outcome.kind === 'conflict') {
        write.block(roleConflictCopy(result.payload));
        return;
      }
      if (result.outcome.kind === 'failed'
        || (result.outcome.kind === 'applied' && !roleChangedMember(result.payload, target, role))) {
        write.block('역할 변경 결과를 확인하지 못했습니다. 명부를 다시 불러와 현재 역할을 확인해 주세요.');
        return;
      }
      if (result.outcome.kind !== 'applied') return;
      trigger.current = null;
      setSelected(null);
      setNewRole('');
      setReason('');
      write.finish(`${memberDisplayName(target)}님의 역할 변경이 확인되었습니다. ${roleChoiceLabel(target.role)} → ${roleChoiceLabel(role)}.`
        + (target.isSelf ? ' 내 계정의 접근 권한이 바뀌었습니다. 명부를 다시 조회해 현재 접근 가능 여부를 확인합니다.' : ''));
      setLoad({ kind: 'loading' });
      await refresh();
      heading.current?.focus();
    } finally {
      inFlight.current = false;
    }
  }

  return (
    <section className="staff-card" aria-labelledby="member-roster-heading">
      <h2 ref={heading} tabIndex={-1} className="staff-card-title" id="member-roster-heading">
        구성원 명부
      </h2>
      {write.notice ? (
        <>
          <p className="shell-warn" role={write.phase.kind === 'blocked' ? 'alert' : 'status'}>{write.notice}</p>
          {write.phase.kind === 'blocked' ? (
            <button type="button" className="button secondary" onClick={reload}>명부 다시 불러오기</button>
          ) : null}
        </>
      ) : null}
      {load.kind !== 'ok' ? (
        <SurfaceState load={load} busyLabel="구성원을 불러오는 중입니다." onRetry={reload} />
      ) : load.data.length === 0 ? (
        <p className="shell-warn">
          구성원이 한 명도 조회되지 않았습니다 — 본인은 반드시 있어야 하므로 이는 정상이
          아닙니다. 문의하기로 알려 주세요.
        </p>
      ) : (
        <>
          <p className="reg-hint" role="status">합류한 구성원 {load.data.length}명.</p>
          <DataTable
            caption="합류한 구성원"
            columns={[
              { key: 'who', header: '구성원' },
              { key: 'role', header: '역할', width: '140px' },
              { key: 'scope', header: '범위', width: '160px' },
              { key: 'joined', header: '합류', width: '148px' },
              ...(members.some((member) => member.status !== 'active')
                ? [{ key: 'status', header: '상태', align: 'right' as const, width: '124px' }] : []),
              ...(members.some((member) => canEnd(member) || roleOptions(member).length > 0)
                ? [{ key: 'action', header: '관리', width: '230px' }] : []),
            ]}
            rows={members.map((member) => ({
              id: member.id,
              locked: member.status !== 'active',
              cells: {
                who: <b>{memberDisplayName(member)}{member.isSelf && member.name ? ' (나)' : ''}</b>,
                role: memberRoleLabel(member.role),
                scope: (
                  <>
                    {terminationScope(member)}
                    {member.status === 'active' && member.otherActiveStoreCount > 0 ? (
                      <small className="tbl-sub" data-testid="other-store-notice">
                        {member.otherActiveStoreNames.length > 0
                          ? `${member.otherActiveStoreNames.join(', ')}에도 소속돼 있습니다.`
                          : '다른 매장에도 소속돼 있습니다.'}
                        {' '}이전 소속은 자동으로 끝나지 않습니다. 옮긴 것이라면 이전 소속을 종료해 주세요.
                      </small>
                    ) : null}
                  </>
                ),
                joined: joinedLabel(member.joinedAt),
                status: member.status === 'active' ? null : (
                  <span className="state-badge state-badge--wait">
                    {member.status === 'inactive' ? '소속 종료'
                      : member.status === 'suspended' ? '이용 중지' : '상태 확인 필요'}
                  </span>
                ),
                action: canEnd(member) || roleOptions(member).length > 0 ? (
                  <div className="decision-actions">
                    {roleOptions(member).length > 0 ? (
                      <button type="button" className="button secondary"
                        aria-label={`${memberDisplayName(member)} 역할 변경`}
                        disabled={write.sending || selected !== null}
                        onClick={(event) => {
                          trigger.current = event.currentTarget;
                          setAction('role');
                          setSelected(member);
                          setNewRole('');
                          setReason('');
                          write.reset();
                        }}>역할 변경</button>
                    ) : null}
                    {canEnd(member) ? (
                  <button
                    type="button"
                    className="button secondary"
                    aria-label={`${memberDisplayName(member)} 소속 종료`}
                    disabled={write.sending || selected !== null}
                    onClick={(event) => {
                      trigger.current = event.currentTarget;
                      setAction('end');
                      setSelected(member);
                      setReason('');
                      write.reset();
                    }}
                  >소속 종료</button>
                    ) : null}
                  </div>
                ) : null,
              },
            }))}
          />
          {needsNameExplanation(members) ? <p className="reg-hint">{NO_NAME_REASON}</p> : null}
        </>
      )}
      {selected && action === 'end' ? (
        <AlertDialogSection className="support-form" label="소속 종료 확인" onDismiss={dismiss}>
          <h3 className="section-title">이 구성원의 소속을 종료할까요?</h3>
          <p><strong>{memberDisplayName(selected)}</strong> · {memberRoleLabel(selected.role)} · {terminationScope(selected)}</p>
          <p className="reg-hint">
            {selected.role === 'owner' || selected.role === 'hq_admin'
              ? '전 매장에 적용되는 이 관리자 소속의 접근 권한이 사라집니다. 다른 역할의 소속과 기존 기록은 유지됩니다.'
              : '선택한 소속의 접근 권한이 사라집니다. 다른 매장 소속과 기존 기록은 유지됩니다.'}
          </p>
          <form onSubmit={(event) => { event.preventDefault(); void endMembership(); }}>
            <div className="field">
              <label htmlFor="membership-end-reason">종료 이유</label>
              <textarea
                id="membership-end-reason"
                value={reason}
                onChange={(event) => setReason(event.target.value)}
                maxLength={500}
                rows={3}
                required
                disabled={write.sending || write.phase.kind === 'blocked'}
              />
            </div>
            <div className="decision-actions">
              <button type="submit" className="button primary"
                disabled={write.sending || write.phase.kind === 'blocked' || !reason.trim()}>
                {write.sending ? '종료 중…' : '소속 종료하기'}
              </button>
              <button type="button" className="button secondary" onClick={dismiss} disabled={write.sending}>
                취소
              </button>
            </div>
          </form>
        </AlertDialogSection>
      ) : null}
      {selected && action === 'role' ? (
        <AlertDialogSection className="support-form" label="역할 변경 확인" onDismiss={dismiss}>
          <h3 className="section-title">이 구성원의 역할을 변경할까요?</h3>
          <p><strong>{memberDisplayName(selected)}</strong> · {terminationScope(selected)}</p>
          <p aria-live="polite">{roleChoiceLabel(selected.role)} → {newRole ? roleChoiceLabel(newRole) : '새 역할을 선택해 주세요'}</p>
          <p className="reg-hint">
            {selected.role === 'owner' || selected.role === 'hq_admin'
              ? '전 매장에 적용되는 이 관리자 소속의 역할이 바뀝니다. 같은 역할의 소속이 여러 개면 함께 변경됩니다.'
              : '선택한 소속의 역할만 변경합니다. 매장 범위는 바뀌지 않습니다.'}
            {selected.isSelf ? ' 내 계정의 역할을 변경하면 현재 로그인으로 명부에 접근하지 못할 수 있습니다.' : ''}
          </p>
          <form onSubmit={(event) => { event.preventDefault(); void changeRole(); }}>
            <div className="field">
              <label htmlFor="membership-new-role">새 역할</label>
              <select id="membership-new-role" value={newRole} required
                disabled={write.sending || write.phase.kind === 'blocked'}
                onChange={(event) => setNewRole(event.target.value)}>
                <option value="">역할 선택</option>
                {roleOptions(selected).map((role) => <option key={role} value={role}>{roleChoiceLabel(role)}</option>)}
              </select>
            </div>
            <div className="field">
              <label htmlFor="membership-role-reason">변경 이유</label>
              <textarea id="membership-role-reason" value={reason}
                onChange={(event) => setReason(event.target.value)} maxLength={500} rows={3} required
                disabled={write.sending || write.phase.kind === 'blocked'} />
            </div>
            <div className="decision-actions">
              <button type="submit" className="button primary"
                disabled={write.sending || write.phase.kind === 'blocked' || !newRole || !reason.trim()}>
                {write.sending ? '변경 중…' : '역할 변경하기'}
              </button>
              <button type="button" className="button secondary" onClick={dismiss} disabled={write.sending}>취소</button>
            </div>
          </form>
        </AlertDialogSection>
      ) : null}
    </section>
  );
}
