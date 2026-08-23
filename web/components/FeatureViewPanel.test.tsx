/**
 * 기능 상세 본문의 **렌더 결과**를 본다 (PLAN_54 x4 · C2).
 *
 * 🔴 **이 파일이 이 레포의 첫 컴포넌트 테스트다.** `web/components` 39개에 유닛 검증이
 *    0건이었고, vitest 675건은 전부 `web/lib/*` 순수 어댑터에 대한 진술이었다. 그래서
 *    2026-08-21 진단이 *"웹 화면 동작 신뢰도 🔴 낮음"* 으로 적었다.
 *
 * 🔒 **여기서 레이아웃을 주장하지 않는다.** jsdom 에는 레이아웃 엔진이 없어 잘림·겹침·
 *    대비는 잴 수 없다. 이 갈래가 대는 증거는 **무엇이 글자로 나오고 어떤 뜻의 배지가
 *    붙는가** 까지다. 그 밖은 E2E 의 몫이다 — 이 레포는 *"잘린 레이아웃은 모든 센서를
 *    통과한다"* 를 이미 겪었다.
 */
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { FeatureViewPanel } from './FeatureViewPanel';
import type { FeatureView } from '@/lib/feature-views';

const base: FeatureView = { status: 'ready', headline: '', reasons: [], notes: [], items: [] };

describe('FeatureViewPanel — 배지가 뜻과 같은 색으로 뜬다', () => {
  it('🔴 지원사업 목록의 어느 배지도 "완료" 가 아니다', () => {
    // 🔴 예전 문구는 '요건 충족' + 초록 완료 배지였다. 그 조합은 같은 봉투가
    //    `forbidden_claims` 로 금지한 주장(`eligibility_confirmed`)을 화면이 대신 하는
    //    것이었다 — 문구와 색 **둘 다** 고쳤다(PLAN_54 C9 Phase 2).
    render(
      <FeatureViewPanel
        view={{
          ...base,
          headline: '적합 공고',
          items: [
            { id: 'op-1', title: '소상공인 성장지원', detail: '걸리는 조건 없음', tone: 'waiting' },
            { id: 'op-2', title: '청년창업 지원', detail: '조건에 맞지 않음', tone: 'blocked' },
          ],
        }}
      />,
    );

    // 🔒 클래스가 아니라 **문구로** 찾는다 — 클래스로 찾으면 문구가 바뀌어도 통과한다.
    const matched = screen.getByText('걸리는 조건 없음');
    expect(matched.className).toContain('state-badge--wait');
    expect(matched.className).not.toContain('state-badge--done');
    const rejected = screen.getByText('조건에 맞지 않음');
    expect(rejected.className).toContain('state-badge--error');
    expect(rejected.className).not.toContain('state-badge--done');
  });

  it('완료는 여전히 완료 배지를 쓴다 — 위 검사가 색을 통째로 죽인 것이 아니다', () => {
    render(
      <FeatureViewPanel
        view={{ ...base, items: [{ id: 'c-1', title: '정산', detail: '완료', tone: 'done' }] }}
      />,
    );
    expect(screen.getByText('완료').className).toContain('state-badge--done');
  });

  it('막힌 항목은 행 자체도 "열림"으로 표시하지 않는다', () => {
    render(
      <FeatureViewPanel
        view={{
          ...base,
          headline: '발주 후보',
          items: [{ id: '원두 1kg', title: '원두 1kg', detail: '판단 불가 — 발주 정책 없음', tone: 'blocked' }],
        }}
      />,
    );

    const row = screen.getByText('원두 1kg').closest('li');
    expect(row?.getAttribute('data-unlocked')).toBe('false');
  });

  it('대기와 시스템 처리는 완료와 다른 배지를 쓴다', () => {
    render(
      <FeatureViewPanel
        view={{
          ...base,
          headline: '접수된 문의',
          items: [
            { id: '고객 문의', title: '고객 문의', detail: '답변 승인 대기', tone: 'waiting' },
            { id: '리뷰 이슈', title: '리뷰 이슈', detail: '참고', tone: 'neutral' },
          ],
        }}
      />,
    );

    expect(screen.getByText('답변 승인 대기').className).toContain('state-badge--wait');
    expect(screen.getByText('참고').className).toContain('state-badge--sys');
  });
});

describe('FeatureViewPanel — 세 상태를 다르게 그린다', () => {
  it('insufficient 는 **무엇이 없는지**를 글자로 낸다', () => {
    render(
      <FeatureViewPanel
        view={{
          ...base,
          status: 'insufficient',
          headline: '아직 마진을 계산할 수 없습니다.',
          reasons: ['판매 기록이 아직 없습니다 (POS 연동 또는 직접 입력)'],
        }}
      />,
    );

    expect(screen.getByText('아직 마진을 계산할 수 없습니다.')).toBeTruthy();
    // 🔒 이유가 화면에 없으면 `empty` 와 구별되지 않는다 — 점주는 채워야 할 것을 기다린다.
    expect(screen.getByText(/판매 기록이 아직 없습니다/)).toBeTruthy();
  });

  it('empty 는 이유 목록을 그리지 않는다 — 기다리면 되는 상태다', () => {
    const { container } = render(
      <FeatureViewPanel
        view={{ ...base, status: 'empty', headline: '지금 맞는 공고가 없습니다.' }}
      />,
    );

    expect(screen.getByText('지금 맞는 공고가 없습니다.')).toBeTruthy();
    expect(container.querySelectorAll('.gate-list')).toHaveLength(0);
  });

  it('notes 는 라벨과 값을 함께 낸다 — 숫자만 두면 무엇의 숫자인지 사라진다', () => {
    render(
      <FeatureViewPanel
        view={{
          ...base,
          headline: '메뉴별 마진',
          notes: [{ label: '제외된 비용', value: '인건비 · 임대료' }],
          items: [{ id: '아메리카노', title: '아메리카노', detail: '1,200원', tone: 'done' }],
        }}
      />,
    );

    expect(screen.getByText('제외된 비용')).toBeTruthy();
    expect(screen.getByText(/인건비 · 임대료/)).toBeTruthy();
  });
});

