/**
 * 사고·문의·공고 **상세** 본문의 렌더 결과 (PLAN_55 Phase C9).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-25)
 *
 * 상세 화면이 정본 대비 얇은 이유는 자료가 없어서가 아니었다 — **자료는 다 와 있는데
 * 전부 같은 모양으로 그려지고 있었다.** 사실 8개도, 기록 6줄도, 한계 4줄도 전부
 * `<p><b>라벨</b> — 값</p>` 아니면 `gate-list` 였다. 그래서:
 *
 * | 자료 | 정본 대응 | 우리가 그리던 것 |
 * |---|---|---|
 * | `facts` | 라벨·값 표(KV) | 문단 8줄 |
 * | `timeline` | **시간 순 타임라인** | 자물쇠 목록(`gate-row`) |
 * | `limits` | 곁다리 참조 | 본문 한가운데 |
 *
 * 🔴 특히 `timeline` 을 `gate-list` 로 그린 것은 **뜻이 반대**다. `gate-row` 는 "잠겨
 *    있음/열림"을 말하는 관용구인데 기록은 잠금과 아무 상관이 없다. 게다가 순서가
 *    의미인데 순서를 나타내는 표시가 하나도 없었다.
 */
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { CaseDetailPanel } from './CaseDetailPanel';
import type { CaseDetail } from '@/lib/case-detail';

const base: CaseDetail = {
  id: 'incident:1',
  kind: '사고',
  state: '처리 중',
  stateCode: 'in_progress',
  version: 3,
  facts: [
    { label: '심각도', value: '높음' },
    { label: '접수', value: '2026-08-25 09:12' },
  ],
  timeline: [
    { label: '접수됨', value: '09:12' },
    { label: '담당 배정', value: '09:20' },
  ],
  limits: ['자동으로 종결하지 않습니다', '고객에게 대신 연락하지 않습니다'],
};

describe('CaseDetailPanel — 사실은 표가 된다', () => {
  it('검토할 초안의 값과 출처를 함께 읽고 철회된 본문을 노출하지 않는다', () => {
    render(<CaseDetailPanel detail={{ ...base, dossierDrafts: [{ version: 1, conflictCount: 1,
      fields: [{ label: '직원 수', value: '4명', source: '준비 당시 매장 정보' },
        { label: '연매출', value: null, source: '근거를 확인할 수 없습니다' }],
      citations: ['https://example.com/notice'],
    }] }} back="/store/grants" />);
    expect(screen.getByRole('heading', { name: '검토할 초안 · 1판' })).toBeTruthy();
    expect(screen.getByText('4명')).toBeTruthy();
    expect(screen.getByText('준비 당시 매장 정보')).toBeTruthy();
    expect(screen.getByText('내용을 표시할 수 없습니다')).toBeTruthy();
    expect(screen.getByText(/확인이 필요한 항목 1개/)).toBeTruthy();
    expect(screen.getByRole('link', { name: '공고 출처 1 (새 창)' }).getAttribute('rel'))
      .toBe('noopener noreferrer');
  });
  it('🔴 사실이 라벨·값 쌍으로 그려진다 — 문단 8줄이 아니다', () => {
    const { container } = render(<CaseDetailPanel detail={base} back="/ops" />);
    const kv = container.querySelectorAll('.kv');
    expect(kv.length).toBe(2);
    expect(kv[0].querySelector('.kv-k')?.textContent).toBe('심각도');
    expect(kv[0].querySelector('.kv-v')?.textContent).toBe('높음');
  });

  it('🔒 값이 비어도 빈칸을 남기지 않는다 — 빈칸은 "0" 이나 "없음"으로 읽힌다', () => {
    const { container } = render(
      <CaseDetailPanel detail={{ ...base, facts: [{ label: '담당', value: '' }] }} back="/ops" />,
    );
    expect(container.querySelector('.kv-v')?.textContent).toBe('—');
  });
});

