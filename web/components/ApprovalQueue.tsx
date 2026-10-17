'use client';

import { useCallback, useEffect, useMemo, useRef, useState, useTransition } from 'react';

import {
  decidability,
  decisionLabels,
  parseApprovalQueue,
  type ApprovalItem,
  type ApprovalQueue as Queue,
} from '@/lib/approval-queue';
import { displayMoment } from '@/components/BriefingBoard';
import {
  consequenceOfWaiting,
  decisionRoleLabel,
  raisedByLabel,
  splitPreview,
  waitedFor,
} from '@/lib/approval-decision-context';
import { RISK_TIER_LABEL, label } from '@/lib/case-labels';
import { BulkBar, DataTable } from '@/components/ui/primitives';
import { SurfaceState } from '@/components/SurfaceState';
import type { OpsLoad } from '@/lib/ops-deep';
import { loadSurface } from '@/lib/surface-load';
import { AlertDialogSection } from '@/components/AlertDialogSection';
import { DecisionReviewCard } from '@/components/DecisionReviewCard';
import type { ManagerContactReview } from '@/lib/manager-contact-review';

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

/**
 * 제안(`kind: 'proposal'`)의 `대상` — 표면 키(`orders`)를 점주가 읽는 말로.
 *
 * 🔴 **이 표는 구 `[surface]` 레지스트리(`surfaces.ts`)의 제목을 빌려 쓰던 것을 옮겨 온 것이다**
 *    (PLAN_70 Phase 2 선행 P2). 레지스트리에서 키를 지우면 `Object.hasOwn` 검사에서 빠져 라벨이
 *    원문 키로 떨어지는데, **오류도 시험 실패도 없이 사용자 표면만 영문으로 바뀐다.** 그래서
 *    이 화면이 자기 표를 소유한다.
 * 🔒 **값의 전수는 백엔드가 정한다.** 제안의 `target_kind` 는 `product_approvals.py` 가
 *    `pending_writes.target` 으로 내보내고, 그 값은 `product_actions.py` 의 `_RISK_BY_SURFACE`
 *    키만 들어올 수 있다. 키 집합 대조는 `ApprovalQueue.target.test.tsx` 가 한다 —
 *    백엔드에 표면이 늘면 그 시험이 먼저 빨개진다.
 * 🔴 `onboarding`·`ops` 는 구 레지스트리에 같은 키가 없어(`store-onboarding` 만 있었다)
 *    원문 키가 그대로 떴다. 이번에 라벨을 정했다.
 * 🔒 **객체 리터럴이 아니라 `[키, 라벨]` 쌍의 `Map` 이다.** 키 중에 `owner`·`staff` 가 있어서
 *    `{ owner: '…', staff: '…' }` 모양으로 쓰면 `role-label.test.ts` 가 이 파일을 **두 번째 역할 표**로
 *    읽는다. 여기 키는 역할이 아니라 표면 키이므로 면제를 받지 않고 표의 모양을 바꿨다
 *    (PLAN_60 P6.2 의 같은 충돌에서 쓴 방식이다). `Map` 은 `constructor` 같은 프로토타입 이름이
 *    키로 들어와도 값이 되지 않는다는 이점도 있다.
 */
const PROPOSAL_TARGET: ReadonlyMap<string, string> = new Map([
  ['consent', '빠른 동의'],
  ['staff', '오늘 할 일'],
  ['inquiries', '문의하기'],
  ['owner', '오늘, 가게는 잘 돌고 있어요'],
  ['hq', '본사 운영 대시보드'],
  ['margin', '상품 마진 가드'],
  ['monitoring', '매장 모니터링'],
  ['forecast', '수요·인력 예측'],
  ['location', '상권·입지 브리프'],
  ['grants', '지원사업 매칭'],
  ['schedule', 'AI 근무표'],
  ['labor', '인건비·노무 요약'],
  ['reviews', '고객 케이스'],
  ['social', 'SNS 콘텐츠'],
  ['franchise', '프랜차이즈 로드맵'],
  ['tax', '세무 검토 패키지'],
  ['reports', '파일럿 리포트'],
  ['approvals', '제안 검토함'],
  ['campaigns', '고객 캠페인'],
  ['orders', '재고·발주 추천'],
  ['onboarding', '매장 온보딩'],
  ['ops', '운영'],
]);

