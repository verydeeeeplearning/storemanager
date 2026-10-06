# PLAN68 다음 에이전트 인수인계 — 2026-10-07 Mac mini

> 원격 보존용 WIP 안내: 사용자가 이 Mac 작업본의 push를 요청했다. 아래 HEAD·dirty 수는 인계 작성 직전의 기준이며, 이 문서를 포함하는 보존 커밋 이후 현재 HEAD는 git log -1로 직접 확인한다. 제품 구현 중지는 유지하고, 0170 회귀와 회차·제어 미완료를 보존한다.

작성: 2026-10-07T00:46:21.376820+09:00 (한국시간). 이 문서가 20261004/20261005 인계의 최신 상태 설명보다 우선한다. 옛 인계는 당시 증거로 보존한다.

**현재는 구현 중지 상태다.** 사용자가 “현재까지 구현한걸로 멈춰보자…설계 자체/Overengineering/전체검증 방향을 진단”하도록 지시했고, 이어 서브에이전트와 이번 인계 작성을 요청했다. 이 세션에서는 진단과 문서만 작성했다. 새 개발 작업 지시가 있으면 그 재개 범위를 따르며, 이 파일의 존재만으로 과거 “전체 계속” 문구를 자동 실행하지 않는다. 이전 로컬 구현 권한은 보존되어 있고, 명확한 재개 지시를 받으면 routine 구현 승인을 다시 묻지 않는다.

## 1. 정확한 작업 위치와 보존 상태

| 항목 | 상태 |
|---|---|
| 구현 폴더 | /Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager |
| 브랜치 / HEAD | codex/plan68-u05 / 6822f5e5e4c19c7baaaf5f7530b50be678a1ccdb |
| 인계 작성 직전 dirty | 추적 수정22개 + 새 제품/시험15개; 문서·증거 untracked는 별도 |
| 마지막 로컬 commit | fix(manager): restore accepted reviews and fence reassessment periods |
| 원본 clone main | /Users/second_brain/Developer/dot-projects/storemanager, 9d0e960864f2f0fc13b4aa2f5ee5e53618d9078d; 읽기 재확인, 변경0 |
| 작업 자료 폴더 | /Users/second_brain/Documents/Codex/2026-10-06/task |
| 실행 프로세스 | 2026-10-07 00:42:46 KST 확인: 소유 PLAN68 시험·개발 서버0. 프로세스 종료0 |
| 컨테이너 | 기존 core/KP 두 개 running; 아래 프로필 재사용. 생성·중지·변경0 |

clone/pull/reset/stash/강제 checkout으로 이 폴더를 덮지 않는다. 원본 clone, CAL/Factory/Hermes, 다른 프로젝트 프로세스도 건드리지 않는다. 먼저 HEAD·dirty·최근 파일과 소유 프로세스를 다시 읽어 중복 쓰기를 피한다. 이 인계·증거 추가 때문에 문서 dirty 수는 이후 증가한다.

[인계 직전 수정 파일/새 파일/SHA 목록](evidence/design-audit-handoff-20261007/working-tree-before-handoff.json), [전체 dirty183파일 보존 목록](evidence/design-audit-handoff-20261007/pause/pause-state.json), [보존 확인](evidence/design-audit-handoff-20261007/pause/preservation-check.json)을 따른다. 기존 호출자의 untracked node-report4개는 manifest의 caller_untracked_reports_preserve에 명시했다. 임의 stage/delete하지 않는다. 현재 src/test/web에는 audit 동안 바이트 변경이 없다.

## 2. 먼저 읽을 정본

