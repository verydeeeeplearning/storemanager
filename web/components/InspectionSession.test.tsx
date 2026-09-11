/**
 * 점검 세션의 **면제** 완주 (PLAN_54 M2 Exit ② · x4 하네스).
 *
 * 🔴 이 컴포넌트가 332줄이나 되는데 렌더 테스트가 **한 줄도 없었다**(2026-08-24 실측).
 *    백엔드 라우트·통합 테스트·live E2E 는 전부 있는데, 면제 버튼을 실제로 눌러
 *    무엇이 나가는지 확인한 자리가 없었다 — 화면이 있는 것과 화면이 검증된 것은 다르다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { InspectionSession } from './InspectionSession';

const SESSION = 'sess-1';
const STORE = 'store-a';
const ITEM = 'fridge-temperature';

function makeSession(overrides: { status?: string; version?: number } = {}) {
  return {
    data: {
      sessionId: SESSION,
      storeId: STORE,
      lifecycle: 'open',
      businessDate: '2026-07-15',
      version: overrides.version ?? 1,
      attentionRequired: false,
      items: [
        {
          itemId: ITEM,
          label: '냉장고 온도 확인',
          status: overrides.status ?? 'missing',
          assigneeId: 'staff-a',
          evidenceRule: { allowedKinds: [], minimumCount: 0, acknowledgmentRequired: false },
          evidence: [],
        },
      ],
    },
  };
}

/** GET 은 항상 `current` 를 돌려주고, POST 는 `onPost` 로 다음 `current` 를 받는다. */
function stubFetch(onPost: (url: string, body: Record<string, unknown>) => void) {
  let current = makeSession();
  const setCurrent = (next: ReturnType<typeof makeSession>) => {
    current = next;
  };
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (!init?.method || init.method === 'GET') {
      return { ok: true, status: 200, json: async () => current };
    }
    const body = JSON.parse(String(init.body)) as Record<string, unknown>;
    onPost(url, body);
    return { ok: true, status: 200, json: async () => current };
  });
  return { setCurrent };
}

async function openWaivePanel() {
  await screen.findByText('냉장고 온도 확인');
  fireEvent.click(screen.getByRole('button', { name: '면제 · 재배정' }));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('InspectionSession — 면제', () => {
  it('면제 버튼을 누르면 정해진 사유만 고를 수 있다 — 자유 서술은 없다', async () => {
    stubFetch(() => {});
    render(<InspectionSession canManage sessionId={SESSION} storeId={STORE} />);
    await openWaivePanel();

    expect(screen.getByRole('button', { name: '설비 고장으로 점검할 수 없었음' })).toBeTruthy();
    expect(screen.getByRole('button', { name: '오늘은 해당 없음(미운영·휴무)' })).toBeTruthy();
    expect(screen.getByRole('button', { name: '다른 방법으로 확인함' })).toBeTruthy();
    // 🔒 자유 입력 칸이 없다는 것도 화면의 일부다 — 있으면 100% 422 를 부른다.
    expect(screen.queryByRole('textbox')).toBeNull();
  });

  it('면제 사유를 고르면 그 항목이 waive 로 나가고, 완주하면 면제됨으로 보인다', async () => {
    const posts: { url: string; body: Record<string, unknown> }[] = [];
    const { setCurrent } = stubFetch((url, body) => {
      posts.push({ url, body });
      setCurrent(makeSession({ status: 'waived', version: 2 }));
    });
    render(<InspectionSession canManage sessionId={SESSION} storeId={STORE} />);
    await openWaivePanel();

    fireEvent.click(screen.getByRole('button', { name: '다른 방법으로 확인함' }));

    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0].url).toBe(
      `/api/operations/sessions/${SESSION}/items/${ITEM}/waive?storeId=${STORE}`,
    );
    // 🔒 사유는 `scheme:path` 참조다 — 사람이 쓴 문장이 아니다
    //    (백엔드 `reasonRef` 정규식 `^[A-Za-z][\w.-]*:[\w.:/-]+$`).
    expect(posts[0].body).toEqual({ expectedVersion: 1, reasonRef: 'waive:verified-otherwise' });

    expect(await screen.findByText(/면제됨/)).toBeTruthy();
    // 🔒 면제 완주 후에는 이 항목에 더 이상 면제·재배정 버튼을 주지 않는다(`canWaive` 가 막는다).
    expect(screen.queryByRole('button', { name: '면제 · 재배정' })).toBeNull();
  });

  it('🔒 409 는 낡음이다 — 다른 실패와 다른 말을 한다', async () => {
    vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
      if (!init?.method || init.method === 'GET') {
        return { ok: true, status: 200, json: async () => makeSession() };
      }
      return { ok: false, status: 409, json: async () => null };
    });
    render(<InspectionSession canManage sessionId={SESSION} storeId={STORE} />);
    await openWaivePanel();

    fireEvent.click(screen.getByRole('button', { name: '설비 고장으로 점검할 수 없었음' }));

    expect(
      await screen.findByText('선행 항목 또는 점검 상태가 바뀌었습니다. 새로 불러온 항목 상태를 확인한 뒤 다시 시도해 주세요.'),
    ).toBeTruthy();
  });
});
