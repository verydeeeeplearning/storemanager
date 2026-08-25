'use client';

import { useCallback, useEffect, useState } from 'react';

import { DataTable } from '@/components/ui/primitives';

import {
  joinedLabel,
  memberDisplayName,
  memberRoleLabel,
  memberScopeLabel,
  needsNameExplanation,
  NO_NAME_REASON,
  parseRoster,
  type RosterLoad,
} from '@/lib/member-roster';

/**
 * `E5b` 구성원·초대 중 **명부** 부분 (PLAN_54 C4 Phase 6).
 *
 * ## 🔴 이 자리에 오래 있던 문장
 *
 *     구성원 명부(이미 합류한 사람 목록)는 아직 조회할 수 없습니다 —
 *     서버가 돌려주는 것은 본인의 권한뿐입니다.
 *
 * 그 진단은 정확했다. 이제 `GET /v1/control/members` 가 명부를 준다.
 *
 * 🔒 **매장 선택과 무관하다.** 옆의 `MemberInvites` 는 `E0` 스위처가 고른 매장에 초대하지만,
 *    명부는 **테넌트 단위**다. 범위를 좁히는 판단(매니저는 자기 매장만)은 **서버가** 한다 —
 *    화면이 걸러 내면 "안 보이는 것" 과 "볼 수 없는 것" 이 같아지고, 그건 인가를 화면에
 *    맡기는 것이다.
 *
 * 🔒 **"내보내기" 버튼을 만들지 않는다.** 멤버십을 끝내는 production 경로가 **없다**
 *    (INSERT 둘 + `SET status='active'` 하나가 전부다 — `test_member_roster_pg` 가 등재).
 *    없는 능력에 버튼을 달면 누른 사람이 100% 실패한다
 *    ([[ui-capability-vs-backend-authority]]). 대신 화면이 그 사실을 말한다.
 */
export function MemberRoster() {
  const [load, setLoad] = useState<RosterLoad>({ kind: 'loading' });

  const refresh = useCallback(async (signal?: AbortSignal) => {
    try {
      const response = await fetch('/api/members', { cache: 'no-store', signal });
      if (signal?.aborted) return;
      // 🔒 권한 없음은 장애가 아니다 — 다시 눌러도 달라지지 않는다.
      if (response.status === 403) {
        setLoad({ kind: 'forbidden' });
        return;
      }
      if (!response.ok) {
        setLoad({ kind: 'failed' });
        return;
      }
      const members = parseRoster(await response.json().catch(() => null));
      if (signal?.aborted) return;
      setLoad(members === null ? { kind: 'failed' } : { kind: 'ok', members });
    } catch {
      if (!signal?.aborted) setLoad({ kind: 'failed' });
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    return () => controller.abort();
  }, [refresh]);

  return (
    /* 🔒 `aria-labelledby` 가 없으면 `<section>` 은 **`region` 역할을 갖지 않는다** —
        제목이 있어도 그렇다. 그러면 테스트도 스크린리더도 이 덩어리를 집을 수 없다. */
    <section className="staff-card" aria-labelledby="member-roster-heading">
      <h2 className="staff-card-title" id="member-roster-heading">
        구성원 명부
      </h2>

      {load.kind === 'loading' ? (
        <p className="reg-hint" role="status">
          구성원을 불러오는 중입니다.
        </p>
      ) : load.kind === 'forbidden' ? (
        <p className="shell-warn">구성원 명부는 점주·본사·매장 관리자만 볼 수 있습니다.</p>
      ) : load.kind === 'failed' ? (
        /* 🔒 못 불러온 것을 "아무도 없다" 로 그리지 않는다 — 명부에는 최소한 본인이 있다. */
        <p className="shell-warn">
          구성원을 불러오지 못했습니다. 아무도 없는 것이 아니라 확인하지 못한 것입니다.
        </p>
      ) : load.members.length === 0 ? (
        <p className="shell-warn">
          구성원이 한 명도 조회되지 않았습니다 — 본인은 반드시 있어야 하므로 이는 정상이
          아닙니다. 문의하기로 알려 주세요.
        </p>
      ) : (
        <>
          <p className="reg-hint" role="status">
            합류한 구성원 {load.members.length}명.
          </p>
          {/*
            🔴 **다섯 값이 한 줄에 이어 붙어 있었다** (PLAN_55 Phase C8). 구성원이 12명이면
               그 문장이 12줄이고, *"매니저가 몇 명인가"* 를 세려면 눈으로 읽어 내려가야
               했다. 정본 `W-MEMBERS` 는 표다.

            🔒 **선택 체크박스도 일괄 역할 변경도 만들지 않는다.** `/members` 는 GET
               하나뿐이고 멤버십을 바꾸는 production 경로가 없다 — 없는 능력에 버튼을 달면
               누른 사람이 100% 실패한다. 백엔드에 쓰기 문이 생기면
               `MemberRoster.test.tsx` 가 빨개지고, 그때 연다.
          */}
          <DataTable
            caption="합류한 구성원"
            columns={[
              { key: 'who', header: '구성원' },
              { key: 'role', header: '역할', width: '140px' },
              { key: 'scope', header: '범위', width: '160px' },
              { key: 'joined', header: '합류', width: '148px' },
              // 🔒 `active` 를 매 줄에 적지 않는다 — 전부 같은 값이면 소음이고, 다른 값이
              //    하나라도 있을 때만 정보다. 그때만 열을 만든다.
              ...(load.members.some((member) => member.status !== 'active')
                ? [{ key: 'status', header: '상태', align: 'right' as const, width: '124px' }]
                : []),
            ]}
            rows={load.members.map((member) => ({
              id: member.id,
              locked: member.status !== 'active',
              cells: {
                who: (
                  <b>
                    {memberDisplayName(member)}
                    {member.isSelf && member.name ? ' (나)' : ''}
                  </b>
                ),
                role: memberRoleLabel(member.role),
                scope: memberScopeLabel(member),
                joined: joinedLabel(member.joinedAt),
                status:
                  member.status === 'active' ? null : (
                    <span className="state-badge state-badge--wait">{member.status}</span>
                  ),
              },
            }))}
          />

          {needsNameExplanation(load.members) ? (
            <p className="reg-hint">{NO_NAME_REASON}</p>
          ) : null}

          {/* 🔒 있는 것과 없는 것을 각각 말한다. 이 문장이 없으면 점주는 명부를 보고
              "여기서 내보낼 수 있겠지" 하고 버튼을 찾다가 못 찾는다. */}
          <p className="reg-hint">
            구성원을 내보내는 기능은 아직 없습니다. 대기 중인 초대는 위에서 취소할 수 있지만,
            이미 합류한 사람은 취소로 나가지 않습니다.
          </p>
        </>
      )}
    </section>
  );
}