AGENTS.md → [HARNESS](../../HARNESS_PROTOCOL.md) → 본 파일 → [종합 설계 진단](evidence/design-audit-handoff-20261007/assessment.md). 다음 구현의 정본은 PLAN_00/25와 [PLAN68](../../plans/PLAN_68_agent_first_manager.md), [계약68A](../../plans/PLAN_68A_agent_manager_contracts.md), [경험68B](../../plans/PLAN_68B_agent_manager_experience.md), [검증68C](../../plans/PLAN_68C_agent_manager_verification.md)다. [공식49 대장](implementation-status.json), [기존 U05 계획](u05-implementation-plan-20261005.md)은 최신 코드·증거와 대조한다.

web/E2E에 들어가면 docs/agents/e2e-control.md의 필요한 절과 e2e/SSOT.md를 직접 읽는다. 백엔드 현재 상태는 docs/agents/execution-status.md, LangChain 변경은 docs/agents/langchain-ecosystem.md를 읽는다. 이 Mac에 .agents/skills가 존재한다는 근거는 없다. 파일 경로는 rg --files로 발견하고, git ls-files는 프로그램에서 -z로 읽는다. archive/reference vendored 프레임워크 코드를 구현 근거와 혼동하지 않는다.

## 3. 무엇이 구현되었고 어디서 끊기는가

| 흐름 | 현재 실제 상태 | 중요한 한계 |
|---|---|---|
| 로그인 원 요청 복귀·직원 권한 경합 | 앞선 checkpoint에 구현·관련 증거 보존 | 전체 M3 완료로 승격하지 않는다 |
| 근무표 확정·직원 명시 확인·달력 | 기존 commit에 반영, 실제 모바일 browser 확인 | 달력은 다시 구현할 필요 없다. [증거](u08-published-revision-receipt-calendar-20261006-macmini.md) |
| 일회 텍스트 검토·Case 접수·cold 복원·재확인 | 실제 저장/worker/관련 흐름 존재 | 실 모델 품질과 전체 업무 완료는 별도 |
| 직원 문의 승인→APP 게시→본인 응답 | 실제 API·기본 driver/worker 통합 | 시험이 문의 준비본을 직접 API로 만든다. 점주 UI/manager 준비 producer는 미확인·미연결 |
| 유한 반복 요청 검토 | typed schedule, 기간·cadence·latest_only, API/UI/PG/고정 모델 browser 증거 | 정확한 검토이지 실제 모델 품질 증명은 아님 |
| 반복 책임 접수 | 실제 parent/snapshot/첫 wakeup/원 decision 원자 저장, replay·cold read·rollback | 이후 소비·제어 없음. 이 후보에 아래 SQL 회귀가 존재 |
| 기본 tick 반복 회차 | **미구현**. 마지막 실제 RED2실패/1통과 | 부모 조회·중지·재개·결과도 미완료 |

반복 후보의 주요 파일:
- domain: src/domain/entities/manager_recurring_intent.py, manager_recurring_acceptance.py, manager_responsibility_decision.py, manager_responsibility.py, wakeup_commitment.py
- persistence: manager_recurring_acceptance_owner.py, manager_recurring_metadata.py, manager_intent_acceptance_repository.py, manager_decision_repository.py
- migrations: 0169_manager_recurring_review.sql, **0170_manager_recurring_acceptance.sql**
- 배선: src/infrastructure/composition/parts.py의 MANAGER_RESPONSIBILITIES_ENABLED는 접수만 연결한다. runtime.py에는 responsibility_round consumer/driver가 없다.
- 시험: test/integration/test_manager_recurring_acceptance_pg.py, test_manager_recurring_preview_pg.py, **test_manager_responsibility_rounds_pg.py**; domain/agent recurring 시험과 web/components/ManagerConversationSurface.recurring.test.tsx

ManagerWakeupClaims/ConsumeManagerWakeups/RunFactory는 재사용 대상이다. 현재 manager_wakeup_store.py의 target은 case_id와 Case accepted snapshot 전용이다. 부모 ID를 가짜 Case로 치환하거나 새 cron/agent loop를 만들지 않는다. LangGraph/LangChain ToolStrategy와 canonical RunContextResolver를 유지한다.

