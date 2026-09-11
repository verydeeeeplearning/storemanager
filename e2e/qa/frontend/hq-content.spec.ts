import { expect, test } from '@playwright/test';

import { QA_BASE_URL } from '../harness';
import { loadSeedIds, QA_SCREENS, resolveUrl } from '../screens.manifest';

// API-prepared, read-only content checks. Authoring, receipt submission and
// completing/closing a check remain the responsibility of the HQ customer flows.
const routes = [
  '/notifications/standards',
  '/ops/distributions',
  '/ops/standards',
  '/work/inspections/[sessionId]',
  '/work/standards',
] as const;
const seed = loadSeedIds();
for (const key of [
  'storeId', 'staffActorId', 'operationDraftId', 'operationDistributionId',
  'staffOperationSessionId', 'operationItemId', 'operationItemLabel',
  'operationStandardText', 'operationDeclarationRef', 'operationContentSha256',
]) {
  if (!seed[key]) throw new Error(`HQ 화면 QA 시드 누락: ${key}. 시드를 먼저 성공시켜야 합니다.`);
}

test.describe('본사·직원 새 화면의 실제 콘텐츠 (API 준비, 읽기 전용)', () => {
  for (const route of routes) {
    const screen = QA_SCREENS.find((entry) => entry.route === route);
    if (!screen) throw new Error(`HQ 화면 QA manifest 누락: ${route}`);

    test(route, async ({ browser, page }, testInfo) => {
      const context = screen.session === 'staff'
        ? await browser.newContext({
          baseURL: QA_BASE_URL,
          storageState: 'e2e/qa/.auth/staff.json',
        })
        : null;
      const target = context ? await context.newPage() : page;
      const url = resolveUrl(screen, seed);
      const author = route === '/ops/standards';
      const inspection = route === '/work/inspections/[sessionId]';
      const apiPath = author
        ? `/api/operation-standards/drafts/${seed.operationDraftId}`
        : inspection
          ? `/api/operations/sessions/${seed.staffOperationSessionId}`
          : `/api/operation-distributions/${seed.operationDistributionId}`;
      const scoped = !author && route !== '/ops/distributions';

      try {
        const [response, navigation] = await Promise.all([
          target.waitForResponse((entry) => {
            const endpoint = new URL(entry.url());
            return entry.request().method() === 'GET' && endpoint.pathname === apiPath
              && endpoint.searchParams.get('storeId') === (scoped ? seed.storeId : null);
          }),
          target.goto(url),
        ]);
        expect(navigation?.status(), '콘텐츠 경로의 최종 문서가 열려야 한다').toBe(200);
        await expect(target).toHaveURL(new URL(url, QA_BASE_URL).href);
        await expect(target).toHaveTitle(new RegExp(screen.title!));
        expect(response.status(), '실제 화면이 보낸 해당 매장의 본문 조회가 성공해야 한다').toBe(200);
        const payload = await response.json();

        if (author) {
          expect(payload.draftId).toBe(seed.operationDraftId);
          expect(payload.storeId).toBe(seed.storeId);
          expect(payload.body.items).toEqual([expect.objectContaining({
            itemId: seed.operationItemId,
            label: seed.operationItemLabel,
            standardText: seed.operationStandardText,
            requiredRole: 'staff',
          })]);
          await expect(target.getByRole('textbox', { name: '항목 1 이름', exact: true }))
            .toHaveValue(seed.operationItemLabel);
          await expect(target.getByRole('textbox', { name: '항목 1 기준 설명(선택)', exact: true }))
            .toHaveValue(seed.operationStandardText);
          await expect(target.getByRole('heading', { name: '발행 기록 확인', exact: true })).toBeVisible();
        } else {
          const data = inspection ? payload.data : payload;
          expect(data.declaration.declarationRef).toBe(seed.operationDeclarationRef);
          expect(data.declaration.contentSha256).toBe(seed.operationContentSha256);
          expect(data.declaration.items).toEqual([expect.objectContaining({
            itemId: seed.operationItemId,
            label: seed.operationItemLabel,
            standardText: seed.operationStandardText,
            requiredRole: 'staff',
          })]);
          const contents = inspection
            ? target.getByRole('region', { name: '이 점검에 고정된 기준', exact: true })
            : target.getByRole('list', { name: '배포된 기준 내용', exact: true });
          await expect(contents.getByRole('heading', { name: seed.operationItemLabel, exact: true })).toBeVisible();
          await expect(contents.getByText(seed.operationStandardText, { exact: true })).toBeVisible();

          if (inspection) {
            expect(data.sessionId).toBe(seed.staffOperationSessionId);
            expect(data.storeId).toBe(seed.storeId);
            expect(data.lifecycle).toBe('open');
            expect(data.items).toEqual([expect.objectContaining({
              itemId: seed.operationItemId, assigneeId: seed.staffActorId,
            })]);
            await expect(target.getByRole('button', { name: '확인했습니다', exact: true })).toBeEnabled();
            await expect(target.getByRole('button', { name: '점검 시작', exact: true })).toHaveCount(0);
            await expect(target.getByRole('button', { name: '점검 종료', exact: true })).toHaveCount(0);
            await expect(target.getByRole('button', { name: '면제 · 재배정', exact: true })).toHaveCount(0);
          } else {
            expect(data.distribution.distributionId).toBe(seed.operationDistributionId);
            expect(data.targets.map((entry: { storeId: string }) => entry.storeId)).toEqual([seed.storeId]);
            await expect(target.getByRole('heading', { name: '통지 대상과 수신 확인', exact: true })).toBeVisible();
            if (scoped) {
              await expect(target.getByRole('checkbox', {
                name: '이 매장에 배포된 기준 내용을 읽었습니다.', exact: true,
              })).toBeVisible();
            }
          }
        }

        await testInfo.attach('hq-screen-content-scope', {
          body: JSON.stringify({
            route, url, session: screen.session ?? 'owner', storeId: seed.storeId,
            draftId: seed.operationDraftId, distributionId: seed.operationDistributionId,
            sessionId: inspection ? seed.staffOperationSessionId : null,
            declarationRef: seed.operationDeclarationRef,
            contentSha256: seed.operationContentSha256,
            verification: 'API-prepared read-only content; no user write flow executed',
          }, null, 2),
          contentType: 'application/json',
        });
      } finally {
        await context?.close();
      }
    });
  }
});
