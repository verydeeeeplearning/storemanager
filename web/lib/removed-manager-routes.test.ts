import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

/**
 * 사용자 결정(2026-10-11, p8e2)으로 제거한 매니저 BFF route와 화면 키가 다시 생기지 않도록 고정한다.
 *
 * 제거 근거는 다음과 같다. 화면은 서버 로더(`lib/manager-server.ts`)가 백엔드를 직접 부르므로 브라우저가
 * 부르는 BFF가 없다. `briefing`, `cases`(목록), `cases/[caseId]/events`는 호출처가 시험뿐이었다.
 * `action-receipts/[receiptId]`는 백엔드 route와 함께 제거했고, 필요해지면 업무 상세 응답에 필드를
 * 추가하는 방식으로 다시 만든다. `cases/[caseId]` 단건 BFF는 e2e helper(`native-work.ts`)가 쓰므로 남긴다.
 *
 * `[surface]` 키 `owner`는 `/today`와 `/manager`가 같은 브리핑을 보여 주므로 제거했다. `hq`는 유지한다.
 */

const WEB = resolve(fileURLToPath(new URL('.', import.meta.url)), '..');
const REPO = resolve(WEB, '..');
const SELF = fileURLToPath(import.meta.url);
const SKIP_DIRS = new Set(['node_modules', '.next', 'test-results', 'playwright-report']);

const REMOVED_ROUTE_FILES = [
  'app/api/manager/action-receipts/[receiptId]/route.ts',
  'app/api/manager/briefing/route.ts',
  'app/api/manager/briefing/route.test.ts',
  'app/api/manager/cases/route.ts',
  'app/api/manager/cases/[caseId]/events/route.ts',
] as const;

/** 제거하지 않고 남기는 인접 route. 경로 검사가 공허하지 않도록 대조한다. */
const KEPT_ROUTE_FILES = [
  'app/api/manager/cases/[caseId]/route.ts',
  'app/api/manager/cases/[caseId]/[command]/route.ts',
  'app/api/manager/connections/route.ts',
] as const;

const REMOVED_BROWSER_PATHS = ['/api/manager/briefing', '/api/manager/action-receipts'] as const;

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

describe('제거한 매니저 BFF route', () => {
  it.each(REMOVED_ROUTE_FILES)('%s 는 없다', (file) => {
    expect(existsSync(join(WEB, file))).toBe(false);
  });

  it('공허한 통과 방지 - 남기는 인접 route는 실재한다', () => {
    for (const file of KEPT_ROUTE_FILES) {
      expect(existsSync(join(WEB, file)), file).toBe(true);
    }
  });

  it.each(REMOVED_BROWSER_PATHS)('%s 를 부르는 소스가 web/ 과 e2e/ 어디에도 없다', (path) => {
    const files = [...sources(WEB), ...sources(join(REPO, 'e2e'))];
    expect(files.length).toBeGreaterThan(100);
    const hits = files
      .filter((file) => readFileSync(file, 'utf8').includes(path))
      .map((file) => relative(REPO, file).replaceAll('\\', '/'));
    expect(hits).toEqual([]);
  });
});