describe('FeatureViewPanel — 목록에서 상세로 들어간다', () => {
  const base: FeatureView = { status: 'ready', headline: '', reasons: [], notes: [], items: [] };

  it('🔴 href 가 있으면 제목이 누를 수 있는 링크가 된다', () => {
    render(
      <FeatureViewPanel
        view={{
          ...base,
          headline: '접수된 사고',
          items: [
            {
              id: 'inc-1',
              title: '안전·의료',
              detail: '접수됨',
              tone: 'waiting',
              meta: '8. 22. 10:00',
              href: '/store/incidents/inc-1',
            },
          ],
        }}
      />,
    );

    const link = screen.getByRole('link', { name: '안전·의료' });
    expect(link.getAttribute('href')).toBe('/store/incidents/inc-1');
    // 🔒 같은 종류 두 건을 가르는 보조선도 함께 뜬다 — 제목만으로는 구별되지 않는다.
    expect(screen.getByText(/8\. 22\. 10:00/)).toBeTruthy();
  });

  it('🔴 출처 링크는 새 탭으로 나가고 opener 를 넘기지 않는다', () => {
    render(
      <FeatureViewPanel
        view={{
          ...base,
          items: [
            {
              id: 'op-1',
              title: '소상공인 경영개선 지원',
              detail: '걸리는 조건 없음',
              tone: 'waiting',
              sourceLink: { label: '공고 원문 보기', href: 'https://www.bizinfo.go.kr/x' },
            },
          ],
        }}
      />,
    );
    const link = screen.getByRole('link', { name: '공고 원문 보기' });
    expect(link.getAttribute('href')).toBe('https://www.bizinfo.go.kr/x');
    expect(link.getAttribute('target')).toBe('_blank');
    // 🔒 `noopener` 가 없으면 새 탭이 `window.opener` 로 이 페이지를 조작할 수 있다.
    expect(link.getAttribute('rel')).toContain('noopener');
  });

  it('🔒 출처 링크가 없으면 아무것도 그리지 않는다', () => {
    render(
      <FeatureViewPanel
        view={{ ...base, items: [{ id: 'op-2', title: '공고', detail: '', tone: 'neutral' }] }}
      />,
    );
    expect(screen.queryByRole('link')).toBeNull();
  });

  it('🔒 href 가 없으면 링크가 아니다 — 갈 곳 없는 링크는 없는 것보다 나쁘다', () => {
    render(
      <FeatureViewPanel
        view={{
          ...base,
          headline: '접수된 사고',
          items: [{ id: 'inc-2', title: '설비 고장', detail: '접수됨', tone: 'waiting' }],
        }}
      />,
    );

    expect(screen.queryByRole('link', { name: '설비 고장' })).toBeNull();
    expect(screen.getByText('설비 고장')).toBeTruthy();
  });

  /**
   * 🔴 파서가 `lines` 를 만든다고 화면에 뜨는 것이 아니다 (PLAN_54 C8 Phase 2).
   *    이 레포는 *"만드는 곳은 있는데 읽는 곳이 0"* 을 반복해 겪었고, 그 상태의
   *    증상은 오류가 아니라 **정상으로 보이는 화면**이다.
   */
  it('🔴 근거 줄이 실제로 렌더된다', () => {
    render(
      <FeatureViewPanel
        view={{
          ...base,
          headline: '발주 후보',
          items: [
            {
              id: 'sku-1',
              title: '원두-1kg',
              detail: '발주 제안 가능',
              tone: 'done',
              lines: [
                { label: '제안 수량', value: '40 kg' },
                { label: '예상 비용', value: '40,000원' },
              ],
            },
          ],
        }}
      />,
    );

    expect(screen.getByText('제안 수량')).toBeTruthy();
    expect(screen.getByText('40 kg')).toBeTruthy();
    expect(screen.getByText('40,000원')).toBeTruthy();
  });

  it('🔒 줄이 없으면 빈 목록을 그리지 않는다', () => {
    const { container } = render(
      <FeatureViewPanel
        view={{
          ...base,
          headline: '발주 후보',
          items: [{ id: 'sku-2', title: '우유-1L', detail: '판단 불가', tone: 'blocked' }],
        }}
      />,
    );
    expect(container.querySelector('.feature-item-lines')).toBeNull();
  });

  it('🔒 같은 라벨이 두 번 와도 키가 겹치지 않는다 — 계산 입력은 라벨이 반복될 수 있다', () => {
    render(
      <FeatureViewPanel
        view={{
          ...base,
          headline: '발주 후보',
          items: [
            {
              id: 'sku-3',
              title: '컵-소',
              detail: '판단 불가',
              tone: 'blocked',
              lines: [
                { label: '막힌 이유', value: '발주 정책이 없습니다' },
                { label: '막힌 이유', value: '단위를 환산할 수 없습니다' },
              ],
            },
          ],
        }}
      />,
    );
    expect(screen.getAllByText('막힌 이유')).toHaveLength(2);
  });
});
