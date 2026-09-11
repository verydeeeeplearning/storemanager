import type { Metadata } from 'next';
import { BOUNDARY } from '@/lib/hint-glyph';
import Link from 'next/link';
import { AppShell } from '@/components/AppShell';
import { DeepSurfaceLinks } from '@/components/DeepSurfaceLinks';
import { GraceBanner } from '@/components/GraceBanner';
import { OpsAreaStats } from '@/components/OpsAreaStats';
import { ATTENTION_LABEL, label } from '@/lib/case-labels';
import { loadTodayBriefing } from '@/lib/manager-server';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { AREA_METRIC_SOURCE } from '@/lib/ops-area-loaders';
import { groupByArea, OPS_AREAS, type OpsArea } from '@/lib/ops-areas';
import type { OpsAreaMetrics } from '@/lib/ops-hub-metrics';
import type { OpsLoad, ScheduleBoardView } from '@/lib/ops-deep';
import { OpsWeekStrip } from '@/components/OpsWeekStrip';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';
import { getVerifiedIdentity } from '@/lib/auth';

/**
 * 운영 — F02 체크리스트 · F03 근무표 · F04 근태 (PLAN_49 M4 · `42` §1.1 탭2 · 데모 `W-OPS`).
 *
 * 🔒 **승인 경계를 매 영역에 적는다** (`_설계브리프` §6-3). 근무표 확정·결근 확정 같은
 *    일이 "자동 실행됨"으로 보이면 점주는 자기가 결정한 적 없는 일을 자기가 한 것으로
 *    믿는다.
 *
 * 🔒 **지표를 지어내지 않는다.** 아래 `OpsAreaStats` 의 숫자는 전부 **심화 화면과 같은
 *    상류**에서 온다(`/v1/operations/daily-status`·`/v1/schedules`·`/v1/attendance/exceptions`).
 *    허브에서 다시 세는 것은 나눗셈 하나(이행률)뿐이다.
 *
 * 🔴 **세 영역을 한 덩어리로 묶지 않는다** (PLAN_56 Phase 7). 근태 상류가 403 일 때
 *    체크리스트 이행률까지 사라지면, 그 빈 화면은 **오류가 아니라 정상처럼 보인다.**
 *    `Promise.all` 이 아니라 `Promise.allSettled` 로 받고 영역마다 자기 상태를 그린다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '운영' };

export default async function OpsPage() {
  const [shellIdentity, status, identity] = await Promise.all([
    loadShellIdentity(), loadOnboardingStatus(), getVerifiedIdentity(),
  ]);
  // 🔒 셸이 긴급 배너를 그리려고 읽는 것과 **같은 호출**이다 (리뷰 A-20).
  const briefing = await loadTodayBriefing();
  const groups = groupByArea(briefing);
  const { metrics, schedule, store } = await areaMetrics();

  return (
    <AppShell
      active="ops"
      title="운영"
      /*
        🔴 **허브만 매장을 안 적었다** (리뷰 A-02). 하위 4화면은 전부
           `광안점 · 2026-08-26` 형식으로 부제에 매장을 쓰는데 여기만 빠져서, 같은
           화면이 매장 범위 숫자(선택 매장)와 전사 케이스 목록(다른 매장 이름들)을
           **나란히** 보여 주면서 어느 쪽이 어느 매장인지 말하지 않았다.
        🔒 형식을 새로 만들지 않는다 — `FeatureScreenShell` 이 쓰는 것과 같은 모양이다.
      */
      subtitle={store ? `${store.name} · 체크리스트 · 근무표 · 근태` : '체크리스트 · 근무표 · 근태'}
      identity={shellIdentity}
      banner={<GraceBanner status={status} />}
    >
      {/*
        🔴 **한 화면에 두 범위가 섞여 있었다** (리뷰 A-02). 위 지표는 **선택 매장** 것이고
           아래 확인 요청 목록은 **전 매장**을 담는다 — 그래서 광안점을 보고 있는데 목록에는
           해운대점·수성점이 이름과 함께 떴다. 두 숫자가 서로를 반박하는 것처럼 읽혔다.
        🔒 범위를 말하는 것으로 충분하다 — 목록을 매장으로 좁히면 본사 점주가 다른 매장의
           확인 요청을 **영영 못 보게** 된다. 우리가 고칠 것은 자료가 아니라 침묵이다.
      */}
      {store ? (
        <p className="ops-scope">
          아래 지표는 <b>{store.name}</b> 기준입니다. 확인 요청 목록은 전 매장을 포함합니다.
        </p>
      ) : null}
      {/*
        🔒 `data-ops-area` 는 **정체성**이고 `className` 은 **모양**이다. 한때 클래스 하나가
           둘 다 답했는데, `DeepSurfaceLinks`(이 그리드 **밖**)가 같은 모양을 원해
           `.ops-area` 를 빌려 쓰면서 *"운영 영역 카드"* 를 세던 spec 둘이 3 대신 4를 봤다
           ([[one-field-two-questions]] · 실측 2026-08-30 `e2e:demo`).
        ⚠️ 스타일이 필요한 곳은 앞으로도 클래스를 빌린다 — 그러니 **세는 쪽은 이 속성을**
           봐야 한다. 클래스로 되돌리면 다음에 카드를 하나 더 얹는 순간 같은 일이 난다.
      */}
      {identity && ['owner', 'hq_admin'].includes(identity.role) && (
        <p><Link className="button secondary" href="/ops/standards">본사 점검 기준 작성</Link></p>
      )}
      <div className="ops-areas">
        {groups.map(({ area, items }) => (
          <section
            key={area.id}
            className="ops-area"
            data-ops-area={area.id}
            aria-labelledby={`ops-${area.id}`}
          >
            <header>
              <h2 id={`ops-${area.id}`}>{area.label}</h2>
              {/*
                🔴 여기엔 `{area.id}` 가 배지로 걸려 있었다 — 화면에 **`F02`** 가 그대로
                   떴다. 내부 feature id 는 `key`·`aria-labelledby` 로 쓰라고 있는 것이지
                   사용자에게 보일 값이 아니다. 대신 이 영역에 지금 몇 건이 있는지를
                   말한다(브리핑이 준 수 그대로 — 지어내지 않는다).
              */}
              {items.length > 0 && (
                <span className="state-badge state-badge--sys">{items.length}건</span>
              )}
            </header>

            {/* 🔒 승인 경계 — 이 영역에서 사람 승인 없이 일어나지 않는 일. */}
            <p className="ops-boundary">{BOUNDARY} {area.approvalBoundary}</p>

            {/* 🔴 P5 — 허브가 영역마다 "N건" 하나만 말하던 자리다 (PLAN_56 Phase 7). */}
            <OpsAreaStats metrics={metrics[area.id]} />

            {/* 🔴 P5 — 근무표는 **이번 주가 어떻게 생겼는지**가 답이다 (7.8).
                숫자 넷만으로는 어느 날이 비었는지 알 수 없어 결국 심화 화면을
                열어야 했다. 7칸이면 카드에서 끝난다. */}
            {area.id === 'F03' && schedule !== null && <OpsWeekStrip load={schedule} />}

            {/*
              🔴 **카드가 74px 안에서 자기 자신과 모순됐다** (리뷰 A-03). 근태 카드가
                 `확인 필요 2건`·`급여 영향 2건` 바로 아래 `지금 확인할 일이 없습니다.`
                 라고 적었다. 둘 다 참이다 — 위는 **이 매장의 지표**고 아래는 **올라온
                 확인 요청**이라 세는 대상이 다르다. 화면이 그것을 말하지 않아 반대되는
                 두 진술로 읽혔을 뿐이다.
              🔒 그래서 목록에 이름을 준다. 무엇의 목록인지 적으면 "없다" 가 무엇이
                 없다는 말인지 정해진다.
            */}
            <p className="ops-list-label">올라온 확인 요청</p>
            {briefing === null ? (
              <p className="reg-hint">운영 자료를 불러오지 못했습니다.</p>
            ) : items.length === 0 ? (
              <p className="reg-hint">아직 올라온 확인 요청이 없습니다.</p>
            ) : (
              <ul>
                {items.map((item) => (
                  <li key={item.id}>
                    <Link href={`/cases/${item.case_id}`}>{item.title}</Link>
                    {/*
                      🔴 **`user_attention` 을 그대로 그리고 있었다** (실측 2026-08-25 — 시연
                         캡처에 `해운대점 · decision` 이 떠 있었다). 같은 값을 브리핑 표는
                         `label(ATTENTION_LABEL, …)` 로 옮겨 `확인 필요` 라 적는다 —
                         한 값이 두 화면에서 **다른 말**을 하고 있었다.

                      🔒 매핑에 없는 값은 `label()` 이 원문을 그대로 낸다. 새 enum 이
                         조용히 숨지 않는다는 뜻이고, 그때는 여기가 아니라 표를 고친다.
                    */}
                    <span className="reg-hint">
                      {item.store?.name ?? '매장 미지정'} · {label(ATTENTION_LABEL, item.user_attention)}
                    </span>
                  </li>
                ))}
              </ul>
            )}

            {/* 🔴 종전에는 세 카드가 전부 *"심화 화면 열기"* 였다 (PLAN_55 Phase D).
                은어일 뿐 아니라 **세 링크가 같은 이름**이라 어디로 가는지 구별되지
                않았고, 스크린리더에서는 링크 목록이 같은 문구 셋이 됐다. */}
            <Link className="ops-more" href={area.href}>
              {area.hrefLabel}
            </Link>
            {/* 🔴 C5 Phase 6 — **행동** 화면으로 들어가는 문. 조회 링크 하나만 있던 동안
                업무 지시 화면은 주소를 직접 쳐야만 도달할 수 있었다. */}
            {area.actions?.map((action) => (
              <Link className="ops-more" href={action.href} key={action.href}>
                {action.label}
              </Link>
            ))}
          </section>
        ))}
      </div>
      {/* 🔴 A8 — 백엔드·BFF·화면이 다 있는데 **링크가 없어** 도달 불가였던 심화
          화면들. 배치 규칙은 `deep-surfaces.ts` 가 소유한다(BFF 네임스페이스). */}
      <DeepSurfaceLinks hub="ops" />
    </AppShell>
  );
}

