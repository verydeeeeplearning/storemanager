/**
 * 컴포넌트 갈래 공통 준비 (PLAN_54 x4).
 *
 * 🔒 **매 테스트 뒤 DOM 을 비운다.** testing-library 는 `document.body` 에 붙여 렌더하는데,
 *    치우지 않으면 앞 테스트의 화면이 남아 `getByText` 가 **엉뚱한 노드**를 집는다.
 *    그 실패는 "찾지 못했다"가 아니라 "여러 개 찾았다"로 나오거나, 더 나쁘게는
 *    앞 테스트의 값을 보고 **조용히 통과**한다.
 */
import { cleanup } from '@testing-library/react';
import { afterEach, beforeEach, vi } from 'vitest';

// jsdom has no media-query engine; individual viewport/motion tests override this.
beforeEach(() => {
  vi.stubGlobal('matchMedia', vi.fn((media: string) => ({ media, matches: false,
    addEventListener: vi.fn(), removeEventListener: vi.fn(), onchange: null })));
});

afterEach(() => {
  cleanup();
});
