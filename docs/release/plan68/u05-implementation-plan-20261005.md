# Implementation Plan: PLAN68 U05 업무 상세의 정직한 상태 표시(M2 기본)

**Status**: M2 로컬 구현·critical flow 확인, 전체 게이트 검증 중. [Mac mini 체크포인트](u05-checkpoint-20261005-macmini.md) 참조. U05 전체·M2·PLAN68 완료 판정은 아니다.
**Started**: 2026-10-05
**Last Updated**: 2026-10-05

**CRITICAL INSTRUCTIONS**: 각 단계를 마치면 체크박스를 갱신하고, 품질 게이트를 모두 통과한 뒤에만 다음 단계로 간다. 실패한 검사를 건너뛰지 않는다.

## Overview

### Feature Description

U05 의 M2 범위는 업무 상세에서 목표, 기한, 대기 대상, 다음 확인 등록 상태, 자료 신선도와 증거를 읽고, 기존 case version CAS 의 stop/takeover 경로로 제어하는 것이다(PLAN_68B P68-U05). 조사(2026-10-05) 결과 업무 상세 화면, 원장 기반 다음 확인 판정, stop/takeover 의 버전 검사는 이미 있다. 반면 다음 5가지가 빠져 있다. 먼저 중지를 요청했지만 진행 중 단계가 끝나지 않았거나 이미 보낸 연락이 있는 경우를 서버가 '실패 · 사람 개입 필요'로 투영한다. 다음으로 알림함 카드가 원장 확인 없이 '다음 확인' 시각을 표시하고, 에이전트 run 항목은 원장 근거가 없는 '지금부터 5분 뒤'를 다음 확인으로 내보낸다. 또한 상세의 '다시 확인 예정' 문구는 K06 소비자의 실행 여부와 무관하게 '아직 연결되지 않았어요'로 고정되어 있다. 그리고 기한, 대기 대상, 신선도가 화면에 없고 사람 확인과 수신 확인의 구분이 상태 근거 한 줄에만 있다. 마지막으로 웹 시험은 다음 확인 렌더 시험만 있고 제어 표시 시험과 e2e 가 없다.

### 사용자 결정 (2026-10-05)

| 질문 | 결정 |
|---|---|
| 범위 | M2 갭 전부. 재판단은 '재판단 대기 중' 표시 1줄만 추가하고 결과 상세는 M3 U06 에서 다룬다 |
| 중지 표시 | 상세 DTO 에 중지 진행 필드(`stop_progress`)를 추가한다. 기존 lifecycle 과 execution_status 투영은 바꾸지 않는다 |
| 다음 확인 | 원장 약속과 tick heartbeat 를 함께 본다. 소비자가 조립되지 않았으면 '연결 안 됨', 마지막 성공 tick 이 오래됐으면 '처리 지연', 정상이면 '다시 확인 예정'이다 |
| 상세 위치 | `/cases/[caseId]` 를 유지하고 `from=work` 문맥이면 돌아가는 길을 `/manager/work` 로 둔다 |

### Success Criteria

- [ ] 중지를 요청했고 진행 중 단계가 아직 멈추지 않았으면 상세가 '중지 요청됨'으로 표시하고 '실패'나 '중지됨'으로 표시하지 않는다. 이미 보낸 연락은 '취소되지 않음'으로, 결과를 알 수 없는 발송은 '확인 필요'로 표시한다.
- [ ] 원장에 등록된 약속이 있고 tick 이 정상일 때만 '다시 확인 예정'과 시각을 표시한다. 약속이 없거나 tick 이 지연·미조립이면 시각을 '예정'으로 표시하지 않는다.
- [ ] 알림함과 오늘 화면의 카드는 원장 상태가 scheduled 또는 overdue 일 때만 다음 확인 시각을 표시한다. 에이전트 run 항목은 다음 확인 시각을 내보내지 않는다.
- [ ] 상세가 목표, 기한, 대기 대상(필요한 결정과 역할, 만료), 자료 관측 시각과 오래됨 여부를 표시한다.
- [ ] 사람이 기록한 확인과 수신 확인(provider receipt)을 다른 구역에 표시한다.
- [ ] 맡긴 일 목록에서 연 상세는 맡긴 일 목록으로 돌아간다.
- [ ] 실제 BFF, FastAPI, Postgres 를 거치는 e2e 가 위 표시를 관측한다. UI mock 만으로 인수하지 않는다.

## Architecture Decisions (Clean Architecture)

