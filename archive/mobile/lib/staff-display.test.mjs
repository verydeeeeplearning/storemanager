import assert from 'node:assert/strict';
import test from 'node:test';
import {
  EARLY_LEAVE_REASON_HINT,
  INPUT_ERROR_FALLBACK,
  apiErrorMessage,
  inputErrorMessage,
  clockLabel,
  formatApiTimestamp,
  isOfflineFailure,
  taskDetail,
} from './staff-display.ts';

test('detects the offline failure shape fetch actually throws', () => {
  assert.equal(isOfflineFailure(new TypeError('Network request failed')), true);
  assert.equal(isOfflineFailure(new Error('500')), false);
  assert.equal(isOfflineFailure('boom'), false);
});

test('does not invent a deadline when there is none', () => {
  // 🔒 마감 없음을 "지금 마감"처럼 그리면 직원이 잘못 움직인다.
  assert.equal(taskDetail(null), '완료하면 운영 현황에 즉시 반영됩니다.');
  assert.equal(taskDetail(undefined), '완료하면 운영 현황에 즉시 반영됩니다.');
  assert.equal(taskDetail(''), '완료하면 운영 현황에 즉시 반영됩니다.');
});

test('does not invent a time when the deadline cannot be parsed', () => {
  assert.equal(taskDetail('not-a-date'), '마감 시간이 등록되어 있습니다.');
});

test('formats a real deadline as a time', () => {
  const detail = taskDetail('2026-08-16T09:30:00Z');
  assert.ok(detail.endsWith('까지'), detail);
  assert.ok(!detail.includes('NaN'), detail);
});

test('labels every clock state, and unknown states read as not-yet', () => {
  assert.equal(clockLabel('clocked_in'), '근무 중');
  assert.equal(clockLabel('clocked_out'), '퇴근 완료');
  assert.equal(clockLabel('not_clocked_in'), '출근 전');
  // 🔒 모르는 상태를 "근무 중"으로 그리면 출근하지 않은 사람이 출근한 것처럼 보인다.
  assert.equal(clockLabel('something_new'), '출근 전');
});

test('returns the raw value when a timestamp cannot be parsed', () => {
  // 🔒 그럴듯한 거짓 시각보다 이상한 원문이 낫다.
  assert.equal(formatApiTimestamp('garbage'), 'garbage');
});

test('formats a real timestamp', () => {
  const shown = formatApiTimestamp('2026-08-16T09:30:00Z');
  assert.ok(!shown.includes('NaN'), shown);
  assert.notEqual(shown, '2026-08-16T09:30:00Z');
});

test('translates the opaque server code into the action the staff must take', () => {
  assert.equal(apiErrorMessage('invalid_or_incomplete_input', 422), EARLY_LEAVE_REASON_HINT);
});

test('passes other server messages through instead of inventing one', () => {
  assert.equal(apiErrorMessage('근무 기록을 찾을 수 없습니다.', 404), '근무 기록을 찾을 수 없습니다.');
});

test('falls back to the status when the server said nothing', () => {
  assert.equal(apiErrorMessage(undefined, 503), '운영 API가 503로 응답했습니다.');
});

test('shows a thrown Error message to the user', () => {
  assert.equal(inputErrorMessage(new Error('사유를 입력해 주세요.')), '사유를 입력해 주세요.');
});

test('🔒 does not show a non-Error throw value to the user', () => {
  // 문자열·객체를 던진 경우 무엇이 들어 있을지 모른다 — 그대로 화면에 실으면 안 된다.
  assert.equal(inputErrorMessage('token=SECRET'), INPUT_ERROR_FALLBACK);
  assert.equal(inputErrorMessage({ store: '성수점' }), INPUT_ERROR_FALLBACK);
  assert.equal(inputErrorMessage(undefined), INPUT_ERROR_FALLBACK);
});
