import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { readFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';
import { expectNoHorizontalOverflow } from './hq02-distribution-helper';
import { measureReadability } from '../fixtures/readable';

function fixture(command: string, ...args: string[]) {
  const result = spawnSync(process.platform === 'win32' ? 'uv.exe' : 'uv',
    ['run', '--frozen', '--no-sync', 'python',
      'scripts/e2e/data_return_replacement_probe.py', command, ...args],
    { cwd: process.cwd(), encoding: 'utf8', shell: false, windowsHide: true });
  expect(result.error ?? null).toBeNull();
  expect(result.status, result.stderr).toBe(0);
  return JSON.parse(result.stdout);
}

test('변경된 반환 범위를 새로 승인해 파일을 받고 기존 종료 효력을 유지한다', async ({ page }, info) => {
  const seed = fixture('prepare');
  await page.goto('/settings/data-return');
  await page.getByRole('combobox', { name: '대상 매장', exact: true }).selectOption(seed.storeId);
  await expect(page.getByRole('button', { name: '반환 파일 내려받기', exact: true })).toBeVisible();
  const rejected = page.waitForResponse((r) => r.request().method() === 'GET'
    && new URL(r.url()).pathname.endsWith('/artifacts/' + seed.artifactId));
  await page.getByRole('button', { name: '반환 파일 내려받기', exact: true }).click();
  expect((await rejected).status()).toBe(409);
  await expect(page.getByText(/자료가 달라졌다면 반환 범위를 다시 검토해 주세요/)).toBeVisible();
  const replacing = page.waitForResponse((r) => r.request().method() === 'POST'
    && new URL(r.url()).pathname.endsWith('/' + seed.requestId + '/replacement'));
  await page.getByRole('button', { name: '반환 범위 다시 검토', exact: true }).click();
  const replaced = await replacing;
  expect(replaced.status()).toBe(201);
  const replacementId = (await replaced.json()).item.requestId;
  expect(replacementId).not.toBe(seed.requestId);
  await page.getByRole('button', { name: '요청 범위 승인', exact: true }).click();
  await expect(page.getByRole('button', { name: '반환 파일 준비', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '이용 종료 적용', exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: '반환 파일 준비', exact: true }).click();
  const downloading = page.waitForEvent('download');
  await page.getByRole('button', { name: '반환 파일 내려받기', exact: true }).click();
  const download = await downloading;
  const saved = info.outputPath('reapproved-inventory-return.json');
  await download.saveAs(saved);
  const data = await readFile(saved);
  const payload = JSON.parse(data.toString('utf8'));
  const policies = payload.resources.inventory.rows.filter((row: { sourceTable: string }) =>
    row.sourceTable === 'inventory_policies');
  expect(policies).toHaveLength(1);
  expect(policies[0].id).toBe(seed.policyId);
  expect(data.toString('utf8')).not.toContain('idempotency_key');
  await page.getByRole('checkbox', { name: '반환 파일을 내려받아 확인했습니다.' }).check();
  await page.getByRole('button', { name: '반환 확인 기록', exact: true }).click();
  await expect(page.getByText('반환 확인 기록됨', { exact: true })).toBeVisible();
  await page.reload();
  await page.getByRole('combobox', { name: '대상 매장', exact: true }).selectOption(seed.storeId);
  await expect(page.getByText('반환 확인 기록됨', { exact: true })).toBeVisible();
  const proof = fixture('probe', seed.requestId);
  expect(proof.old.status).toBe('effective');
  expect(proof.old.manifest_digest).toBe(seed.originalManifestDigest);
  expect(proof.old.replaced_by_request_id).toBe(replacementId);
  expect(proof.replacement.status).toBe('exported');
  expect(proof.artifacts.find((a: { artifact_id: string }) => a.artifact_id === seed.artifactId)
    .content_sha256).toBe(seed.originalHash);
  expect(proof.artifacts.find((a: { request_id: string }) => a.request_id === replacementId)
    .content_sha256).toBe(createHash('sha256').update(data).digest('hex'));
  expect(proof.modelReservations).toBe(0);
  await page.setViewportSize({ width: 375, height: 812 });
  await expectNoHorizontalOverflow(page);
  expect((await measureReadability(page)).unreadable).toEqual([]);
  await page.screenshot({ path: info.outputPath('return-replacement-375.png'), fullPage: true });
});