/**
 * 🔒 표 밖의 값은 **그대로 돌려준다.** 파서가 `target_kind` 가 비면 `대상 미기재` 를 채우므로,
 *    지어낸 문구로 바꾸면 "설명이 없다" 와 "설명이 이것이다" 가 화면에서 구별되지 않는다.
 */
function proposalTargetTitle(kind: string): string {
  if (kind === 'manager_memory') return '매장 기억';
  return PROPOSAL_TARGET.get(kind) ?? kind;
}

/**
 * 실행 승인의 `대상` — **런타임 도구 이름**을 사람 말로.
 *
 * 🔴 한 칸에 **두 어휘**가 들어온다 (실측 2026-08-26, 시연 캡처를 눈으로 보고 찾았다).
 *    제안이면 `target_kind` 가 표면 키(`orders`)지만, 실행 승인이면 **도구 이름**
 *    (`agent_execute`)이다. `surfaces` 는 앞엣것만 알고 뒤엣것은 통과시켜 버려서,
 *    시연에서 가장 중요한 행이 `agent_execute` 를 그대로 찍고 있었다.
 *
 * 🔒 모르는 값을 **그대로 내보내지 않는다.** 이 자리의 fail-open 은 대가가 사용자
 *    표면이다 — 영문 스네이크는 화면에 뜨는 순간 은어다. 아래 센서가 빈 칸을 잡는다.
 */
/**
 * 낱건 결정을 되돌릴 수 있는 시간 (PLAN_59 Phase 6 · 리뷰 A-06 · DC-05 ②).
 *
 * 🔴 **한 번 누르면 곧바로 `POST /api/approvals` 가 나갔다.** 확인 단계도(`dialog` 0건)
 *    되돌리기도 없었다. 이 화면의 `실행 승인` 은 에이전트 실행을 재개시켜 **결과가 외부로
 *    나가는** 조작이고, 화면 스스로 *"승인하면 실행이 재개되지만…"* 이라고 적는다.
 *    WCAG 2.2 AA **3.3.4** 는 그런 제출에 되돌리기·검증·확인 **중 하나**를 요구한다 —
 *    셋 다 없었다.
 *
 * 🔒 **막지 않는 마찰이다.** 확인 다이얼로그를 낱건마다 띄우면 하루 수십 번 결정하는
 *    점주에게는 그냥 한 번 더 누르는 일이 된다(리뷰 스스로 마찰 비용을 경고한다).
 *    유예는 **아무것도 요구하지 않으면서** 되돌릴 창을 준다.
 */
const GRACE_MS = 5_000;

/** 유예 중인 결정 하나. */
type Grace = {
  readonly entry: ApprovalItem;
  readonly decision: 'approve' | 'reject';
  /** 이 시각이 지나면 실제로 보낸다. */
  readonly firesAt: number;
  /** 연락 검토는 이 읽기에서 확인한 범위에만 적용한다. */
  readonly readGeneration: number;
};

function isContact(entry: ApprovalItem): boolean {
  return Boolean(entry.managerContact || entry.contactUnavailable);
}

const RUNTIME_TARGET: Record<string, string> = {
  agent_execute: '매장 운영',
};

function runtimeTargetTitle(kind: string): string {
  return Object.hasOwn(RUNTIME_TARGET, kind) ? RUNTIME_TARGET[kind] : '자동 실행';
}

