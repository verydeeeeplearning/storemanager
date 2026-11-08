import type { Metadata } from 'next';
import { BLOCKED } from '@/lib/hint-glyph';
import Link from 'next/link';
import { AppShell } from '@/components/AppShell';
import { DeepSurfaceLinks } from '@/components/DeepSurfaceLinks';
import { GraceBanner } from '@/components/GraceBanner';
import { Icon } from '@/components/Icon';
import { NoStoreYet } from '@/components/NoStoreYet';
import { Stat, StatGrid } from '@/components/ui/primitives';
import { featureIcon, featureLabel, featureSummary, isUnlocked, unlockHint } from '@/lib/entitlements';
import { featureDestination } from '@/lib/feature-destinations';
import { loadEntitlements } from '@/lib/onboarding-server';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';
import { SurfaceState } from '@/components/SurfaceState';
import { ManagerMemoryPanel } from '@/components/ManagerMemoryPanel';
import { ManagerInteractionDefault } from '@/components/ManagerTaskInteraction';
import { getVerifiedIdentity } from '@/lib/auth';
import { STORE_WORKFLOWS_PATH } from '@/lib/store-workflow';

/**
 * 매장 — 기능 5+ 게이트 허브 (PLAN_49 M2 · 데모 `W-STORE` · `42` §1.1 탭3).
 *
 * 🔒 **잠긴 기능을 숨기지 않는다** (`42` §3 · 회의 49:03 합의). 자물쇠와 **해제 조건**을
 *    함께 보여준다 — 숨기면 점주는 "없는 기능"으로 이해하고 해제 조건을 볼 기회가 없다.
 *
 * 🔒 **여기서 판정하지 않는다.** 서버의 `entitlements` 를 그대로 그린다. 프론트가
 *    "결제했으니 열렸겠지"를 계산하면 실제 게이트와 화면이 어긋난다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '우리 가게' };

export default async function StorePage() {
  // 🔒 **선택된 매장**이다. `stores[0]` 를 쓰면 다점포 점주가 2호점을 영원히 못 본다(`E0`).
  const [identity, { status, selected: store }, session] = await Promise.all([
    loadShellIdentity(),
    loadStoreContext(),
    getVerifiedIdentity(),
  ]);
  const entitlements = store ? await loadEntitlements(store.id) : null;
  // 🔒 잠긴 것을 **한 번만** 센다. 요약과 카드가 각자 세면 둘이 갈릴 수 있다.
  const locked = (entitlements ?? []).filter((item) => !isUnlocked(item.state));

  const groups = [
    { label: '일상 운영', accepts: (code: string) => ['F01', 'F02', 'F03', 'F04'].includes(code) },
    { label: '재고·수익·고객', accepts: (code: string) => ['F05', 'F07', 'F08', 'F09'].includes(code) },
    { label: '지원·성장과 기타 기능', accepts: (code: string) => !['F01', 'F02', 'F03', 'F04', 'F05', 'F07', 'F08', 'F09'].includes(code) },
  ];

  return (
    <AppShell
      active="store"
      title="우리 가게"
      subtitle={store ? `${store.name} · 기능별 사용 범위` : '기능별 사용 범위'}
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      {store && <nav className="store-section-links" aria-label="우리 가게 화면 안 이동">
        <a href="#store-memory">매니저 설정</a>
        {entitlements !== null && <a href="#store-features">기능 목록</a>}
      </nav>}
      {store && entitlements !== null && (
          <section className="hub-summary" aria-label="기능 사용 범위 요약">
            <StatGrid>
              <Stat label="전체 기능" value={`${entitlements.length}개`} />
              <Stat
                label="사용 가능"
                value={`${entitlements.length - locked.length}개`}
              />
              {/* 🔒 **0건에 안내를 달지 않는다.** "자물쇠를 누르면 해제 조건이 보입니다" 를
                  잠김 0개 옆에 두면, 없는 자물쇠를 찾게 만든다. 색도 마찬가지다 —
                  0을 빨갛게 칠하면 아무 일 없는 화면이 경고처럼 보인다. */}
              <Stat
                label="잠김"
                value={`${locked.length}개`}
                detail={locked.length > 0 ? '카드에 해제 조건이 적혀 있습니다' : undefined}
                tone={locked.length > 0 ? 'urgent' : 'default'}
              />
            </StatGrid>
          </section>
      )}
      {store && <section id="store-memory" className="workspace-store-context" aria-label="매니저의 매장 설정">
        <h2>매니저와 운영하기</h2>
        <p>이 매장의 진행 방식과 매니저가 기억한 내용을 확인합니다.</p>
        <Link className="button secondary" href={STORE_WORKFLOWS_PATH}>업무 방식 만들기·수정</Link>
        <Link className="button secondary" href="/settings/policy">자동 처리 권한</Link>
        <ManagerInteractionDefault key={`default:${session?.tenantId}:${session?.actorId}:${store.id}`} storeId={store.id} />
        {session?.role === 'owner' || session?.role === 'hq_admin' ? <ManagerMemoryPanel
          key={`memory:${session.tenantId}:${session.actorId}:${store.id}`} store={{ id: store.id, name: store.name }} /> : null}
      </section>}
      {!store ? (
        <NoStoreYet>
          등록 진행에서 매장을 먼저 등록해 주세요.
        </NoStoreYet>
      ) : entitlements === null ? (
        /* 🔒 빈 배열로 떨어뜨리지 않는다 — "잠긴 기능이 없다"로 읽힌다. 그 판단은 그대로다.
           🔴 바뀐 것은 **그것을 그리는 물건**이다. 종전에는 `.pending-wiring`(= *"이 기능은
              아직 만들어지지 않았다"*) 안에 그려서 **잠깐 죽은 상류가 미구현으로 읽혔고**,
              화면에는 다시 시도할 길도 나갈 길도 없었다(리뷰 B-05).
           🔒 이 화면은 서버에서 그리므로 재시도는 **같은 주소를 다시 요청하는 것**이다 —
              `retryHref` 가 그 갈래다(`onRetry` 는 클라이언트 전용). */
        <SurfaceState
          load={{ kind: 'unavailable', reason: 'transient' }}
          busyLabel="기능 상태를 불러오는 중입니다."
          retryHref="/store"
        />
      ) : (
        <>
          {/* 🔴 목록을 읽기 전에 **전체 그림**을 준다. 열 줄을 세어야 "몇 개가 잠겼나"를
              알 수 있던 것이 이 화면의 단조로움이었다. 여기 숫자는 지어내지 않는다 —
              서버가 준 `entitlements` 를 셀 뿐이다. */}
          <h2 id="store-features">기능 목록</h2>
          {groups.map((group) => {
            const items = entitlements.filter((item) => group.accepts(item.feature));
            if (!items.length) return null;
            return <section className="hub-group" key={group.label} aria-label={group.label}>
            <h2>{group.label}</h2>
            <ul className="hub-grid">
            {items.map((item) => {
              const hint = unlockHint(item.state);
              const summary = featureSummary(item.feature);
              const unlocked = isUnlocked(item.state);
              // 🔒 **열렸을 때만 링크한다.** 잠긴 기능에 링크를 달면 눌러서 들어간 뒤
              //    다시 잠금 문구를 보게 된다 — 해제 조건은 여기서 이미 말했다.
              // 🔒 화면이 없는 기능에도 링크하지 않는다. 없는 곳으로 보내는 링크는
              //    404 가 아니라 **신뢰 손실**이다(§7.5 D-2 가 그 반대 실수였다 — 화면도
              //    링크도 없어 게이트만 열리고 갈 곳이 없었다).
              // 🔴 2026-08-26: 갈 곳을 아는 기능이 6/10 → **9/10** 이 됐다. 늘어난 셋은
              //    새로 적은 것이 아니라 `OPS_AREAS` 가 이미 소유하던 경로다.
              const destination = unlocked ? featureDestination(item.feature) : null;
              return (
                <li key={item.feature} className="hub-card" data-unlocked={unlocked}>
                  <span className="hub-card-icon">
                    <Icon name={featureIcon(item.feature)} size={20} />
                  </span>
                  <b>
                    {destination ? (
                      <Link href={destination.href}>{featureLabel(item.feature)}</Link>
                    ) : (
                      featureLabel(item.feature)
                    )}
                  </b>
                  <span className={`state-badge state-badge--${unlocked ? 'done' : 'wait'}`}>
                    {unlocked ? '사용 가능' : '잠김'}
                  </span>
                  {summary && <p className="hub-card-desc">{summary}</p>}
                  {/* 🔒 해제 조건을 **숨기지 않는다**. 자물쇠만 그리면 왜 잠겼는지 모른다. */}
                  {hint && <p className="hub-card-lock">{BLOCKED} {hint}</p>}
                </li>
              );
            })}
          </ul>
          </section>;
          })}
        </>
      )}
      {/* 🔴 A8 — 성장 계열 심화 화면(`/api/growth/*`)으로 들어가는 문. */}
      <DeepSurfaceLinks hub="store" />

    </AppShell>
  );
}
