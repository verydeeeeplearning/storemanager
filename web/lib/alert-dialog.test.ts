import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * `role="alertdialog"` 에는 **임자가 하나** (PLAN_59 Phase 9 · 리뷰 D-12).
 *
 * 🔴 실측: 그 역할을 선언한 `<section>` 이 둘이었는데 **둘 다 나타날 때 포커스를 받지
 *    않았다.** `alertdialog` 은 `alert` 과 달리 암묵적 live 영역이 아니라 *"포커스를
 *    받는다"* 는 전제로 안내되는 역할이라, 포커스가 안 가면 낭독기에는 **아무 일도
 *    일어나지 않은 것**이 된다(WCAG 2.2 A 4.1.2).
 *
 * ⚠️ **리뷰는 하나만 찾았다.** 다른 하나(`ApprovalQueue` 의 일괄 결정 확인)는 실제로
 *    띄우려면 승인을 눌러야 해서 그 회차에 닿지 못했다 — 그리고 그것이 이 센서가 문서가
 *    아니라 **코드**여야 하는 이유다. 셋째가 생기면 여기서 빨개진다
 *    ([[sync-list-cannot-count-itself]] — 목록 말고 소비자에서 역추적).
 */

function tsxFiles(): string[] {
  const out: string[] = [];
  const stack = ['app', 'components'];
  while (stack.length > 0) {
    const dir = stack.pop() as string;
    for (const entry of readdirSync(join(process.cwd(), dir), { withFileTypes: true })) {
      const rel = `${dir}/${entry.name}`;
      if (entry.isDirectory()) {
        stack.push(rel);
        continue;
      }
      if (rel.endsWith('.tsx') && !rel.includes('.test.')) out.push(rel);
    }
  }
  return out.sort();
}

const OWNER = 'components/AlertDialogSection.tsx';

describe('인라인 확인 블록', () => {
  const declarers = tsxFiles().filter((file) =>
    readFileSync(join(process.cwd(), file), 'utf8').includes('role="alertdialog"'),
  );

  it('🔴 그 역할을 손으로 다는 곳이 임자뿐이다', () => {
    expect(
      declarers,
      '`role="alertdialog"` 를 직접 다는 곳이 늘었다 — `AlertDialogSection` 을 쓰면 포커스와 `Esc` 가 따라온다',
    ).toEqual([OWNER]);
  });

  it('🔒 임자가 실제로 포커스를 옮긴다', () => {
    const source = readFileSync(join(process.cwd(), OWNER), 'utf8');
    expect(source, '포커스를 받을 수 없다 — tabIndex 가 없다').toContain('tabIndex={-1}');
    expect(source, '나타날 때 포커스를 옮기지 않는다').toContain('ref.current?.focus()');
  });

  it('🔒 임자를 쓰는 곳이 있다 — 소비자 없는 컴포넌트는 아무 일도 안 한다', () => {
    const users = tsxFiles().filter(
      (file) =>
        file !== OWNER && readFileSync(join(process.cwd(), file), 'utf8').includes('<AlertDialogSection'),
    );
    expect(users.length, 'AlertDialogSection 을 부르는 곳이 없다').toBeGreaterThanOrEqual(2);
  });

  it('🔴 `aria-modal` 을 달지 않는다 — 가두지 않으면서 그렇다고 말하면 거짓말이다', () => {
    /*
      🔒 이 블록들은 포커스를 가두지 않고 뒤 내용을 감추지도 않는 **인라인** 확인이다.
         `aria-modal="true"` 는 낭독기에게 *"이 밖은 없는 셈 치라"* 고 말하는 것이라,
         사실이 아닌 것을 선언하면 그 밖의 내용이 통째로 안 읽힌다. 리뷰가 *"`aria-modal`
         이 없다"* 고 적었지만, 없는 것이 옳다 — 더할 것은 **포커스**였다.
    */
    const source = readFileSync(join(process.cwd(), OWNER), 'utf8');
    /*
      ⚠️ `<section` 만으로 잡으면 **이 파일의 설명문**이 먼저 걸린다 — 머리말이 그 낱말을
         쓰고 있기 때문이다([[grep-shaped-conclusions]] 다섯째 형태: 설명은 대상 안에 산다).
         실제로 그렇게 한 번 빨개졌다. `ref={ref}` 로 **진짜 태그**를 집는다.
    */
    const openingTag = source.match(/<section\s+ref=\{ref\}[\s\S]*?>/)?.[0] ?? '';
    expect(openingTag, '여는 태그를 못 찾았다').toContain('role="alertdialog"');
    expect(openingTag, 'aria-modal 을 달았다').not.toContain('aria-modal');
  });
});
