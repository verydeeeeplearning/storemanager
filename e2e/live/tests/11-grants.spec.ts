import { expect, test } from '@playwright/test';

import { probeGrants, seedGrantMatch, seedStore } from '../harness';

/**
 * F06 지원사업 준비실 완주 — 목록 → 상세 → 동의+시작 → 준비실 → 중단, 실 PG
 * (PLAN_54 M3 잔여 · C9).
 *
 * ## 왜 이 순서인가
 *
 * `test/e2e/test_grant_dossier_completion.py` 가 API 레벨에서 이미 증명한 순서를 그대로
 * 브라우저로 따라간다 — 목록(matches) → 상세(opportunity) → 동의+준비 시작(create) →
 * 준비실(read) → 중단(cancel). 그 pytest 의 "조사 대상" 확인(`PostgresResearchReadyCases`)
 * 만 뺀다 — DB 전용 조회라 브라우저로 도달할 화면이 없다.
 *
 * ## 왜 세그먼트/캠페인처럼 화면이 다 한다
 *
 * `GrantDossierStart.submit()` 이 **한 번의 클릭**으로 동의(`POST /api/consents`)와
 * 준비 시작(`POST /api/grants/{id}/dossiers`)을 순서대로 두드린다
 * (`web/components/GrantDossierStart.tsx`) — 그래서 동의를 미리 심지 않는다. 성공하면
 * `router.push`로 준비실로 **자동 이동**한다.
 *
 * ## `grants_catalog` 는 왜 직접 심나
 *
 * 사람이 만드는 화면이 없다 — 운영은 Cloud Run Job 이 채우는 전역 카탈로그다. 로컬은 그
 * Job 이 안 돌아 항상 비어 있으므로 `scripts/seed/live_e2e_seed_grant.py` 로 직접 심는다
 * (`test_grant_dossier_completion.py` 의 `grant_client` 픽스처와 같은, 이미 매칭·완주가
 * 증명된 값 조합 — 새로 추측하지 않는다).
 *
 * ## 🔒 판정은 화면이 아니라 컬럼으로
 *
 * "중단" 버튼이 사라지는 것은 화면 신호일 뿐이다(`GrantDossierActions`는
 * `available_actions`가 비면 통째로 `null`을 그린다). `probeGrants()`가 실 Postgres 의
 * `grant_dossier_cases.state`를 되읽어 `cancelled`로 실제로 바뀌었는지 확인한다.
 *
 * ## 왜 시드 매장인가
 *
 * `04`/`10`과 같은 이유 — `main`/`second`는 `02`/`03`이 먼저 돌아야 하는 순서 의존이
 * 생긴다. 시드 매장은 `stores.biz_type` 등을 **UPDATE**로 심으므로(추가가 아니라 덮어쓰기)
 * 반복 실행이 남긴 값과 충돌하지 않는다 — `10`이 겪은 "가장 최근 스냅샷이 이긴다" 류의
 * 오염이 여기는 없다.
 */

test('지원사업 준비실 완주 — 동의·준비·중단이 실 PG 에 함께 남는다 [M3 C9]', async ({ page }) => {
  const store = seedStore();
  expect(
    store.onboarding_state,
    '전제 위반: 시드 매장이 STORE_ACTIVE 가 아니다 — 지원사업 화면이 열리지 않는다',
  ).toBe('STORE_ACTIVE');

  seedGrantMatch(store.id);

  const selected = await page.request.post('/api/stores/select', { data: { storeId: store.id } });
  expect(selected.status(), await selected.text()).toBe(200);

  // ── ① 목록 → ② 상세.
  await page.goto('/store/grants');
  // 🔒 `exact` 없이는 **두 링크**가 잡힌다. 같은 행에 공고 원문(외부) 링크가 있고,
  //    그 접근 이름이 `{제목} — 공고 원문 보기 (새 창)` 라 제목을 **포함**하기 때문이다
  //    (`FeatureViewPanel.tsx` · 리뷰 A-25 — 새 창으로 열린다는 사실을 이름에 담았다).
  //    ⚠️ 그 접근성 개선(4836764)이 이 spec 을 깨뜨렸는데 `e2e:live` 는 CI 에 없어
  //    **아무도 몰랐다** — 공용 컴포넌트를 고치면 이 스위트도 손으로 부른다.
  await page.getByRole('link', { name: '라이브 E2E 매칭용 지원사업', exact: true }).click();
  await expect(page).toHaveURL(/\/store\/grants\//, { timeout: 15_000 });

  // ── ③ 동의 + 준비 시작 — 한 번의 클릭이 세그먼트/캠페인처럼 전체 사슬을 두드린다.
  await page.getByRole('button', { name: '서류 준비 시작' }).click();
  await page.getByRole('button', { name: '동의하고 시작' }).click();

  // ── ④ 준비실 — 성공하면 자동으로 이동한다.
  await expect(page).toHaveURL(/\/store\/grants\/dossiers\//, { timeout: 15_000 });
  await expect(page.getByRole('button', { name: '준비 중단하기' })).toBeVisible({
    timeout: 15_000,
  });

  // ── ⑤ 중단 — 성공하면 "지금 할 수 있는 일" 섹션 자체가 사라진다
  //    (`GrantDossierActions`는 `available_actions`가 비면 null을 그린다).
  await page.getByRole('button', { name: '준비 중단하기' }).click();
  await expect(page.getByRole('button', { name: '준비 중단하기' })).toBeHidden({
    timeout: 15_000,
  });

  const grants = probeGrants(store.id);
  expect(
    grants.cancelled ?? 0,
    `grant_dossier_cases 가 cancelled 로 남지 않았다: ${JSON.stringify(grants)}`,
  ).toBeGreaterThanOrEqual(1);
});
