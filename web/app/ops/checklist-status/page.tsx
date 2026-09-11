import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { ChecklistJudgmentBoard } from '@/components/ChecklistJudgmentBoard';
import { InspectionSessionCreate } from '@/components/InspectionSessionCreate';
import { InspectionSessionList } from '@/components/InspectionSessionList';
import { DeepSurfaceState } from '@/components/DeepSurfaceState';
import { GraceBanner } from '@/components/GraceBanner';
import { NoStoreYet } from '@/components/NoStoreYet';
import { loadAssigneeNames, loadChecklistBoard, seoulToday } from '@/lib/ops-deep-server';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

/**
 * 체크리스트 예외 · 판정 현황 — F02 (PLAN_49 M4 · 데모 `W-CHK`).
 *
 * 🔒 영업일은 **서울 기준**으로 잡는다. UTC 로 자르면 한국 자정~09시 사이에 어제 날짜를
 *    조회하게 되고, 화면은 "오늘 제출된 체크가 없다"고 말한다 — 조용히 틀린다.
 */

/**
 * 판정할 수 있는 역할 — 백엔드 `MANUAL_CHECK_JUDGE_ROLES` 와 같은 집합이다.
 *
 * ⚠️ 두 곳에 적혀 있다는 것 자체가 위험이므로 `web/lib/no-jargon` 이 아니라
 *    `test/harness/test_bff_backend_path_parity.py` 옆에 센서를 둔다 — 아래 배열이
 *    백엔드 상수와 갈리면 화면이 못 누르는 버튼을 그리거나(넓을 때) 점주에게서
 *    기능을 숨긴다(좁을 때).
 */
const CAN_JUDGE = new Set(['owner', 'hq_admin', 'store_manager']);

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '체크리스트 현황' };

export default async function ChecklistStatusPage() {
  // 🔒 **선택된 매장**이다. `stores[0]` 를 쓰면 다점포 점주가 2호점을 영원히 못 본다(`E0`).
  const [identity, verifiedIdentity, { status, selected: store }] = await Promise.all([
    loadShellIdentity(),
    getVerifiedIdentity(),
    loadStoreContext(),
  ]);
  const businessDate = seoulToday();
  /*
    🔒 **둘을 나란히 부른다.** 이름표를 순서대로 부르면 이 화면의 첫 바이트가 그만큼
       늦어지는데, 둘은 서로를 필요로 하지 않는다.
    ⚠️ 이름표가 실패해도 보드는 그린다 — `loadAssigneeNames` 가 빈 표를 돌려주고,
       화면은 그때 `확인 필요` 라고 쓴다. 이름 하나 때문에 현황 전체를 잃지 않는다.
  */
  const [board, assigneeNames] = store
    ? await Promise.all([
        loadChecklistBoard(store.id, businessDate),
        loadAssigneeNames(store.id),
      ])
    : [null, new Map<string, string>()];

  return (
    <AppShell
      active="ops"
      title="체크리스트 현황"
      subtitle={store ? `${store.name} · ${businessDate}` : '예외 · 판정 현황'}
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      <BackLink href="/ops" label="운영" />
      {board === null ? (
        <NoStoreYet>
          매장을 먼저 등록하면 체크리스트 현황을 볼 수 있습니다.
        </NoStoreYet>
      ) : board.kind === 'ok' ? (
        <ChecklistJudgmentBoard
          assigneeNames={assigneeNames}
          board={board.data}
          /* 🔒 판정은 점주·본사·매니저만 한다(백엔드 `MANUAL_CHECK_JUDGE_ROLES`).
             화면이 그보다 넓게 그리면 눌렀을 때 403 이 나는 버튼이 된다. */
          judgeable={CAN_JUDGE.has(verifiedIdentity?.role ?? '')}
        />
      ) : (
        <DeepSurfaceState load={board} />
      )}

      {/* 🔴 C5 Phase 5 — 여기가 세션 상세로 들어가는 **유일한 문**이다. Phase 3 이 만든
          `/ops/sessions/[sessionId]` 에 링크하는 곳이 **0건**이라 주소를 직접 쳐야만
          도달할 수 있었다. 허브에서 "심화 화면 열기" 를 눌러 들어와도 거기서 끝이었다.

          🔒 위 보드와 **다른 것을 읽는다.** 보드는 `daily-status`(다른 서비스)이고 이쪽은
             점검 세션이다. 둘을 한 덩어리로 그리면 어느 쪽이 비었는지 구별할 수 없다. */}
      {store && CAN_JUDGE.has(verifiedIdentity?.role ?? '') ? <InspectionSessionCreate key={store.id} storeId={store.id} storeName={store.name} businessDate={businessDate} canAuthor={['owner','hq_admin'].includes(verifiedIdentity?.role ?? '')} /> : null}
      {store ? <InspectionSessionList storeId={store.id} /> : null}
    </AppShell>
  );
}
