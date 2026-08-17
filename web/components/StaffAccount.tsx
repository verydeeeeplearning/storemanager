'use client';

import { useEffect, useState } from 'react';

import { parseStoreOptions, type StoreOption } from '@/lib/staff-store';

/**
 * 내 계정 · 소속 — 직원 `F3c` 와 점주 `E5f` 가 **같은 본문**을 쓴다
 * (`SPEC_화면_배선` §7.3·§7.10).
 *
 * 🔒 **이 화면은 "내 소속" 이지 "구성원 명부" 가 아니다.** 백엔드 `list_memberships` 는
 *    `role = 호출자의 현재 역할` 로 걸러 자기 것만 준다. 그래서 여기에 동료를 그릴 수 없고,
 *    같은 이유로 **역할 전환도 만들 수 없다**(`SPEC` §3 E그룹 `E5f`).
 *
 * 🔒 **활성 멤버십이 없으면 403 이다** — 빈 목록이 아니다. 둘을 같게 그리면 배정을 못 받은
 *    직원이 "아직 안 불러왔나" 하고 기다린다.
 *
 * 🔒 **두 역할이 같은 코드를 쓴다.** 점주용을 따로 쓰면 파싱·403 판정이 두 벌이 되고,
 *    그중 하나는 반드시 403 을 빈 목록으로 접는다 — 같은 값을 만드는 경로가 둘이면
 *    테스트는 대개 한쪽만 탄다([[upsert-tests-half-the-code]]). 다른 것은 **문구뿐**이라
 *    문구만 주입받는다.
 */

type Membership = { readonly storeId: string | null; readonly role: string; readonly joinedAt: string | null };

type Load =
  | { kind: 'loading' }
  | { kind: 'failed' }
  | { kind: 'unassigned' }
  | { kind: 'ok'; memberships: Membership[]; stores: StoreOption[] };

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function parseMemberships(payload: unknown): Membership[] | null {
  const envelope = record(payload);
  if (!envelope || !Array.isArray(envelope.items)) return null;
  const items: Membership[] = [];
  for (const raw of envelope.items) {
    const item = record(raw);
    if (!item || typeof item.role !== 'string') continue;
    items.push({
      storeId: typeof item.store_id === 'string' ? item.store_id : null,
      role: item.role,
      joinedAt: typeof item.created_at === 'string' ? item.created_at : null,
    });
  }
  return items;
}

function joinedLabel(value: string | null): string {
  if (!value) return '';
  const parsed = Date.parse(value);
  if (Number.isNaN(parsed)) return '';
  return new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul', year: 'numeric', month: 'long', day: 'numeric',
  }).format(new Date(parsed));
}

export function StaffAccount({
  role,
  switchNotice = '다른 역할로 바꾸려면 점주에게 문의해 주세요.',
}: {
  role: string;
  /** 역할 전환이 왜 없는지 — 직원과 점주가 물어볼 상대가 다르다. */
  switchNotice?: string;
}) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });

  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    (async () => {
      try {
        const [membershipResponse, storeResponse] = await Promise.all([
          fetch('/api/memberships', { cache: 'no-store', signal }),
          fetch('/api/stores', { cache: 'no-store', signal }),
        ]);
        if (signal.aborted) return;
        if (membershipResponse.status === 403) {
          setLoad({ kind: 'unassigned' });
          return;
        }
        if (!membershipResponse.ok) {
          setLoad({ kind: 'failed' });
          return;
        }
        const memberships = parseMemberships(await membershipResponse.json().catch(() => null));
        if (signal.aborted) return;
        if (!memberships) {
          setLoad({ kind: 'failed' });
          return;
        }
        if (memberships.length === 0) {
          setLoad({ kind: 'unassigned' });
          return;
        }
        const stores = storeResponse.ok
          ? parseStoreOptions(await storeResponse.json().catch(() => null))
          : [];
        if (signal.aborted) return;
        setLoad({ kind: 'ok', memberships, stores });
      } catch {
        if (!signal.aborted) setLoad({ kind: 'failed' });
      }
    })();
    return () => controller.abort();
  }, []);

  return (
    <>
      <section className="staff-card">
        <h2 className="staff-card-title">내 계정</h2>
        <dl className="staff-account-facts">
          <div><dt>역할</dt><dd>{role}</dd></div>
        </dl>
        {/* 🔒 **이름을 지어내지 않는다.** 지금 신원에는 이름 클레임이 없다(`VerifiedIdentity`
            는 `actorId`·`tenantId`·`role` 뿐이고 셸이 쓰는 `name` 은 id 첫 글자다).
            "이름: 5" 를 보여 주느니 없다고 말한다 — `shell-identity` 가 세운 규칙이다. */}
        <p className="reg-hint">이름·연락처는 아직 서버가 주지 않습니다.</p>
      </section>

      <section className="staff-card">
        <h2 className="staff-card-title">소속 매장</h2>
        {load.kind === 'loading' ? (
          <p className="reg-hint" role="status">소속을 확인하는 중입니다.</p>
        ) : load.kind === 'failed' ? (
          <p className="shell-warn">소속을 불러오지 못했습니다. 배정이 없는 것이 아니라 확인하지 못한 것입니다.</p>
        ) : load.kind === 'unassigned' ? (
          <p className="reg-hint">아직 매장에 배정되지 않았습니다. 점주가 초대하면 여기에 표시됩니다.</p>
        ) : (
          <ul className="gate-list">
            {load.memberships.map((membership) => {
              const store = load.stores.find((item) => item.id === membership.storeId);
              const joined = joinedLabel(membership.joinedAt);
              return (
                <li className="gate-row" data-unlocked key={`${membership.storeId}-${membership.role}`}>
                  <div>
                    <h3>{store?.name ?? '매장 이름을 불러오지 못했습니다'}</h3>
                    {/* 🔒 여기에 역할을 다시 쓰지 않는다. 이 목록은 **현재 역할의** 멤버십만
                        이라 행마다 같은 값이 반복되고, 게다가 백엔드 원문(`staff`)이라
                        위 카드의 한국어 표기(`직원`)와 어긋나 보인다. */}
                    <span className="reg-hint">{joined ? `${joined} 합류` : '합류일을 알 수 없습니다'}</span>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
        <p className="reg-hint">
          {/* 🔒 없는 능력을 암시하지 않는다. 역할 전환은 서버가 다른 역할을 돌려주지 못해 만들 수 없다. */}
          여기 보이는 것은 <b>{role}</b> 역할로 소속된 매장입니다. {switchNotice}
        </p>
      </section>
    </>
  );
}
