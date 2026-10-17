import { describe, expect, it } from 'vitest';

import { parseIndustryOptions } from './onboarding-industries';

/**
 * 업종 선택지 파서 (P71-F052).
 *
 * 🔒 선택지는 서버 카탈로그가 정한다. 화면이 따로 들고 있는 목록은 없고, 이 파서는 서버가
 *    준 모양을 그대로 통과시키되 **모양이 틀리면 전체를 버린다**(부분 렌더링 금지).
 */
describe('parseIndustryOptions', () => {
  it('서버 응답의 value 와 label 을 그대로 돌려준다', () => {
    expect(
      parseIndustryOptions({ items: [{ value: 'cafe', label: '카페' }] }),
    ).toEqual([{ value: 'cafe', label: '카페' }]);
  });

  it('선택지가 없으면 빈 배열이다(업종 카탈로그가 비어 있는 정상 상태)', () => {
    expect(parseIndustryOptions({ items: [] })).toEqual([]);
  });

  it.each([
    ['null', null],
    ['items 없음', {}],
    ['items 가 배열이 아님', { items: 'cafe' }],
    ['value 없음', { items: [{ label: '카페' }] }],
    ['label 없음', { items: [{ value: 'cafe' }] }],
    ['빈 value', { items: [{ value: '', label: '카페' }] }],
    ['하나라도 틀리면 전체', { items: [{ value: 'cafe', label: '카페' }, { value: 3, label: 'x' }] }],
  ])('%s 이면 null 이다', (_name, payload) => {
    expect(parseIndustryOptions(payload)).toBeNull();
  });

  it('중복 value 는 거절한다(같은 값이 두 번 보이면 어느 쪽을 골랐는지 알 수 없다)', () => {
    expect(
      parseIndustryOptions({
        items: [
          { value: 'cafe', label: '카페' },
          { value: 'cafe', label: '커피' },
        ],
      }),
    ).toBeNull();
  });
});
