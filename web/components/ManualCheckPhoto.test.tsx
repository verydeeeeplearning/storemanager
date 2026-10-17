/**
 * 점검 사진 열람 (P71-F016).
 *
 * 점주는 판정하기 전에 사진 원본을 볼 수 있어야 한다. 사진은 누를 때만 불러온다. 목록의
 * 모든 행이 한 번에 원본을 내려받으면 느리고, 열람 기록의 의미도 흐려진다.
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { ManualCheckPhoto } from './ManualCheckPhoto';

const CHECK = '4f2b0a11-8c3d-4e6f-9a0b-1c2d3e4f5a6b';

describe('ManualCheckPhoto', () => {
  it('does not load the image until the button is pressed', () => {
    const { container } = render(<ManualCheckPhoto checkId={CHECK} label="마감 사진" />);
    expect(container.querySelector('img')).toBeNull();
    expect(screen.getByRole('button', { name: /사진 보기/ })).toBeTruthy();
  });

  it('shows the photo from the same-origin BFF path after the press', () => {
    const { container } = render(<ManualCheckPhoto checkId={CHECK} label="마감 사진" />);

    fireEvent.click(screen.getByRole('button', { name: /사진 보기/ }));

    const image = container.querySelector('img');
    expect(image?.getAttribute('src')).toBe(`/api/manual-checks/${CHECK}/photo`);
    expect(image?.getAttribute('alt')).toBe('마감 사진 점검 사진');
    expect(screen.getByRole('button', { name: /사진 닫기/ })).toBeTruthy();
  });

  it('says so when the photo cannot be loaded instead of leaving a broken image', () => {
    const { container } = render(<ManualCheckPhoto checkId={CHECK} label="마감 사진" />);
    fireEvent.click(screen.getByRole('button', { name: /사진 보기/ }));

    fireEvent.error(container.querySelector('img') as HTMLImageElement);

    expect(container.querySelector('img')).toBeNull();
    expect(screen.getByRole('status').textContent).toContain('사진을 불러오지 못했습니다');
  });

  it('renders a plain note when the evidence has no photo', () => {
    const { container } = render(<ManualCheckPhoto checkId={CHECK} label="마감 사진" hasPhoto={false} />);
    expect(container.querySelector('button')).toBeNull();
    expect(container.textContent).toContain('사진이 없습니다');
  });
});