/**
 * 영역별 지표를 **따로** 불러온다.
 *
 * 🔴 `Promise.all` 은 하나가 던지면 셋 다 잃는다. 여기서는 한 영역의 상류 실패가
 *    나머지를 죽이면 안 되므로 `allSettled` 로 받고, 던진 자리는 **일시 장애**로 적는다.
 *
 * 🔒 **매장이 없으면 부르지 않는다.** 셋 다 `store_id` 를 요구하므로, 없는 채로 부르면
 *    422 를 받아 화면이 *"불러오지 못했습니다"* 라고 말한다 — 사실은 아직 매장이 없다.
 *
 * 🔴 **영역 id 를 손으로 나열하지 않는다** (PLAN_56 Phase 7 항목 7.9). 예전에는
 *    `F02`·`F03`·`F04` 를 부르는 자리와 담는 자리에 **두 번씩** 적었다. 영역을 하나
 *    더하면 두 곳을 함께 고쳐야 하고, 한 곳만 고치면 새 카드가 **조용히 빈다** —
 *    오류가 아니라 침묵이다. 이제 `OPS_AREAS` 를 순회하고 결합표가 짝을 안다.
 */
async function areaMetrics(): Promise<{
  metrics: Record<OpsArea['id'], OpsAreaMetrics>;
  schedule: OpsLoad<ScheduleBoardView> | null;
  /** 🔒 지표를 부른 **그 매장**이다. 화면이 따로 다시 읽으면 두 값이 갈릴 수 있다. */
  store: { id: string; name: string } | null;
}> {
  const { selected: store } = await loadStoreContext();
  const ids = OPS_AREAS.map((area) => area.id);
  if (!store) {
    const none: OpsAreaMetrics = { kind: 'unavailable', reason: 'stale' };
    return {
      metrics: Object.fromEntries(ids.map((id) => [id, none])) as Record<
        OpsArea['id'],
        OpsAreaMetrics
      >,
      schedule: null,
      store: null,
    };
  }

  const settledAll = await Promise.allSettled(
    ids.map((id) => AREA_METRIC_SOURCE[id].load(store.id)),
  );
  const metrics = Object.fromEntries(
    ids.map((id, index) => [id, settled(settledAll[index], AREA_METRIC_SOURCE[id].toMetrics)]),
  ) as Record<OpsArea['id'], OpsAreaMetrics>;

  // 🔒 근무표만 원본을 한 번 더 쓴다 — 7칸 요약은 지표가 아니라 **모양**이라
  //    `OpsAreaMetrics` 에 욱여넣으면 나머지 두 영역이 쓰지 않는 칸이 생긴다.
  //    ⚠️ 다시 부르지 않는다. 같은 응답을 두 번 읽으면 두 숫자가 갈릴 수 있다.
  const scheduleIndex = ids.indexOf('F03');
  const scheduleResult = settledAll[scheduleIndex];
  return {
    metrics,
    schedule:
      scheduleResult?.status === 'fulfilled'
        ? (scheduleResult.value as OpsLoad<ScheduleBoardView>)
        : null,
    store: { id: store.id, name: store.name },
  };
}

function settled<T>(
  result: PromiseSettledResult<T>,
  toMetrics: (value: T) => OpsAreaMetrics,
): OpsAreaMetrics {
  // 🔒 던진 것은 **일시 장애**다 — 게이트나 인가 거부로 위장하면 안내가 틀린다.
  return result.status === 'fulfilled'
    ? toMetrics(result.value)
    : { kind: 'unavailable', reason: 'transient' };
}
