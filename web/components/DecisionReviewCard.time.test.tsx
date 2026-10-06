import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';

import { DecisionReviewCard } from '@/components/DecisionReviewCard';
import { parseManagerContactReview } from '@/lib/manager-contact-review';
import { managerContactFixture } from '@/test/manager-contact-fixture';

function v2(at: string) {
  const old = managerContactFixture();
  return { ...old, schema_version: 2, contact: { ...old.contact, followup_at: at } };
}

it('shows the exact reviewed followup instant in Korea time and changed-time re-review', () => {
  const value = v2('2026-10-05T08:30:05.123456+00:00');
  const previous = v2('2026-10-05T08:29:05.123456+00:00');
  const { container } = render(<DecisionReviewCard preview={parseManagerContactReview(value)} previous={parseManagerContactReview(previous)} now="2026-10-05T07:30:00Z" />);
  expect(screen.getByText('후속 문의 시각')).toBeTruthy();
  expect(screen.getByText('2026년 10월 5일 17:30:05.123456')).toBeTruthy();
  expect(screen.getByText('후속 문의 시각이 바뀌었습니다.')).toBeTruthy();
  expect(screen.getByText(/응답한 직원에게는 다시 문의하지 않습니다/)).toBeTruthy();
  expect([...container.querySelectorAll('time')].map((element) => element.dateTime)).toContain(value.contact.followup_at);
});

it('does not invent a followup instant for a legacy count-only approval', () => {
  render(<DecisionReviewCard preview={parseManagerContactReview(managerContactFixture())} now="2026-10-05T07:30:00Z" />);
  expect(screen.getByText(/후속 시각이 정해지지 않았습니다/)).toBeTruthy();
});
