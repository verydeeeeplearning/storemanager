# PLAN68 독립 사용자 흐름 감사 — 읽기 전용

기준: `/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager`, HEAD `6822f5e5e4c19c7baaaf5f7530b50be678a1ccdb`와 보존된 미커밋 반복 변경. 구현·시험·서버·DB·외부 작업은 실행하지 않았다. 아래 시험 결과는 기존 실행 영수증을 읽은 것이며 새 검증이 아니다. 파일 인용은 이 저장소 기준이다. 시험 보조 코드의 절대 경로는 별도 표시한다.

## 판단

**최근 반복 책임 구현은 사용자에게 끝까지 보이는 흐름보다 저장 계약이 앞섰다. 그러나 PLAN68 전체가 기반만 만들고 사용자 가치를 전혀 내지 못했다는 평가는 틀린다.** M1의 텍스트 접수/재방문, M2의 단일 Case 재확인, 실제 근무표 수정/승인/직원 확인/달력, 문의 승인/APP 게시/본인 응답의 로컬 배선은 존재한다. 다만 문의 준비는 시험에서 직접 API로 생성하고 반복 책임 소비자는 아직 없으며, 통합된 자율 매니저 전체 여정·완료 projection·운영 활성화는 다르다.

계획은 처음부터 수직 슬라이스를 요구했다(`docs/HARNESS_PROTOCOL.md:59`, `docs/plans/PLAN_68_agent_first_manager.md:398`). 특히 첫 결과 GREEN은 **마진 자료부족 → 앱 종료 → 사람이 자료 보완 → worker 재개 → 근거 있는 조사 결과**를 권고했다(`PLAN_68_agent_first_manager.md:201`). 현재 U09/U10은 pending이고 U08에 실제 구현/검증이 집중됐다(`docs/release/plan68/implementation-status.json:1194`, `:1240`, `:1254`). 이는 엄밀한 실행 순서의 변화를 보여준다. 그 자체로 사용자 달력 요청이나 실제 승인 경계 구현이 불필요했다는 뜻은 아니다.

## 현재 제공되는 최소 흐름과 증거 한계

| 흐름 | 현재 관측 가능한 끝 | 끝까지 인정하지 않는 부분 |
|---|---|---|
| 텍스트 일회 맡김 | 메시지 저장 → 실제 해석/계획 run → 검토 → confirm → Case → 재방문 같은 업무/원 accepted review 복원 | 실제 모델 품질, 질문/변경/중지 모든 intent owner, 지속 책임 전체 |
| Case 재확인 | 실제 source commit/inbox → 기존 Case wakeup → 기본 runtime 재확인/다음 행동; M2는 K08-A와 U05 읽기/등록된 다음 확인으로 로컬 인수 | 모든 source writer/전체 교정/HQ 충돌/K11 결과, 전역 liveness 및 운영 활성화 |
| 근무표 수정/확정 | 기존 UI에서 변경 초안 → 승인요청 → 실제 driver/aggregate 원자 게시 → 직원 본인 확정 근무 → 명시 ACK/응답유실 재시도 → 달력 | 자연어 근무 공백 접수부터 모든 조정·후속 문의·당사자 확인까지 하나의 통합 여정 |
| 직원 문의 | UI 맡김/confirm → **시험이 contact-preparations API 호출** → 실제 driver 승인대기 → UI 승인 → 실제 driver/aggregate APP 게시 → 직원 달력/본인 요청/응답 | 점주 화면/agent가 실제 문의 준비를 선택·생성하는 연결; 한 시험에서 응답 이후 최종 새 근무 결정/확정/ACK까지 |
| 반복 책임 | 유한 주기/기간 해석·검토 + 원 검토/부모/첫 wakeup의 원자 저장 | 기본 tick 첫 실제 child, 다음 회차, 부모 제어, 결과 확인, 운영 활성화 |

근거: M1 gate `docs/release/plan68/m1-gate-record-20261004.md:5`, `:26`; M2 gate `m2-gate-record-20261005.md:3`, `:19`, `:21`; 원 accepted review 복원 `review-recovery-20261006-macmini.md:3`; 근무 확정/ACK/달력 `u08-published-revision-receipt-calendar-20261006-macmini.md:13`, `:17`, `:21`, `:25`, `:27`; APP 문의 `k09-contact-app-20261006-macmini.md:3`; 직원 원천/독립 소비 `k07-staff-source-20261006-macmini.md:3`, `:7`.

