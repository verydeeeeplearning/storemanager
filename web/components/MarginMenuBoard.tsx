'use client';

import { useState } from 'react';

import { Donut, ParetoList, Quadrant } from '@/components/ui/charts';
import { DataTable } from '@/components/ui/primitives';
import { marginQuadrant, pareto, type MarginLine } from '@/lib/margin-analysis';
import type { MarginAnalysisContext } from '@/lib/margin-analysis';
import { costBasisLabel, evidenceRefLabel, marginZoneLabel } from '@/lib/feature-vocab';

/**
 * 메뉴별 마진 — 표 + 순위 + 사분면 + **클릭했을 때 한 잔의 원가 구성** (PLAN_56 Phase 2).
 *
 * ## 🔴 무엇이 없었나
 *
 * 표에 열이 **둘**(마진·마진율)뿐이라 *"왜 이 메뉴가 나쁜가"* 에 답할 수 없었다 —
 * 적게 팔려서인지, 개당 원가가 높아서인지, 판매가가 낮아서인지가 **전부 다른 처방**인데
 * 백엔드는 그 셋을 줄마다 이미 보내고 있었다(실측 2026-08-25).
 *
 * ## 🔒 도넛은 여기서만 옳다 (PLAN_56 §0.4.1)
 *
 * 메뉴 **여럿을 비교**하는 데 파이를 쓰면 안 된다 — 각도는 근접값에 약해서 62.5% 와
 * 61.8% 가 2.5° 차이다. 대신 **한 잔의 원가 구성**은 전체(판매가)가 자명하게 100% 이고
 * 조각이 배타적이라 파이의 전제가 성립한다. 그래서 비교는 표·파레토·사분면이 맡고,
 * 도넛은 **한 줄을 눌렀을 때만** 나온다.
 *
 * ⚠️ **조각 수는 입력이 정한다.** 변동비를 안 넣은 메뉴는 둘(재료비·마진)이라
 *    `Donut` 이 스스로 막대로 떨어지고, 넣으면 **넷~다섯**이 되어 원이 된다(PLAN_56 Phase 3).
 *
 * 🔒 **상세를 `DetailPane`(우측 상주 패널)에 넣지 않았다.** 그쪽은 셸 그리드와 결합돼
 *    있고, 이 화면은 바로 그 그리드에서 표가 통째로 사라지는 결함을 막 고친 자리다
 *    (`[[overflow-hidden-eats-the-grid-track]]`). 시연 직전에 레이아웃 위험을 새로
 *    만들지 않는다 — 표 바로 아래 펼침이 같은 일을 하고 되돌리기도 쉽다.
 */
