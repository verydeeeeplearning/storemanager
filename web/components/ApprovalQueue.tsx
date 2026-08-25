'use client';

import { useCallback, useEffect, useState, useTransition } from 'react';

import {
  decidability,
  decisionLabels,
  parseApprovalQueue,
  type ApprovalItem,
  type ApprovalQueue as Queue,
} from '@/lib/approval-queue';
import { displayTime } from '@/components/BriefingBoard';
import {
  consequenceOfWaiting,
  decisionRoleLabel,
  raisedByLabel,
  splitPreview,
  waitedFor,
} from '@/lib/approval-decision-context';
import { RISK_TIER_LABEL, label } from '@/lib/case-labels';
import { surfaces, type SurfaceKey } from '@/lib/surfaces';
import { BulkBar, DataTable } from '@/components/ui/primitives';

/**
 * 승인 검토함 — 새 셸 (PLAN_49 M4 잔여).
 *
 * 구 셸 `/approvals`(`SurfaceClient`)가 하던 일을 그대로 한다: 제안 채택·반려와 실행
 * 승인·반려. 옮기며 두 가지를 바꿨다.
 *
 * 1. **행마다 결정한다.** 구 표면은 "현재 선택" 하나를 옆 패널에서 결정하는 형태였다.
 *    무엇을 승인하는지와 버튼 사이가 멀수록 잘못 누르기 쉽다.
 * 2. **결정할 수 없는 항목은 버튼을 잠근다.** 근거 해시가 없는 항목은 눌러도 422 다
 *    (`lib/approval-queue.ts` 주석 참조).
 *
 * 🔒 **`/api/approvals` 를 통해 부른다.** 서버에서 FastAPI 를 직접 부르면 E2E 의
 *    `storeos_e2e_branch` 갈래(`approvals-empty`·`runtime-approval`)가 죽는다.
 */

type Props = { initialMessage?: string };

function surfaceTitle(kind: string): string {
  return Object.hasOwn(surfaces, kind) ? surfaces[kind as SurfaceKey].title : kind;
}

