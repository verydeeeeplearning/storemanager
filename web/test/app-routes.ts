/**
 * 링크가 가리키는 경로가 실제 `app/**\/page.tsx` 라우트에 대응하는지 판정하는 시험 보조 도구입니다.
 *
 * 🔒 라우트 목록을 손으로 적지 않고 파일 시스템에서 읽습니다. 화면이 추가되거나 삭제되면
 *    이 판정이 바로 따라갑니다.
 * 🔒 최상위 동적 라우트 `app/[surface]` 는 `surfaces` 레지스트리의 키이면서 렌더러가 있는
 *    경우에만 화면을 그립니다(`app/[surface]/page.tsx` 가 그 밖의 값은 `notFound()` 로 보냅니다).
 *    따라서 `[surface]` 가 모든 한 단계 경로와 맞는다고 보면 존재하지 않는 경로가 통과합니다.
 */
import { readdirSync } from 'node:fs';
import { join } from 'node:path';

import { surfaceRender } from '@/lib/surface-render';
import { surfaces, type SurfaceKey } from '@/lib/surfaces';

const APP = join(process.cwd(), 'app');

export type PageRoute = { readonly segments: readonly string[]; readonly file: string };

/** `app/**\/page.tsx` 를 열거합니다. 그룹 폴더 `(...)` 는 URL 에 나타나지 않습니다. */
export function pageRoutes(root: string = APP): PageRoute[] {
  const out: PageRoute[] = [];
  const walk = (dir: string, segments: readonly string[]) => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const full = join(dir, entry.name);
      if (entry.isDirectory()) {
        const isGroup = entry.name.startsWith('(') && entry.name.endsWith(')');
        walk(full, isGroup ? segments : [...segments, entry.name]);
      } else if (entry.name === 'page.tsx') {
        out.push({ segments, file: full });
      }
    }
  };
  walk(root, []);
  return out;
}

function matches(route: PageRoute, parts: readonly string[]): boolean {
  const { segments } = route;
  for (let index = 0; index < segments.length; index += 1) {
    const segment = segments[index];
    const optionalCatchAll = /^\[\[\.\.\.[^\]]+\]\]$/.test(segment);
    if (optionalCatchAll || /^\[\.\.\.[^\]]+\]$/.test(segment)) {
      return index === segments.length - 1 && (optionalCatchAll || parts.length > index);
    }
    const value = parts[index];
    if (value === undefined || value === '') return false;
    if (/^\[[^\].]+\]$/.test(segment)) {
      if (index === 0 && segment === '[surface]') {
        if (!Object.hasOwn(surfaces, value) || surfaceRender(value as SurfaceKey) === null) return false;
      }
      continue;
    }
    if (segment !== value) return false;
  }
  return segments.length === parts.length;
}

/** 내부 경로(쿼리·해시 제외)가 실제 화면을 그리는 라우트와 맞는지 확인합니다. */
export function resolvesToPage(href: string, routes: readonly PageRoute[] = pageRoutes()): boolean {
  if (!href.startsWith('/') || href.startsWith('//')) return false;
  const path = href.split(/[?#]/, 1)[0];
  let parts: string[];
  try {
    parts = path.split('/').slice(1).map((part) => decodeURIComponent(part));
  } catch {
    return false;
  }
  if (parts.length === 1 && parts[0] === '') parts = [];
  return routes.some((route) => matches(route, parts));
}
