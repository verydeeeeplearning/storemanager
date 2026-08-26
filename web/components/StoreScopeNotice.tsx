'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import { useState } from 'react';

/**
 * **매장이 방금 바뀌었다고 말한다** (PLAN_59 Phase 6 · 리뷰 A-19).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * 케이스 상세의 `마진 분석 화면에서 자세히 보기 →` 를 누르면 **전역 선택 매장이 조용히
 * 바뀐다** — 누르기 전 전환기는 `광안점`, 누른 뒤는 `수성점`. 도착 화면은 옳은 매장을
 * 여는데(그건 의도한 동작이다) 그 변화를 **아무도 알리지 않는다.** 이후 `운영`·`매장` 탭
 * 전체가 새 매장 기준으로 남고, 되돌리려면 전환기를 직접 다시 열어야 한다.
 *
 * ## 🔒 왜 쿼리 파라미터인가
 *
 * 전환은 `POST /api/stores/select` 가 굽는 **쿠키**로 일어난다. 그 쿠키만으로는 *"방금
 * 바뀌었다"* 를 알 수 없다 — 어제 바꾼 것과 1초 전에 바꾼 것이 같은 모양이다. 그래서
 * **바꾼 쪽이** 어디서 왔는지를 주소에 실어 보낸다(`?from=<이전 매장 id>`).
 *
 * ⚠️ 그 값은 **사용자가 손으로 고칠 수 있는 입력**이다. 그래서 이름을 지어내지 않고
 *    테넌트의 매장 목록에서 **찾을 때만** 그린다. 못 찾으면 아무것도 그리지 않는다 —
 *    쓰레기 값에 반응하면 없는 매장으로 되돌리는 버튼이 생긴다.
 */
export function StoreScopeNotice({
  stores,
  selectedId,
}: {
  readonly stores: readonly { readonly id: string; readonly name: string }[];
  readonly selectedId: string | null;
}) {
  const params = useSearchParams();
  const router = useRouter();
  const [pending, setPending] = useState(false);

  const from = params.get('from');
  const previous = from ? stores.find((entry) => entry.id === from) : undefined;
  const current = selectedId ? stores.find((entry) => entry.id === selectedId) : undefined;

  // 🔒 같은 매장이면 바뀐 것이 없다 — 알릴 것도 없다.
  if (!previous || !current || previous.id === current.id) return null;

  async function goBack() {
    if (pending) return;
    setPending(true);
    try {
      const response = await fetch('/api/stores/select', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ storeId: previous!.id }),
      });
      // 🔒 실패하면 **이동하지 않는다.** 되돌리지 못했는데 안내만 사라지면 사용자는
      //    되돌아간 줄 안다.
      if (!response.ok) return;
      router.refresh();
    } catch {
      /* 🔒 안내는 남는다 — 다시 누를 수 있다. */
    } finally {
      setPending(false);
    }
  }

  return (
    <p className="store-scope-notice" role="status">
      지금 <b>{current.name}</b> 으로 보고 있습니다.
      <button
        className="button secondary"
        type="button"
        disabled={pending}
        data-busy={pending ? 'true' : undefined}
        onClick={() => void goBack()}
      >
        {previous.name}으로 되돌리기
      </button>
    </p>
  );
}
