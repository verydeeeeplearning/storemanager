import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { parseManagerContactReview } from '@/lib/manager-contact-review';
import { managerContactFixture } from '@/test/manager-contact-fixture';
import { DecisionReviewCard } from './DecisionReviewCard';

describe('DecisionReviewCard', () => {
  it('shows the exact current contact scope and separates approval from completion', () => {
    render(<DecisionReviewCard preview={parseManagerContactReview(managerContactFixture())} now="2026-10-05T07:30:00Z" />);
    expect(screen.getByText('거래 안내')).toBeTruthy();
    expect(screen.getByText(managerContactFixture().contact.message)).toBeTruthy();
    expect(screen.getByText(/수신자별 최초 1회 · 미응답 후속 최대 1회/)).toBeTruthy();
    expect(screen.getByText(/판단 v2 · 선택 v3 · 업무 v4/)).toBeTruthy();
    expect(screen.getByText(/발송·응답·근무 확정이 완료된 것은 아닙니다/)).toBeTruthy();
    expect(screen.getByRole('link', { name: '업무 확인' }).getAttribute('href')).toContain(managerContactFixture().manager_binding.subject_id);
  });
  it('shows changed purpose, recipients and message and requires another explicit review', () => {
    const old = managerContactFixture();
    const current = managerContactFixture();
    current.contact.purpose = 'advertisement';
    current.contact.message = '새 연락 문구';
    current.contact.recipient_ids = [current.contact.recipient_ids[1]];
    render(<DecisionReviewCard preview={parseManagerContactReview(current)} previous={parseManagerContactReview(old)} now="2026-10-05T07:30:00Z" />);
    expect(screen.getByText('연락 목적: 거래 안내 → 광고')).toBeTruthy();
    expect(screen.getByText(/수신자 범위가 바뀌었습니다/)).toBeTruthy();
    expect(screen.getByText(/연락 문구가 바뀌었습니다/)).toBeTruthy();
    expect(screen.getByText(/바뀐 내용을 읽고 새로 결정해야 합니다/)).toBeTruthy();
  });
  it('does not render old contact scope when current source access is unavailable', () => {
    render(<DecisionReviewCard preview={null} previous={parseManagerContactReview(managerContactFixture())} now="2026-10-05T07:30:00Z" />);
    expect(screen.getByText(/현재 연락 범위를 확인하지 못했습니다/)).toBeTruthy();
    expect(screen.queryByText(managerContactFixture().contact.message)).toBeNull();
    expect(screen.queryByText(/aaaaaaaa-aaaa/)).toBeNull();
  });
  it('shows expiry without implying the pending request was handled', () => {
    render(<DecisionReviewCard preview={parseManagerContactReview(managerContactFixture())} now="2026-10-05T10:00:00Z" />);
    expect(screen.getByText(/검토 기한이 지났습니다/)).toBeTruthy();
  });

  it('distinguishes seconds within one minute and states included start, excluded end and exact review deadline', () => {
    const source = managerContactFixture();
    source.contact.window_start = '2026-10-05T08:00:05+00:00';
    source.contact.window_end = '2026-10-05T08:00:45+00:00';
    source.review_expires_at = '2026-10-05T08:00:30+00:00';
    render(<DecisionReviewCard preview={parseManagerContactReview(source)} now="2026-10-05T07:30:00Z" />);
    expect(screen.getByText('2026년 10월 5일 17:00:05')).toBeTruthy();
    expect(screen.getByText('2026년 10월 5일 17:00:45')).toBeTruthy();
    expect(screen.getByText('2026년 10월 5일 17:00:30')).toBeTruthy();
    expect(screen.getByText(/시작 포함 · 종료 제외/)).toBeTruthy();
    expect(screen.getByText(/검토 기한 직전까지/)).toBeTruthy();
  });

  it('preserves exact public microseconds and ISO strings in time elements', () => {
    const source = managerContactFixture();
    source.contact.window_start = '2026-10-05T08:00:05.000001+00:00';
    source.contact.window_end = '2026-10-05T08:00:05.999999+00:00';
    source.review_expires_at = '2026-10-05T08:00:05.123456+00:00';
    const publicBefore = JSON.stringify(source);
    const { container } = render(<DecisionReviewCard preview={parseManagerContactReview(source)} now="2026-10-05T07:30:00Z" />);
    expect(screen.getByText('2026년 10월 5일 17:00:05.000001')).toBeTruthy();
    expect(screen.getByText('2026년 10월 5일 17:00:05.999999')).toBeTruthy();
    expect(screen.getByText('2026년 10월 5일 17:00:05.123456')).toBeTruthy();
    expect([...container.querySelectorAll('time')].map((element) => element.dateTime)).toEqual([
      source.contact.window_start, source.contact.window_end, source.review_expires_at,
    ]);
    expect(JSON.stringify(source)).toBe(publicBefore);
    expect(container.textContent).toContain('한국 시간');
  });
});
