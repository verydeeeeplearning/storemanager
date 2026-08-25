/**
 * 우측 상세 패널 계약 (PLAN_55 Phase C10 · 정본 `.dpane` / `.dov`).
 *
 * 🔴 **정본 16화면 중 8화면이 master-detail 인데 우리는 0이었다**(실측 2026-08-25).
 * 목록에서 항목을 고르면 옆에서 근거·이력·조치가 함께 보이는 것이 웹에 대량·정밀 작업을
 * 위임한 이유인데(`41` §2), 우리는 매번 화면을 통째로 갈아 끼우고 있었다.
 *
 * 🔒 **화면마다 따로 만들지 않는다.** 8화면이 공유하는 자리라 화면별로 붙이면 절반이
 *    누락되고, 그 절반은 *"이 화면은 원래 상세가 없다"* 로 읽힌다.
 */
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { DetailPane } from './DetailPane';

function walkTsx(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) walkTsx(path, out);
    else if (name.endsWith('.tsx') && !name.includes('.test.')) out.push(path);
  }
  return out;
}

describe('DetailPane', () => {
  it('제목과 본문을 싣는다', () => {
    render(
      <DetailPane title="11월 2주 근무표 확정 요청">
        <p>직원 6명 · 기한 오늘 18:00</p>
      </DetailPane>,
    );
    expect(screen.getByText('11월 2주 근무표 확정 요청')).toBeTruthy();
    expect(screen.getByText('직원 6명 · 기한 오늘 18:00')).toBeTruthy();
  });

  it('🔒 좁은 프리셋용 여닫이가 있고 기본은 닫혀 있다', () => {
    // 1024·1280 에는 상주할 폭이 없다. 정본은 그 프리셋에서 **전체화면 전환**으로 바꾼다.
    // 기본이 열림이면 좁은 화면에서 목록이 처음부터 가려진다.
    const { container } = render(<DetailPane title="상세"><p>본문</p></DetailPane>);
    const pane = container.querySelector('.pos-detail');
    expect(pane, '.pos-detail 이 없다').toBeTruthy();
    expect((pane as Element).getAttribute('data-open')).toBe('false');
    expect(screen.getByRole('button', { name: /상세 열기/ })).toBeTruthy();
  });

  it('여닫이를 누르면 열린다', () => {
    const { container } = render(<DetailPane title="상세"><p>본문</p></DetailPane>);
    fireEvent.click(screen.getByRole('button', { name: /상세 열기/ }));
    expect(container.querySelector('.pos-detail')?.getAttribute('data-open')).toBe('true');
    // 🔒 닫는 길이 있어야 한다 — 좁은 프리셋에서 열리면 목록을 통째로 가린다.
    //    그리고 그 길은 **하나뿐**이어야 한다. 여는 버튼이 "상세 닫기" 로 바뀌면
    //    같은 이름의 버튼이 둘이 되고 스크린리더에서 구별되지 않는다.
    expect(screen.getAllByRole('button', { name: /닫기/ })).toHaveLength(1);
    expect(screen.queryByRole('button', { name: /상세 열기/ })).toBeNull();
  });

  it('🔒 내용이 없으면 아무것도 그리지 않는다 — 빈 패널이 폭을 먹지 않는다', () => {
    // 상세가 없는 화면에서 빈 컬럼이 서면 본문이 그만큼 좁아지고, 사용자는 그 자리가
    // 무엇인지 알 수 없다. "선택하세요" 안내조차 없는 빈 면은 고장으로 읽힌다.
    const { container } = render(<DetailPane title="상세">{null}</DetailPane>);
    expect(container.querySelector('.pos-detail')).toBeNull();
  });

  it('🔴 소비자를 센다 — 슬롯만 파고 아무도 안 쓰는 상태를 막는다', () => {
    // 🔒 미완을 문서가 아니라 **센서**로 적는다(`register-gaps-as-sensors`). 슬롯만 파고
    //    아무도 안 쓰는 상태가 조용히 유지되는 것이 Phase 3 에서 실제로 벌어진 일이다
    //    (프리미티브 9종 중 7종 소비자 0).
    //
    // 🔴 **이 센서는 한 번 스스로 실명할 뻔했다.** 처음에는 `app/` 만 훑었는데, 첫
    //    소비자(C9 사고·문의 상세)가 `components/CaseDetailShell.tsx` 에 붙었다 —
    //    라우트가 셸을 부르고 셸이 `AppShell` 을 부르는 구조라 `app/` 에는 `detail={`
    //    가 영영 안 나타난다. 위치로 대상을 찾는 센서는 리팩터 때 정확히 빗나간다
    //    (`refactor-blinds-the-sensor`). 그래서 **셸이 사는 곳까지** 훑는다.
    //
    //    정본 대응: W-TODAY · W-CARD · W-SCHED · W-ATT · W-MARGIN · W-INV · W-GRANT · W-INQ (8화면)
    const shell = readFileSync(join(process.cwd(), 'components/AppShell.tsx'), 'utf8');
    expect(shell, 'AppShell 이 detail 슬롯을 갖고 있어야 한다').toContain('detail?: ReactNode');

    const files = [
      ...walkTsx(join(process.cwd(), 'app')),
      ...walkTsx(join(process.cwd(), 'components')),
    ];
    const consumers = files
      .filter((file) => !file.endsWith('AppShell.tsx') && !file.includes('.test.'))
      .filter((file) => /\bdetail=\{/.test(readFileSync(file, 'utf8')))
      .map((f) => f.replace(process.cwd(), '').replace(/\\/g, '/'));

    // 🔒 **개수 단언**이다. 0 이면 슬롯이 장식이고, 줄어들면 누군가 배선을 걷어낸 것이다.
    //    C1~C8 이 붙을 때마다 이 숫자가 오르며, 오르는 것은 손으로 확인하고 적는다.
    expect(consumers.length, `DetailPane 소비자: ${consumers.join(' · ')}`).toBeGreaterThanOrEqual(
      1,
    );
    expect(consumers, 'C9 상세 셸이 소비자 목록에서 사라졌다').toContain(
      '/components/CaseDetailShell.tsx',
    );

    // 🔒 양성 대조 — 열거가 공허하지 않다. 파일을 실제로 읽고 있다.
    expect(files.length).toBeGreaterThan(40);
  });

  it('🔒 셸에 자기 존재를 알린다 — 컬럼 수는 셸이 정한다', () => {
    // 패널이 스스로 폭을 잡으면 레일·본문과 합이 안 맞는다. 존재만 알리고
    // `grid-template-columns` 는 `.pos-shell[data-detail]` 이 정한다.
    const { container } = render(<DetailPane title="상세"><p>본문</p></DetailPane>);
    expect(container.querySelector('.pos-detail')?.getAttribute('data-pane')).toBe('detail');
  });
});