export function ApprovalQueue({ initialMessage = '' }: Props) {
  /*
    🔴 종전에는 상태가 `queue | loading | failed` **세 조각**이었고 응답 status 를 버렸다.
       그래서 기능 게이트(503)와 일시 장애(500)가 같은 화면을 냈다(리뷰 B-02). 조각이
       셋이면 *"로딩이면서 실패"* 같은 있을 수 없는 조합도 표현된다 — 실제로 `failed ||
       !queue` 라는 방어적 조건이 그 불안을 말하고 있었다.
    🔒 3상태 하나로 접는다. `queue` 는 그 안에서 **파생**된다.
  */
  const [load, setLoad] = useState<{ kind: 'loading' } | OpsLoad<Queue>>({ kind: 'loading' });
  const queue = load.kind === 'ok' ? load.data : null;
  const [message, setMessage] = useState(initialMessage);
  /** 일괄 처리 선택. 결정 가능한 항목만 들어온다. */
  const [selected, setSelected] = useState<string[]>([]);
  /** 🔒 **행별 실패.** 화면 하나짜리 문자열로 두면 어느 항목이 실패했는지 사라진다. */
  const [rowError, setRowError] = useState<Map<string, string>>(new Map());
  const [previousContacts, setPreviousContacts] = useState<ReadonlyMap<string, ManagerContactReview>>(new Map());
  /** 유예 중인 낱건 결정 (리뷰 A-06). */
  const [grace, setGrace] = useState<ReadonlyMap<string, Grace>>(new Map());
  const graceRef = useRef(grace);
  graceRef.current = grace;
  const readGenerationRef = useRef(0);
  const mountedRef = useRef(false);
  /** 🔒 카운트다운을 다시 그리기 위한 박자. 값 자체에는 뜻이 없다. */
  const [graceTick, setGraceTick] = useState(0);
  /**
   * 일괄 결정의 **확인 단계** (리뷰 A-06 · DC-05 ①).
   *
   * 🔒 낱건과 달리 일괄은 **유예로 못 막는다** — 되돌릴 창이 하나인데 되돌릴 것이 N개다.
   *    무엇이 포함되는지 먼저 보여 주는 편이 정직하다.
   */
  const [confirmBulk, setConfirmBulk] = useState<'approve' | 'reject' | null>(null);
  /*
    🔒 **대기 시간의 기준 시각을 목록 단위로 한 번 고정한다.** 행마다 `new Date()` 를
       부르면 같은 표 안에서 "지금" 이 조금씩 달라지고, 그 어긋남은 재현이 안 된다.
    ⚠️ 목록을 다시 불러올 때 함께 갱신된다 — `load()` 가 이 값을 새로 쓴다.
  */
  const [now, setNow] = useState(() => new Date().toISOString());
  const [pending, startTransition] = useTransition();

  /*
    🔒 **확인 패널이 세는 것과 실제로 보내는 것이 같아야 한다.** 두 곳에서 따로 거르면
       *"3건 승인합니다"* 라 묻고 2건만 보내는 날이 온다.
  */
  const bulkTargets = useMemo(
    () =>
      (load.kind === 'ok' ? load.data.items : []).filter(
        (entry) => selected.includes(entry.id) && decidability(entry).ok && !entry.managerContact && !entry.contactUnavailable,
      ),
    [load, selected],
  );

  const reload = useCallback(async (signal?: AbortSignal) => {
    const generation = ++readGenerationRef.current;
    const retained = new Map([...graceRef.current].filter(([, item]) => !isContact(item.entry)));
    const cancelled = retained.size !== graceRef.current.size;
    graceRef.current = retained;
    setGrace(retained);
    if (cancelled) setMessage('연락 범위를 다시 확인하므로 예약한 결정은 취소했습니다. 내용을 확인한 뒤 새로 결정해 주세요.');
    setLoad({ kind: 'loading' });
    // 🔒 파싱 실패를 빈 목록으로 접지 않는다 — "검토할 게 없음"과 정반대의 뜻이다.
    //    그 판단은 `decideOpsLoad` 안에 있다(200 인데 못 읽으면 `transient`).
    const next = await loadSurface('/api/approvals', parseApprovalQueue, signal);
    if (!next || generation !== readGenerationRef.current || !mountedRef.current) return;
    if (next.kind !== 'ok' || next.data.items.some((entry) => entry.contactUnavailable)) {
      setPreviousContacts(new Map());
    }
    setLoad(next);
    if (next.kind === 'ok') setNow(new Date().toISOString());
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    const controller = new AbortController();
    void reload(controller.signal);
    return () => {
      mountedRef.current = false;
      controller.abort();
    };
  }, [reload]);

  useEffect(() => {
    if (load.kind !== 'ok') return;
    const nextExpiry = Math.min(...load.data.items.flatMap((entry) => {
      const expiry = entry.managerContact ? Date.parse(entry.managerContact.reviewExpiresAt) : NaN;
      return expiry > Date.now() ? [expiry] : [];
    }));
    if (!Number.isFinite(nextExpiry)) return;
    const timer = setTimeout(() => setNow(new Date().toISOString()),
      Math.min(2_147_483_647, Math.max(1, nextExpiry - Date.now())));
    return () => clearTimeout(timer);
  }, [load, now]);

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
    return { ok: response.ok, status: response.status, detail: data.detail };
  }

  /** 처리된 건을 목록과 선택에서 함께 뺀다. 한쪽만 빼면 유령 선택이 남는다. */
  function drop(ids: readonly string[]) {
    if (ids.length === 0) return;
    const gone = new Set(ids);
    setLoad((current) =>
      current.kind === 'ok'
        ? { kind: 'ok', data: { ...current.data, items: current.data.items.filter((row) => !gone.has(row.id)) } }
        : current,
    );
    setSelected((current) => current.filter((id) => !gone.has(id)));
  }

  /**
   * 🔴 **실패가 어느 항목의 것인지 화면이 말하지 않았다** (리뷰 A-07 · WCAG 2.2 A 3.3.1).
   *    안내는 화면 맨 위(top 120)에 뜨는데 누른 버튼은 top 662 — 세로로 **542px** 떨어져
   *    있었고, 문구는 *"네트워크 연결을 확인한 뒤 다시 시도해 주세요."* 한 줄이라 검토
   *    대기 3건 중 **어느 것이 실패했는지** 알 수 없었다. 행에는 아무 표시도 남지 않았다.
   * 🔒 그래서 실패를 **그 행에** 남긴다. 상단 안내는 성공·일괄 처리용으로 그대로 두되,
   *    낱건 실패는 누른 자리에서 말한다.
   */
  function send(entry: ApprovalItem, decision: 'approve' | 'reject', generation?: number) {
    if (isContact(entry) && generation !== undefined && generation !== readGenerationRef.current) return;
    const sentGeneration = readGenerationRef.current;
    const verdict = decidability(entry, decision);
    if (!verdict.ok) {
      setRowError((current) => new Map(current).set(entry.id, verdict.reason));
      return;
    }
    startTransition(async () => {
      setMessage('');
      setRowError((current) => {
        const next = new Map(current);
        next.delete(entry.id);
        return next;
      });
      try {
        const result = await post(entry, decision);
        if (result.ok) {
          if (entry.managerContact) {
            const caseId = entry.managerContact.caseId;
            setPreviousContacts((current) => {
              const next = new Map(current);
              next.delete(caseId);
              return next;
            });
          } else if (entry.contactUnavailable) {
            setPreviousContacts(new Map());
          }
          drop([entry.id]);
          setMessage(result.detail ?? '결정이 기록되었습니다.');
          return;
        }
        if (isContact(entry) && sentGeneration !== readGenerationRef.current) return;
        setRowError((current) =>
          new Map(current).set(entry.id, result.detail ?? '결정을 처리하지 못했습니다.'),
        );
        if ((entry.managerContact || entry.contactUnavailable) && [409, 410].includes(result.status)) {
          if (entry.managerContact) {
            setPreviousContacts((current) => new Map(current).set(entry.managerContact!.caseId, entry.managerContact!));
          }
          setMessage('현재 검토 상태를 다시 확인했습니다. 바뀐 내용을 읽고 새로 결정해 주세요.');
          await reload();
        }
      } catch {
        if (isContact(entry) && sentGeneration !== readGenerationRef.current) return;
        setRowError((current) =>
          new Map(current).set(entry.id, '보내지 못했습니다. 연결을 확인한 뒤 다시 눌러 주세요.'),
        );
      }
    });
  }

  /**
   * **되돌릴 수 없는 것에만 유예를 준다** (리뷰 A-06 · DC-05 ②).
   *
   * 🔴 리뷰의 지적은 *"확인이 없다"* 가 아니라 **"위험이 다른데 대우가 같다"** 였다 —
   *    `실행 승인` 은 에이전트 실행을 재개시켜 결과가 외부로 나가고, `제안 채택/반려` 는
   *    화면 스스로 *"제안 상태만 바꾸며 실제 실행은 하지 않습니다"* 라고 적는데 셋 다
   *    확인 단계가 없었다.
   * 🔒 그래서 **셋 다 유예를 주지도 않는다.** 그건 같은 잘못을 반대 방향으로 반복하는
   *    것이다 — 되돌릴 수 있는 결정에 5초를 물리면 하루에 수십 번 결정하는 점주에게는
   *    그냥 느려진 화면이다(리뷰 스스로 마찰 비용을 경고한다).
   * ⚠️ 같은 행을 다시 누르면 **덮어쓴다**(승인 → 반려로 바꿀 수 있다). 두 결정이 큐에
   *    쌓이면 하나는 반드시 422 다.
   */
  function decide(entry: ApprovalItem, decision: 'approve' | 'reject') {
    const verdict = decidability(entry, decision);
    if (!verdict.ok) {
      setRowError((current) => new Map(current).set(entry.id, verdict.reason));
      return;
    }
    if (entry.kind !== 'run') {
      // 🔒 실행이 없는 제안은 되돌릴 수 있다 — 마찰을 물리지 않는다.
      send(entry, decision);
      return;
    }
    setMessage('');
    setRowError((current) => {
      const next = new Map(current);
      next.delete(entry.id);
      return next;
    });
    setGrace((current) =>
      new Map(current).set(entry.id, { entry, decision, firesAt: Date.now() + GRACE_MS, readGeneration: readGenerationRef.current }),
    );
  }

  /** 유예 중인 결정을 취소한다 — 아무것도 보내지 않았으므로 되돌릴 것도 없다. */
  function cancelGrace(id: string) {
    setGrace((current) => {
      const next = new Map(current);
      next.delete(id);
      return next;
    });
  }

  /*
    🔒 **유예가 도는 동안만 박자를 만든다.** 큐가 비면 타이머도 없다 — 화면이 조용할 때
       250ms 마다 재렌더하는 것은 그 자체가 결함이다.
    ⚠️ `grace` 를 의존성에 두는 것이 핵심이다. 없으면 이 효과가 **처음 값에 갇혀** 나중에
       예약한 건이 영원히 발화하지 않는다.
  */
  useEffect(() => {
    if (grace.size === 0) return;
    const timer = setInterval(() => {
      const now = Date.now();
      const due = [...grace.values()].filter((item) => item.firesAt <= now);
      if (due.length === 0) {
        setGraceTick((value) => value + 1);
        return;
      }
      setGrace((current) => {
        const next = new Map(current);
        for (const item of due) next.delete(item.entry.id);
        return next;
      });
      for (const item of due) send(item.entry, item.decision, item.readGeneration);
    }, 250);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [grace]);

  /**
   * 🔴 **떠날 때 유예 중이던 결정을 잃지 않는다.** 사용자는 이미 눌렀고, 5초는 *마음을
   *    바꿀 창*이지 *결정을 취소하는 조건*이 아니다. 조용히 버리면 점주는 승인한 줄 안다.
   * 🔒 실패하면 항목이 백엔드 큐에 **그대로 남는다** — 다음에 화면을 열면 다시 보인다.
   *    그래서 이 자리에서 오류를 못 그리는 것이 회복 불가로 이어지지 않는다.
   * ⚠️ 마운트 직후 한 번 정리되는 개발 모드(StrictMode)에서는 큐가 비어 있어 아무 일도
   *    일어나지 않는다.
   */
  useEffect(
    () => () => {
      for (const item of graceRef.current.values()) {
        if (isContact(item.entry) && (item.readGeneration !== readGenerationRef.current
          || !decidability(item.entry, item.decision).ok)) continue;
        void fetch('/api/approvals', {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify({
            approvalId: item.entry.id,
            decision: item.decision,
            expectedPreviewHash: item.entry.previewHash,
          }),
        }).catch(() => undefined);
      }
    },
    [],
  );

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
    const targets = bulkTargets;
    if (targets.length === 0) return;
    setConfirmBulk(null);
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

  if (!queue) {
    /* 🔒 이 화면은 리뷰가 *"유일하게 다시 불러오기를 주고 실제로 회복된다"* 고 적은
       자리였다. 그 행동은 그대로 두고, **게이트와 장애를 가르는 것**만 더한다 —
       게이트에는 재시도가 붙지 않는다(`failureCopy(...).retryable` 이 정한다). */
    return (
      <SurfaceState
        load={load as Exclude<typeof load, { kind: 'ok' }>}
        busyLabel="검토 대기 항목을 불러오는 중입니다."
        onRetry={() => void reload()}
      />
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
      ⚠️ 그때는 이 화면만 `.inbox--wide` 로 예외를 뒀는데, 2026-08-26 에 **알림함도 같은
         이유로 비어 있다는 것**이 드러나(1202 칸에 758) 상한 자체를 없앴다. 그래서
         예외 클래스도 함께 사라졌다 — 지금은 `.inbox` 가 기본으로 전폭이다.
    */
    <div className="inbox">
      {message ? (
        <p className="shell-notice" role="status">
          {message}
        </p>
      ) : null}

      {/* 🔒 계약을 벗어나 못 그린 항목이 있으면 밝힌다 — 조용히 줄이면 "다 처리했다"로 읽힌다. */}
      {queue.dropped > 0 ? (
        <p className="shell-warn" role="status">
          형식을 확인하지 못해 표시하지 못한 항목이 {queue.dropped}건 있습니다. 처리된 것이
          아닙니다.
        </p>
      ) : null}

      <section className="inbox-section" aria-labelledby="approval-queue-heading">
        <h2 id="approval-queue-heading">
          검토 대기
          <span className="state-badge state-badge--wait">{queue.items.length}</span>
        </h2>
        <button className="button secondary" type="button" onClick={() => void reload()}>
          최신 요청 확인
        </button>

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
                {/* 🔴 **일괄도 한 번 누르면 곧바로 나갔다** (리뷰 A-06). 되돌릴 창을 주는
                    것으로는 부족하다 — 창은 하나인데 되돌릴 것이 N개다. 무엇이
                    포함되는지 먼저 보여 준다(WCAG 2.2 AA 3.3.4 Confirmed). */}
                <button
                  className="button primary"
                  disabled={pending}
                  onClick={() => setConfirmBulk('approve')}
                >
                  선택 {selected.length}건 승인
                </button>
                <button
                  className="button secondary"
                  disabled={pending}
                  onClick={() => setConfirmBulk('reject')}
                >
                  선택 {selected.length}건 반려
                </button>
              </>
            }
          />
          {/* 🔒 여기엔 **안전한 취소가 있다**(`그만두기`) — 그래서 `Esc` 를 넘긴다.
              유사 매장 확인에는 안 넘긴다: 거기 두 선택지는 **둘 다 결과를 만든다**. */}
          {confirmBulk ? (
            <AlertDialogSection
              className="bulk-confirm"
              label="일괄 결정 확인"
              onDismiss={() => setConfirmBulk(null)}
            >
              <p className="bulk-confirm-title">
                {bulkTargets.length}건을 {confirmBulk === 'approve' ? '승인' : '반려'}합니다.
              </p>
              {/*
                🔒 **무엇이 섞여 있는지 말한다.** 이 표에는 성격이 다른 두 종류가 함께
                   있다 — 실행 승인은 에이전트 실행을 재개시켜 결과가 **외부로 나가고**,
                   제안은 상태만 바꾼다. 합계만 보여 주면 그 차이가 사라진다.
              */}
              <ul className="bulk-confirm-what">
                <li>
                  실행 승인 {bulkTargets.filter((entry) => entry.kind === 'run').length}건 —
                  {confirmBulk === 'approve'
                    ? ' 멈춰 있던 실행이 다시 시작되고, 결과가 외부로 나갈 수 있습니다.'
                    : ' 멈춰 있던 실행이 취소됩니다.'}
                </li>
                <li>
                  실행 없는 제안 {bulkTargets.filter((entry) => entry.kind !== 'run').length}건 —
                  제안 상태만 바뀌며 실제 실행은 하지 않습니다.
                </li>
              </ul>
              <p className="bulk-confirm-act">
                <button
                  className="button primary"
                  type="button"
                  disabled={pending || bulkTargets.length === 0}
                  data-busy={pending ? 'true' : undefined}
                  onClick={() => decideMany(confirmBulk)}
                >
                  {bulkTargets.length}건 {confirmBulk === 'approve' ? '승인' : '반려'}하기
                </button>
                <button className="button secondary" type="button" onClick={() => setConfirmBulk(null)}>
                  그만두기
                </button>
              </p>
            </AlertDialogSection>
          ) : null}
          <DataTable
            caption="검토 대기 항목"
            mobileStacked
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
              if (entry.managerContact || entry.contactUnavailable) {
                labels.approve = '이 연락 범위 승인';
                labels.reject = '이 연락 요청 반려';
                labels.note = '결정 기록과 발송·응답·근무 확정 결과는 따로 확인합니다.';
              }
              const verdict = decidability(entry);
              const rejection = decidability(entry, 'reject');
              const checked = selected.includes(entry.id);
              const preview = splitPreview(entry.actionPreview);
              // ⚠️ 시각은 **행마다** 재지 않는다 — 같은 표 안에서 기준이 달라진다.
              const waited = entry.createdAt ? waitedFor(entry.createdAt, now) : null;
              // 🔒 `graceTick` 을 읽어야 카운트다운이 다시 그려진다 — 값 자체에는 뜻이 없다.
              const waiting = graceTick >= 0 ? grace.get(entry.id) : undefined;
              return {
                id: entry.id,
                selected: checked,
                cells: {
                  // 🔒 결정할 수 없는 항목에는 체크박스를 **만들지 않는다.** 눌러도 422 인
                  //    것을 일괄에 넣으면 "N건 승인" 이 조용히 N-1건이 된다.
                  pick: verdict.ok && !entry.managerContact && !entry.contactUnavailable ? (
                    <label className="approval-pick">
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
                    </label>
                  ) : null,
                  what: (
                    <>
                      <b>{preview.title}</b>
                      {entry.managerContact || entry.contactUnavailable ? <DecisionReviewCard
                        preview={entry.managerContact ?? null}
                        previous={entry.managerContact ? previousContacts.get(entry.managerContact.caseId) : undefined}
                        now={now}
                      /> : null}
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
                              {entry.createdAt ? ` · ${displayMoment(entry.createdAt)}` : ''}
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
                      <small className="tbl-sub">
                        {entry.targetKind === 'manager_memory'
                          ? '승인한 행동 규칙을 매니저의 기억 문맥에 적용합니다.'
                          : labels.note}
                      </small>
                      {verdict.ok ? null : <small className="tbl-warn">{verdict.reason}</small>}
                    </>
                  ),
                  store: entry.storeName,
                  // 🔒 `targetKind` 는 표면 키(`orders`)라 그대로 두면 영문이 뜬다. 이 화면이
                  //    소유한 한글 라벨 표(`PROPOSAL_TARGET`)로 바꾼다.
                  // 🔴 **단, 실행 승인은 어휘가 다르다** — 도구 이름이 온다. 종류로 갈라야
                  //    한 맵이 두 어휘를 짐작하지 않는다.
                  target:
                    entry.kind === 'run'
                      ? runtimeTargetTitle(entry.targetKind)
                      : proposalTargetTitle(entry.targetKind),
                  kind: entry.kind === 'run' ? '실행 승인' : entry.targetKind === 'manager_memory' ? '기억 규칙 승인' : '실행 없는 제안',
                  // 🔒 원시 등급(`R3`)이 아니라 무엇이 위험한지를 적는다.
                  risk: (
                    <span className="state-badge state-badge--policy">
                      {label(RISK_TIER_LABEL, entry.riskTier)}
                    </span>
                  ),
                  act: (
                    <span className="tbl-act">
                      {/*
                        🔴 **유예 중에는 결정 버튼 대신 되돌리는 길을 준다** (리뷰 A-06).
                           둘 다 두면 같은 자리에서 "또 누를 수 있다" 로 읽혀, 5초 안에
                           두 번 눌러 두 결정이 큐에 쌓인다.
                        🔒 남은 시간을 **초 단위로** 말한다. 진행률 막대는 몇 초인지
                           말하지 않으므로 되돌릴 시간이 있는지 판단할 수 없다.
                      */}
                      {waiting ? (
                        <>
                          <span className="tbl-grace" role="status">
                            {Math.max(1, Math.ceil((waiting.firesAt - Date.now()) / 1000))}초 뒤{' '}
                            {waiting.decision === 'approve' ? '승인' : '반려'}합니다
                          </span>
                          <button
                            className="button secondary"
                            type="button"
                            onClick={() => cancelGrace(entry.id)}
                          >
                            되돌리기
                          </button>
                        </>
                      ) : (
                        <>
                          <button
                            className="button primary"
                            disabled={pending || !verdict.ok}
                            data-busy={pending ? 'true' : undefined}
                            aria-label={`${entry.actionPreview} — ${labels.approve}`}
                            onClick={() => decide(entry, 'approve')}
                          >
                            {labels.approve}
                          </button>
                          <button
                            className="button secondary"
                            disabled={pending || !rejection.ok}
                            data-busy={pending ? 'true' : undefined}
                            aria-label={`${entry.actionPreview} — ${labels.reject}`}
                            onClick={() => decide(entry, 'reject')}
                          >
                            {labels.reject}
                          </button>
                        </>
                      )}
                      {/* 🔒 실패는 **누른 자리**에 남는다 — 상단 배너까지 542px 을 올려다볼
                          이유가 없고, 그 배너는 어느 항목인지도 말하지 못한다. */}
                      {rowError.has(entry.id) ? (
                        <span className="tbl-warn" role="alert">
                          {rowError.get(entry.id)}
                        </span>
                      ) : null}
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