export function MarginMenuBoard({ margin }: { margin: MarginAnalysisContext }) {
  const [openId, setOpenId] = useState<string | null>(null);
  const lines = margin.lines;
  if (lines.length === 0) return null;

  const open = lines.find((line) => line.id === openId) ?? null;
  const ranked = pareto(lines);
  const quadrant = marginQuadrant(lines);

  return (
    <section className="margin-board" aria-labelledby="margin-board-title">
      <h2 id="margin-board-title" className="pending-wiring-what">
        메뉴별 마진
      </h2>

      <DataTable
        caption="메뉴별 마진"
        columns={[
          { key: 'name', header: '메뉴' },
          { key: 'units', header: '판매량', numeric: true, align: 'right', width: '84px' },
          { key: 'price', header: '판매가', numeric: true, align: 'right', width: '96px' },
          { key: 'unitCost', header: '개당 재료비', numeric: true, align: 'right', width: '112px' },
          { key: 'sales', header: '매출', numeric: true, align: 'right', width: '112px' },
          { key: 'cost', header: '재료비', numeric: true, align: 'right', width: '112px' },
          { key: 'margin', header: '마진', numeric: true, align: 'right', width: '112px' },
          { key: 'rate', header: '마진율', numeric: true, align: 'right', width: '88px' },
          /* 🔴 변동비를 안 넣은 줄은 이 두 칸이 **빈다**. 0원을 적으면 그 메뉴는
             "포장비가 안 드는 메뉴" 가 되고, 그 표의 이익은 실제보다 커 보인다. */
          { key: 'contribution', header: '공헌이익', numeric: true, align: 'right', width: '112px' },
          { key: 'contributionRate', header: '공헌이익률', numeric: true, align: 'right', width: '100px' },
          { key: 'zone', header: '구역', width: '96px' },
          // 🔒 파이를 여는 **유일한** 입구다 — 12열 표가 가로로 밀리면 이것이 먼저 사라진다.
          { key: 'act', header: '원가 구성', align: 'right', width: '112px', sticky: 'right' },
        ]}
        rows={lines.map((line) => ({
          id: line.id,
          selected: line.id === openId,
          cells: {
            // 🔒 이름은 굵게 — `FeatureViewPanel` 이 그리는 표 6장이 전부 그렇다.
            //    여기만 평문이면 열 개 사이에서 행의 주어가 눈에 안 걸린다.
            name: <b>{line.name}</b>,
            units: `${line.unitsSold.toLocaleString('ko-KR')}개`,
            price: won(line.sellPrice),
            unitCost: won(line.unitCost),
            sales: won(line.sales),
            cost: won(line.ingredientCost),
            margin: won(line.margin),
            rate: `${(line.rate * 100).toFixed(1)}%`,
            contribution: line.contribution === null ? blank : won(line.contribution),
            contributionRate: line.contributionRate === null ? blank : rate(line.contributionRate),
            zone: <span className={zoneClass(line)}>{marginZoneLabel(line.zone)}</span>,
            act: (
              <span className="tbl-act">
                <button
                  type="button"
                  className="button secondary"
                  aria-expanded={line.id === openId}
                  aria-label={`${line.name} 원가 구성 ${line.id === openId ? '접기' : '펼치기'}`}
                  onClick={() => setOpenId(line.id === openId ? null : line.id)}
                >
                  {line.id === openId ? '접기' : '펼치기'}
                </button>
              </span>
            ),
          },
        }))}
      />

      {open ? <MarginLineDetail line={open} /> : null}

      {ranked.length > 1 ? (
        <div className="margin-board-rank">
          <h3 className="pending-wiring-what">마진을 만드는 순서</h3>
          <ParetoList
            label="마진 기여 순위"
            items={ranked.map((row) => ({
              key: row.line.id,
              label: row.line.name,
              value: row.line.margin,
              tone: 'done' as const,
            }))}
          />
          {/* 🔴 "80%" 는 관례값이지 **관측값이 아니다.** 실제 누적을 적는다. */}
          <p className="reg-hint">
            점선 위 {cutoffIndex(ranked) + 1}개가 오늘 마진의{' '}
            {Math.round((ranked[cutoffIndex(ranked)]?.cumulative ?? 0) * 100)}% 를 만듭니다.
          </p>
        </div>
      ) : null}

      {quadrant ? (
        <div className="margin-board-quadrant">
          <h3 className="pending-wiring-what">많이 팔리나 · 많이 남나</h3>
          <Quadrant
            label="판매량과 마진율"
            points={quadrant}
            xLabel="판매량"
            yLabel="마진율"
          />
          <p className="reg-hint">
            오른쪽 위는 많이 팔리고 많이 남는 메뉴, 왼쪽 아래는 둘 다 낮은 메뉴입니다.
          </p>
        </div>
      ) : null}
    </section>
  );
}