**문의 시험의 정확한 qualification:** `/Users/second_brain/Documents/Codex/2026-10-06/task/plan68-contact-app/browser/tests/contact-app.spec.ts:36–38`에서 시험이 수신자·본문·기간·후속 횟수를 구성하여 `owner.context.request.post(contact-preparations)`를 호출한다. 저장/승인/효과를 mock한 것이 아니다. 같은 디렉터리 `fixtures/contact_app.py:174–194`의 stage/resume은 실제 PostgresRunQueue claim → 기본 agent driver → queue settlement를 하고, resume은 실제 aggregate saga worker.dispatch까지 구동한다. 이 호출은 실제 worker를 수동으로 펌프하는 합성 시험이며 그 자체는 누락된 제품 기능을 주입하는 것이 아니다. **비즈니스 준비본을 시험이 대신 생성한다는 점**이 UI/agent 여정의 한계다.

실제 소스에서도 `src/infrastructure/api/schedules.py:3324–3367`는 인간 API 요청을 ContactSender.HUMAN으로 준비하며 `:3373`에서 실제 runtime 연결한다. `src`/`web`/`e2e`의 `prepare_vacancy_contact`, `contact-preparations`, `PostgresManagerContactPreparations`, 해당 `.prepare` 호출을 대조한 결과 준비 생성 caller는 route→service뿐이었다. 웹은 BFF(`web/app/api/vacancies/[[...operation]]/route.ts:51`)만 발견했고 제품 UI caller는 발견하지 못했다. runtime builders는 owner를 조립/검증하며, mgr01 판단은 pure read/context/deterministic domain 계산만 통과시킨다(`src/infrastructure/runtime/manager_decision_runtime.py:90–98`). 따라서 별도 발견되지 않은 호출자가 없다고 절대 증명하는 대신, **현재 확인한 제품 경로에서는 UI/manager의 준비 producer가 연결되지 않았음**으로 판정한다.

## 반복 흐름의 끊긴 지점

```text
기존 일회:
/manager 발화 → durable message → mgr01 해석/계획 → 검토/confirm
 → Case + accepted snapshot + Decision → source event/Case wakeup
 → default claim + current authority → recheck/reassess run
 → Case 관찰/다음 행동 → 기존 상세
                           ↓ staffing
                 [준비본 선택·생성의 UI/agent bridge 미확인]
                 contact-preparation API → peo01 → 승인함
                 → normal resume → APP receipt → staff reply
                 → source inbox → Case wakeup → 조정/근무 확정/ACK

새 반복:
발화 → 유한 반복 검토 → confirm
 → immutable accepted responsibility + ACTIVE/SCHEDULED parent
 → responsibility_round 첫 wakeup
 → [기본 claim purpose/target 소비자 없음]
 → 실제 round→child Case 없음
 → [부모 control / 결과 projection / 반복 목록·상세 없음]
```

부모 저장은 `src/infrastructure/persistence/manager_recurring_acceptance_owner.py:105–139`에서 ACTIVE/SCHEDULED와 첫 responsibility_round 예약을 만든다. 결과는 case_id=None/responsibility_id를 반환한다(`:225–234`). 반면 기본 wake 조립은 `src/infrastructure/composition/runtime.py:1309–1313`에서 `PostgresManagerWakeupClaims(app_factory)`를 그대로 사용하며, 기본 purpose는 `src/infrastructure/persistence/manager_wakeup_store.py:186`의 CASE_MONITORING_RECHECK다. 해당 resolver는 subject_id를 case_id로 쓰고 Case 전용 accepted snapshot을 읽는다(`:252–302`). tick은 이 조립된 wakeup/reassessment만 호출한다(`runtime.py:2992–2998`, `:3031–3050`).

실제 RED는 `test/integration/test_manager_responsibility_rounds_pg.py:31`, `:87`이고 기존 로그 `/Users/second_brain/Documents/Codex/2026-10-06/task/plan68-canonical-phases/recurringround-red1/run.txt:100–102`는 첫 child 생성과 권한 상실 attention이 2failed, 미래 예약 무변화 1passed다. 미래 예약의 pass는 미래에 실행된다는 뜻이 아니다. 로그의 maintenance UndefinedTable 경고는 별도 환경 관측이며 두 assertion이 깨진 사실/소비자 코드 부재와 구분한다.