describe('CaseDetailPanel — 기록은 타임라인이 된다', () => {
  it('🔴 순서가 보이는 관용구로 그린다', () => {
    const { container } = render(<CaseDetailPanel detail={base} back="/ops" />);
    const timeline = container.querySelector('.tl');
    expect(timeline, '기록이 타임라인이 아니다').toBeTruthy();
    expect(timeline?.tagName).toBe('OL'); // 🔒 순서가 의미다 — ul 이 아니다.
    expect(timeline?.querySelectorAll('.tl-i').length).toBe(2);
  });

  it('🔒 기록을 자물쇠 목록으로 그리지 않는다 — `gate-row` 는 잠금을 뜻한다', () => {
    const { container } = render(<CaseDetailPanel detail={base} back="/ops" />);
    // 한계 목록은 여전히 자물쇠가 맞다. 기록만 타임라인으로 옮긴 것이다.
    for (const row of container.querySelectorAll('.gate-row')) {
      expect(row.textContent).not.toContain('접수됨');
    }
  });

  it('🔒 기록이 없으면 빈 타임라인을 만들지 않는다', () => {
    const { container } = render(
      <CaseDetailPanel detail={{ ...base, timeline: [] }} back="/ops" />,
    );
    expect(container.querySelector('.tl')).toBeNull();
  });
});

describe('CaseDetailPanel — 한계는 곁다리로 나간다', () => {
  it('🔴 본문이 한계 목록을 그리지 않는다 — 그것은 상세 패널의 몫이다', () => {
    render(<CaseDetailPanel detail={base} back="/ops" />);
    // 🔒 **숨기는 것이 아니다.** 같은 화면 오른쪽 패널로 옮긴다. 한계는 점주가 "이제
    //    뭘 해야 하나" 를 정할 때 참조하는 자료지, 본문 흐름을 끊고 읽을 것이 아니다.
    expect(screen.queryByText(/자동으로 종결하지 않습니다/)).toBeNull();
  });

  it('🔴 곁다리 조립이 한계를 실제로 싣는다', async () => {
    const { CaseDetailAside } = await import('./CaseDetailPanel');
    const { container } = render(<CaseDetailAside detail={base} />);
    const rows = container.querySelectorAll('.gate-row');
    expect(rows.length).toBe(2);
    expect(rows[0].getAttribute('data-unlocked')).toBe('false');
    expect(container.textContent).toContain('자동으로 종결하지 않습니다');
  });

  it('🔒 한계도 출처도 없으면 곁다리 자체가 없다 — 빈 패널이 폭을 먹지 않는다', async () => {
    const { CaseDetailAside } = await import('./CaseDetailPanel');
    const { container } = render(
      <CaseDetailAside detail={{ ...base, limits: [], sourceLink: null }} />,
    );
    expect(container.innerHTML).toBe('');
  });

  it('🔒 출처 링크는 곁다리에서 새 탭으로 나가고 opener 를 넘기지 않는다', async () => {
    const { CaseDetailAside } = await import('./CaseDetailPanel');
    render(
      <CaseDetailAside
        detail={{ ...base, sourceLink: { label: '공고 원문', href: 'https://example.test/a' } }}
      />,
    );
    /*
      ⚠️ **접근 이름이 `공고 원문 (새 창)` 으로 늘어났다** (PLAN_59 Phase 9 · 리뷰 A-25) —
         새 창으로 열린다는 말이 어디에도 없어서 더한 것이다. Testing Library 의 `name` 은
         **완전 일치**라(Playwright 의 부분 일치와 다르다) 문자열 그대로면 못 찾는다.
      🔒 그렇다고 `(새 창)` 을 여기 박아 넣으면 다음 문구 변경 때 또 깨진다. 지키려던 사실은
         *"라벨로 시작하는 링크가 있다"* 이므로 그렇게 다시 적는다.
    */
    const link = screen.getByRole('link', { name: /^공고 원문/ });
    expect(link.getAttribute('target')).toBe('_blank');
    expect(link.getAttribute('rel')).toContain('noopener');
  });
});