/** 한 잔의 원가 구성 — 여기가 도넛의 자리다(§0.4.1). */
function MarginLineDetail({ line }: { line: MarginLine }) {
  return (
    <div className="margin-line-detail" data-testid="margin-line-detail">
      <h3 className="pending-wiring-what">{line.name} 한 잔</h3>
      <Donut
        label={`${line.name} 1잔 원가 구성`}
        total={line.sellPrice}
        parts={unitCostParts(line)}
        centerValue={rate(line.contributionRate ?? line.rate)}
        centerLabel={line.contributionRate === null ? '마진율' : '공헌이익률'}
      />
      {/*
        🔴 **적자 메뉴는 원으로 못 그린다.** 조각이 음수면 "전체가 100%" 라는 도넛의
           전제가 깨져 `Donut` 이 `null` 을 낸다 — 그 침묵을 그대로 두면 화면에 아무것도
           없는 것이 *"문제 없음"* 으로 읽힌다. 그래서 말로 대신한다.
      */}
      {unitContribution(line) !== null && unitContribution(line)! < 0 ? (
        <p className="margin-line-loss">
          한 잔 팔 때마다 <strong>{won(Math.abs(unitContribution(line)!))}</strong>씩 손해입니다 —
          재료비 {won(line.unitCost)} 에 부자재·포장 {won(line.variableCost ?? 0)} 이 더 나갑니다.
        </p>
      ) : null}
      {/*
        🔴 **원시 UUID 가 화면에 떠 있었다** — `menu_cost:c93d3fef-…` (실측 캡처).
           같은 규칙이 이 레포에 이미 있었다(`marginFieldLabel`): 행 id 는 점주에게
           의미가 없으므로 문장에 싣지 않는다. `evidenceRefLabel` 이 그 자리를 맡는다.

        ⚠️ `기준` 과 `근거` 는 다른 질문에 답한다 — 기준은 *어떻게 계산했나*,
           근거는 *어느 기록에서 왔나*다. `cost_input_ref` 는 basis 가 무엇이든 항상
           `menu_cost:` 로 오므로(`finance.py:704`) 둘이 어긋나 보이면 안 된다.
      */}
      <dl className="margin-line-refs">
        <div>
          <dt>원가 기준</dt>
          <dd>{costBasisLabel(line.costBasis)}</dd>
        </div>
        <div>
          <dt>원가 근거</dt>
          <dd>{evidenceRefLabel(line.costRef)}</dd>
        </div>
        <div>
          <dt>매출 근거</dt>
          <dd>{line.salesRefs.length === 0 ? '기록 없음' : `${line.salesRefs.length}건`}</dd>
        </div>
        {/* 🔴 **빈칸을 침묵으로 두지 않는다** — 왜 공헌이익 칸이 비었는지 여기서 말한다. */}
        <div>
          <dt>부자재·포장</dt>
          <dd>{line.variableCost === null ? '아직 입력 없음' : won(line.variableCost)}</dd>
        </div>
      </dl>
    </div>
  );
}

/** 누적이 80% 를 처음 넘는 줄 — `ParetoList` 가 점선을 긋는 그 줄이다. */
function cutoffIndex(rows: readonly { cumulative: number }[]): number {
  const found = rows.findIndex((row) => row.cumulative >= 0.8);
  return found < 0 ? rows.length - 1 : found;
}

function won(value: number): string {
  return `${value.toLocaleString('ko-KR')}원`;
}

function rate(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}

/**
 * 🔴 **비었다는 것을 보이게 적는다.** 빈 문자열을 넣으면 칸이 사라진 것처럼 보이고,
 *    0원을 넣으면 없는 사실을 그린다. 이 레포의 다른 표들이 쓰는 것과 같은 기호다.
 */
const blank = '—';

/**
 * 한 잔의 구성 조각.
 *
 * 🔒 **합은 판매가와 정확히 같아야 한다** — `Donut` 이 어긋난 구성을 **거부**한다.
 *    그래서 마지막 조각은 빼기로 구하고, 줄 합계를 판매량으로 나누지 않는다(반올림 두 번).
 */
function unitCostParts(line: MarginLine) {
  const ingredient = { key: 'ingredient', label: '재료비', value: line.unitCost, tone: 'wait' as const };
  const parts = line.variableCostBreakdown;
  if (!parts) {
    return [
      ingredient,
      { key: 'margin', label: '마진', value: line.sellPrice - line.unitCost, tone: 'done' as const },
    ];
  }
  return [
    ingredient,
    { key: 'packaging', label: '포장비', value: parts.packaging, tone: 'user' as const },
    { key: 'supplies', label: '부자재비', value: parts.supplies, tone: 'policy' as const },
    { key: 'other', label: '기타 변동비', value: parts.other, tone: 'sys' as const },
    {
      key: 'contribution',
      label: '공헌이익',
      value: line.sellPrice - line.unitCost - parts.packaging - parts.supplies - parts.other,
      tone: 'done' as const,
    },
  ];
}

/** 한 잔당 공헌이익. ⚠️ 변동비 입력이 없으면 `null` — 마진과 같은 값이 아니다. */
function unitContribution(line: MarginLine): number | null {
  return line.variableCost === null ? null : line.sellPrice - line.unitCost - line.variableCost;
}

/** 🔒 구역은 배지 색으로도 말한다 — 표를 훑는 눈이 글자보다 색을 먼저 본다. */
function zoneClass(line: MarginLine): string {
  const tone = line.zone === 'loss' ? 'error' : line.zone === 'thin' ? 'wait' : 'done';
  return `state-badge state-badge--${tone}`;
}