UI도 아직 Case 중심이다. `web/components/ManagerConversationSurface.tsx:593–602`는 accepted의 case_ids만 상세 링크로 연결하고, `web/app/manager/work/page.tsx:63`은 계속 살피기를 아직 맡길 수 없다고 표시한다. accepted 부모가 있어도 동일 대상을 다시 찾아 상태/중지/다음 확인을 볼 제품 흐름이 없다. 새 책임 flag(`src/infrastructure/composition/parts.py:1192`)가 꺼져 있으면 partial acceptance가 열리지 않으므로 운영 피해가 발생했다고 단정하지 않는다. 켜면 검토 버튼/부모 저장·목록 문구가 엇갈릴 수 있다.

## 필요한 복잡성과 앞당겨진 복잡성

- **본질적:** 앱 종료/재시작에도 약속 유지, tenant/store/current actor 경계, exact review/policy/version 승인, 중복 효과 방지·결과불명·재시도, immutable 원 검토와 현재 판단의 분리, 직원 private 이유 최소화, source freshness, 부모와 회차/child 수명 분리 및 부모 stop barrier. 제거하면 R68-01/03/04/05/07/08/09/10을 훼손한다(`PLAN_68_agent_first_manager.md:110–121`; 권위 분리 `PLAN_68A_agent_manager_contracts.md:72–76`, `:114–121`).
- **반복에서 본질적:** review된 기간/주기/기준시각, 늦은 tick의 처리 정책, 회차 고유키, 현재 권한, stop_epoch, expired parent에서 새 child 금지, 개별 child 실패와 부모 전체 종료의 구별. 단순 cron+자연어 재해석으로 대체하면 원래 맡긴 조건/승인/멱등성이 바뀐다.
- **수직 종료 이전에 미룰 수 있는 것:** M4의 새 proactive report/delivery/improvement/철회 UI, M5 voice, M6 default-entry rollout/파일럿, 전체 3D avatar, 추가 업무/연동. 이들은 받아들인 최종 요구이므로 **순서를 늦출 수 있을 뿐 조용히 삭제할 수 없다**. Q04는 새 K12/K13 보고를 직접 선행으로 요구하지 않는다(`PLAN_68C_agent_manager_verification.md:258`, `:278`, `:291`). 음성 제외 텍스트 cohort는 명시적으로 허용된다(`PLAN_68_agent_first_manager.md:61`; `PLAN_68C_agent_manager_verification.md:40`).
- **축소 후보지만 증거 부족:** immutable snapshot/decision/event/link의 수가 많거나 0170이 535줄이라는 사실만으로 중복 권위/불필요한 테이블을 증명할 수 없다. 관계별 독립 수명/재시도/인가를 표로 대조한 뒤 축소해야 한다. 현재 이미 구현된 보안/트랜잭션 장치를 삭제하는 것보다 새 기능 병행을 멈추고 consumer/UI bridge를 닫는 편이 위험이 작다.

## 세 가지 구체적인 완료 경계

1. **이미 있는 UI 가치 유지 + 한 운영 업무 완성:** 직원 달력/확정/ACK를 현재 로컬 결과로 유지한다. 새 접수 Case에서 사람 또는 bounded manager가 정확한 contact preparation을 만들 실제 제품 진입 하나를 연결하고, 실제 worker로 승인→APP→일부 시간 응답→현재 source 재판단→새 결정/근무 승인→확정→당사자 ACK→같은 Case 근거를 끝까지 잇는다. UI가 없는 단계는 문서/API 호출로 대체해 인수하지 않는다. 이때 원 승인·현재 권한·불가자 제외·최초1/후속1·Case stop·response-loss는 유지한다. **종료:** 좁은 근무 흐름 L1, 전체 M3/PLAN68가 아님. 계획 U08의 해당 기준 `PLAN_68B_agent_manager_experience.md:204–207`.
2. **현재 미커밋 반복 묶음의 기술 종료:** 검토→원자 acceptance→기본 tick의 첫 genuine child→같은 child 조회를 하나로 연결하고, 중복 tick/재시작/현재 권한 상실/미래 예약/기간 만료/원 slot/다음 예약을 대조한다. 기존 queue/claim/lease/run factory를 재사용한다. **종료:** 반복 실행 core L1; 아직 사용자 제공 가능한 지속 책임이라고 부르지 않는다. **사용자 제공 종료에는** 부모 목록/상세/next-check, stop→새 회차 및 미실행 child 차단, 재개→current policy/new revision, 개별 실패·부모 상태 표현이 추가 필수다. 첫 child만 만드는 것은 중간 checkpoint다.
3. **계획의 원 첫 결과 GREEN으로 복귀:** 한 read-only 마진 업무에 고정된 범위를 잡아 기존 MarginEntryForm 입력→durable source→worker 재조회/결정론 계산→근거 있는 결과→실제 CompletionContract 판정→앱 재방문을 닫는다. 외부 발송과 반복 부모를 처음 시연의 선행으로 추가하지 않는다. **종료:** 특정 마진 수직 L1; 세 업무/실 모델 품질/전체 gate는 후속이다. 원 계획 `PLAN_68_agent_first_manager.md:201`; 실제 인수 자극 `PLAN_68C_agent_manager_verification.md:271`, 독립 DB 원천 oracle `:293`.

