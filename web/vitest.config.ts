import { fileURLToPath } from 'node:url';

import { defineConfig } from 'vitest/config';

const alias = { '@': fileURLToPath(new URL('.', import.meta.url)) };

/**
 * 두 갈래다 — **순수 어댑터**와 **화면**.
 *
 * 🔴 **왜 갈랐나** (PLAN_54 x4, 2026-08-21). 여기는 오랫동안 `environment: 'node'` +
 *    `include: ['**\/*.test.ts']` 하나였다. `.tsx` 가 include 에 **없어서** 컴포넌트
 *    테스트는 파일을 만들어도 수집되지 않았고, 그래서 `web/components` 39개의 유닛
 *    검증이 0건이었다. 675건의 초록은 전부 `web/lib/*` 에 대한 진술이다.
 *
 * 🔒 **lib 갈래를 jsdom 으로 옮기지 않는다.** BFF·서버 어댑터는 `node` 에서 도는 코드이고,
 *    jsdom 에는 브라우저 전역이 있어 `typeof window` 분기가 **프로덕션과 반대로** 떨어진다.
 *    한 환경으로 합치면 테스트가 실물보다 관대해진다.
 *
 * ⚠️ 진단(2026-08-21)이 기록한 *"화면 동작 신뢰도 🔴 낮음"* 이 닫히는 자리는 여기다.
 *    다만 이 하네스가 검증하는 것은 **렌더 결과의 텍스트**이지 레이아웃이 아니다 —
 *    jsdom 에는 레이아웃 엔진이 없다. 잘린 화면·안 보이는 색은 여전히 E2E 의 몫이다.
 */
export default defineConfig({
  resolve: { alias },
  test: {
    // Bound DOM workers so the full suite does not starve individual tests.
    maxWorkers: 4,
    restoreMocks: true,
    projects: [
      {
        resolve: { alias },
        test: {
          name: 'lib',
          environment: 'node',
          include: ['**/*.test.ts'],
          restoreMocks: true,
        },
      },
      {
        resolve: { alias },
        test: {
          name: 'components',
          environment: 'jsdom',
          include: ['**/*.test.tsx'],
          setupFiles: ['./test/setup-dom.ts'],
          restoreMocks: true,
        },
      },
    ],
  },
});
