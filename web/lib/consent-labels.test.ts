import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { CONSENT_TERMS } from '@/lib/consent-terms';

/**
 * 🔒 **`B1a` 가 만든 동의는 `E5c` 설정 화면에서도 이름이 있어야 한다.**
 *
 * `ConsentSurface` 의 `PURPOSE_LABEL` 은 모르는 `purpose` 를 만나면 **코드를 그대로**
 * 내보낸다(`?? item.purpose`). 그건 오류가 아니라 **누락**이라 렌더도 성공하고 타입체크도
 * 통과한다 — `/store` 가 점주에게 "F01" 을 보여 주던 것과 같은 형태다. 한쪽에서 목적을
 * 늘리고 다른 쪽 라벨을 잊는 것을 여기서 막는다.
 */
describe('동의 목적 라벨', () => {
  const SOURCE = readFileSync(join(process.cwd(), 'components/ConsentSurface.tsx'), 'utf8');

  it('열거가 비어 있지 않다', () => {
    expect(CONSENT_TERMS.length).toBeGreaterThan(0);
    expect(SOURCE).toContain('PURPOSE_LABEL');
  });

  it('가입 동의 목적이 전부 라벨을 갖는다', () => {
    const missing = CONSENT_TERMS.map((term) => term.purpose).filter(
      (purpose) => !SOURCE.includes(`${purpose}:`),
    );
    expect(missing, 'ConsentSurface 의 PURPOSE_LABEL 에 없는 목적').toEqual([]);
  });
});