| Layer | Components | Responsibility |
|---|---|---|
| Domain | `manager_case_stop_progress.py`(중지 신호 → 진행 상태), `manager_next_check_display.py`(원장 판정과 소비자 상태 → 화면 상태) | 순수 규칙 |
| Application | 변경 없음. 읽기 전용 표시이므로 API 서비스가 도메인 함수를 직접 쓴다(기존 `next_check_state` 와 같은 방식) | |
| Infrastructure | 중지 신호 읽기 어댑터(graph_runs, outbox 읽기 전용), 다음 확인 소비자 상태 probe(K06 플래그와 heartbeat), `CaseDetailDTO`·`BriefingItemDTO` 필드 추가, run 항목의 근거 없는 다음 확인 제거 | DB, API |
| Presentation | `manager-types.ts`, `manager-work-state.ts`, `WorkSummaryCard.tsx`, `ManagerCaseDetailSurface.tsx`, `inbox-item.ts`, `/cases/[caseId]` 복귀 문맥 | 표시 |

| Decision | Rationale | Trade-offs |
|---|---|---|
| 중지 진행은 별도 필드로 둔다 | lifecycle 과 execution_status 를 바꾸면 목록, 알림함, 기존 시험에 영향이 크다. 상세가 정직하게 말할 재료만 추가한다 | 목록 행은 M2 에서 중지 진행을 표시하지 않는다 |
| 중지 신호는 읽을 때 계산한다 | 제어 시점에 저장하면 진행 중 단계가 끝난 뒤의 변화를 반영하지 못한다. graph_runs 의 stop 필드와 outbox 상태가 원본이다 | 상세 조회마다 연결된 run·outbox 를 읽는다. 업무당 연결 수는 작다 |
| 소비자 상태는 heartbeat 로 판정한다 | D68-17: 설정은 실행의 증거가 아니다. 대화 화면의 처리 지연 판정과 같은 근거를 쓴다 | API 프로세스가 tick 의 조립 여부를 직접 알 수 없으므로 플래그와 heartbeat 를 함께 본다 |
| e2e 는 매니저 live 하네스(`e2e:manager`)에 둔다 | 기본 스위트는 fixture 모드라 셸이 닫혀 있다. PLAN_68A 는 K06 재개와 K10 중지를 UI mock 만으로 인수하지 말라고 정한다 | CI 에서 돌지 않는다. 전용 DB(55468 의 별도 DB)를 쓴다 |

## Implementation Phases

### Phase 1: 도메인 표시 규칙
- RED: `test/unit/domain/test_manager_case_stop_progress.py`(중지 요청 없음, run 진행 중, 모두 멈춤, 이미 발송, 결과 불명, 취소 확정), `test/unit/domain/test_manager_next_check_display.py`(약속 상태 6종 × 소비자 상태 3종).
- GREEN: 두 도메인 모듈.

### Phase 2: API 계약과 읽기 어댑터
- RED: `test/integration/test_manager_work_detail_pg.py`(실행 중 run 의 중지 요청이 상세에 '요청됨'으로 남고 lifecycle 은 그대로, 발송된 outbox 는 already_sent, 기한·대기 대상·신선도 필드, heartbeat 유무에 따른 다음 확인 표시, 재판단 대기 표시, 알림 항목의 next_check_state, run 항목의 다음 확인 없음). 단위는 BFF 계약 시험(`test/unit/api/...` 기존 계약 파일 확장).
- GREEN: `CaseDetailDTO`(`stop_progress`, `due_at`, `waiting_for`, `next_check_display`, `reassessment_pending`), `BriefingItemDTO.next_check_state`, 중지 신호 어댑터, 소비자 상태 probe 배선, run 항목의 근거 없는 다음 확인 제거.

### Phase 3: 웹 표시
- RED: `web/lib/manager-work-state.test.ts`(상태 매핑), `web/components/WorkSummaryCard.test.ts`, `ManagerCaseDetailSurface.test.ts` 확장(중지 요청됨이 실패로 보이지 않음, 미등록·지연 시각 숨김, 사람 확인과 수신 확인 분리), `web/lib/inbox-item.test.ts` 확장(원장 상태 없는 시각 숨김), 복귀 문맥.
- GREEN: 타입, 매핑, 카드, 상세, 알림 카드, 복귀 링크, 이벤트 라벨 보강.

### Phase 4: 실제 경로 e2e
- RED: `e2e/manager/tests/agent-work-controls.spec.ts`. 시드한 monitoring 업무의 상세에서 heartbeat 가 있으면 '다시 확인 예정', 없으면 '처리 지연'을 관측한다. 실행 중 run 이 있는 업무를 중지하면 '중지 요청됨'이 표시되고 '실패'가 표시되지 않는다. 다른 탭에서 버전이 바뀐 뒤 제어하면 충돌 문구 뒤 다시 불러온다. 맡긴 일 목록에서 연 상세는 목록으로 돌아간다.
- GREEN: 시드 보강(필요한 경우 e2e 전용 시드 함수), 하네스 DSN 을 전용 DB 로 지정.
- 기록: simplify, verify 서브에이전트, 실행 대장, TESTING.md.

