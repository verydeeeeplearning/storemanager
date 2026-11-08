import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

/**
 * PLAN_70 Phase 8.5 (묶음 E): 호출처가 없어 지운 웹 심볼이 다시 생기지 않도록 고정한다.
 *
 * 지운 근거는 다음과 같다. 와이어 타입 3개(`ManagerIntentWorkWire`, `ManagerNextCheckWire`,
 * `ManagerCompletionWire`)는 참조가 0건이었고, 투영 함수 3개는 자기 시험 말고는 호출처가 없었다.
 * `managerCaseMutation`은 `manager-bff.test.ts`만, `policyRow`는 `delegation-policy-view.test.ts`만
 * 불렀다. 지금 BFF와 화면은 `managerCaseCommandMutation`, `policyMatrix`를 쓴다.
 *
 * 이 시험은 `web/`과 `e2e/`의 소스를 읽어 지운 이름이 어디에도 없는지 확인한다. 이름이 다시
 * 필요하면 호출처를 만든 뒤 이 목록에서 해당 이름을 뺀다.
 */

const REMOVED = [
  'ManagerIntentWorkWire',
  'ManagerNextCheckWire',
  'ManagerCompletionWire',
  'ManagerNextCheckProjection',
  'ManagerCompletionProjection',
  'ManagerMessageProjection',
  'ManagerMessageReceipt',
  'projectManagerMessageReceipt',
  'projectManagerNextCheck',
  'projectManagerCompletion',
  'ManagerCaseMutation',
  'managerCaseMutation',
  'policyRow',
  // p8e2(2026-10-11): 호출처가 제거한 BFF `cases` 목록 route 하나뿐이었다.
  'managerCaseQuery',
] as const;

const WEB = resolve(fileURLToPath(new URL('.', import.meta.url)), '..');
const REPO = resolve(WEB, '..');
const SELF = fileURLToPath(import.meta.url);
const SKIP_DIRS = new Set(['node_modules', '.next', 'test-results', 'playwright-report']);

function sources(root: string): string[] {
  const found: string[] = [];
  for (const name of readdirSync(root)) {
    if (SKIP_DIRS.has(name)) continue;
    const path = join(root, name);
    if (statSync(path).isDirectory()) found.push(...sources(path));
    else if (/\.(ts|tsx)$/.test(name) && path !== SELF) found.push(path);
  }
  return found;
}

describe('호출처가 없어 지운 웹 심볼', () => {
  const files = [...sources(WEB), ...sources(join(REPO, 'e2e'))];
  // 고정한 소스를 한 번 읽고, 모든 이름을 같은 내용에 대조합니다.
  const snapshot = files.map((file) => ({ file, text: readFileSync(file, 'utf8') }));

  it('소스 수집이 비어 있지 않다 (빈 수집은 통과가 아니다)', () => {
    expect(files.length).toBeGreaterThan(100);
    expect(files.some((file) => file.endsWith('manager-bff.ts'))).toBe(true);
  });

  it.each(REMOVED)('%s 는 web/ 과 e2e/ 어디에도 없다', (name) => {
    const word = new RegExp(`\\b${name}\\b`);
    const hits = snapshot
      .filter(({ text }) => word.test(text))
      .map(({ file }) => relative(REPO, file).replaceAll('\\', '/'));
    expect(hits).toEqual([]);
  });
});