## 4. 재개 시 먼저 처리할 결함과 설계 결정

**P1: 미커밋0170이 기존 재판단 admission을 제거한다.** [0154:144](../../../src/infrastructure/persistence/migrations/0154_manager_reassessment_results.sql#L144)의 reassess 분기가 [0170:427](../../../src/infrastructure/persistence/migrations/0170_manager_recurring_acceptance.sql#L427)의 plan-only 조건에서 빠졌다. 실제 manager_reassess_runs.py:34는 reassess를 발급하고 Python producer는 여전히 허용한다. 0170 적용 뒤 기존 유효 재판단 결정이23503으로 거절되는 높은 확신의 코드 모순이다. 현재 후보의 결함이며 운영 발생/새 RED재현으로 보고하지 않는다. **발견 후 수정·시험0**이다.

최근 접수 PG68에는 기존 재판단 결정 insert가 빠져 있었다. 재개하면 이 결함을 가장 작은 기존 caller 회귀로 먼저 다루고 test_manager_reassessment_tick_e2e_pg.py, test_manager_reassessment_source_clock_pg.py, test_manager_reassessment_requests_pg.py 및 실제 decision 저장 시험을 영향 목록에 포함한다. 공유 SQL 함수를 예전 migration에서 통째로 복사하면 최신 허용 조건이 사라진다. 기존 guard를 보존하는 좁은 확장/helper를 검토한다.

그다음 다음 계약을 짧게 결정하고 한 수직 흐름만 닫는다.
1. 안정된 parent ID / immutable acceptance revision / lifecycle version·stop epoch의 관계. 현재 parent별 snapshot UNIQUE이고 accepted parent는 v1/epoch0/INSERT만 허용되어, 재개·중지는 callback만 추가해서 완성되지 않는다. 이는 의도적 phase-frozen 제약이며 기존 완료 resume의 회귀는 아니다.
2. 같은 업무 기간을 반복 확인할지, 회차에서 새 기간을 파생할지. 현재 schedule만으로는 두 의미가 구분되지 않는다. 처음엔 fixed scope로 제한하거나 사람이 검토하는 좁은 typed rule을 둔다. 모델이 각 회차 날짜를 조용히 바꾸게 하지 않는다.
3. 접수 activation과 실제 consumer/stop readiness. 실제 예약 INSERT는 실행 가능함의 증거가 아니다. 현재 staged candidate를 사용자에게 완성된 지속 책임으로 제공하지 않는다.

4명 독립 진단의 판단은 core 개념 분리는 타당하나 공통 규칙의 수동 복사·비공개 저장소 객체 사슬·사용 흐름 이전의 계약 폭 확대가 변경을 증폭한다는 것이다. 별도 snapshot/link는 legacy v2 byte/hash·Case FK·운영 보존·RLS를 유지하는 타당한 선택이다. 권한·멱등성·stop·영수증·DB 방어를 제거하거나 광범위 framework/테이블 통합을 먼저 하지 않는다.

[아키텍처](evidence/design-audit-handoff-20261007/architecture/architecture-review-independent.md), [과잉설계](evidence/design-audit-handoff-20261007/overengineering/assessment.md), [검증 운영](evidence/design-audit-handoff-20261007/verification/read-only-verification-audit.md), [사용자 흐름](evidence/design-audit-handoff-20261007/flow/independent-flow-audit.md)에 선택지·효과·위험을 기록했다.

## 5. 실제 검증과 정확한 적용 범위

아래는 **기존 실행 기록**이다. 이번 audit/인계는 시험을 실행하지 않았다. 각 파일의 freeze_digest/로그 SHA/시점을 따른다.

| 기존 게이트 | 실제 결과 | 범위·시점 |
|---|---|---|
| [recurringaccept-relatedpg1](evidence/design-audit-handoff-20261007/phases/recurringaccept-relatedpg1/result.json) | 68pass/skip0, exit0 | 접수/복원/격리/관련 기존 책임·Case; 10/06 23:50 KST 종료. reassess insert는 미포함 |
| [recurringaccept-relatedunit2](evidence/design-audit-handoff-20261007/phases/recurringaccept-relatedunit2/result.json) | 201pass, exit0 | 단위·원 v2 호환·closed purpose·composition·clean arch; 10/06 23:58 KST |
| [recurringaccept-static3](evidence/design-audit-handoff-20261007/phases/recurringaccept-static3/result.json) | Ruff/format/mypy759 통과 | 10/06 23:52 KST. 후속 회차 RED 파일 전체 검사와 동일 source라고 합치지 않는다 |
| [recurringround-red1](evidence/design-audit-handoff-20261007/phases/recurringround-red1/result.json) | 2fail/1pass, exit1 | 10/07 00:00 KST. child0/권한 상실 claim0; 미래 예약 무변화 |
| [반복 이전 literal full](evidence/design-audit-handoff-20261007/full-before-recurring/result.json) | backend11314pass40skip / web3325pass6skip / security1475pass0skip, exit0 | 10/06 21:30→22:31 KST. freeze831c44e9…a2f4a0dd, 4284 files; **0169/0170/모든 후속 반복 변경 미포함** |

recurring private review의 scoped PG87/web3328/static/고정 모델 browser 증거는 [당시 기록](recurring-review-20261006-macmini.md)을 따른다. 그 문서의 parent 미구현 표시는 작성 시점의 역사다. current parent acceptance 코드 존재와 대조한다.

원인 미확정: 과거 full wakeup11실패는 공통 초기 메시지 fixture가 completed 대신 failed된 지점까지 확인했고 후속 full은 통과했지만 최초 원인은 확정하지 못했다. 403 연결 화면도 최초 원인 미확정이며 StoreManager 제품 오류로 단정하지 않는다. Python3.14 종료 경고와 raw 실패 기록은 보존한다. 새 migration 회귀 발견으로 기존 green을 최신 전체 green으로 말하지 않는다.

## 6. 개발 검증 방식을 바꾸는 제안

사용자가 반복 전체 검증 방향을 직접 문제 삼았다. HARNESS의 Phase별 전량 금지와 웹/모든 계약 변경 full·Phase gate 문구가 충돌한다. **현재 정본을 자동 수정하지 않았다.** 재개 범위에서 정책을 명확하게 정리한 뒤 빠른 feedback와 최종 전량을 구분한다.

- 수정 중: 실제 실패 node/기능 + static + 바뀐 실제 DB/현재 권한 불변식.
- 흐름 후보: caller 기준 영향 회귀, migration·격리 목록, 기존 producer/stop/recovery, UI·OpenAPI·공유 센서. 신규 목적만 검사하지 않는다.
- 안정된 기능/계약 묶음 종료: frozen verify:full1회 + 해당 실제 browser critical flow. full에는 Playwright가 포함되지 않는다.
- 광범위 회귀는 큰 인수 경계에 유지. 격리 security의 보장을 조용히 삭제하지 않는다. cheap prerequisite를 긴 backend 뒤에서 처음 발견하지 않게 한다.

실측은 scoped phase223건, 광범위10건(verify:full9 + 전체 backend 진단1), 경과 합373.34분이다. full9 중 성공3/자연 실패2/의도 중단4다. 최신 성공61.64분의98.5%가 backend+security이고 integration setup 합1468초다. 특정 fixture 원인/절감시간을 측정 없이 단정하지 않는다.

명령은 기존 /Users/second_brain/Documents/Codex/2026-10-06/task/run-plan68-canonical-phase.py의 고유 tag + pytest 실제경로 또는 static을 사용한다. wrapper는 승인된 DSN·단일 소유·freeze를 강제하며 기존 tag를 덮어쓰지 않는다. 새 시험 재개 전 관련 지침을 읽고 원 실패 assertions를 skip/xfail/expectation 완화로 숨기지 않는다. 원 template/적용 script를 재실행하여 현재 변경을 중복 적용하지 않는다.

## 7. 환경·권한·데이터 경계

[현재 metadata](evidence/design-audit-handoff-20261007/handoff-readonly-environment.json):
- core storemanager-plan68-test, 127.0.0.1:55468. pytest용 storeos_plan68_m3_20261005.
- KP storemanager-plan68-kp-test, 127.0.0.1:55469, AGE1.5.0/vector0.8.7, CPU2/RAM2GB/PID256/--rm. 기존 승인된 컨테이너 재사용. 이번 metadata는 자원/포트/running만 읽었고 extension 버전을 새 SQL로 확인한 것은 아니다.
- browser storeos_dev_plan68_e2e는 pytest profile과 분리한다. **reset/reseed 금지.** 원 확정v8/ACK/실제 근무·문의 영수증을 보존한다. 10/06 14:44→15:14 KST의 기존 APP 창은 이미 만료했다. 기존 preparation/approval을 재사용해 새 유효 기간을 꾸미지 않는다.
- 실제 PG 시험은 같은 DB에서 root 한 소유자씩. subagents/xdist로 공유 DB를 병렬 실행하지 않는다. production DSN aliases/libpq service/options를 제거한 기존 runner를 사용하고 .env·인증·운영 설정을 임의 변경/출력하지 않는다.

로컬 합성 구현·검증·문서·로컬 commit은 이전 승인 범위지만 최신 중지 지시가 우선한다. 모든 구현은 GPT-6.1 Sol. push/PR/merge/배포, 운영/실고객/실기기 파일럿, 외부 발송·voice egress, 새 인증/실제 보안 권한, 유료 서비스는 별도 승인 대상이다. Docker SQL 로그 조회의 이전 auto-review 거절을 우회하지 않는다.

## 8. 남은 전체 범위와 다음 완료선

공식 대장은 complete2/verification1/in_progress20/pending26, 21요구 unverified를 유지한다. 이것은 최신 제품 흐름의 상세가 모두 반영된다는 뜻은 아니다. HANDOFF/remaining 상세의 stale 문구는 코드와 최신 증거로 대조하고, 이번 문서·scoped 숫자로 status를 승격하지 않는다.

아직 부모 회차·현재 원천 재판단·stop/resume/handover, M3 세 업무와 K11 업무 완료 projection, K15 전체 보존/만료, M4 보고·개선·privacy, M5 local voice/사용자 avatar, M6 관측·전환·최종 인수가 남았다. 실 모델 품질·운영/외부 rollout 증거도 별도다. accepted operational 기간과 private evidence TTL(K15)의 기존 공백, 원 wholeFacts 표시(K11)의 공백도 읽는다.

재개 지시가 주어지면 첫 보고는 정확한 HEAD/dirty·충돌 없음·첫 좁은 수정으로 한다. 우선 새0170의 기존 재판단 회귀를 처리하고, 근무 문의의 제품 준비 진입→응답→새 승인→확정→ACK 또는 반복 검토→접수→기본 tick child→조회/중지 중 **하나의 완료선**을 잡는다. 첫 child 생성은 기술 checkpoint이며 지속 책임 사용자 제공 완료가 아니다. 한 흐름을 끝내기 전 후속 타입/보고/음성으로 폭을 넓히지 않는다. 기존 최종49/21 목표를 조용히 삭제하지 않는다.

인계 증거 파일은 [manifest](evidence/design-audit-handoff-20261007/manifest.json)에 원본/SHA를 기록한 exact copies다. 추가 freeze manifests·실패/raw log·모든 적용 history는 기존 작업 자료 폴더에 보존되어 있다. 이 인계 작성에서는 소스·시험·DB 변경/실행0, commit/push0이다.