## Risk Assessment

| Risk | Probability | Impact | Mitigation |
|---|---|---|---|
| run 항목의 다음 확인 제거가 오늘 화면·알림함 시험을 깨뜨린다 | Med | Med | 기존 시험을 먼저 실행해 의존 위치를 찾고, 시각 대신 상태를 단언하도록 고친다. 앱 동작을 시험에 맞추지 않는다 |
| 중지 신호 읽기가 RLS 로 다른 테넌트 행을 읽는다 | Low | High | 앱 역할 세션에서 tenant 조건과 함께 읽고, 다른 테넌트 시험을 둔다 |
| 매니저 live 하네스의 시연 DB 가드가 전용 DB 이름을 거부한다 | Med | Low | 가드 목록을 확인하고, 필요하면 e2e 전용 DB 이름을 가드에 추가하는 대신 DSN env 로 지정한다 |
| heartbeat 판정이 대화 화면 판정과 달라진다 | Low | Med | 같은 도메인 함수(`is_worker_delayed`)와 같은 env 를 쓴다 |

## Rollback Strategy

- 추가 필드는 선택 필드이므로 웹 변경만 되돌려도 API 는 호환된다. 반대로 API 를 되돌리면 웹은 필드가 없을 때 기존 표시로 돌아간다.
- run 항목의 다음 확인 제거를 되돌리면 근거 없는 시각 표시가 돌아오므로, 되돌릴 때는 웹의 원장 상태 조건을 유지한다.
- migration 은 없다.

## Progress Tracking

- Phase 1: 로컬 구현·단위 검증 완료. 전체 gate 대기
- Phase 2: 상세 DTO·영속 projection·PG53 검증 완료. 전체 gate 대기
- Phase 3: 웹 표시·복귀·409 갱신 구현, 관련 단위 검증 완료. 최신 전체 웹 gate 대기
- Phase 4: 실제 manager11 흐름 검증 완료. child-env 수리 뒤 fresh 실행과 전체 gate 확인 중

## Notes & Learnings