export function ApprovalQueue({ initialMessage = '' }: Props) {
  const [queue, setQueue] = useState<Queue | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [message, setMessage] = useState(initialMessage);
  /** 일괄 처리 선택. 결정 가능한 항목만 들어온다. */
  const [selected, setSelected] = useState<string[]>([]);
  /*
    🔒 **대기 시간의 기준 시각을 목록 단위로 한 번 고정한다.** 행마다 `new Date()` 를
       부르면 같은 표 안에서 "지금" 이 조금씩 달라지고, 그 어긋남은 재현이 안 된다.
    ⚠️ 목록을 다시 불러올 때 함께 갱신된다 — `load()` 가 이 값을 새로 쓴다.
  */
  const [now, setNow] = useState(() => new Date().toISOString());
  const [pending, startTransition] = useTransition();

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setFailed(false);
    try {
      const response = await fetch('/api/approvals', { cache: 'no-store', signal });
      const payload: unknown = await response.json().catch(() => null);
      const parsed = response.ok ? parseApprovalQueue(payload) : null;
      if (signal?.aborted) return;
      // 🔒 파싱 실패를 빈 목록으로 접지 않는다 — "검토할 게 없음"과 정반대의 뜻이다.
      if (!parsed) {
        setQueue(null);
        setFailed(true);
        return;
      }
      setQueue(parsed);
      setNow(new Date().toISOString());
    } catch {
      if (!signal?.aborted) {
        setQueue(null);
        setFailed(true);
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  /**
   * 한 건을 보낸다. 성공 여부와 서버 문구를 돌려준다 — **목록·메시지는 건드리지 않는다.**
   *
   * 🔒 낱건과 일괄이 같은 함수를 타야 권한 경계가 하나로 유지된다. 일괄용 경로를 따로
   *    만들면 그쪽만 `expectedPreviewHash` 를 빠뜨리는 날이 온다.
   */
  async function post(entry: ApprovalItem, decision: 'approve' | 'reject') {
    const response = await fetch('/api/approvals', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({
        approvalId: entry.id,
        decision,
        expectedPreviewHash: entry.previewHash,
      }),
    });
    const data = (await response.json().catch(() => ({}))) as { detail?: string };
    return { ok: response.ok, detail: data.detail };
  }

  /** 처리된 건을 목록과 선택에서 함께 뺀다. 한쪽만 빼면 유령 선택이 남는다. */
  function drop(ids: readonly string[]) {
    if (ids.length === 0) return;
    const gone = new Set(ids);
    setQueue((current) =>
      current ? { ...current, items: current.items.filter((row) => !gone.has(row.id)) } : current,
    );
    setSelected((current) => current.filter((id) => !gone.has(id)));
  }

  function decide(entry: ApprovalItem, decision: 'approve' | 'reject') {
    const verdict = decidability(entry);
    if (!verdict.ok) return;
    startTransition(async () => {
      setMessage('');
      try {
        const result = await post(entry, decision);
        if (result.ok) drop([entry.id]);
        setMessage(
          result.detail ?? (result.ok ? '결정이 기록되었습니다.' : '결정을 처리하지 못했습니다.'),
        );
      } catch {
        setMessage('네트워크 연결을 확인한 뒤 다시 시도해 주세요.');
      }
    });
  }

  /**
   * 선택한 건을 차례로 보낸다 (정본 W-TODAY·W-INQ·W-ATT 의 일괄바).
   *
   * 🔴 **부분 실패를 전체 성공으로 보고하지 않는다.** 그게 일괄의 진짜 위험이다 — 점주가
   *    처리되지 않은 건을 처리됐다고 믿고 화면을 닫는다. 성공한 것만 목록에서 빼고,
   *    실패 건수를 문장에 싣는다. 실패한 행은 **남는다**.
   *
   * 🔒 동시에 던지지 않고 **차례로** 보낸다. 같은 테넌트에 N개를 병렬로 던지면 승인
   *    경계 뒤의 outbox 가 같은 순간에 N번 열린다 — 순서가 있는 결정을 순서 없이 만든다.
   */
  function decideMany(decision: 'approve' | 'reject') {
    const targets = (queue?.items ?? []).filter(
      (entry) => selected.includes(entry.id) && decidability(entry).ok,
    );
    if (targets.length === 0) return;
    startTransition(async () => {
      setMessage('');
      const done: string[] = [];
      let failed = 0;
      for (const entry of targets) {
        try {
          const result = await post(entry, decision);
          if (result.ok) done.push(entry.id);
          else failed += 1;
        } catch {
          failed += 1;
        }
      }
      drop(done);
      const verb = decision === 'approve' ? '승인' : '반려';
      setMessage(
        failed === 0
          ? `${done.length}건 ${verb}했습니다.`
          : `${done.length}건 처리했고 ${failed}건 실패했습니다. 실패한 항목은 목록에 남아 있습니다.`,
      );
    });
  }

  if (loading) {
    return (
      <p className="reg-hint" role="status">
        검토 대기 항목을 불러오는 중입니다.
      </p>
    );
  }

  if (failed || !queue) {
    return (
      <section className="deep-state">
        <p className="deep-state-title">검토함을 불러오지 못했습니다.</p>
        <p className="deep-state-hint">
          잠시 후 다시 시도해 주세요. 불러오지 못한 것을 &ldquo;검토할 항목 없음&rdquo;으로
          표시하지 않습니다.
        </p>
        <button className="button secondary" onClick={() => void load()}>
          다시 불러오기
        </button>
      </section>
    );
  }

  return (
    /*
      🔴 **`.inbox` 의 `max-width: 760px` 이 이 화면을 목 졸랐다** (실측 2026-08-25:
         그릇 760px 에 표 888px — `등급` 열 128px 이 밖으로 나갔는데 화면 오른쪽에는
         460px 이 **비어** 있었다). 그 상한은 알림 **카드 목록**에는 옳다 — 한 줄이
         길면 안 읽힌다. 그런데 여기는 7열짜리 **결정 표**다.
      🔒 그래서 표를 줄이는 대신 **그릇을 넓힌다.** 열을 깎으면 근거가 다시 접히고
         (그 결함은 이미 한 번 고쳤다 — 위 열 정의의 ⚠️ 참조) 비어 있는 460px 은
         그대로 남는다.
    */
    <div className="inbox inbox--wide">
      {message ? (
        <p className="shell-notice" role="status">
          {message}
        </p>
      ) : null}

      {/* 🔒 계약을 벗어나 못 그린 항목이 있으면 밝힌다 — 조용히 줄이면 "다 처리했다"로 읽힌다. */}
      {queue.dropped > 0 ? (
        <p className="shell-warn">
          형식을 확인하지 못해 표시하지 못한 항목이 {queue.dropped}건 있습니다. 처리된 것이
          아닙니다.
        </p>
      ) : null}

      <section className="inbox-section" aria-labelledby="approval-queue-heading">
        <h2 id="approval-queue-heading">
          검토 대기
          <span className="state-badge state-badge--wait">{queue.items.length}</span>
        </h2>

        {queue.items.length === 0 ? (
          <p className="reg-hint">
            검토가 필요한 제안이나 실행 승인 요청이 도착하면 여기에 표시됩니다.
          </p>
        ) : (
          <p className="reg-hint">각 항목의 근거와 적용 매장을 확인한 뒤 결정합니다.</p>
        )}
      </section>

      {/*
        🔴 **여기는 카드 목록(`gate-list`)이었다.** 정본 웹 16화면 중 12화면이 표이고,
           검토함처럼 **여러 건을 한 번에 처리하는 것이 본업**인 화면은 전부 표+일괄바다
           (`41` §2 — 웹에 위임한 일이 "대량·정밀 작업"). 카드로는 매장·대상·등급을
           **세로로 비교할 수 없어서** 12개 매장을 가진 본사가 한눈에 훑지 못한다.
        🔒 낱건 버튼은 남긴다 — 한 건만 볼 때 일괄바를 켜라고 요구하는 것은 손이 더 간다.
      */}
      {queue.items.length > 0 ? (
        <>
          <BulkBar
            selectedCount={selected.length}
            actions={
              <>
                <button
                  className="button primary"
                  disabled={pending}
                  onClick={() => decideMany('approve')}
                >
                  선택 {selected.length}건 승인
                </button>
                <button
                  className="button secondary"
                  disabled={pending}
                  onClick={() => decideMany('reject')}
                >
                  선택 {selected.length}건 반려
                </button>
              </>
            }
          />
          <DataTable
            caption="검토 대기 항목"
            columns={[
              { key: 'pick', header: '선택', align: 'center', width: '64px' },
              { key: 'what', header: '항목' },
              // ⚠️ 고정 폭을 줄여 **항목 열에 자리를 준다.** 근거가 붙으면서 그 칸이
              //    여섯 줄로 접혔다(라이브 캡처 1440px). 나머지 넷은 짧은 명사구라 덜 준다.
              { key: 'store', header: '매장', width: '92px' },
              { key: 'target', header: '대상', width: '104px' },
              { key: 'kind', header: '종류', width: '96px' },
              { key: 'risk', header: '등급', align: 'center', width: '116px' },
              // 🔒 결정 화면의 **결정 버튼**이다. 밀려나면 이 화면이 할 일을 못 한다.
              { key: 'act', header: '결정', align: 'right', width: '176px', sticky: 'right' },
            ]}
            rows={queue.items.map((entry) => {
              const labels = decisionLabels(entry.kind);
              const verdict = decidability(entry);
              const checked = selected.includes(entry.id);
              const preview = splitPreview(entry.actionPreview);
              // ⚠️ 시각은 **행마다** 재지 않는다 — 같은 표 안에서 기준이 달라진다.
              const waited = entry.createdAt ? waitedFor(entry.createdAt, now) : null;
              return {
                id: entry.id,
                selected: checked,
                cells: {
                  // 🔒 결정할 수 없는 항목에는 체크박스를 **만들지 않는다.** 눌러도 422 인
                  //    것을 일괄에 넣으면 "N건 승인" 이 조용히 N-1건이 된다.
                  pick: verdict.ok ? (
                    <input
                      type="checkbox"
                      checked={checked}
                      aria-label={`${entry.actionPreview} 선택`}
                      onChange={() =>
                        setSelected((current) =>
                          current.includes(entry.id)
                            ? current.filter((id) => id !== entry.id)
                            : [...current, entry.id],
                        )
                      }
                    />
                  ) : null,
                  what: (
                    <>
                      <b>{preview.title}</b>
                      {/*
                        🔴 **결정 화면에 결정 근거가 없었다** (피드백 P6). 제안이 실을 수
                           있는 자유 문장은 `action_preview` 하나뿐이라, 시드가
                           `제목 — 근거` 로 한 줄에 싣고 여기서 가른다. 구분선이 없으면
                           통째로 제목이다 — 없는 근거를 지어내지 않는다.
                      */}
                      {preview.basis ? (
                        <small className="tbl-sub">{preview.basis}</small>
                      ) : null}
                      <dl className="approval-basis">
                        <div>
                          <dt>올린 주체</dt>
                          <dd>{raisedByLabel(entry.source)}</dd>
                        </div>
                        <div>
                          <dt>결정 권한</dt>
                          <dd>{decisionRoleLabel(entry.requiredRole)}</dd>
                        </div>
                        {waited ? (
                          <div>
                            {/* 🔒 이름표가 `대기` 면 값도 `…째 대기` 라 겹말이 된다
                                (라이브 캡처 실측). 이름표는 **언제 왔나**를 묻는다. */}
                            <dt>접수</dt>
                            {/* 🔒 오래된 것만 눈에 띈다 — 전부 강조하면 순위가 없다. */}
                            <dd data-wait={waited.state}>
                              {waited.label}
                              {entry.createdAt ? ` · ${displayTime(entry.createdAt)}` : ''}
                            </dd>
                          </div>
                        ) : null}
                        {entry.previewHash ? (
                          <div>
                            <dt>근거 지문</dt>
                            {/*
                              🔒 **이 지문이 "본 것과 같은 것을 승인한다" 를 만든다.**
                                 결정 요청에 같은 값이 함께 실려, 그사이 내용이 바뀌면
                                 서버가 거부한다. 앞 8자리면 사람이 대조하기 충분하다.
                            */}
                            <dd>{entry.previewHash.slice(0, 8)}</dd>
                          </div>
                        ) : null}
                        {/*
                          🔴 *"결정 안 하면 어떻게 되나"* — 계약에 없는 질문이라 아무도
                             답하지 않았다. 제안과 실행 승인은 **답이 다르다.**
                          🔒 문장이 아니라 격자 한 줄이다. 이름표가 질문을 말하므로
                             본문이 짧아지고, 좁은 칸에서 여섯 줄로 접히지 않는다.
                        */}
                        <div>
                          <dt>안 하면</dt>
                          <dd>{consequenceOfWaiting(entry.kind)}</dd>
                        </div>
                      </dl>
                      <small className="tbl-sub">{labels.note}</small>
                      {verdict.ok ? null : <small className="tbl-warn">{verdict.reason}</small>}
                    </>
                  ),
                  store: entry.storeName,
                  // 🔒 `targetKind` 는 표면 키(`orders`)라 그대로 두면 영문이 뜬다. 새 맵을
                  //    만들지 않고 표면 레지스트리의 한글 제목을 쓴다.
                  target: surfaceTitle(entry.targetKind),
                  kind: entry.kind === 'run' ? '실행 승인' : '실행 없는 제안',
                  // 🔒 원시 등급(`R3`)이 아니라 무엇이 위험한지를 적는다.
                  risk: (
                    <span className="state-badge state-badge--policy">
                      {label(RISK_TIER_LABEL, entry.riskTier)}
                    </span>
                  ),
                  act: (
                    <span className="tbl-act">
                      <button
                        className="button primary"
                        disabled={pending || !verdict.ok}
                        onClick={() => decide(entry, 'approve')}
                      >
                        {labels.approve}
                      </button>
                      <button
                        className="button secondary"
                        disabled={pending || !verdict.ok}
                        onClick={() => decide(entry, 'reject')}
                      >
                        {labels.reject}
                      </button>
                    </span>
                  ),
                },
              };
            })}
          />
        </>
      ) : null}
    </div>
  );
}
