import type { Metadata } from 'next';
import { notFound } from 'next/navigation';

import { AppShell } from '@/components/AppShell';

import { BackLink } from '@/components/BackLink';
import { ManagerCaseDetailSurface } from '@/components/ManagerCaseDetailSurface';
import { getVerifiedIdentity } from '@/lib/auth';
import { managerCaseId } from '@/lib/manager-bff';
import { loadManagerCase, probeManagerConversations } from '@/lib/manager-server';
import { managerShellGate } from '@/app/manager/shell-gate';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';
import { managerReturnContext, managerReturnHref } from '@/lib/manager-return-context';

/**
 * 운영 케이스 상세 — `/today` 브리핑에서 케이스 제목을 눌러 들어오는 화면.
 *
 * 🔒 **셸이 바뀌면 안 된다.** 이전에는 구 `AppNav` 로 렌더되고 "오늘의 운영으로" 가
 *    `/owner`(구 표면)로 되돌렸다. 점주 입장에서는 브리핑을 눌렀을 뿐인데 내비가 바뀌고
 *    돌아가는 길이 다른 제품으로 이어진 셈이다. 두 셸 다 정상 렌더되므로 빌드·타입체크·
 *    E2E 로는 드러나지 않는다 — `lib/surfaces.test.ts` 센서가 이 화면의 셸을 고정한다.
 *
 * 🔒 `active="today"` 인 이유: 이 화면은 nav 항목이 아니라 **오늘에서 파생된 상세**다.
 *    레일에서 아무것도 선택돼 있지 않으면 사용자는 자기가 어디서 왔는지 잃는다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '운영 케이스' };

type Props = {
  params: Promise<{ caseId: string }>;
  searchParams: Promise<{ from?: string }>;
};

export default async function ManagerCasePage({ params, searchParams }: Props) {
  const caseId = managerCaseId((await params).caseId);
  if (!caseId) notFound();
  const from = (await searchParams).from;
  const fromWork = from === 'work';
  const fromManager = from === 'manager';
  const [identity, shellIdentity, { stores, selected: shellStore }] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
    loadStoreContext(),
  ]);
  const bundle = await loadManagerCase(identity, caseId);
  /*
    🔴 **화면에 보이는 유일한 매장명이 틀린 매장이었다** (리뷰 A-04). 이 케이스는
       `/today` 에서 `수성점 · 마진 분석` 으로 소개되는데 상세 본문에는 매장명이 0건이고,
       셸 전환기의 `광안점` 만 보였다. 앱은 이 케이스가 수성점 것임을 알고 있었다 —
       기능 화면으로 점프하면 수성점으로 바꾼다. **아는데 말하지 않았다.**
    🔒 이름은 **스위처와 같은 출처**(`loadStoreContext().stores`)에서 뽑는다. 케이스 DTO 는
       `store_id` 만 싣고 이름은 없다 — 새 필드를 요구하는 대신 이미 가진 목록으로 푼다.
       그래야 셸이 부르는 이름과 이 화면이 부르는 이름이 갈릴 수 없다.
  */
  const caseStoreId = bundle?.detail.case.store_id ?? null;
  const caseStoreName = caseStoreId
    ? (stores.find((entry) => entry.id === caseStoreId)?.name ?? null)
    : null;

  const content = <>
      {/* 🔴 **가장 자주 밟는 하위 화면인데 되돌아가는 링크가 없었다** (리뷰 A-05).
          브라우저 뒤로가기는 스크롤 위치를 복원하지 않는다 — 스크롤 컨테이너가
          `main.pos-content` 라 브라우저 기본 복원이 걸리지 않기 때문이다. */}
      <BackLink href={fromManager ? managerReturnHref(managerReturnContext(bundle?.detail.conversation_context)) : fromWork ? '/manager/work' : '/today'} label={fromManager ? '매니저 대화' : fromWork ? '맡긴 일' : '오늘'} />
      {bundle ? (
        <ManagerCaseDetailSurface
          bundle={bundle}
          storeName={caseStoreName}
          shellStoreId={shellStore?.id ?? null}
        />
      ) : (
        <section className="briefing-unavailable" role="status" aria-label="케이스 연결 상태">
          {/* 🔒 화면 문구는 한국어다 — 영문 eyebrow 는 렌더에 성공하므로 테스트가 못 잡는다. */}
          <p className="eyebrow">케이스 연결 대기</p>
          <h1>케이스를 불러오지 못했습니다</h1>
          <p>접근 권한, 매장 범위 또는 운영 API 연결을 확인해 주세요. 존재 여부는 별도로 노출하지 않습니다.</p>
        </section>
      )}
    </>;
  if (fromManager || fromWork) {
    const gate = await managerShellGate(await probeManagerConversations());
    if (gate.kind !== 'closed') return <AppShell active={fromManager ? 'manager' : 'work'}
      title="업무 상세" subtitle={caseStoreName ?? '맡긴 업무의 진행과 결과'} identity={{ initial: '', role: gate.role }} degraded={gate.degraded}>
      {content}
    </AppShell>;
  }
  return <AppShell active="today" title="운영 케이스" subtitle="오늘에서 열린 상세" identity={shellIdentity}>
    {content}
  </AppShell>;
}