추천은 사용자 첫 가치가 근무라면 1, 현재 반복 변경의 회수라면 2를 선택해 동시에 넓히지 않는 것이다. 2의 저장 계층을 버리고 새 scheduler를 만드는 것은 재작업과 승인 drift 위험이 크다. 3은 계획상 가장 낮은 effect 범위지만 현재 U09가 pending이므로 무조건 가장 적은 잔여 작업이라고 말할 근거는 없다. 기존 사용자 달력 요청은 이미 제공된 로컬 UI 가치로 보존한다.

## test pass / usable flow / production activation

- **Test pass:** 지정 frozen source·node·fixture·DB·model·시간의 assertion 통과다. 13:31 UTC의 literal full은 그 후 recurring 변경을 포함하지 않는다(`docs/release/plan68/review-recovery-20261006-macmini.md:7`; `recurring-review-20261006-macmini.md:5`). scoped 68/201 green이나 전체 11,314 green으로 consumer 미구현을 지울 수 없다.
- **Usable flow:** 허용 역할이 화면에서 맡기고 같은 대상을 다시 찾으며 필요한 승인/정정/중지/결과 확인을 할 수 있고, 앱을 닫아도 실제 backend가 약속을 수행한다. 실제 worker를 합성 시험에서 펌프하는 것은 L1 증거로 유효하지만 지속 운영 liveness/실 모델을 증명하지 않는다. 시험이 비즈니스 준비본을 직접 만드는 단계는 사용자 행동 연결의 별도 미완료다.
- **Production activation:** 코드 인수가 아니라 현 readiness·인가·정책·provider·운영·파일럿 증거의 추가 gate다. 현재 mgr01 runtime은 dev admission으로 제한되고 production에서 거부한다(`src/infrastructure/composition/runtime.py:1116–1119`; `src/infrastructure/composition/parts.py:912–914`). flag 켜기로 운영 완료가 되지 않는다. 공식 L0/L1/L2/L3와 LOCAL/PILOT/EXPAND 경계 `PLAN_68C_agent_manager_verification.md:23–40`.

## 상태와 증거의 어긋남

공식49는 complete2/in_progress20/pending26/verification1, 요구21은 모두 unverified, LOCAL/PILOT/EXPAND도 unverified다. 이는 **거짓 전체 Done 승격을 막고 있다**. M1/M2의 로컬 범위 조정도 의도적으로 명시되어 있다. 그러나 `implementation-status.json:1237`의 U08 remaining은 current full/contact producer/raw privacy 등을 여전히 미완료로 적어 후속 receipts보다 뒤처지고, 최신 HANDOFF 첫 줄(2026-10-06 13:38 UTC)은 후속 반복 후보를 정본 미적용이라고 적지만 현재 dirty에는 acceptance owner·0170·actual tests가 있다. `recurring-review-20261006-macmini.md:7`은 해당 review receipt 시점의 parent acceptance 미완료 기록이므로 역사로 유지할 수 있지만 현재 상태의 유일한 정본으로 읽으면 틀린다. 이것은 **보수적인 stale 상세**이지 완료 수를 부풀린 증거는 아니다.

더 큰 위험은 긴 로그·많은 gates가 사용 가능한 흐름의 종료 조건을 대신하는 것이다. 새 시험 숫자 대신 각 행마다 producer→consumer→composition→UI 진입→evidence 마지막 연결과 현재 missing link 하나를 표시하면 다음 작업을 좁힐 수 있다. 완료 경계를 축소하더라도 기존 전체49/21·SMB12/PLUS5·avatar·voice 목표를 삭제하지 않고 후속 backlog/제외 cohort에 남겨야 한다. PLAN68의 최종 범위 보존은 `PLAN_68_agent_first_manager.md:67–73`, 사용자 추가 avatar는 `implementation-status.json:1374–1387`에 명시되어 있다.