- 조사(2026-10-05, 코드 읽기만 했고 시험은 실행하지 않았다). 아래 줄 번호는 커밋 93fcb425 기준이다. 구현 전에 다시 확인한다.
  - 상세 화면은 `web/app/cases/[caseId]/page.tsx`(AppShell `active="today"`, 돌아가는 길 `/today`)와 `web/components/ManagerCaseDetailSurface.tsx` 다. 다음 확인 표시는 206~222행, 제어는 493~603행이며 요청 본문에 `expected_case_version` 과 `idempotency_key` 를 넣는다(307~312행). 성공 문구는 362행의 단일 문구('서버에 기록했습니다')다.
  - `web/lib/case-labels.ts` 의 `NEXT_CHECK_LABEL`(159~167행)은 scheduled 에 '자동으로 다시 확인하는 기능은 아직 연결되지 않았어요'를 고정으로 붙인다. `CANCEL_LABEL`(170~176행)은 상세에서 쓰이지 않는다. `BASIS_LABEL`(70~77행)이 수신 확인과 사람 확인을 구분하는 유일한 표시다.
  - 웹 타입 `ManagerCaseDetail`(`web/lib/manager-types.ts:90-115`)에는 `cancel_outcome`, `last_receipt_at`, `due_at` 이 없고, `ManagerCaseSummary`(70~88행)에는 API 가 보내는 `freshness` 가 없다.
  - API 상세는 `src/infrastructure/api/manager.py` 의 `case_detail`(약 1121~1182행)이다. 다음 확인은 `self._wakeups.active_for_cases` 로 원장을 읽는다(기본 목적은 재확인이며 재판단 약속은 보이지 않는다). `state_reason` 은 항상 빈 문자열, `last_receipt_at` 은 항상 None 이다. `CaseDetailDTO` 는 `src/infrastructure/api/manager_contracts.py:344-376` 이며 `due_at`, 대기 대상, 재판단 필드가 없다. 반면 엔티티 `ManagerCase` 에는 `due_at`, `next_user_action`(kind, label, required_role, expires_at 등), `freshness`(observed_at, stale_after, stale_reason)가 있다.
  - 중지 처리(`src/infrastructure/runtime/manager_case_control.py`)는 lease 를 가진 run 에 `stop_requested_at` 만 기록하고 확정하지 않는다. 확정 조건은 run 중지, 수신 확인 없음, outbox 취소 CONFIRMED 다(103~108행). 확정되지 않으면 `select_case_control_target` 이 NEEDS_TAKEOVER 를 고르고, `project_case_execution`(`src/domain/services/manager_case_decisions.py:101-106`)이 이를 FAILED_TAKEOVER 로 투영한다. outbox 상태와 취소 결과의 대응은 `src/infrastructure/outbox/worker.py:236-281` 의 `request_cancel_in_transaction` 이 원본이다(cancelled→CONFIRMED, outcome_unknown→UNKNOWN, dispatched·dead_letter·expired_unexecuted→NOT_CANCELLABLE_ALREADY_EXECUTED, leased 이고 발송 시작 뒤→REQUESTED). 읽기 전용 어댑터는 이 대응을 같은 규칙으로 계산해야 한다.
  - 알림함의 원장 없는 시각은 `web/lib/inbox-item.ts:136` 과 `web/components/InboxItemCard.tsx:113-117` 이다. `BriefingItemDTO`(`manager_contracts.py:141-172`)에는 `next_check_state` 가 없다. run 항목은 `manager.py` 의 run 브리핑 투영(약 744, 761행)에서 `now + timedelta(minutes=5)` 를 `next_check_at` 과 `execution_next_check_at` 에 넣는다.
  - tick 상태 판정은 `src/infrastructure/composition/parts.py` 의 `manager_worker_delayed()`(1140행)와 도메인 `is_worker_delayed` 를 재사용한다. 대화 API 는 `src/infrastructure/api/main.py:790` 에서 probe 를 주입받고, 예외는 지연으로 처리한다(`manager_conversations.py:234-239`). 업무 API 에도 같은 방식으로 주입한다. K06 소비자 조립 플래그는 `MANAGER_WAKEUPS_ENABLED` 다.
  - `/manager/work` 는 이미 있다(`web/app/manager/work/page.tsx`, 행 매핑 `web/lib/manager-work-view.ts:26-35`). 섀도잉 센서(`web/lib/surfaces.test.ts:67-86`)는 최상위 `app/<surface>/page.tsx` 만 검사한다.
  - 기존 웹 시험은 `ManagerCaseDetailSurface.test.ts`(4건, 다음 확인 6상태 포함), command `route.test.ts`(3건), `manager-work-view.test.ts` 다. 백엔드 정직성 시험은 `test_manager_case_api_pg.py:111`, `test_manager_case_approval_outbox_pg.py`(165, 261, 295, 356, 396행), `test_manager_authority_matrix.py:73`, `test_manager_next_check_owner_pg.py` 에 있다.
  - `EVENT_LABEL`(`ManagerCaseDetailSurface.tsx:86-96`)에는 `case.recheck_advanced`, `case.recheck_scheduled`, `case.monitoring_resumed`, `case.source_data_awaited`, `case.manual_result_attested` 가 없어 원문이 그대로 표시된다. 반면 `case.stopped`, `case.taken_over` 는 src 에서 쓰이지 않는다(중지는 `case.lifecycle_transitioned` 로 기록된다).
- e2e 환경. 매니저 live 하네스(`playwright.manager.config.ts`, `e2e/manager/harness.ts`)의 기본 DSN 은 `127.0.0.1:5433/storeos_dev` 다. 이 작업에서는 5433 과 `storeos_dev` 를 쓰지 않는다. 따라서 55468 서버에 전용 DB 를 만들고 `STOREOS_MANAGER_E2E_APP_DSN`·`STOREOS_MANAGER_E2E_ADMIN_DSN` 으로 지정한다. 하네스 선행 조건(마이그레이션, `seed_local_dev.py`, `seed_franchise_demo.py`)과 `scripts/dev/run_manager_demo.py` 의 DB 가드(`LOCAL_DEV_DATABASES`)가 전용 DB 이름을 허용하는지 먼저 확인한다. `storeos_k05` 는 pytest fixture 가 매 세션 초기화하므로 e2e 용으로 쓰지 않는다.

- 2026-10-05 Mac mini 체크포인트는 [현재 U05 기록](u05-checkpoint-20261005-macmini.md)을 따른다. 위 Notes의 기존 줄 번호/실행 전 조사는 과거 근거다. 실제 최신 숫자와 남은 한계를 현재 기록과 TESTING에서 확인한다.


## 2026-10-05 current 통합 checkpoint — 역사 본문 보존

