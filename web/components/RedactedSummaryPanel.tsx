'use client';

import { useEffect, useState } from 'react';

import {
  type RedactedSummaryView,
  authorLabel,
  parseRedactedSummary,
  summaryIdOf,
} from '@/lib/redacted-summary';

/**
 * `redacted:<id>` 참조가 가리키는 **문장**을 읽어 보여준다 (PLAN_54 C1 Phase 5).
 *
 * 🔴 점주 화면에 보이는 것이 유형 6종 이름과 심각도뿐이었다. *"시설 문제 S2"* 만으로는
 *    누수인지 정전인지 냉장고 고장인지 알 수 없어 결국 전화를 건다 — 직원이 쓴 문장은
 *    저장돼 있는데 **읽는 경로가 없었다**(BFF 에 GET 이 없었다).
 *
 * 🔒 **없음과 못 읽음을 다르게 그린다.** 저장소가 생기기 전 에이전트 경로가 만든 참조는
 *    전부 dangling 이라, "없음"을 오류로 그리면 정상 사고가 통째로 고장으로 보인다.
 */
export function RedactedSummaryPanel({ summaryRef }: { summaryRef: string }) {
  const [view, setView] = useState<RedactedSummaryView | null>(null);
  const id = summaryIdOf(summaryRef);

  useEffect(() => {
    if (!id) return;
    let alive = true;
    (async () => {
      try {
        const response = await fetch(`/api/redacted-summaries/${encodeURIComponent(id)}`, {
          cache: 'no-store',
        });
        const payload = await response.json().catch(() => null);
        if (alive) setView(parseRedactedSummary(response.status, payload));
      } catch {
        if (alive) setView({ state: 'failed', retryable: true });
      }
    })();
    return () => {
      alive = false;
    };
  }, [id]);

  // 참조 모양이 아니면 이 패널의 대상이 아니다 — 빈 상자를 그리지 않는다.
  if (!id) return null;
  if (!view) return <p className="surface-state--busy" role="status" aria-busy="true">요약을 불러오는 중입니다.</p>;

  if (view.state === 'absent') {
    return (
      <p className="reg-hint">
        {/* 🔒 "없음" 은 정상 상태다. 오류 문구·빨간 색을 쓰지 않는다. */}
        적어 둔 요약이 없습니다. 접수 당시 설명이 저장되지 않았습니다.
      </p>
    );
  }
  if (view.state === 'failed') {
    return (
      <p className="reg-hint" role="status">
        요약을 불러오지 못했습니다.
        {view.retryable ? ' 잠시 후 다시 조회해 주세요.' : ' 저장된 내용을 읽을 수 없습니다.'}
      </p>
    );
  }

  const author = authorLabel(view.authorRole);
  return (
    <blockquote className="case-summary-quote">
      <p>{view.body}</p>
      {author && <cite>{author}</cite>}
    </blockquote>
  );
}
