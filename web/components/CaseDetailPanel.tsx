import Link from 'next/link';
import { BLOCKED } from '@/lib/hint-glyph';
import { BackLink } from '@/components/BackLink';

import { KeyValue, Timeline } from '@/components/ui/primitives';
import type { CaseDetail } from '@/lib/case-detail';
import { GrantDossierAttachments } from './GrantDossierAttachments';

/**
 * 사고·문의 **상세** 본문 (PLAN_54 C7 Phase 2 · PLAN_55 Phase C9).
 *
 * ## 🔴 왜 다시 손댔나 (실측 2026-08-25)
 *
 * 이 화면이 정본 대비 얇았던 이유는 **자료가 없어서가 아니었다.** 사실 8개도 기록 6줄도
 * 다 와 있었는데 셋 다 같은 모양으로 그려지고 있었다 — 문단이거나 자물쇠 목록.
 *
 * | 자료 | 정본 대응 | 종전 |
 * |---|---|---|
 * | `facts` | 라벨·값 표 | `<p><b>라벨</b> — 값</p>` × 8 |
 * | `timeline` | 시간 순 타임라인 | `gate-row` 목록 |
 * | `limits` | 곁다리 참조 | 본문 한가운데 |
 *
 * 🔴 특히 기록을 `gate-list` 로 그린 것은 **뜻이 반대**였다. `gate-row` 는 "잠김/열림"을
 *    말하는 관용구인데 기록은 잠금과 무관하고, 순서가 의미인데 순서 표시가 없었다.
 *
 * 🔒 **한계 목록을 접거나 숨기지 않는다.** 상세는 점주가 "이제 뭘 해야 하나" 를 정하는
 *    자리고, 그 판단은 *시스템이 무엇을 안 하는지*를 알아야 옳게 선다. 옮긴 것은
 *    **자리**지 존재가 아니다 — 오른쪽 상세 패널(`CaseDetailAside`)에서 계속 보인다.
 */
export function CaseDetailPanel({ detail, back }: { detail: CaseDetail; back: string }) {
  return (
    <>
      <section className={`pending-wiring${detail.dossier ? ' dossier-summary' : ''}`}>
        <p className="pending-wiring-what">
          {detail.kind} · {detail.state}
        </p>
        {/* 🔒 `KeyValue` 가 빈 값을 `—` 로 바꾼다. 빈칸을 남기면 점주는 그것을 "0" 이나
            "없음" 으로 읽는다 — 사고 화면에서 그건 가장 비싼 오해다. */}
        <div className="kv-list">
          {detail.facts.map((item) => (
            <KeyValue key={item.label} label={item.label} value={item.value} />
          ))}
        </div>
      </section>

      {detail.dossierDrafts?.map((draft) => (
        <section className="pending-wiring dossier-draft" key={draft.version}
          aria-labelledby={`dossier-draft-${draft.version}`}>
          <h2 className="pending-wiring-what" id={`dossier-draft-${draft.version}`}>
            검토할 초안 · {draft.version}판
          </h2>
          <p className="pending-wiring-owner">항목별 내용과 출처를 확인해 주세요. 문서 발췌는 원문 일부입니다.</p>
          {draft.fields.length === 0 ? (
            <p>이 초안의 항목별 내용을 확인할 수 없습니다. 새 준비실에서 다시 준비해 주세요.</p>
          ) : (
            <dl className="dossier-draft-fields">
              {draft.fields.map((field, index) => (
                <div key={`${field.label}-${index}`}>
                  <dt>{field.label}</dt>
                  <dd>
                    <p data-confirm={field.label}>{field.value ?? '내용을 표시할 수 없습니다'}</p>
                    <p className="dossier-draft-source">{field.source}</p>
                  </dd>
                </div>
              ))}
            </dl>
          )}
          {draft.conflictCount > 0 && <p>확인이 필요한 항목 {draft.conflictCount}개가 있습니다. 제출 전에 근거를 확인해 주세요.</p>}
          {draft.citations.length > 0 && <ul className="dossier-draft-citations">
            {draft.citations.map((url, index) => <li key={`${url}-${index}`}>
              <a href={url} target="_blank" rel="noopener noreferrer"
                aria-label={`공고 출처 ${index + 1} (새 창)`}>공고 출처 {index + 1}</a>
            </li>)}
          </ul>}
        </section>
      ))}

      {detail.dossier && detail.version !== null && !!detail.dossierDrafts?.length
        && <GrantDossierAttachments key={`${detail.id}:${detail.version}`} caseId={detail.id} version={detail.version} />}

      {detail.timeline.length > 0 && (
        <section className="pending-wiring">
          <p className="pending-wiring-what">기록</p>
          {/*
            🔒 **전부 `done` 이다.** 기록은 이미 일어난 일이라 "아직 아님" 이 없다.
               타임라인의 미완 표시는 예정된 다음 걸음을 그릴 때 쓰는 것이고, 여기에
               쓰면 지나간 일을 "안 한 일" 로 말하게 된다.
          */}
          <Timeline
            label={`${detail.kind} 기록`}
            items={detail.timeline.map((entry) => ({
              title: entry.value,
              detail: entry.label,
              done: true,
            }))}
          />
        </section>
      )}

      <BackLink href={back} label="목록" />
    </>
  );
}

/**
 * 상세 화면의 **곁다리** — 오른쪽 패널 내용 (PLAN_55 Phase C9).
 *
 * 🔴 **`DetailPane` 의 첫 소비자다.** Phase 3 에서 프리미티브 9종을 만들고 그중 7종이
 *    소비자 0건으로 남았던 일을 되풀이하지 않기 위해, 슬롯을 판 다음 걸음에서 바로
 *    꽂는다. `ui/DetailPane.test.tsx` 가 소비자 수를 센다.
 *
 * 🔒 **내용이 없으면 `null`.** 빈 패널이 서면 본문이 그만큼 좁아지고, 사용자는 그 자리가
 *    무엇인지 알 수 없다 — "선택하세요" 안내조차 없는 빈 면은 고장으로 읽힌다.
 */
export function CaseDetailAside({ detail }: { detail: CaseDetail }) {
  const hasLimits = detail.limits.length > 0;
  if (!hasLimits && !detail.sourceLink) return null;

  return (
    <>
      {hasLimits && (
        <section className="pending-wiring">
          <p className="pending-wiring-what">이 화면이 하지 않는 일</p>
          <ul className="gate-list">
            {detail.limits.map((limit) => (
              <li key={limit} className="gate-row" data-unlocked={false}>
                <div>
                  <span className="reg-hint">{BLOCKED} {limit}</span>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* 🔒 레포 밖으로 나가는 링크는 `Link` 가 아니라 `a` 다. `target="_blank"` 에는
          `rel="noopener noreferrer"` 를 함께 단다 — 없으면 새 탭이 `window.opener` 로
          이 페이지를 조작할 수 있다. */}
      {detail.sourceLink && (
        <section className="pending-wiring">
          <p className="pending-wiring-what">접수처</p>
          <p className="pending-wiring-owner">
            <a
              className="feature-item-source"
              href={detail.sourceLink.href}
              target="_blank"
              rel="noopener noreferrer"
              aria-label={`${detail.sourceLink.label} (새 창)`}
            >
              {detail.sourceLink.label}
              <span className="sr-only"> (새 창)</span>
            </a>
          </p>
        </section>
      )}
    </>
  );
}