As of `2026-10-05T14:44:14.366397+00:00`. Primary HEAD `07a0e5b7291823859ac130e94921eb1dfe6a3c85` + 승인된 통합 delta; historical M3 HEAD `9d0e960864f2f0fc13b4aa2f5ee5e53618d9078d`. 이 추가 기록은 root/소유자의 실행 artifact를 읽어 연결하며 기존 본문·날짜·checkbox·실패/완료 이력을 다시 쓰지 않는다. 작성자 제품 실행0이다.

Overview와 Notes의 최초 발견·줄 번호는 당시 baseline 근거이며 현재 미해결 결함 목록으로 재사용하지 않는다. [current manager11](../../../../evidence/plan68-integrated-browser/manager-11-result.json)은 실제 UI/BFF/API/합성 DB·고정 local model의11passed/retry0이며 직원/contact 시나리오는 포함0이다. 현재 next-check liveness와 message lease/settlement 인수는 [worker liveness12](../../../../evidence/plan68-m3-pg/q03-liveness-k08-race-progress.json), [F2 Phase1](../../../../evidence/plan68-m3-pg/q03-message-phase1-passed-result.json), [F2 Phase2](../../../../evidence/plan68-m3-pg/q03-message-phase2-new-pg-passed-result.json), [F2 Phase3](../../../../evidence/plan68-m3-pg/q03-message-phase3-new-pg-passed-result.json)를 각각 따른다. 위 Status·checkbox·원래 phase/과거 full38879 기록은 바꾸지 않으며 U05 전체 완료로 올리지 않는다.

[통합 full83857 최종 결과](../../../../evidence/plan68-integrated-current-full-web-failure/result.json)은 실제 exit1이다. 당시 source3005/digest `df6be10ac97219fb24988469d665704d71fe2de48fed11c1d32ccec493849b34`에서 backend10801passed/40skipped는 exit0, web2998passed/1failed/6skipped는 exit1이었다. [required47/expanded68 실제 node 결속](../../../../evidence/q03-current-backend-required-nodes-actual.json)의 base47/expanded68은 모두 실제 setup/call/teardown passed이며 전체 gate 승격과는 구분한다. 후속 source/test delta나 owning 수리 통과를 이 full의 통과로 바꾸지 않는다. 중간 literal full93943은 문서 링크4개 dangling citation 실패를 관측한 뒤 root가 중단했다. 실제 exit2/1failed1185passed31skipped/189.48초, 당시 frozen3007 변경0이며 통과가 아니다. [중단 및 링크4개 수리 기록](../../../../evidence/plan68-final-full-document-citation-repair.json)과 root가 통보한 owning sensor4passed/0.02초/exit0를 구분한다. Root는 네 TESTING evidence 링크만 고쳤으며 이를 제품 동작 수리나 전체 gate 통과로 바꾸지 않는다. [링크 수리 후 full79285 최종 결과](../../../../evidence/plan68-integrated-full-after-citation-repair-result.json)는 actual exit1이며 backend6failed/10842passed/40skipped/2365.19초로 종료했다. Frozen3007/digest `ada34bf4e8533f7182256b44ba8e43ad21e62f41f43e772607c30b7729451bd5` 변경0이다. [79285 node 결속 기록](../../../../evidence/q03-required-nodes-full79285-backend-failure-actual.json)의 required47/expanded68 개별 사례는 통과했으나 전체 backend 실패 때문에 metadata_valid/required_binding_complete는 false이고 gate 승격은 없다. Runner가 `DATABASE_URL`, `STOREOS_APP_DSN`, `STOREOS_SERVICE_DSN` 세 production DSN alias를 주입해 미구성 거절 시험에서 서비스를 실제 autowire한 환경 문제는 alias3만 제거했다. [환경 수리 owning6](../../../../evidence/plan68-unconfigured-owning-after-env-correction-result.json)는 root session85158 actual6passed/3.81초/exit0/변경0이다. 제품·시험은 바꾸지 않았고 검증용 합성 test profile과 실제 guard는 유지했다. [수정 runner](../../../../run_plan68_integrated_full_after_env_correction.py) SHA `51015f0e948218d25bff9c42d97c04dd46a539d67e1a50b82d2e8f2ae41cc8b1`로 같은 [동결3007](../../../../evidence/plan68-integrated-full-after-citation-repair-freeze.json)에서 새 literal full root session80891을 실행했다. [새 full 실행 기록](../../../../evidence/plan68-integrated-full-after-env-correction-result.json)의 started2026-10-05T14:37:45.367710+00:00, status running/exit null이며 최종 결과는 pending이다. Owning6을 전체 gate 통과나 미래 예상 통과로 바꾸지 않는다. G68-M2·task 완료·counts·holds는 유지한다.
