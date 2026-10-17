/**
 * 게시 채널 안내 구획 (P71-F037, F039).
 *
 * 🔒 재는 것: 세 채널이 모두 '승인 대기 중' 배지와 '직접 게시' 안내로 보이고, 제출 버튼이나
 *    입력 칸이 없는가(이 구획은 안내일 뿐 게시 기능이 아니다).
 */
import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { PublishingChannelsNotice } from './PublishingChannelsNotice';

describe('게시 채널 안내 구획', () => {
  it('세 채널을 목록으로 보이고 각각 승인 대기 중이라고 적는다', () => {
    render(<PublishingChannelsNotice />);

    const region = screen.getByRole('region', { name: '답글과 게시물 올리기' });
    const items = within(region).getAllByRole('listitem');
    expect(items).toHaveLength(3);
    for (const item of items) {
      expect(within(item).getByText('승인 대기 중')).toBeTruthy();
      expect(within(item).getByText(/직접 게시/)).toBeTruthy();
    }
    expect(within(items[0]).getByText('구글 리뷰 답글')).toBeTruthy();
    expect(within(items[1]).getByText('인스타그램 게시물')).toBeTruthy();
    expect(within(items[2]).getByText('페이스북 게시물')).toBeTruthy();
  });

  it('리뷰 수신 연결과 답글 게시가 별개임을 한 번 밝힌다', () => {
    render(<PublishingChannelsNotice />);
    expect(screen.getAllByText(/리뷰를 받는 연결/)).toHaveLength(1);
  });

  it('안내일 뿐이므로 버튼, 입력 칸, 링크가 없다', () => {
    const { container } = render(<PublishingChannelsNotice />);
    expect(container.querySelectorAll('button, input, select, textarea, a')).toHaveLength(0);
  });
});
