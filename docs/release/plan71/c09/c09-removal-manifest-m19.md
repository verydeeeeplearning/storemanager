# P71-C09 옛 단계 파이프라인 제거 manifest

대상 트리: `C:/Users/aquap/.codex/worktrees/p71-c09` (W 후보 m19 복사본). 읽기 전용 정적 조사다.

## 1. 범위와 근거

### 1.1 이 문서가 하는 일

이 문서는 PLAN70 Phase 8(8.1~8.7)과 PLAN71 P71-C09의 제거 묶음을 실제 제거 전에 검토하기 위한 읽기 전용 manifest입니다. 파일 수정, 시험, 서버, DB 명령, 커밋을 하지 않았습니다. 모든 '확인'은 W 후보 m19 복사본(`C:/Users/aquap/.codex/worktrees/p71-c09`)의 정적 검색과 `ast` import 그래프로 얻은 사실입니다. 실행해서 확인한 사실은 없습니다.

### 1.2 대상 트리의 상태 (정적 확인)

| 항목 | 확인한 값 | 의미 |
|---|---|---|
| 브랜치와 HEAD | `claude/p71-c09`, `e036b9b1`(PLAN70 Phase 5 종료 커밋) | 후보 코드는 커밋이 아니라 작업 트리 변경입니다. `git status --short`가 508줄을 보여 줍니다 |
| migration 최고 번호 | `0226_p71_customer_opt_out_time.sql`, 파일 207개 | 의뢰서가 말한 0233이 아닙니다. 0194, 0195, 0199, 0201~0205, 0208~0210, 0212~0215, 0221~0223, 0225는 이 트리에 없습니다. 다른 후보가 가진 번호일 수 있으므로 새 DROP migration 번호는 통합 시점에 정해야 합니다 |
| 추적되지 않은 migration | 0186~0193, 0196~0198, 0200, 0206, 0207, 0211, 0216~0220, 0224, 0226 | 0001~0185만 `e036b9b1`에 커밋돼 있습니다. 후보 migration은 아직 커밋되지 않았습니다 |
| 새 경로 선택 플래그 | `MANAGER_AGENT_ENABLED`(`.env.example:58`, 기본 false) | `src/infrastructure/composition/runtime.py:1131`과 `:1594`가 이 플래그로 native 조립과 옛 단계 조립을 가릅니다. 옛 경로는 지금 플래그로 되돌릴 수 있는 상태입니다 |
| 반복 책임 플래그 | `MANAGER_NATIVE_ROUNDS_ENABLED`, `MANAGER_MORNING_CHECK_ENABLED` | `src/infrastructure/composition/manager_agent.py:244-251`. 둘 다 `MANAGER_AGENT_ENABLED`가 켜진 뒤에만 의미가 있습니다 |

### 1.3 근거 문서 (읽은 것)

- `docs/plans/PLAN_70_autonomous_manager_agent.md` 8.1~8.7(485~507행), U2(33행), D-05(449·453·468·490행).
- `docs/release/plan70/dead-code-inventory-20261007.md` §5(568행~), §6(591행~), §8, §9.
- `docs/plans/PLAN_71_adlc_engine_product_completion.md` P71-C09(88·96·152·205~216행), `docs/release/plan71/implementation-status.json`의 P71-C09, G71-NATIVE-REPLACEMENT, G71-LEVEL4-REMOVAL. 두 gate의 `status`는 각각 `not_verified`, `not_assessed`이고 `evidence`는 비어 있습니다. P71-C09는 `not_started`입니다.
- 선행 사전검토 3개: `docs/release/plan70/phase8-manifests/manager-api-removal-review.md`, `p8-db-dependency-review-20261009.md`, `p8-query-absorption-review-20261009.md`. 이 문서들은 2026-10-09에 `e036b9b1` 작업 트리에서 쓴 것이고 Phase 7 전의 사전검토입니다. 이 manifest는 그 결론을 m19에서 다시 대조했고, 달라진 곳은 해당 절에 적었습니다.
- `docs/release/plan70/evidence/r5-pipeline-map.md`(옛 15단계 지도와 공유 지점 10개).

### 1.4 확인 방법과 한계

- 호출처 검색은 Grep과 `ast` 기반 import 그래프로 했습니다(`src`, `test`, `scripts`, `e2e`, `deploy`, `infra`의 Python 약 4,000개 파일). `graft callers`는 쓰지 않았습니다.
- `archive/reference/`는 제외했습니다.
- 문자열로 조립한 경로, SQL 안의 함수 호출, 동적 SQL은 import 그래프에 나오지 않습니다. SQL 쪽은 migration 파일을 Grep으로 따로 확인했고, `pg_depend` 같은 실제 DB 조회는 하지 못했습니다.
- 운영 DB의 행 수와 외부 호출자(저장소 밖)는 확인할 수 없었습니다.

### 1.5 핵심 결론 (m19 기준, 정적 확인)

1. **DB 표는 23개 중 17개만 지울 수 있습니다.** 보류 6개: `agent_wakeup_claims`(native가 Python 5개 모듈과 SQL 함수 5개로 사용), `agent_manager_work_evidence`와 결정 원장 4개 표(직원 연락 준비의 옛 Decision 경로, 접수 링크 두 표의 FK, `round_decision_fk`가 걸림). PLAN70 완료 조건 '19개 제거'와 어긋나므로 사용자 결정이 필요합니다(4.2, 9.1).
2. **남기는 표에 걸린 옛 트리거 16개를 표보다 먼저 지워야 합니다.** 그중 5개(`atomic_intent_family_candidate`, `accepted_intent_family_current`, `accepted_intent_family_terminal`, `dismissed_intent_family_current`, `dismissed_intent_family_terminal`)는 조건 없이 발화해 native 자율 초안·접수·기각 INSERT마다 family 표를 조회하고, 2개(`manager_case_reassign_hold`, `manager_case_assignment_hold`)는 담당 변경과 `case.assigned` 이벤트에서 재할당 head 표를 조회합니다. 표를 먼저 지우면 이 경로가 `relation does not exist` 오류를 낼 것으로 읽힙니다(함수 본문 정적 확인. 실행하지 않음)(4.3 D1).
3. **옛 단계 모듈은 인프라·응용 28개와 도메인 10개가 파일 단위로 삭제 가능합니다.** 그 전에 공유 심볼 10건을 native 소유 모듈로 추출해야 합니다(3.2 묶음 B0). 옛 모듈 import 시험은 45개 파일(약 12,450줄)이고 대부분이 공유 모듈과 섞여 있어 파일마다 읽고 정해야 합니다.
4. **등급 5 52행 중** 완료 2, 유지 18, 삭제 가능 18, 사용자 결정 1, 다른 절에서 정할 것 13입니다(2.2). 이전 사전검토가 '삭제'로 본 항목 중 `cancel_wakeup`, `GET /v1/manager/connections`, 시연 스크립트 4개, BFF 16개 중 10개는 m19에서 live 또는 native가 사용합니다.
5. **D-05 장치 `manager_case_cancels_monitoring_wakeup`는 지울 표를 읽지 않으므로 지울 필요가 없습니다.** `app.restrict_manager_case_update`는 native 로직을 포함하므로 0051 본문으로 되돌리면 안 됩니다(4.3 D2, 4.7).
6. **C 묶음 뒤에는 `MANAGER_AGENT_ENABLED=false`로 돌아갈 수 없고, D 뒤에는 데이터를 되돌릴 수 없습니다.** D를 C보다 한 릴리스 뒤로 미루고 C 앞 커밋에 태그를 둘 것을 권고합니다(8.3).
7. **8.7 질문 패널은 조회 5종 중 4종이 매니저 도구로 대체되지 않았고(매장 마진은 부분), 운영에서 매니저 대화가 열려 있지 않습니다.** 패널 삭제는 운영 개방 증거 뒤에만 가능합니다(6.2, 6.5).

본 문서는 정적 읽기 결과입니다. 시험, 서버, DB를 실행하지 않았고 운영 값은 읽지 못했습니다. 확인하지 못한 항목은 9절에 모았습니다.

## 2. native 대체 대조표

이 절의 '확인' 수준은 정적 읽기입니다. 'native 대체'는 파일 이름, 조립 위치(`src/infrastructure/composition/manager_agent.py`), import 관계로 찾은 것이고, 옛 단계와 같은 동작을 한다는 실행 증거는 없습니다. 실행 증거는 Phase 5~7의 PG 시험과 Playwright가 만들어야 합니다(G71-NATIVE-REPLACEMENT는 `evidence`가 비어 있습니다).

### 2.1 옛 15단계와 native 대체

| # | 옛 단계 (`r5-pipeline-map.md`) | native 대체 (m19 파일) | 대체 확인 수준 |
|---|---|---|---|
| 1 | 메시지 수신·처리 | `application/use_cases/process_manager_agent_message.py`, `run_manager_agent_messages.py`, `consume_manager_agent_inputs.py`. 수신 API `/v1/manager/conversations/*`는 그대로 씁니다 | 코드 있음. 운영 개방은 미확인(6.5절) |
| 2 | 해석(모델) | 단계가 없습니다. 단일 에이전트 `infrastructure/agents/manager_agent.py`가 한 번의 run에서 판단합니다 | 설계상 대체. 동등성은 확인하지 못함 |
| 3 | 업무 근거·업무 원천 | 읽기 도구 `agents/tools/manager_reads.py`와 `runtime/manager_work_sources.py`(공유). 업무 근거 표 쓰기에 해당하는 native 기록은 `manager_agent_operational_sources`와 `manager_operational_results` | 읽기는 대체됨. 표 `agent_manager_work_evidence`는 아직 직원 연락 준비가 읽음(4.3절) |
| 4 | plan(모델) | 에이전트 도구 호출이 대신합니다. 초안 제안은 `application/use_cases/autonomous_manager_intents.py` | 코드 있음 |
| 5 | 초안·revision·family·publication | 자율 초안은 `agent_intent_drafts`에 `producer_run_id`를 붙여 기록합니다(`persistence/autonomous_manager_intents.py`). 교정 계열(family)과 publication 묶음은 대체가 없고 폐기 대상입니다 | family는 의도적 폐기. 대화에서 기각하고 다시 말하는 흐름으로 대체 |
| 6 | 검토·접수 | 배치 접수 `POST /v1/manager/intents/confirm`은 유지되고, 접수 본체는 `persistence/autonomous_manager_intents.py:856,924`가 `agent_accepted_intent_snapshots`, `agent_accepted_intent_links`에 INSERT합니다(`initial_decision_id`, `decision_id`는 NULL 허용으로 바뀜, 0183) | 코드 있음. 단 옛 접수 저장소가 `decode_accepted_snapshot`을 native에 공급 중(3.2절 묶음 B0) |
| 7 | Case 생성 | 접수 안에서 같은 `manager_cases` 경로를 씁니다 | 코드 있음 |
| 8 | 결정 서명·head·selection | native는 서명 결정 원장을 쓰지 않고 `manager_agent_action_choices`, `agent_manager_case_tool_receipts`를 씁니다 | 부분. 직원 연락 준비의 옛 Decision 경로가 원장을 계속 읽음(4.3절) |
| 9 | wakeup(commitment·claim) | `manager_agent_case_wakeups`, `manager_agent_due_attention`, 표 `agent_manager_wakeups`(0187). claim 표 `agent_wakeup_claims`는 native도 씁니다 | 부분. claim 표는 대체가 아니라 공유 |
| 10 | recheck | `schedule_check` 도구(`manager_workload_catalog.py:29-35`)와 due attention | 설계상 대체 |
| 11 | reassess(모델) | 에이전트의 `record_result`, `complete_case`, `ask_owner`, `handover` 도구 | 설계상 대체 |
| 12 | 원천 사건 | `persistence/manager_source_event_store.py`의 `PostgresSourceReceiptInbox`(공유), 소비는 `consume_manager_agent_inputs.py`(`native_source_pass`) | 부분. 저장소 모듈이 옛 클래스와 한 파일 |
| 13 | 반복 책임 회차 | `manager_native_responsibilities`, `manager_native_rounds`, `consume_manager_native_rounds.py`. 표는 `agent_manager_native_responsibilities`, `agent_manager_native_rounds`(0192) | 코드 있음. 옛 `agent_responsibilities` 계열은 목록 밖(4.5절) |
| 14 | 직원 연락 준비·승인 | `manager_staff_contact.py`(native)가 `PostgresManagerContactPreparations`를 감쌉니다. 옛 Decision 경로는 native 행이 아닌 행에 남아 있습니다(`manager_contact_preparations.py`의 `native` 속성 주석) | 부분 |
| 15 | Case 제어(중지·인계·재배정) | 책임 중지는 `manager_native_responsibility_controls.py`(`cancel_wakeup` 사용). Case stop/takeover는 `runtime/manager_case_control.py`(공유 여부는 확인하지 못함). 재배정 요청은 폐기(결정 4) | 부분 |

### 2.2 등급 5 52개 행 처분 표

행 번호는 이 문서에서 `dead-code-inventory` §6 표의 위에서부터 순서대로 매긴 것입니다. 운영 DB의 행 유무는 확인하지 못했습니다. mgr01은 운영에서 개방되지 않으므로(6.5절) 운영 데이터는 없을 가능성이 높지만, 이것은 코드 읽기로 얻은 추정입니다. '처분'은 이 조사의 권고이고 사용자 결정이 아닙니다.

#### 도메인·애플리케이션 11행

| 행 | 항목 | m19 현황과 호출처 | native 대체 | 처분 권고 |
|---|---|---|---|---|
| R5-01 | `new_source_receipt` | grep 0건. 이미 제거됨(D-04) | 해당 없음 | 완료. 목록에서 닫음 |
| R5-02 | `cancel_wakeup` (`wakeup_commitment.py:217`) | native가 씀: `persistence/manager_native_responsibility_controls.py:209` | 해당 없음 | **유지.** 등급 5에서 뺌 |
| R5-03 | `prepare_manager_contact_stager_preview`, `ManagerContactStagerPreview` | `src/` 호출 0건, 시험만 | 직원 연락 native(`manager_staff_contact`) | 삭제 가능. 단 소비 쪽 `agents/prepared_decision_seam.py`, `api/product_approvals.py`의 `manager_contact_preview` 키 읽기와 짝으로 판단 |
| R5-04 | `is_source_event_commitment` | 시험 2줄만 | 해당 없음 | 삭제(시험 단언 수정) |
| R5-05 | `counts_as_unchanged` | 시험만. 속한 모듈 `manager_source_read_state`는 대부분 옛 단계 | 해당 없음 | 모듈과 함께 삭제. 단 같은 모듈의 `source_digest`는 `evaluation/experiment_gate.py`와 `manager_wakeup_store.py`가 씀. 먼저 추출 |
| R5-06 | `missing_readiness_requirements` | grep 0건. 이미 제거됨(5.6) | 해당 없음 | 완료 |
| R5-07 | `is_auto_closed` (`manager_case.py:1254`) | 공용 Case 엔티티 함수. 단계 코드 아님 | 해당 없음 | 유지 권고. 호출처 0건이면 별도 판단 |
| R5-08 | `retire_message_processing` (`manager_conversation.py:376`) | 공용 대화 엔티티 함수. 같은 이름의 SQL 함수가 0139:222에 있음 | 해당 없음 | 유지 권고 |
| R5-09 | `is_reassessment_commitment` | 시험만. 모듈 `domain/services/manager_reassessment.py`는 옛 단계 | 해당 없음 | 모듈과 함께 삭제 |
| R5-10 | `ManagerRecheckTargetPort`, `ManagerRecheckRunPort` | 옛 recheck 모듈만 씀 | 해당 없음 | 삭제(`ports/manager_wakeups.py`의 다른 포트는 native가 씀: `consume_manager_agent_inputs`, `consume_manager_native_rounds`) |
| R5-11 | (참고) `margin_explanation.py`, `business_sli.py`, `confirm_schedule.py` | 등급 5 표시 없음. 이 조사에서 호출처를 다시 확인하지 못함 | 해당 없음 | 등급 2·3 처분을 따름. 이 manifest의 범위 밖 |

#### 인프라·스크립트 6행

| 행 | 항목 | m19 현황과 호출처 | native 대체 | 처분 권고 |
|---|---|---|---|---|
| R5-12 | `build_manager_event_repository` | `src` 사용처 0건, 시험 1개(`test_manager_event_composition.py`) | 표 `agent_manager_events`는 native가 씀 | 빌더와 시험 파일 삭제. 표는 유지 |
| R5-13 | `build_manager_responsibility_repository`, `PostgresManagerResponsibilityRepository` | 빌더는 시험만. 클래스는 `manager_recurring_acceptance_owner.py`, `manager_responsibility_round_store.py`가 씀 | 옛 `agent_responsibilities` 계열 전체가 대상 | 옛 회차 묶음과 함께 삭제. 표 계열은 목록 밖(4.5절) |
| R5-14 | `manager_worker_last_success` | 시험만 | `manager_worker_liveness_snapshot` | 삭제(시험 4줄) |
| R5-15 | 단계 builder 27개 | 2.3절에 개별 대조 | 2.3절 | 2.3절 |
| R5-16 | `_repository_contract` 2개 | `manager_intent_family_repository.py`의 것은 모듈과 함께 삭제. `conversation_repository.py`의 것은 TYPE_CHECKING 함수 | 해당 없음 | 앞의 것만 삭제 |
| R5-17 | (참고) `manager_test_profile.py`의 `guard`, `connect` | `scripts/dev/manager_plan70_demo.py`, `e2e/manager/fixtures/*.py`, `test_manager_plan70_e2e_profile.py`가 씀 | 해당 없음 | **유지.** 오탐 |

#### 웹 8행

| 행 | 항목 | m19 현황과 호출처 | 처분 권고 |
|---|---|---|---|
| R5-18 | `ManagerIntentWorkWire`, `ManagerNextCheckWire`, `ManagerCompletionWire` | 참조 0건 | 삭제 가능 |
| R5-19 | `projectManagerMessageReceipt`, `projectManagerNextCheck`, `projectManagerCompletion` | `manager-conversation-contract.test.ts`만 호출 | 삭제 가능. 시험의 해당 describe만 지움 |
| R5-20 | `managerCaseMutation` | `manager-bff.test.ts:7,227,235`만 | 삭제 가능 |
| R5-21 | `policyRow` | `delegation-policy-view.test.ts`만 | 삭제 가능 |
| R5-22 | BFF 16개 | 브라우저 fetch가 있는 것: `cases/[caseId]/[command]`, `conversations`, `conversations/[id]`, `conversations/[id]/messages`, `intents`, `intents/confirm`, `intents/dismiss`, `policies`, `policies/[featureId]/activate`, `connections`. 브라우저 fetch 0건: `action-receipts/[receiptId]`, `briefing`, `cases`, `cases/[caseId]`, `cases/[caseId]/events`, `policies/[featureId]/versions`. 이 중 `briefing`, `cases`, `cases/[caseId]`, `cases/[caseId]/events`는 서버 로더 `web/lib/manager-server.ts:45,67,68,96`이 백엔드를 직접 부르므로 BFF가 필요 없습니다 | 10개 유지, 6개 삭제 후보(5.1절 8·10번 포함). `briefing` BFF를 지우면 `web/test-support/manager-briefing.pg.integration.test.ts`, `manager-degraded.pg.integration.test.ts`를 고쳐야 함 |
| R5-23 | 페이지 4개 | 모두 진입 경로가 있고 native 화면이 같은 경로를 씀 | 유지 |
| R5-24 | `[surface]` 키 `owner`, `hq` | `app/[surface]/page.tsx:59-73`이 `ManagerBriefingSurface`를 렌더링. e2e `owner-briefing.spec.ts`, `owner-approval.spec.ts` | 사용자 결정 필요. `/today`, `/manager`로 대체할지 |
| R5-25 | 컴포넌트 5개 | 5개 모두 진입점 있음. `ManagerBriefingSurface`만 R5-24에 묶임 | 유지. `ManagerBriefingSurface`는 R5-24 결정을 따름 |

#### 플래그·설정 14행

| 행 | 플래그 | m19에서 읽는 곳 | native 영향 | 처분 권고 |
|---|---|---|---|---|
| R5-26 | `AGENT_MANAGER_CONVERSATION` | `api/feature_flags.py:22,77,98`, `web/lib/feature-flags.ts:31,62`, `.env.example:23`, `deploy/gcp/production.env.example:28` | native 라우트(`/v1/manager/responsibilities`, 시험 `test_manager_responsibilities_api.py:192`)가 같은 게이트를 씀 | **유지** |
| R5-27 | `MANAGER_CONVERSATIONS_ENABLED` | `parts.py:842`, `_manager_metadata_settings()`(`parts.py:896-904`) | native 저장소 설정의 입구 | **유지** |
| R5-28 | `MANAGER_MESSAGE_PROCESSING_ENABLED` | `parts.py:900,1098,1437` | native worker 판정 `_MANAGER_WORKER_FLAGS`에 포함 | **유지** |
| R5-29 | `MANAGER_DECISIONS_ENABLED` | `parts.py:901,971,1100,1126` | native는 이미 우회(`parts.py:1123-1127`, 시험 `test_manager_conversations_composition.py:84`) | 옛 Decision 경로 제거 뒤 삭제 |
| R5-30 | `MANAGER_INSTRUCTION_CONFLICTS_ENABLED` | `parts.py:902,1045` | 없음 | 5.1절 1·2번 route와 함께 삭제 |
| R5-31 | `MANAGER_INTENTS_ENABLED` | `parts.py` 약 20곳, `runtime.py:1010,1058,1229` | native worker 판정 `_MANAGER_WORKER_FLAGS`와 여러 빌더의 게이트 | **유지**(옛 전용 빌더만 지우고 플래그는 남김) |
| R5-32 | `MANAGER_INTENT_FAMILIES_ENABLED` | `parts.py:1388` | 없음 | 5.1절 4~6번과 함께 삭제 |
| R5-33 | `MANAGER_RESPONSIBILITIES_ENABLED` | `parts.py:1378`, `runtime.py:1106,1467,1470` | native 조립은 읽지 않음(`composition/manager_agent.py`에 0건) | 삭제 |
| R5-34 | `MANAGER_SOURCE_EVENTS_ENABLED` | `runtime.py:1109,1515,1520`, `playwright.manager.config.ts:29`, `e2e/.env.example:60` | native 조립은 읽지 않음 | 삭제 |
| R5-35 | `MANAGER_WAKEUPS_ENABLED` | `parts.py:1503`, `runtime.py:1100,1316,1319`, `.env.example:97~116` | native 조립은 읽지 않음 | 삭제 |
| R5-36 | `MANAGER_REASSESSMENT_ENABLED` | `runtime.py:1103,1358,1376,1379`, `runtime/manager_recheck_consumer.py:125` | native 조립은 읽지 않음 | 삭제 |
| R5-37 | `MANAGER_RUN_ADMISSION` | `parts.py:1076-1083,1120`, `runtime.py:1127`, `runtime/checkpointer.py` | native worker 판정이 `manager_staged_admission()`을 씀 | **유지** |
| R5-38 | 표시 U-05 (`capability_catalog.py:146-157,395-397`) | mgr01 staged 승인 문구 | native 승인 체계와 같은 카탈로그 | 유지 권고. 문구 정리는 Phase 8 범위 밖 |
| R5-39 | 표시 U-06 (owner not wired 문구) | `manager_message_item_result.py:19` 등 | 옛 단계 모듈 안의 문구 | 해당 모듈이 삭제되면 함께 사라짐. 이주 파일 주석은 이미 적용된 migration이므로 수정하지 않음 |

#### DB 4행, 엔드포인트 1행, scripts 4행, 시험 지원 4행

| 행 | 항목 | m19 현황 | 처분 권고 |
|---|---|---|---|
| R5-40 | 0139~0177의 `agent_*`, `manager_*` 개요(표 47, 함수 95, 트리거 79) | 개별 대조는 4절 | 4절 |
| R5-41 | `manager_reassign_audit` | 쓰기 함수 `record_manager_reassign_request`, `prepare_manager_reassign_apply`, `finish_manager_reassign_apply`와 `manager_instruction_conflict_repository.py`가 씀. 이 모듈은 `api/manager.py`가 import | route 1·2번 삭제 뒤 DROP(4절) |
| R5-42 | `agent_accepted_intent_family_provenance` | 트리거 함수 `finish_intent_family_terminal`이 씀. 이 함수는 native 쓰기 경로의 트리거에도 걸림 | 4절에서 트리거를 먼저 지움 |
| R5-43 | `manager_decision_signing_keys` | `require_manager_decision_proof`가 읽음. 쓰는 코드는 시연 seed 하나 | 4절. 결정 원장이 남는 동안은 DROP 금지 |
| R5-44 | `/v1/manager/*` 10개 | 5절 | 5절 |
| R5-45 | `scripts/dev/manager_demo_gateway.py` | `scripts/dev/manager_plan70_demo.py:24,414`가 import | **유지.** native 시연이 씀 |
| R5-46 | `scripts/dev/run_manager_demo.py` | `manager_plan70_demo.py:73`(`maintenance_dsn_for`), `e2e/manager/fixtures/start_api.py:12`(`main`, `refuse_in_production`), `test_manager_plan70_demo.py:186`(`enable_manager_demo`) | **유지.** 옛 `tick` 부분만 정리 후보 |
| R5-47 | `scripts/seed/seed_manager_demo.py` | `e2e/manager/harness.ts:64`가 실행. `test_manager_plan70_demo.py:364-375`가 옛 시드를 막는 시험 | 옛 시드 본문(`seed_manager_demo()`)만 정리 후보. 확인 필요 |
| R5-48 | `scripts/e2e/manager_test_profile.py` | R5-17과 같음 | **유지** |
| R5-49 | `e2e/manager/dsn.ts`, `flow.ts`, `harness.ts` | native e2e(`agent-*.spec.ts`)가 같은 harness를 씀 | **유지** |
| R5-50 | `e2e/manager/fixtures/*` | `native-work.ts`가 새로 추가됨. `start_api.py`가 `run_manager_demo`를 씀 | **유지** |
| R5-51 | `test/manager_case_support.py` | 이 조사에서 호출처를 다시 세지 않음 | 유지(KEEP 판정을 따름) |
| R5-52 | `web/test/manager-contact-fixture.ts`, `briefing-fixture.ts` | 보고서가 판단하지 않은 항목 | R5-24 결정을 따름 |

### 2.3 단계 builder 27개의 개별 대조 (R5-15)

`src/infrastructure/composition/parts.py`의 빌더를 호출처로 나눈 결과입니다. 'live'는 `composition/manager_agent.py` 또는 `api/main.py`의 조립이 부르는 경우입니다.

| 구분 | 빌더 | 사용처 (m19) | 처분 |
|---|---|---|---|
| native 또는 live 사용 | `build_manager_service`, `build_manager_conversations_service`, `build_manager_contact_preparations`, `build_manager_work_sources`, `build_manager_message_input_source`, `build_manager_memory_service`, `build_manager_activity_service`, `build_manager_goal_progress_service`, `build_manager_morning_check_service`, `build_manager_questions_service`, `build_manager_responsibilities_service`, `build_manager_completion_confirmation_service`, `manager_message_worker_configured`, `manager_staged_admission`, `manager_worker_delayed`, `manager_maintenance_connector` | `api/main.py`, `composition/manager_agent.py`, `composition/runtime.py` | **유지** |
| 옛 단계 전용 | `build_manager_decision_repository`, `build_manager_intelligence`, `build_manager_intent_repository`, `build_manager_intent_acceptance_repository`, `build_manager_intent_family_repository`, `build_manager_intents_service`, `build_manager_interpretation_repository`, `build_manager_message_processing_repository`, `build_manager_message_run_handoff`, `build_manager_message_settlement`, `build_manager_plan_preparer`, `build_manager_plan_publication`, `build_manager_plan_results`, `build_manager_plan_source`, `build_manager_run_producer`, `build_manager_work_evidence`, `build_process_manager_message`, `manager_next_check_consumer` | `composition/runtime.py`의 옛 분기뿐 | 삭제. 단 `build_manager_decision_repository`는 직원 연락 준비의 옛 Decision 경로가 남는 동안 유지합니다. `build_manager_intent_repository`는 공유 정적 메서드가 있어 추출 뒤에 삭제합니다 |
| 호출처 0 또는 시험만 | `build_manager_event_repository`, `build_manager_responsibility_repository`, `build_manager_instruction_conflict_repository`(5.1절 1·2번에 묶임), `build_manager_staff_contacts` | 시험 또는 같은 파일 안 | 삭제 |

`build_manager_message_processing_repository`는 시험이 4개이고 `MANAGER_MESSAGE_PROCESSING_ENABLED`(유지 플래그)가 게이트입니다. native 대화 수신이 이 빌더를 간접으로 쓰는지 확인하지 못했습니다. 삭제 전에 `parts.py:1437` 호출 경로를 읽어야 합니다. 같은 이유로 `build_manager_intents_service`도 `main.py`의 `/v1/manager/intents` router가 쓰는 조립인지 3.2절 묶음 B0에서 확인해야 합니다.

## 3. 제거 묶음별 manifest

### 3.1 묶음 순서와 의존

PLAN70은 8.1~8.7을 번호순이 아닌 'RED, GREEN, REFACTOR'로 나눕니다. 실제 제거는 아래 순서가 안전합니다. 앞 묶음이 끝나기 전에 뒤 묶음을 시작하면 native 경로가 깨집니다.

| 순서 | 묶음 | PLAN70 번호 | 선행 조건 | 되돌리는 방법 |
|---|---|---|---|---|
| 1 | **B0 공유 심볼 추출** (삭제 없음) | 8.4 선행 | 없음 | git revert. 데이터 변화 없음 |
| 2 | **A 등급 4 route 제거** | 8.4, 8.5 일부 | B0의 일부(3.2절 A 선행) | git revert. 재생성한 `generated.ts`도 함께 되돌림 |
| 3 | **C 옛 단계 코드·조립·플래그 제거** | 8.4 | B0, A | git revert. **단 `MANAGER_AGENT_ENABLED=false`로 옛 경로에 돌아가는 방법이 이 묶음에서 사라집니다** |
| 4 | **D DB 정리** | 8.1, 8.2, 8.3 | C가 main에 있고 native 기본 경로가 PG 시험과 매니저 Playwright를 통과한 뒤 | **되돌릴 수 없음.** DROP은 데이터를 지웁니다. 복구는 DROP 전 백업뿐 |
| 5 | **E OpenAPI·BFF·웹 정리** | 8.5 | A, C | git revert |
| 6 | **F 문서·센서 정리** | 8.6 | C, D | git revert |
| 별도 | **G 질문 패널 흡수** | 8.7 | 사용자 결정 둘(6.3절), 운영 개방 증거(6.5절) | 입구 교체는 revert. 패널 삭제는 revert 가능하나 `/v1/assistant/*` 데이터 변화는 없음 |

G는 다른 묶음과 파일이 겹치지 않으므로 독립 일정으로 진행할 수 있습니다. 단 `ASSISTANT_CONVERSATION` 플래그, `PostgresRunlessSpendLedger` 조립이 C의 `runtime.py` 편집과 같은 파일을 건드리므로 병합 순서만 맞추면 됩니다.

### 3.2 묶음별 상세

#### 묶음 B0. 공유 심볼 추출

옛 모듈에 들어 있으나 native가 쓰는 심볼입니다. 삭제 전에 native가 소유하는 모듈로 옮기고, 옮긴 자리를 고정하는 시험을 둡니다. 이 묶음이 없으면 다음 묶음에서 '파일 삭제'가 native를 깨뜨립니다.

| # | 옛 위치 | 옮길 심볼 | native 사용처 (m19) | 옛 위치에 남기지 않는 것 |
|---|---|---|---|---|
| 1 | `persistence/manager_intent_acceptance_repository.py` | `decode_accepted_snapshot`, `_dismissal` | native 모듈 10개와 `manager_wakeup_store.py`(import), `autonomous_manager_intents.py:988` | 옛 접수 본체 `:768-997`. 이 모듈은 `manager_decision_repository`(`:65-66`)를 모듈 최상단에서 import하므로 추출 전에는 native가 결정 원장 모듈을 함께 끌어옵니다 |
| 2 | `persistence/manager_intent_repository.py` | `PostgresManagerIntentRepository._drafts`, `._review_items`, `_decode`(정적 메서드), `work_evidence_business_dates` | `autonomous_manager_intents.py:71,72,459,460`; `manager_contact_preparations.py:45,202`; `manager_wakeup_store.py:43`; `manager_recurring_acceptance_owner.py:37` | `:125`의 `agent_manager_message_item_results` INSERT, family 연결(`check_family_publication` 등) |
| 3 | `persistence/manager_work_evidence.py` | `MANAGER_RESULT_FACTS` | `autonomous_manager_intents.py:74`, `manager_agent_followups.py:58` | 해석·work evidence 저장소 본체. 이 모듈은 `manager_interpretation_repository`도 import합니다. 상수는 domain 계층으로 옮기는 편이 의존 방향에 맞습니다 |
| 4 | `persistence/manager_wakeup_store.py` | 유지: `PostgresManagerWakeupClaims`, `tenant_transaction` | native 저장소 여러 곳 | 삭제: `PostgresManagerRecheckTargets`, `PostgresManagerRecheckHandover`와 이들이 끌어오는 `decode_parent_snapshot`, `round_business_date`, `manager_recurring_acceptance_owner` import |
| 5 | `persistence/manager_source_event_store.py` | 유지: `PostgresSourceReceiptInbox`, `_decode`, `_write`, `source_mismatch_in_transaction`, `PostgresManagerEventRepository` import | `composition/manager_agent.py:115` | 삭제: `PostgresSourceEventTargets`(`:333`, SQL 함수 3개 호출). `PostgresSourceEventPublisher`(`:385`), `PostgresSourceDataCases`(`:409`)의 native 사용 여부는 확인하지 못함 |
| 6 | `domain/services/manager_source_read_state.py` | `source_digest` | `infrastructure/evaluation/experiment_gate.py`, `manager_wakeup_store.py` | 나머지 심볼 전부 |
| 7 | `persistence/manager_message_input.py`, `manager_message_processing.py` | 파일 전체 유지 | `composition/manager_agent.py`, `manager_agent_wakeups.py`, `manager_agent_message_processing.py` | 이 두 파일이 `domain/entities/manager_intelligence.py`의 타입(`ManagerIntelligenceInput`, `ManagerTargetOption`)을 쓰므로 그 엔티티 파일도 유지 |
| 8 | `runtime/manager_instructions.py` | 파일 전체 유지 | `runtime/run_factory.py:463`, `policy/postgres_policy_provider.py` | 이를 부르던 `manager_decision_runtime.py`만 삭제 대상 |
| 9 | `persistence/manager_worker_heartbeat.py` | `record_manager_worker_heartbeat` 유지 | `composition/runtime.py`의 `_heartbeat_recorder` | `manager_worker_last_success` 삭제 |
| 10 | `persistence/wakeup_claim_repository.py`, `wakeup_repository.py` | 파일 전체 유지 | 42개 파일이 import | 없음 |

공통 확인: 추출 뒤 `grep`으로 옛 위치 import가 0건인지 확인합니다. `graft callers`는 Python 호출처를 놓칠 수 있으므로(AGENTS.md 검색 규약 3번) 쓰지 않습니다.

#### 묶음 A. 등급 4 `/v1/manager/*` route 제거

대상은 5절의 1~8번과 10번입니다. 9번(`GET /v1/manager/connections`)은 유지합니다. 사용자 질문은 5.3절 묶음 A~F를 그대로 씁니다.

| 영역 | 삭제·수정 | 위치 |
|---|---|---|
| 백엔드 route | 1·2번 재할당 요청 2개 | `api/manager.py:2361,2370`, service `:866,883` |
| | `assign` 경로의 재할당 훅과 생성자 인자 | `api/manager.py:841-864,1489-1521`, `composition/parts.py:696` |
| | 3·7번 단건 초안 조회·접수 | `api/manager_intents.py:506,640` |
| | 4·5·6번 family 계열 | `api/manager_intents.py:516,532,581`, `api/main.py:305,419-422,845`(`families=` 인자) |
| | 8번 정책 버전 이력 | `api/manager.py:2246` |
| | 10번 영수증 단건 | `api/manager.py:2296`, service `:1756` |
| 짝 모듈 | 재할당 | `persistence/manager_instruction_conflict_repository.py`, `application/use_cases/manager_instruction_conflicts.py`, `domain/services/manager_instruction_conflicts.py`, `domain/interfaces/ports/manager_instruction_conflicts.py` |
| | family | `application/use_cases/manager_intent_families.py`, `persistence/manager_intent_family_repository.py`, `domain/entities/manager_intent_family.py`, `domain/interfaces/ports/manager_intent_families.py` |
| 게이트 | `api/feature_flags.py:42` 정규식에서 `reassign-requests` 제거 | 접두사 분기는 영향 없음 |
| 플래그 | `MANAGER_INSTRUCTION_CONFLICTS_ENABLED`, `MANAGER_INTENT_FAMILIES_ENABLED` | `parts.py:902,1045,1388`, `.env.example:69,70` |
| BFF | `web/app/api/manager/action-receipts/[receiptId]/`, `policies/[featureId]/versions/` | `manager-evidence-routes.test.ts`(영수증 부분), `policy-version-routes.test.ts`(versions 부분만) |
| 생성 계약 | `web/lib/api/generated.ts` 재생성 | `pnpm api:generate`. `test_openapi_types_generation.py`가 바이트 일치를 검사 |

수정할 시험: `test/unit/api/test_manager_instruction_conflicts_api.py`(파일 삭제), `test_manager_intent_families_api.py`(파일 삭제), `test_manager_intents_api.py:203,254`, `test_plan40_feature_flags.py:36-37,39,42,55-56`, `test_manager_api.py:68`, `test/integration/test_manager_instruction_conflicts_pg.py`, `test_manager_instruction_event_race_pg.py`, `test_manager_intent_families_pg.py`, `test_manager_intents_api_pg.py:95`, `test_native_manager_intent_private_review_pg.py:128,143`(목록 route로 이동), `test_manager_case_api_pg.py:465-518`(영수증 부분), `test_delegation_policy_pg.py:186`, `test_manager_decisions_pg.py`(결정 원장 부분은 D에서).

센서: `test/harness/test_bff_backend_path_parity.py:272-292`의 개수 하한(BFF 상류 40개 이상 등)이 BFF 두 개 삭제로 깨지는지, `web/lib/manager-catchall-routes.ts` 허용목록에 지운 BFF가 있는지 확인합니다(`versions`는 `manager-catchall-routes.ts:92`의 `order-version` 매핑과 무관한 별개 문자열로 보임. 확인하지 못함).

#### 묶음 C. 옛 단계 코드·조립·플래그 제거 (8.4)

##### C-1. 삭제하는 모듈 (m19 정적 확인)

도달성 분석으로 얻은 목록입니다. 방법: 옛 단계 이름을 가진 `src` 모듈을 후보로 잡고, 후보 밖의 모듈이 import하는 모듈을 반복해서 후보에서 뺐습니다. `composition/parts.py`, `runtime.py`, 패키지 `__init__.py`의 import는 '중립'으로 취급했습니다. 도메인 포트·엔티티는 `ports/__init__.py` 재수출을 거치므로 심볼 단위로 따로 확인했습니다.

**인프라·응용 28개 (파일 단위로 삭제 가능)**

- `application/use_cases`: `consume_manager_source_events`, `consume_manager_wakeups`, `process_manager_message`, `reassess_manager_case`, `run_manager_messages`
- `infrastructure/agents`: `manager_intelligence`, `manager_reassessment_judge`, `middleware/manager_reassess_tools`
- `infrastructure/evaluation`: `manager_admission_scenario` (목록 밖 후보. 사용: `test_manager_admission_scenario.py`, `test_feature_eval_manager_admission_pg.py`)
- `infrastructure/persistence`: `manager_message_item_results`, `manager_message_run_handoff`, `manager_message_settlement`, `manager_plan_preparation`, `manager_plan_publication`, `manager_plan_results`, `manager_plan_source`, `manager_reassessment_store`, `manager_responsibility_round_store`
- `infrastructure/runtime`: `manager_interpretation_consumer`, `manager_plan_consumer`, `manager_reassess_consumer`, `manager_reassess_runs`, `manager_recheck_consumer`, `manager_recheck_runs`, `manager_review_answer`, `manager_round_consumer`, `manager_round_runs`, `manager_run_producer`

**도메인 10개 (심볼까지 확인함, native 사용 0)**: `entities/manager_plan_preparation`, `entities/manager_reassessment`, `interfaces/ports/manager_message_item_results`, `ports/manager_message_run_handoff`, `ports/manager_message_settlement`, `ports/manager_plan_results`, `ports/manager_plan_source`, `ports/manager_reassessment`, `services/manager_reassessment`, `services/manager_recheck`.

**조건부 (B0 또는 다른 묶음을 마친 뒤)**:

| 모듈 | 조건 |
|---|---|
| `domain/services/manager_source_read_state` | `source_digest` 추출(B0-6) |
| `domain/interfaces/ports/manager_intelligence` | 사용처가 `parts.build_manager_intelligence`뿐. 그 빌더와 함께 |
| `domain/interfaces/ports/manager_intent_acceptance` | `use_cases/manager_intents.py`, 접수 저장소가 씀. 접수 저장소 정리(B0-1) 뒤 |
| `domain/interfaces/ports/manager_interpretations`, `ports/manager_work_evidence` | `manager_interpretation_repository`, `manager_work_evidence`(공유)가 씀. B0-3 뒤 |
| `persistence/manager_decision_repository`, `manager_event_repository`(일부), `manager_intent_acceptance_repository`, `manager_intent_repository`, `manager_interpretation_repository`, `manager_work_evidence`, `manager_recurring_acceptance_owner`, `manager_responsibility_repository` | B0 추출 뒤에도 직원 연락 준비의 옛 Decision 경로(4.2절)가 `manager_decision_repository`를 씁니다. 연락 준비를 정리하기 전에는 이 모듈과 의존 모듈(`manager_event_repository`, `manager_intent_*`)을 삭제하지 못합니다 |

**삭제하지 않는 것 (오탐 확인)**: `persistence/manager_message_run_read`(`parts.build_manager_conversations_service`가 `MANAGER_AGENT_ENABLED`에서 사용, 응용 `manager_conversations.py`가 포트 사용), 도메인 `autonomous_manager_intents`, `manager_activity`, `manager_goal_progress`, `manager_memory`, `manager_operational_results`, `manager_staff_contact`.

##### C-2. 조립(`composition`) 자르는 자리

| 파일:위치 | 내용 | 처리 |
|---|---|---|
| `composition/runtime.py:1131` | `MANAGER_AGENT_ENABLED`이면 native 조립, 아니면 옛 조립 | `if` 제거. native만 남김 |
| `runtime.py:1142-1282` | `build_manager_message_runtime`의 옛 분기 | 삭제 |
| `runtime.py:1306-1577` | `_build_manager_wakeups`, `_build_manager_reassessments`, `_build_manager_responsibility_rounds`, `_build_manager_source_events` | 삭제 |
| `runtime.py:1594`, `1606-1650` | `build_default_manager_intents_service`의 옛 분기 | native만 남김 |
| `runtime.py:1761-1806` | tick driver의 `manager_stage` 분기 | 옛 stage 값 처리 삭제. `product_preparation`(직원 연락)과 native 분기는 유지 |
| `runtime.py` `build_manager_interpretation_consumer`, `build_manager_plan_consumer` | 옛 consumer 조립 | 삭제 |
| `runtime.py:1092` `ManagerMessageRuntime` 데이터클래스 | 필드 `intake_for`, `plan_for`, `recheck_for`, `wakeup_pass`, `reassess_for`, `reassessment_pass`, `round_for`, `round_pass`, `source_event_pass`, `record_heartbeat`, `agent_for` | 유지: `staged_admission`, `run_pass`, `wakeup_pass`(native `native_due_pass`가 채움), `source_event_pass`(`native_source_pass`), `record_heartbeat`, `agent_for`. 삭제: `intake_for`, `plan_for`, `recheck_for`, `reassess_for`, `reassessment_pass`, `round_for`, `round_pass`. tick driver가 이 필드를 읽는 자리를 먼저 확인해야 합니다(`runtime.py:3169-3210`) |
| `composition/parts.py:920-1066, 1177-1434` | 옛 빌더 | 2.3절 표대로 삭제 |
| `composition/__init__.py:113` 등 | 삭제된 빌더의 재수출 | 같이 삭제 |

##### C-3. 플래그

삭제: `MANAGER_DECISIONS_ENABLED`(연락 준비 옛 경로 정리 뒤), `MANAGER_INSTRUCTION_CONFLICTS_ENABLED`, `MANAGER_INTENT_FAMILIES_ENABLED`, `MANAGER_RESPONSIBILITIES_ENABLED`, `MANAGER_SOURCE_EVENTS_ENABLED`, `MANAGER_WAKEUPS_ENABLED`, `MANAGER_REASSESSMENT_ENABLED`. 유지: `AGENT_MANAGER_CONVERSATION`, `MANAGER_CONVERSATIONS_ENABLED`, `MANAGER_MESSAGE_PROCESSING_ENABLED`, `MANAGER_INTENTS_ENABLED`, `MANAGER_RUN_ADMISSION`, `MANAGER_AGENT_ENABLED`(2.2절 R5-26~37). 같이 고칠 위치: `.env.example:65,69,70,97-120`, `e2e/.env.example:59-61`, `playwright.manager.config.ts:29`, `TESTING.md:1229-1241`, `scripts/dev/run_manager_demo.py:32-33,137-141`, `deploy/gcp/production.env.example`(옛 단계 플래그는 운영 예시에 없음. 확인함).

`MANAGER_AGENT_ENABLED` 자체는 이 묶음 뒤에 '항상 켜짐'이 됩니다. 플래그를 지울지, 기본값을 바꿀지는 PLAN70이 정하지 않았습니다. 지우면 `.env.example:58`과 `parts.py`의 분기 6곳(`:400,733,748,829,873,1122`), `runtime.py:3038`을 함께 고쳐야 하며, 복귀 경로가 사라지는 결정이므로 사용자 확인이 필요합니다.

##### C-4. 시험

이 실행은 시험을 돌리지 않고 import 관계만 셌습니다. 옛 모듈 28개와 도메인 10개를 import하는 `test/` 파일은 45개(약 12,450줄)입니다. 그중 '옛 단계 모듈만 import'하는 파일은 1개(`test/unit/runtime/test_manager_plan_consumer.py`, 33줄)이고 나머지 44개는 공유 모듈과 같이 import합니다. 따라서 파일 단위 삭제가 아니라 파일마다 읽고 결정해야 합니다. 앞선 더 넓은 집합(공유 후보 포함)으로 센 값은 11개(1,158줄)와 80개(약 23,300줄)였고, 수치는 '옛 모듈 집합을 어떻게 정의하느냐'에 따라 달라집니다.

파일 이름만으로 분류한 1차 판단입니다(본문은 읽지 않았음).

- 삭제 후보(옛 단계 시나리오): `test_consume_manager_source_events`, `test_consume_manager_wakeups`, `test_manager_admission_scenario`, `test_feature_eval_manager_admission_pg`, `test_manager_intelligence`, `test_manager_interpretation_consumer`, `test_manager_plan_consumer`, `test_manager_message_run_handoff_pg`, `test_manager_message_settlement_pg`, `test_manager_plan_preparation_pg`, `test_manager_plan_publication_pg`, `test_manager_plan_source_pg`, `test_manager_reassess_intelligence`, `test_manager_reassessment`, `test_manager_reassessment_input`, `test_manager_reassessment_requests_pg`, `test_manager_reassessment_source_clock`, `test_manager_reassessment_source_clock_pg`, `test_manager_reassessment_tick_e2e_pg`, `test_manager_recheck`, `test_manager_recheck_composition`, `test_manager_review_answer`, `test_manager_round_composition`, `test_manager_round_head_pg`, `test_manager_run_producer_pg`, `test_manager_source_event_tick_e2e_pg`, `test_process_manager_message`, `test_reassess_manager_case`, `test_run_manager_messages`, `test_manager_message_tick_composition`
- 분리·수정 후보(공유 모듈 포함): `test_manager_message_input_pg`, `test_manager_work_evidence_pg`, `test_manager_source_inbox_pg`, `test_manager_message_continuation_pg`, `test_manager_message_item_result`, `test_manager_message_publication_clock`(+`_pg`), `test_manager_model_source_clock`(+`_pg`), `test_manager_policy_clock_pg`, `test_manager_work_planning_clock`, `test_manager_interpretation_checkpoint_pg`, `test_manager_plan_acceptance_pg`, `test_manager_recurring_interpretation`, `test/unit/domain/test_runtime_contracts.py`

이 외에 옛 표 이름을 직접 쓰는 시험 파일이 53개 더 있습니다(4.4절 목록). 대표: `test_manager_wakeup_claims_pg`, `test_manager_wakeup_current_basis_pg`, `test_manager_wakeup_hard_exit_pg`, `test_manager_wakeup_recovery_pg`, `test_manager_source_claim_commit_wait_pg`, `test_manager_recheck_tick_e2e_pg`, `test_manager_round_child_recheck_pg`, `test_manager_round_child_source_events_pg`, `test_manager_responsibility_rounds_pg`, `test_manager_recurring_acceptance_pg`, `test_manager_recurring_preview_pg`, `test_schedule_reply_source_events_pg`, `test_manager_decisions_pg`, `test_manager_business_capability_pg`, `test_manager_intent_publication_pg`, `test_manager_intent_restore_pg`, `test_manager_message_recovery_pg`, `test_manager_message_tick_e2e_pg`. 같은 목록에 native 시험도 섞여 있습니다: `test_manager_native_rounds_pg`, `test_manager_native_responsibility_controls_pg`, `test_manager_agent_*_pg`, `test_autonomous_manager_intents_pg`, `test_manager_attention_recovery_pg`, `test_manager_deadline_native_graph_pg`. 이 시험들은 `agent_wakeup_claims` 정리 목록 등으로 표 이름을 언급하는 것으로 보이며, 지우지 않고 고쳐야 합니다. 확인하지 못함.

##### C-5. 센서

| 센서 | 영향 |
|---|---|
| `test/harness/test_governance_manager_scope.py:58-62` | 마이그레이션이 만든 `agent_*`, `manager_*` 표 중 지워지지 않은 것을 `MANAGER_TABLE_DISPOSITION`과 대조하고 '지워진 표가 분류에 남으면' 실패합니다. 이 시험은 `DROP TABLE a, b` 형태를 정규식(`_DROP`, `:40`)으로 읽습니다. 새 migration은 이 정규식이 읽는 모양이어야 하고, 같은 변경에서 `governance/manager_data.py`의 분류(`:152~363` 중 지울 표를 가리키는 26줄)와 `governance/return_artifact.py:206-233`을 지워야 합니다 |
| `test/harness/test_plan68_verification_inventory.py:53` | `test/integration/`, `e2e/manager/` 접두사의 검증 인벤토리가 지운 시험 이름을 참조하면 실패할 수 있음. 확인하지 못함 |
| `test/harness/test_clean_arch_boundaries.py` | 새로 옮긴 모듈(B0)이 domain/application/infrastructure 경계를 지키는지 검사 |
| `test/harness/test_langchain_ecosystem.py`, `test_harness_selfcheck.py` 미러 센서 | `.claude/`와 `.codex/prompts/`에 옛 단계를 언급하는 명령이 있으면 두 쪽을 같이 고침 |
| `test/harness/test_legacy_inventory.py:195` | `composition/manager_agent.py`가 'rewire'로 등재됨. 영향 없음으로 보이나 확인하지 못함 |
| `test/conftest.py:65,80` | 정리 목록의 `manager_reassign_requests`, `agent_wakeup_claims` 등. 지운 표를 목록에서 뺌 |

#### 묶음 D. DB (8.1~8.3)

4절에 있습니다. 요약: 지울 수 있는 표 17개, 보류 6개, 먼저 지울 남기는 표의 트리거 16개, 지울 함수 약 32개(보류 표 쪽 함수 제외). 새 migration에는 `DROP TABLE` 한 줄만 쓰지 말고 4.3절 D0~D5를 순서대로 쓰고 4.6절 질의를 실행해 확인합니다.

#### 묶음 E. OpenAPI·BFF·웹 (8.5)

| 항목 | 내용 |
|---|---|
| OpenAPI | 묶음 A, G에서 route를 지운 뒤 `pnpm api:generate`로 `web/lib/api/generated.ts` 재생성. `test_manager_conversation_routes.py:30`은 `/v1/assistant/conversations`가 OpenAPI에 있다고 단언하므로 G와 함께 고침 |
| BFF 삭제 | 2.2절 R5-22: `action-receipts/[receiptId]`, `policies/[featureId]/versions`. 사용자 확인 뒤에 `briefing`, `cases`, `cases/[caseId]`, `cases/[caseId]/events`(서버 로더가 백엔드를 직접 부름) |
| 웹 코드 | R5-18~21: 와이어 타입 3개, 투영 함수 3개, `managerCaseMutation`, `policyRow`와 해당 시험 부분 |
| `[surface]` | `owner`, `hq` 키 처분은 사용자 결정(R5-24). 남는 `[surface]` 키 8개 중 이 둘을 지우면 6개. 섀도잉 센서 `web/lib/surfaces.test.ts:67-84`를 함께 확인 |
| 시험 | `web/test-support/manager-briefing.pg.integration.test.ts`, `manager-degraded.pg.integration.test.ts`(briefing BFF를 직접 import), `owner-briefing.spec.ts`, `owner-approval.spec.ts` |

#### 묶음 F. 문서 (8.6)

7절에 있습니다.

#### 묶음 G. 질문 패널 (8.7)

6절에 있습니다.

## 4. DB 객체 DROP 순서

### 4.1 전제와 한계

- 이 절은 `src/infrastructure/persistence/migrations/*.sql` 207개를 정규식으로 순서대로 읽어 만든 정적 목록입니다. CREATE/DROP TRIGGER는 파일과 문장 순서대로 적용해 최종 상태를 얻었고, 함수는 마지막 정의를 기준으로 본문의 표 이름을 찾았습니다. DO 블록 안의 동적 SQL, 함수 overload, 뷰, `pg_depend`는 해석하지 못했습니다. 실제 DB 조회는 4.6절의 질의로 구현자가 해야 합니다.
- 대상은 사전검토가 정한 19개 표와 별도 판단 4개 표, 합쳐 23개입니다(`p8-db-dependency-review-20261009.md`).
- 적용된 migration은 고치지 않습니다. 모든 정리는 새 migration 한 개(또는 단계별 여러 개)로 합니다. m19의 최고 번호는 0226이고 번호가 비어 있는 자리가 있으므로(1.2절), 새 번호는 다른 후보를 모두 합친 뒤에 정해야 합니다. 이 문서는 번호를 정하지 않았습니다.
- plpgsql 함수 본문은 실행할 때 해석됩니다. 따라서 표를 지워도 그 표를 읽는 함수나 트리거가 있으면 DROP은 성공하고, 그 함수가 처음 호출되는 순간 `relation does not exist` 오류가 납니다. 지금 native 쓰기 경로(자율 초안 INSERT, 접수 INSERT, Case UPDATE)에 걸려 있는 옛 트리거가 이 위험의 중심입니다(4.3절).
- `CASCADE`는 쓰지 않습니다. 사전검토도 같은 원칙입니다.

### 4.2 23개 표의 판정 (m19 기준)

| 구분 | 표 | 판정과 근거 |
|---|---|---|
| 지울 수 있음 (17개) | `agent_manager_message_run_requests`, `agent_manager_message_item_results`, `agent_message_interpretations`, `agent_manager_plan_results`, `agent_intent_publications`, `agent_intent_publication_items`, `agent_intent_families`, `agent_intent_correction_reservations`, `agent_intent_family_candidates`, `agent_intent_family_adoptions`, `agent_accepted_intent_family_provenance`, `agent_manager_recheck_results`, `agent_manager_reassessment_results`, `agent_responsibility_rounds`, `manager_reassign_heads`, `manager_reassign_requests`, `manager_reassign_audit` | 읽고 쓰는 Python이 옛 단계 모듈뿐입니다. 단 아래 조건이 모두 먼저 충족돼야 합니다. 4.3~4.4절의 트리거 제거, FK 정리, 공유 모듈의 SQL 문자열 삭제 |
| **보류** (6개) | `agent_wakeup_claims` | native가 직접 씁니다. Python `manager_agent_case_wakeups.py`, `manager_agent_due_attention.py`, `manager_native_rounds.py`, `manager_source_event_store.py`, `wakeup_claim_repository.py`와 SQL 함수 `require_operational_manager_wakeup`, `require_operational_wake_bundle`(0187), `require_native_round`(0192), `require_native_round_wake_bundle`, `require_native_round_wakeup`(0193), `record_manager_worker_heartbeat`(0172)가 읽습니다. 사전검토는 'Phase 6의 예약 claim을 새 계약으로 옮긴다'고 적었으나 m19에는 옮긴 새 표가 없습니다. 이 표를 지우는 것은 대체가 아니라 native 예약의 삭제입니다. **대체 미확인** |
| | `agent_manager_work_evidence` | 직원 연락 준비의 옛 Decision 경로가 읽습니다: `manager_contact_preparations.py:45,202`가 `work_evidence_business_dates`(`manager_intent_repository.py:154`, SELECT는 `:172`)를 부릅니다. 같은 모듈 `manager_work_evidence.py`는 `MANAGER_RESULT_FACTS`를 native(`autonomous_manager_intents.py:74`, `manager_agent_followups.py:58`)에 공급합니다. **대체 미확인** |
| | `agent_action_decisions`, `agent_action_heads`, `agent_decision_selections`, `manager_decision_signing_keys` | ① `manager_contact_preparations.py`가 `PostgresManagerContactPreparations(decisions=...)`를 받고 native가 아닌 행은 `selected_in_transaction`으로 이 원장을 읽습니다(`:105`). ② 남기는 표 두 곳이 결정 표를 FK로 가리킵니다: `agent_accepted_intent_links.decision_id`(0140:287), `agent_accepted_responsibility_links.decision_id`(0170:58). 둘 다 `NOT NULL`이었다가 0183에서 intent 쪽이 nullable이 되었고, 옛 접수 행은 값이 남아 있습니다. ③ `agent_responsibility_rounds`와의 FK `round_decision_fk`(0174)가 결정 표 쪽에 있습니다. **대체 미확인.** 이 표를 지우려면 연락 준비의 옛 경로를 먼저 없애고, 위 FK 세 개를 지우며, 옛 접수 행의 결정 참조가 사라지는 것을 사용자가 받아들여야 합니다 |

따라서 PLAN70 8.3과 사전검토의 '19개 표 제거'는 m19 기준으로 17개까지만 가능하고, 나머지 6개는 대체가 만들어지기 전에는 지울 수 없습니다. 이것은 Phase 8의 완료 조건('중간 산출물 테이블 19개 제거', PLAN70 83행)과 어긋나므로 사용자 결정이 필요합니다(9절).

### 4.3 단계별 DROP 순서 (지울 수 있는 17개 기준)

각 단계 앞의 조건이 충족돼야 다음 단계로 갑니다. 순서는 '남기는 표의 옛 트리거 → 함수 → FK → 표'입니다.

#### 단계 D0. 보호 시험 (코드 변경 없음, 8.2)

`PostgresRunQueue.claim_due()`(`src/infrastructure/kernel/run_queue.py:167`)가 조인하는 표가 지울 목록에 없음을 고정하는 시험을 먼저 둡니다. 조인 대상은 `manager_vacancy_contact_runtime_links`, `manager_vacancy_contact_preparations`, `manager_cases`입니다. 세 표 모두 위 표에 없으므로 DROP 자체는 이 SQL을 깨지 않습니다. 이 시험의 뜻은 '목록이 늘어날 때 claim SQL이 참조하는 표를 같이 지우지 못하게 막는 것'입니다.

#### 단계 D1. 남기는 표에 걸린 옛 트리거 제거

이 트리거들은 native 쓰기 경로에서도 발화합니다. 표를 먼저 지우면 native 쓰기가 오류를 냅니다.

| 남기는 표 | 트리거 (최종 정의 위치) | 호출하는 함수 | 이 함수가 읽는 지울 표 | 발화 조건 |
|---|---|---|---|---|
| `agent_intent_drafts` | `atomic_intent_family_candidate` (0156) | `require_atomic_intent_family_candidate` | family 후보, 교정 예약 | **조건 없음. native INSERT마다 교정 예약 표를 조회** |
| | `atomic_intent_publication` (0183) | `require_atomic_intent_publication` | 결정, publication, publication_items | `WHEN producer_run_id IS NULL` |
| `agent_intent_revisions` | `intent_revision_binding` (0184) | `require_intent_revision_binding` | `agent_message_interpretations` | `WHEN payload->>'producer_run_id' IS NULL` |
| `agent_intent_commands` | `accepted_command_bundle` (0183) | `require_accepted_intent_bundle` | 결정, head | `WHEN producer_run_id IS NULL` |
| `agent_accepted_intent_snapshots` | `accepted_snapshot_bundle` (0183) | 같음 | 같음 | `WHEN producer_kind='legacy'` |
| | `accepted_intent_family_current` (0156) | `guard_intent_family_terminal` → `require_current_intent_family_head` | family 표 | **조건 없음(`BEFORE INSERT`). native 접수 INSERT마다 family 표를 조회** |
| | `accepted_intent_family_terminal` (0156) | `finish_intent_family_terminal` | family, 후보, provenance | **조건 없음(`AFTER INSERT`). INSERT마다 family 표를 조회하고 없으면 반환** |
| `agent_accepted_intent_links` | `accepted_link_bundle` (0183) | `require_accepted_intent_bundle` | 결정, head | `WHEN producer_run_id IS NULL` |
| `agent_intent_dismissals` | `dismissed_intent_family_current`, `dismissed_intent_family_terminal` (0156) | 위와 같음 | family 표 | **조건 없음. native 기각에도 발화** |
| `agent_accepted_responsibility_snapshots` | `accepted_responsibility_snapshot_bundle`, `accepted_responsibility_family_current` (0170) | `require_accepted_intent_bundle`, `guard_intent_family_terminal` | 결정, head, family 표 | 이 표는 목록 밖의 옛 책임 계열(4.5절) |
| `agent_accepted_responsibility_links` | `accepted_responsibility_link_bundle` (0170) | `require_accepted_intent_bundle` | 결정, head | 같음 |
| `manager_cases` | `manager_case_reassign_hold` (0155) | `guard_manager_case_reassign_hold` | `manager_reassign_heads` | `BEFORE UPDATE OR DELETE`. 담당(`owner_kind`, `owner_ref`)이 바뀌지 않는 UPDATE는 즉시 반환하고, **담당 변경과 DELETE에서 head 표를 조회** (native 인계·takeover·assign도 지남) |
| | `responsibility_round_case` (0172) | `require_manager_responsibility_round_case` | `agent_responsibility_rounds` | `AFTER INSERT`, `WHEN source_type='manager_responsibility'` |
| `manager_case_events` | `manager_case_assignment_hold` (0155) | `guard_manager_case_reassign_hold` | `manager_reassign_heads` | `BEFORE INSERT`. `case.assigned` 이벤트에서만 head 표를 조회 |

보류하는 6개 표 안에서 일어나는 변화가 없다면 위 표 중 `accepted_*_bundle` 계열이 읽는 `agent_action_decisions`와 `agent_action_heads`는 남으므로, 이 트리거 제거는 보류 표와 무관하게 지연할 수 있습니다. 단 family 표와 `manager_reassign_heads`, `agent_responsibility_rounds`를 지우려면 위 굵은 글씨 트리거를 모두 먼저 제거해야 합니다.

#### 단계 D2. 살아남는 함수의 본문 재정의

| 함수 (최종 정의) | 문제 | 처리 |
|---|---|---|
| `app.require_wakeup_commitment_binding` (0186) | `subject_kind='responsibility'` 분기가 `agent_responsibilities`, `agent_accepted_responsibility_snapshots`, `agent_responsibility_rounds`를 읽습니다(0186:314~340). 이 트리거는 `agent_wakeup_commitments`의 native 약속에도 걸립니다 | CREATE OR REPLACE로 responsibility 분기를 제거합니다. 다른 목적(`case_agent_followup`, `case_monitoring_recheck` 등)의 대상·상태·시간 검사는 남깁니다. `agent_responsibilities`가 목록 밖이므로(4.5절) 표 자체는 이 단계에서 건드리지 않습니다 |
| `app.record_manager_worker_heartbeat` (0172) | `agent_wakeup_claims`를 읽습니다. 호출처는 `persistence/manager_worker_heartbeat.py:42`, `composition/runtime.py` | claim 표가 남으므로 이번 DROP에서는 변경하지 않습니다. 단 `agent_responsibility_rounds` 참조는 없습니다(확인) |
| `app.cancel_wakeups_when_case_leaves_monitoring` (0186) | 읽는 표가 `agent_wakeup_commitments`, `manager_cases`뿐입니다 | **건드리지 않습니다** (D-05) |
| `app.restrict_manager_case_update` (0186) | native 도구 영수증 검사를 포함합니다. 지울 표는 읽지 않습니다 | **건드리지 않습니다.** PLAN70 8.1의 '정리'는 0051 본문으로 되돌리는 것이 아니며 그렇게 하면 native 갱신이 깨집니다 |

#### 단계 D3. 옛 함수 제거

`DROP FUNCTION`은 인자 목록이 필요합니다. 아래 이름은 최종 정의 기준이고 overload는 확인하지 못했습니다(4.6절 질의로 `regprocedure`를 얻어 씁니다).

- 재배정: `record_manager_reassign_request`, `prepare_manager_reassign_apply`, `finish_manager_reassign_apply`, `guard_manager_case_reassign_hold`, `guard_manager_reassign_head_mutation`, `require_manager_reassign_atomic_application`
- family: `adopt_manager_intent_candidate`, `link_manager_intent_candidate`, `reserve_manager_intent_correction`, `require_atomic_intent_family_candidate`, `require_atomic_intent_correction_publication`, `require_current_intent_family_head`, `require_intent_family_sources`, `guard_intent_family_terminal`, `finish_intent_family_terminal`
- publication과 접수 bundle: `require_atomic_intent_publication`, `require_intent_publication_integrity`, `require_accepted_intent_bundle`(D1의 트리거 6개를 지운 뒤), `require_intent_revision_binding`
- 메시지 단계: `require_manager_message_run_request`, `require_manager_message_item_result`, `require_manager_plan_result_claim`, `require_manager_interpretation_claim`
- 회차와 재확인: `append_manager_responsibility_round`, `require_manager_responsibility_round_case`, `manager_responsibility_round_owner`, `manager_responsibility_round_handoff_metadata`, `manager_round_child_owner`, `manager_recheck_owner`, `manager_round_child_source_event_targets`
- 원천 사건 대상: `manager_source_event_targets`, `manager_schedule_reply_targets`. 호출처는 `persistence/manager_source_event_store.py:348,355,358`의 옛 클래스 `PostgresSourceEventTargets`뿐이고, native가 쓰는 `PostgresSourceReceiptInbox`는 이 함수를 부르지 않습니다(확인). 클래스를 먼저 지워야 합니다
- 공용 유지: `reject_manager_event_mutation`(남기는 표 11개가 사용), `reject_manager_case_audit_mutation`(`manager_case_events`, `manager_case_links`가 사용). **지우지 않습니다**

보류 표 6개와 함께 쓰는 함수는 표를 지울 때까지 남깁니다: `fence_manager_decision_head`, `fence_manager_decision_key_change`, `require_manager_head_selection`, `require_manager_decision_proof`, `append_manager_decision`, `select_manager_decision`, `append_accepted_manager_intent`, `append_accepted_manager_responsibility`, `append_manager_intent_command`, `validate_*_handoff`, `validate_manager_decision_binding`, `validate_manager_business_capability_binding`, `require_wakeup_claim_start`, `restrict_wakeup_claim_update`, `require_manager_work_evidence_source`.

#### 단계 D4. FK 정리

| FK | 위치 | 처리 |
|---|---|---|
| `agent_action_decisions.round_decision_fk` → `agent_responsibility_rounds` | 0174 | 결정 표를 보류하면서 회차 표를 지우려면 `ALTER TABLE agent_action_decisions DROP CONSTRAINT round_decision_fk`가 필요합니다. 생성 열 `round_handoff_ref`는 남습니다 |
| `agent_manager_work_evidence` → `agent_message_interpretations` | 0140:743 | 업무 근거를 보류하면서 해석 표를 지우려면 이 FK를 지워야 합니다. 제약 이름은 정적으로 확인하지 못했습니다 |
| `agent_manager_message_item_results` → 해석, 업무 근거 | 0143:22,24 | 항목 결과 표를 먼저 지우므로 정리할 필요 없음 |
| `agent_intent_publication_items` → 결정 | 0140:69 | 표를 함께 지우므로 정리할 필요 없음 |
| `agent_accepted_intent_links.decision_id`, `agent_accepted_responsibility_links.decision_id` → 결정 | 0140:287, 0170:58 | 결정 표를 지울 때만 필요. 보류하면 해당 없음 |

#### 단계 D5. 표 제거 (자식에서 부모 순서)

가능한 순서입니다. 같은 문장에 적은 표는 서로 FK로 얽혀 있으므로 `DROP TABLE a, b, c` 한 문장으로 지웁니다.

1. `agent_manager_message_item_results`
2. `agent_intent_family_adoptions`, `agent_intent_family_candidates`, `agent_intent_correction_reservations`, `agent_intent_families`(후보와 family가 서로 FK를 가지므로 한 문장). 그다음 `agent_accepted_intent_family_provenance`
3. `agent_intent_publication_items`, 그다음 `agent_intent_publications`
4. `agent_manager_plan_results`, `agent_manager_message_run_requests`
5. `agent_message_interpretations`(D4의 업무 근거 FK를 지운 뒤)
6. `agent_manager_recheck_results`, `agent_manager_reassessment_results`
7. `agent_responsibility_rounds`(D4의 `round_decision_fk`를 지운 뒤)
8. `manager_reassign_audit`, `manager_reassign_requests`, 그다음 `manager_reassign_heads`

표와 함께 인덱스, RLS 정책, GRANT, 자기 트리거, CHECK는 자동으로 사라집니다.

### 4.4 표 제거 전에 코드에서 지워야 하는 SQL 문자열

표를 가리키는 Python SQL이 남아 있으면 그 경로는 런타임에 실패합니다. 아래는 지울 17개 표를 직접 가리키는 `src/` 파일입니다(governance 제외).

`manager_decision_repository.py`, `manager_instruction_conflict_repository.py`, `manager_intent_acceptance_repository.py`, `manager_intent_family_repository.py`, `manager_intent_repository.py`(`:125`이 `agent_manager_message_item_results`에 INSERT), `manager_interpretation_repository.py`, `manager_message_item_results.py`, `manager_message_run_handoff.py`, `manager_plan_publication.py`, `manager_plan_results.py`, `manager_plan_source.py`, `manager_reassessment_store.py`, `manager_wakeup_store.py`, `manager_work_evidence.py`, `runtime/manager_recheck_consumer.py`, `manager_source_event_store.py`. 이 중 `manager_intent_repository.py`, `manager_intent_acceptance_repository.py`, `manager_wakeup_store.py`, `manager_source_event_store.py`, `manager_work_evidence.py`는 native가 일부 심볼을 쓰는 공유 파일이므로 '파일 삭제'가 아니라 '심볼 추출 뒤 남은 SQL 삭제'가 필요합니다(3.2절 묶음 B0).

`src/infrastructure/governance/manager_data.py`의 `MANAGER_TABLE_DISPOSITION`과 `governance/return_artifact.py`, `governance/store.py`가 표 이름을 목록으로 갖고 있습니다. 표를 지우는 같은 변경에서 이 목록과 `test/conftest.py:65,80` 정리 목록을 고쳐야 센서가 깨지지 않습니다.

### 4.5 목록 밖 후보

| 객체 | m19 현황 | 판단 |
|---|---|---|
| `agent_responsibilities`, `agent_responsibility_commands`, `agent_accepted_responsibility_snapshots`, `agent_accepted_responsibility_links` | `0192` 주석이 'Phase 8이 지운다'고 적은 옛 반복 책임 계열입니다. 읽고 쓰는 Python: `manager_decision_repository.py`, `manager_responsibility_repository.py`, `manager_responsibility_round_store.py`, `manager_intent_acceptance_repository.py`. 이 표를 가리키는 트리거 함수 `require_wakeup_commitment_binding`의 분기를 D2에서 지웁니다 | PLAN70 Phase 8 표 목록에 없습니다. native 반복 책임은 `agent_manager_native_responsibilities`, `agent_manager_native_rounds`(0192)이므로 지울 후보입니다. 단 `accepted_responsibility_*_bundle` 트리거와 `agent_accepted_responsibility_links`→결정 FK가 얽혀 있어 같은 migration에서 다루려면 목록을 사용자에게 확인받아야 합니다 |
| `agent_manager_events` | 남기는 표 11개와 함께 `reject_manager_event_mutation` 트리거를 공유하고, `manager_source_event_store.py`가 씁니다 | 유지 |
| 4개 `manager_vacancy_contact_*` 표 | 직원 연락 승인·outbox와 `run_queue.py:167`이 씁니다 | 유지 |
| 트리거 함수 `reject_manager_event_mutation`, `reject_manager_case_audit_mutation` | 공유 | 유지 |
| 새 표 `agent_manager_native_*`, `agent_manager_wakeups`, `agent_manager_case_tool_receipts` 등 | native | 유지 |

### 4.6 구현자가 DB에서 실행해야 하는 확인 질의 (이 조사에서는 실행하지 않았음)

아래는 새 migration 작성 전후에 전용 로컬 DB에서 돌릴 질의의 모양입니다. 표 이름 목록은 4.2절의 17개(보류를 풀면 그 표를 추가)로 채웁니다.

1. 지울 표를 본문에서 읽는 함수와 트리거: `SELECT p.oid::regprocedure FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname IN ('app','public') AND p.prosrc ~ '\m(표1|표2|...)\M'`. 결과 중 D3의 목록에 없는 함수가 있으면 목록이 부족한 것입니다.
2. 트리거의 소속: `SELECT c.relname, t.tgname, t.tgfoid::regproc FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid WHERE NOT t.tgisinternal AND t.tgfoid IN (위 질의의 oid)`. 남기는 표 이름이 나오면 D1 대상입니다.
3. FK: `SELECT conrelid::regclass, conname, confrelid::regclass FROM pg_constraint WHERE contype='f' AND confrelid = ANY(ARRAY['표1','표2',...]::regclass[])`. 결과의 `conrelid`가 지울 목록 밖이면 D4 대상입니다.
4. 뷰와 정책: `pg_depend`와 `pg_rewrite`로 지울 표를 참조하는 뷰를 찾습니다. 정적 스캔은 뷰 참조를 찾지 못했습니다(CREATE VIEW 본문 검색 결과 0건이나 이는 정규식 한계 안의 결과입니다).
5. DROP 후: 1번 질의가 0행이어야 합니다. 이 조건이 '숨은 plpgsql 참조가 없다'의 유일한 증거입니다.

### 4.7 D-05 확인 방법

D-05는 '중지·인계가 active 약속을 닫는 유일한 DB 장치(`manager_case_cancels_monitoring_wakeup`)를 지운 뒤에도 같은 보장을 유지한다'입니다. m19에서 이 장치의 상태는 다음과 같습니다.

- 트리거는 `AFTER UPDATE OF lifecycle, owner_kind ON manager_cases`이고 최종 정의는 0186:200~216입니다. 함수는 `lifecycle`이 `monitoring`을 벗어나거나 `owner_kind`가 `agent`를 벗어날 때, 같은 Case의 `case_monitoring_recheck`, `case_reassessment`, `case_agent_followup` 목적의 active 약속을 `cancelled`로 닫고 `reason_code='case_left_monitoring'`을 기록합니다.
- 이 함수가 읽는 표는 `agent_wakeup_commitments`, `manager_cases`뿐입니다. 지울 17개 표를 읽지 않으므로 DROP과 충돌하지 않습니다.
- 현재 이 보장을 고정하는 시험은 `test/integration/test_manager_next_check_owner_pg.py:159`(`reason_code == 'case_left_monitoring'`)입니다. 이 시험이 8.4의 옛 단계 시험 삭제 대상에 휩쓸리지 않게 해야 합니다. 파일 이름이 옛 'next_check'이고 안에 옛 단계 시나리오가 섞여 있는지는 확인하지 못했습니다.
- 이 트리거는 `case_*` 목적만 닫습니다. native 반복 책임(`agent_manager_native_responsibilities`)의 약속은 이 트리거가 아니라 `manager_native_responsibility_controls.py:209`의 `cancel_wakeup`이 닫습니다. 두 경로는 서로 다른 보장입니다.

권고: 트리거를 지우지 않습니다. 지우는 쪽을 택한다면 같은 변경에서 PG 시험을 먼저 추가해야 합니다. RED 시험: Case를 `monitoring`/`owner_kind='agent'` 상태에서 `stop`과 `takeover`로 바꾼 뒤 `agent_wakeup_commitments`에 `status='active'`가 0개이고 `reason_code='case_left_monitoring'`인지 확인합니다. 이 시험을 DROP migration 적용 전후 DB에서 모두 통과시키는 것이 D-05의 확인입니다.

## 5. 등급 4 `/v1/manager/*` 10개 route 재확인 목록

대상은 `dead-code-inventory` §5 마지막 `/v1/manager/*` 행이 말하는 TEST_ONLY 7개와 CALLED-BFF고아 3개입니다. 아래 줄 번호는 m19 기준이고, 선행 사전검토(2026-10-09)의 줄 번호와 다릅니다. 호출처는 `web/`, `e2e/`, `scripts/`, `src/`, `test/`를 Grep으로 찾았습니다(저장소 밖 호출자는 확인할 수 없습니다). 각 route의 사용자 재확인 질문은 이 표 아래의 5.3에 있습니다.

### 5.1 route별 사실과 권고

| # | route (m19 위치) | 지금 호출하는 곳 (정적 확인) | 대체 경로 | 지우면 사라지는 것 | 권고 |
|---|---|---|---|---|---|
| 1 | `POST /v1/manager/cases/{case_id}/reassign-requests` (`src/infrastructure/api/manager.py:2361`, service `:866`) | 제품 화면, BFF, e2e, 스크립트 0건. 시험 `test/unit/api/test_manager_instruction_conflicts_api.py:54,76,86,97`, `test/unit/api/test_plan40_feature_flags.py:36`, 생성 계약 `web/lib/api/generated.ts:157`. 게이트 `MANAGER_INSTRUCTION_CONFLICTS_ENABLED`는 기본 false이고(`.env.example:69`), 꺼져 있으면 `build_manager_instruction_conflict_repository`(`parts.py:1041-1050`)가 None을 반환해 route가 503(`manager_instruction_conflicts_not_configured`)을 줍니다 | 결정 4(PLAN70 0.3): 지시가 충돌하면 에이전트가 대화에서 점주에게 묻습니다. 실제 담당 변경은 살아 있는 `POST /v1/manager/cases/{id}/assign`(`manager.py:2349`) | 여러 사람의 재할당 요청을 쌓고 충돌 head로 조회하는 API. 이 API로 만든 기존 요청 행은 표(`manager_reassign_requests`)에 남고, 표를 지우면 함께 사라집니다 | 지움. 결정 4가 이 기능의 폐기를 이미 확정했습니다. 단 `assign` 경로의 `before/then` 훅(`manager.py:1489-1521`)과 생성자 인자를 같은 묶음에서 정리해야 합니다 |
| 2 | `GET /v1/manager/cases/{case_id}/reassign-requests` (`manager.py:2370`, service `:883`) | 위와 같은 시험 파일, `test_plan40_feature_flags.py:37`, 생성 계약 | 위와 같음 | 충돌 head 조회 | 지움. 1번과 한 묶음입니다 |
| 3 | `GET /v1/manager/intents/{intent_id}` (`src/infrastructure/api/manager_intents.py:506`) | 제품 BFF 없음(`web/app/api/manager/intents/`에는 `route.ts`, `confirm`, `dismiss`만 있음). 시험 `test/unit/api/test_manager_intents_api.py:203,254`, native 시험 `test/integration/test_native_manager_intent_private_review_pg.py:128,143`, `test_plan40_feature_flags.py:55` | 같은 DTO를 돌려주는 목록 route `GET /v1/manager/intents?message_id=`(`manager_intents.py:466`)가 대화 화면에서 쓰입니다(`web/components/ManagerConversationSurface.tsx`) | 초안 한 건을 다시 읽는 단건 조회 | 지움 가능. 단 native 시험 2개가 단건과 목록을 한 단언에서 함께 검사하고 '다른 소유자는 404'를 단건 route로 검사하므로(`:143`), 시험을 목록 route로 옮길 때 같은 거부 동작이 있는지 먼저 확인해야 합니다. 확인하지 못했습니다 |
| 4 | `GET /v1/manager/intents/{intent_id}/family` (`manager_intents.py:516`) | 제품 0건. 시험 `test/unit/api/test_manager_intent_families_api.py:91,238` 등 | 없음. 이 계열은 미접수 초안의 교정 후보이고 native `goal_id` 묶음과 다른 계약입니다. native 조립에서는 `families`가 None이라 이미 503입니다(`api/main.py:419-422`는 옛 `ManagerIntents`일 때만 값을 넣습니다) | 교정 계열 검토 조회 | 지움. native 경로에서 이미 닫혀 있습니다 |
| 5 | `POST /v1/manager/intents/{intent_id}/corrections` (`manager_intents.py:532`) | 제품 0건. 가족 API·PG 시험만 | 대화에서 초안을 기각(`/intents/dismiss`)하고 새 메시지를 보내는 흐름 | 미접수 초안 하나의 교정 입력 예약 | 지움. 4번과 한 묶음입니다. 옛 단계 consumer를 닫은 뒤에만 `ManagerIntentFamilies.prepare_correction`을 지울 수 있습니다 |
| 6 | `POST /v1/manager/intents/{intent_id}/family/adoptions` (`manager_intents.py:581`) | 제품 0건. 가족 API·PG 시험만 | 없음. 응답의 `execution_approved`와 `operationally_accepted`는 모두 false이고 접수가 아닙니다 | 교정 후보 초안 선택 기록 | 지움. 4·5번과 한 묶음입니다 |
| 7 | `POST /v1/manager/intents/{intent_id}/confirm` (`manager_intents.py:640`) | 제품 0건. 시험 `test/integration/test_manager_intents_api_pg.py:95`, `test_plan40_feature_flags.py:56` 둘뿐입니다 | 배치 `POST /v1/manager/intents/confirm`(`manager_intents.py:623`). 대화 화면이 쓰고(`web/app/api/manager/intents/confirm/route.ts`), 단건은 `items` 한 개로 같은 일을 합니다 | 단건 URL 접수 | 지움. `IntentReviewBody`는 배치 `IntentBatchItem`이 상속하므로 DTO는 남겨야 합니다 |
| 8 | `GET /v1/manager/policies/{feature_id}/versions` (`manager.py:2246`, service `policy_versions`) | 제품 fetch 0건(`web/components/DelegationPolicySurface.tsx:129` 주석이 과거 호출을 제거했다고 적음). BFF `web/app/api/manager/policies/[featureId]/versions/route.ts`는 남아 있음. 시험 `policy-version-routes.test.ts`, `test/unit/api/test_manager_api.py:68`, `test/integration/test_delegation_policy_pg.py:186`, `test_plan40_feature_flags.py:39` | 전체 조회 `GET /v1/manager/policies`(`manager.py:2217`)가 같은 버전 목록과 effective를 줍니다 | 기능별 버전 이력 조회와 BFF | 지움. 단 `policy-version-routes.test.ts`는 `activate`도 검사하므로 파일 전체를 지우지 말고 versions 부분만 뺍니다 |
| 9 | `GET /v1/manager/connections` (`manager.py:2284`) | **제품 호출이 있습니다.** `web/components/ConnectionsBoard.tsx:38`이 `/api/manager/connections`를 부르고 `web/app/settings/connections/page.tsx:39`가 이 컴포넌트를 렌더링하며 `web/lib/settings-nav.ts:98`이 `upstream`으로 선언합니다. 파서 `web/lib/manager-connections.ts`(PLAN71 P71-F049). 이 세 파일 중 `ConnectionsBoard.tsx`와 `manager-connections.ts`는 `git status`에서 추적되지 않는 후보 파일입니다 | 없음 | `/settings/connections` 화면이 데이터를 잃습니다 | **유지.** 사전검토의 '호출처 없음' 판단은 m19에서 사실과 다릅니다 |
| 10 | `GET /v1/manager/action-receipts/{receipt_id}` (`manager.py:2296`, service `:1756`) | 제품 fetch 0건. BFF `web/app/api/manager/action-receipts/[receiptId]/route.ts`와 `manager-evidence-routes.test.ts`, `test/integration/test_manager_case_api_pg.py:465,487,515,518`, `test_plan40_feature_flags.py:42`, `api/feature_flags.py:86` | 업무 상세의 `execution_receipts` 필드가 영수증 참조를 보여 줍니다(`web/components/ManagerCaseDetailSurface.tsx:516`). 단 이 route의 상세 응답과 같다고 확인하지 못했습니다 | driver call 또는 customer-case provider receipt 단건 조회 | 지움 권고, 단 '대체 부분 확인'이 필요합니다. 상세 응답이 `ActionReceiptDTO`의 모든 필드를 대신하는지 읽지 못했습니다 |

### 5.2 이 10개 안에서 드러난 연결

- 3번을 지우면 native 시험(`test_native_manager_intent_private_review_pg.py`) 수정이 필수입니다. 이 시험은 m19에서 수정된 파일이고, native의 private review 계약(`goal_title`, `declared_completion_conditions`, `preview_hash`)을 단건과 목록 두 곳에서 같이 단언합니다.
- 1·2번을 지우려면 `PostgresManagerInstructionConflictRepository`의 `prepare_assignment`, `finish_assignment`를 부르는 `assign` 경로(`manager.py:1489-1521`)와 `PostgresManagerService.__init__`의 `instruction_conflicts` 인자(`manager.py:841-864`), `parts.build_manager_service`의 `instruction_conflicts=` 인자(`parts.py:696`)를 같은 묶음에서 고쳐야 합니다. `assign` 자체는 웹 화면(`ManagerCaseDetailSurface.tsx`)이 쓰는 살아 있는 route입니다.
- 4·5·6번을 지우면 `main.py`의 `manager_intent_families_service` 인자(`main.py:305, 419-422, 845`)와 `create_manager_intents_router(... families=...)` 인자가 의미를 잃습니다.
- 8번과 10번의 `feature_flags.py` 분기는 접두사 정규식이라 route를 지워도 깨지지 않지만, 1·2번은 `feature_flags.py:42`의 정규식에 이름(`reassign-requests`)이 들어 있어 고쳐야 합니다.

### 5.3 사용자에게 물을 형식 (묶음마다 제거 직전)

묶음 A (재할당 요청 API, 1·2번): '여러 사람의 담당 변경 요청을 쌓는 API 2개를 지웁니다. 화면, BFF, 스크립트 호출이 없고 게이트가 꺼져 있습니다. PLAN70 결정 4가 이 기능의 폐기를 이미 정했습니다. 담당 변경은 `assign`으로 계속 가능합니다. 지워도 됩니까?'

묶음 B (교정 계열 API, 4·5·6번): '미접수 초안의 교정·후보 선택 API 3개를 지웁니다. native 경로에서는 이미 503이고 제품 호출이 없습니다. 대화에서 기각하고 새로 말하는 흐름은 그대로입니다. 지워도 됩니까?'

묶음 C (단건 초안, 3·7번): '초안 단건 조회와 단건 접수 API 2개를 지웁니다. 같은 일을 하는 목록 조회와 배치 접수가 화면에서 쓰이고 있습니다. native 시험 2개를 목록 route 기준으로 고칩니다. 지워도 됩니까?'

묶음 D (정책 이력, 8번): '정책 버전 이력 조회 API와 BFF를 지웁니다. 전체 정책 조회가 같은 정보를 줍니다. 지워도 됩니까?'

묶음 E (연결 현황, 9번): 지우지 않기를 권고합니다. 사용자 질문이 아니라 '유지' 통보로 처리합니다.

묶음 F (실행 영수증 단건, 10번): '실행 영수증 단건 조회 API와 BFF를 지웁니다. 업무 상세가 영수증 참조를 보여 줍니다. 화면 호출은 없습니다. 지워도 됩니까?'. 질문 전에 업무 상세 응답이 이 API의 필드를 대신하는지 확인해야 합니다.

## 6. 8.7 질문 패널 흡수 계획

용어를 먼저 구분합니다. 8.7의 '질문 패널'은 화면 우하단의 점주 질문 패널(`AssistantPanel`, `/v1/assistant/*`)입니다. Phase 6의 `ManagerQuestionsPanel`과 `GET /v1/manager/questions`(`src/infrastructure/api/manager_agent_questions.py`)는 매니저가 점주에게 던진 질문을 보여 주는 별개 기능이므로 8.7과 무관하고 지우지 않습니다.

### 6.1 지금 질문 패널이 하는 일 (정적 확인)

| 구분 | 내용 | 위치 |
|---|---|---|
| 입구 | 일반 셸 `AppShell`이 화면 우하단에 `AssistantPanel`을 올립니다. 매니저 셸 `AgentOwnerShell`은 올리지 않습니다(`assistant-surfaces.test.ts`가 고정) | `web/components/AppShell.tsx:17,186`, `web/lib/assistant-surfaces.test.ts:104-117` |
| 전송 | `POST /api/assistant/conversation` BFF가 `POST /v1/assistant/conversations`로 넘깁니다. 본문은 `message`(최대 300자), `screenContext`뿐이고 매장 범위는 서버가 멤버십에서 정합니다 | `web/app/api/assistant/conversation/route.ts:13`, `src/infrastructure/api/assistant.py:47-52,233` |
| 질문 분류 | 열거된 조회 5종과 거절·불명 3종으로 분류합니다. 모델 분류기가 안 켜지면 규칙 분류기로 답합니다 | `src/domain/interfaces/ports/assistant.py:70-104`, `src/infrastructure/assistant/keyword_classifier.py`, `model_classifier.py` |
| 조회 | `PostgresStoreQueryReader`가 읽기 전용으로 매장 목록, 매장별 마진율, 메뉴별 원가, 미해결 업무 20건을 읽습니다 | `src/infrastructure/assistant/postgres_reader.py:74-167` |
| 계산·근거 | 숫자는 `AnswerStoreQueryUseCase`가 계산하고, 모델이 다시 쓴 문장에 계산하지 않은 숫자가 있으면 버립니다. 근거는 표와 계산식과 화면 링크입니다 | `src/application/use_cases/answer_store_query.py:97-142`, `src/domain/services/numeric_citation.py` |
| 응답 4유형 | answer, proposal, refusal, unknown. proposal은 `approvalRequestId`를 싣지만 현재 use case는 proposal을 만드는 갈래가 없습니다(`_answer`의 match가 5종 조회만 처리). 확인한 범위는 이 파일뿐이고 다른 곳에서 만드는지는 확인하지 못했습니다 | `src/domain/entities/assistant.py:28-41`, `answer_store_query.py:115-125` |
| 플래그 | `ASSISTANT_CONVERSATION`. 백엔드는 `/v1/assistant` 접두사 전체를 이 플래그로 막고(`src/infrastructure/api/feature_flags.py:110-111`), 웹은 `web/lib/feature-flags.ts:30,61`에 이름을 둡니다. 운영 예시는 켜져 있습니다(`deploy/gcp/production.env.example:25-29`) | 같음 |

### 6.2 조회 기능별 매니저 도구 parity 대조 (핵심)

매니저(native)의 읽기 도구는 4개입니다(`src/domain/services/manager_workload_catalog.py:20-23`): `manager_schedule_context`, `manager_margin_evidence`, `manager_margin_compute`, `manager_grant_context`. 모두 run이 묶인 매장 한 곳만 읽습니다(`src/infrastructure/agents/tools/manager_reads.py:78-80`이 `identity.store_id`가 접수자의 허용 매장에 있는지 확인). 읽기 구현은 `PostgresManagerWorkSources.read_from_cursor`이고(`src/infrastructure/runtime/manager_work_sources.py:87-156`), 마진은 `PostgresFinanceService.margins_from_cursor`를 호출합니다.

| 질문 패널의 조회 | 패널이 주는 결과 | 매니저 도구가 같은 결과를 주는가 | 판정 |
|---|---|---|---|
| `STORE_LIST` 매장 목록·수 | 접수자 범위의 모든 매장 이름 | 같은 조회 도구가 없습니다. 매니저는 run의 매장 1곳만 압니다 | **대체 미확인** (도구 없음) |
| `STORE_MARGIN` 매장 마진 | 매장 공헌이익률과 다른 매장 중앙값 대비 차이, 계산식, 입력 표 | 현재 매장의 합계 매출, 직접원가, 마진율, 계산 완결성을 줍니다(`manager_work_sources.py:125-156`). 다른 매장 중앙값은 없습니다. 같은 정본 서비스(`PostgresFinanceService`)를 쓰지만 패널은 `rate_rows`, 매니저는 `margins_from_cursor`를 불러 두 숫자가 항상 같은지는 확인하지 못했습니다 | **부분** (자기 매장 값만. 또래 비교 없음) |
| `MARGIN_RANKING` 매장 순위 | 범위 내 매장의 마진율 순위, 최저·최고, 차이 | 다중 매장 읽기가 없습니다 | **대체 미확인** (도구 없음) |
| `MARGIN_CAUSE` 원인 | 메뉴별 판매가, 직접원가, 원가율, 판매량 표와 계산식 | 매니저 마진 읽기는 합계와 포함·제외 원가 이름만 줍니다. 메뉴별 행이 없습니다 | **대체 미확인** (메뉴 단위 근거 없음) |
| `OPEN_CASES` 미해결 업무 | 범위 내 `manager_cases` 중 resolved·cancelled 제외 최대 20건, 심각도·최신순 | 에이전트 도구에는 없습니다. 업무 하나에 묶인 도구(`schedule_check`, `record_result`, `complete_case`, `ask_owner`, `handover`)만 있습니다(`manager_workload_catalog.py:29-35`). 사람이 보는 화면은 있습니다(`/manager/work`, `/manager/activity`, 백엔드 `GET /v1/manager/cases`) | **대체 미확인** (모델 도구 없음. 화면 대체는 있음) |

패널의 보장 중 매니저 쪽에서 확인한 것과 확인하지 못한 것은 다음과 같습니다.

| 보장 | 패널 | 매니저 | 판정 |
|---|---|---|---|
| 범위를 서버가 정함 | 멤버십에서 `QueryScope`를 만듦(`postgres_reader.py:58-70`). owner·hq_admin은 테넌트 전체 매장 | run이 한 매장에 묶임. 모델의 매장 인자로 범위를 넓히지 못함 | 범위가 다름. 다중 매장 질문을 허용할지는 제품 결정입니다 |
| 유료 기능 차단 | `PostgresFinanceService`가 처리(`test/unit/api/test_paid_feature_enforcement.py:299-310`) | `require_store_feature`(`manager_work_sources.py:93`) | 둘 다 있음(코드 위치만 확인) |
| 숫자를 모델이 만들지 못함 | 문장 재작성 뒤 `uncited_numbers` 검사 | 매니저 도구 결과가 정본 숫자를 주고 `sanitize_manager_text_data`를 거침. 답변 문장의 숫자 인용 검사에 해당하는 센서는 이 조사에서 찾지 못했습니다 | **확인하지 못함** |
| UNKNOWN과 '없음' 구분 | `ObservationStatus` | 마진 읽기의 `coverage`(complete, partial, stale, unknown)와 `missing_inputs` | 비슷하나 같다고 확인하지 못함 |
| 권한 밖 매장 거절 | `REFUSAL(FOREIGN_STORE)`, 존재 비노출 | 다른 매장 질문을 받는 경로 자체가 없음 | 대체 미확인 |
| 모델 비용 상한 | runless 지출 원장(`PostgresRunlessSpendLedger`, `composition/runtime.py:181`) | run 예산 원장(PLAN70 Phase 4) | 두 원장이 따로 있음 |

### 6.3 흡수 순서 제안

1. **조회 도구 먼저.** 위 표에서 '대체 미확인'인 조회(매장 목록, 순위·또래 비교, 메뉴별 원인, 미해결 업무)를 매니저 읽기 도구로 옮깁니다. 이 단계의 설계 결정 둘이 사용자에게 필요합니다. 하나는 owner·hq_admin의 다중 매장 읽기를 도구가 허용하는지(`manager_reads.py`는 매장 1곳 결속을 강제함), 다른 하나는 store_manager가 자기 매장만 보는 규칙입니다. 이 결정 없이 도구를 추가하면 한 매장 조회가 조용히 여러 매장 조회로 넓어지거나 비교 기능이 사라집니다.
2. **parity 시험.** 5개 조회마다 실제 매니저 run의 도구 호출과 답변까지 이어지는 시험, 권한 철회, 다른 매장, 자료 없음, 근거 투영의 반대 대조를 둡니다(선행 사전검토의 최종 완료 증거와 같음). 기존 `test_answer_store_query.py`, `test_assistant_scope.py`, `test_assistant_conversation.py`의 단언은 새 도구의 회귀 센서로 옮깁니다.
3. **입구 교체.** `AppShell`의 `AssistantPanel`을 매니저 대화(`/manager`)를 여는 버튼으로 바꿉니다. `AgentOwnerShell`은 이미 매니저 대화가 입구입니다. 버튼 라벨 함수 `entryLabelFor`는 화면별 대표 질문을 쓰는 설계이므로(`web/lib/assistant-suggestions.ts:55-62`) 버튼 문구를 어떻게 할지 정해야 합니다.
4. **삭제.** 위 1~3이 통과한 뒤에만 `/v1/assistant/*`, BFF, 패널, 플래그를 지웁니다(6.4).

### 6.4 삭제 대상 목록 (8.7 최종 단계)

| 묶음 | 파일·심볼 | 비고 |
|---|---|---|
| 백엔드 API | `src/infrastructure/api/assistant.py`(240줄), `main.py:57,175,295,396-397,836-840`의 import·인자·router 등록, `src/infrastructure/api/feature_flags.py:20,110-111` | `main.py`의 `assistant_service` 인자를 쓰는 시험이 있는지 확인 필요 |
| 백엔드 조립 | `src/infrastructure/composition/runtime.py:95-210`(`build_assistant_model_context`, `build_assistant_service`), `composition/__init__.py:184-185,256-257` | `PostgresRunlessSpendLedger`(`src/infrastructure/model/spend_ledger.py`)는 이 조립에서만 생성됩니다(`runtime.py:181`). 지운 뒤 호출처가 0이 되는지는 별도 판단이 필요하고, 같은 원장 표는 예산 정산이 계속 읽으므로 이 묶음에서 지우지 않기를 권고합니다 |
| 유스케이스·도메인 | `src/application/use_cases/answer_store_query.py`(391줄), `src/domain/entities/assistant.py`(190줄), `src/domain/interfaces/ports/assistant.py`(224줄), `ports/__init__.py`의 재수출 | 6.2에서 옮겨 쓰는 조회 계산·값 객체는 새 도구가 소비하면 남깁니다. `numeric_citation.py`는 `model_phrasing.py`와 이 use case만 씁니다 |
| 어댑터 | `src/infrastructure/assistant/` 5개 파일(`__init__`, `keyword_classifier`, `model_classifier`, `model_phrasing`, `postgres_reader`) | `postgres_reader.py`가 부르는 `PostgresFinanceService`는 유지 |
| 모델 목적 | `src/domain/value_objects/model.py:29`의 `"assistant_query"` | 정책 스냅샷의 허용 목적 목록입니다. 지우기 전에 `platform_snapshot_for` 호출과 정책 데이터에 이 값이 쓰이는지 확인해야 합니다 |
| 웹 | `web/components/assistant/AssistantPanel.tsx`(366줄)와 `.test.tsx`, `web/lib/assistant-suggestions.ts`, `web/lib/assistant-transport.ts`와 `.test.ts`, `web/app/api/assistant/conversation/route.ts`, `web/lib/manager-bff.ts:529,671`의 `'assistant-question'` 분기, `web/app/globals.css`의 `asst-` 스타일 72곳, `AppShell.tsx` 마운트 | `assistant-surfaces.test.ts`는 지우지 않고 '매니저 입구' 검사로 바꿉니다 |
| 플래그 | `ASSISTANT_CONVERSATION`: `.env.example:19`, `deploy/gcp/production.env.example:25-29`(주석과 `PLAN40_ENABLED_FEATURE_FLAGS` 목록), `web/lib/feature-flags.ts:30,61`, `test/unit/deploy/test_plan40_flag_deploy_wiring.py:121-142` | GitHub 변수에 같은 이름이 등록돼 있으면 사람이 따로 정리해야 합니다. 이 트리에서는 확인할 수 없습니다 |
| 생성 계약 | `web/lib/api/generated.ts:13`, `test/unit/api/test_manager_conversation_routes.py:30`(이 경로가 OpenAPI에 있다고 단언) | 재생성 필요 |
| 시험 | `test/unit/domain/test_assistant_conversation.py`, `test/unit/application/test_answer_store_query.py`, `test/unit/infrastructure/test_assistant_{classifier,model_classifier,model_phrasing,service_ports,suggestions_are_answerable}.py`, `test/unit/test_assistant_call_ceiling.py`, `test/security/test_assistant_scope.py`, `test/harness/test_answer_numbers_stay_computed.py`, `test/unit/domain/test_numeric_citation.py`, `test/e2e/agents/test_assistant_phrasing_live.py`, `e2e/tests/assistant-panel.spec.ts`, `test/unit/api/test_paid_feature_enforcement.py`의 assistant 부분(`:267-310`), `test/integration/test_model_spend_accumulates_pg.py`의 assistant 부분(`:209-` 등), `test/harness/test_domain_import_order.py`의 assistant 항목 | 삭제가 아니라 새 도구 시험으로 이동할 것이 다수입니다 |

### 6.5 가장 큰 위험 (정적 확인)

패널은 운영에서 켜져 있고(`deploy/gcp/production.env.example:29`), 매니저 대화는 운영에서 처리되지 않습니다. `manager_staged_admission()`은 `MANAGER_RUN_ADMISSION=dev`를 운영에서 RuntimeError로 거부하고(`src/infrastructure/composition/parts.py:1076-1083`), `manager_message_worker_configured()`는 이 허가가 없으면 False이며(`parts.py:1120-1121`) 대화 intake가 이 값에 묶여 있습니다(`parts.py:891`). 따라서 질문 패널을 매니저 대화로 합치면 운영에서 지금 동작하는 질의 기능이 처리 불가인 입구로 바뀝니다. 운영 개방(PLAN68의 G68-PILOT) 증거 없이 8.7의 삭제 단계를 실행하면 안 됩니다. 이것은 코드 읽기로 얻은 결론이고 배포된 환경 값은 읽지 않았습니다.

## 7. 함께 고칠 센서·문서·플래그

### 7.1 센서와 시험 기준선

| 센서 (m19) | 검사 내용 | 이번 제거에서 깨지는 이유 | 고칠 방법 |
|---|---|---|---|
| `test/harness/test_governance_manager_scope.py:58-62` | 마이그레이션이 만든 `agent_*`, `manager_*` 표 중 지워지지 않은 표가 모두 `MANAGER_TABLE_DISPOSITION`에 있고, 지워진 표가 분류에 남아 있지 않은지 | 17개 표를 DROP하면 분류에 남은 항목이 실패를 일으킵니다. 이 시험은 `DROP TABLE a, b` 모양을 정규식 `_DROP`(`:40`)으로 읽습니다 | 새 migration이 그 정규식이 읽는 모양으로 DROP해야 합니다. 같은 변경에서 `src/infrastructure/governance/manager_data.py`(지울 표를 가리키는 26줄: `:152-213, 256-258, 273-281, 351-363`), `governance/return_artifact.py:206-233`의 분류를 지웁니다. `CONVERSATION_BOUND_TABLES`(`:348-363`)에서 지운 표를 뺍니다 |
| 같은 파일의 반환·파기 검사 | `agent_message_interpretations`, `agent_manager_plan_results`, `agent_manager_message_item_results`(보류 표 `agent_manager_work_evidence` 포함)는 `returned_as="manager_conversations"`입니다. 사용자에게 돌려주는 대상이 목록에 들어 있습니다 | 이 표를 지우면 반환 대상에서 빠집니다. 운영에 행이 있으면 지우기 전에 반환·보존 의무를 확인해야 합니다 | `MANAGER_RETURN_KINDS`의 출처 목록과 `test_classification_agrees_with_the_return_sources`를 함께 고침. 운영 행 수는 확인하지 못함 |
| `test/harness/test_plan68_verification_inventory.py:53` | `docs/release/plan68/acceptance-matrix.json`의 `test_nodeids`가 실재하는 시험을 가리키는지 | R68 요구 21개 중 최소 6개(R68-02, 05, 09, 15, 17, 19)가 삭제 후보 시험을 근거로 적고 있습니다(이 조사의 후보 목록 일부로만 센 값) | 근거 시험을 native 시험으로 바꾸거나 해당 요구를 '대체됨'으로 표시. 그 정책은 PLAN71/PLAN70이 정해야 함. `expanded-acceptance-matrix.json`도 같은 문제가 있는지 확인하지 못함 |
| `test/unit/api/test_openapi_types_generation.py:16-20` | `web/lib/api/generated.ts`가 생성기 출력과 바이트 단위로 같은지 | route를 하나라도 지우면 불일치 | `pnpm api:generate` |
| `test/harness/test_bff_backend_path_parity.py:272-292` | BFF 상류 경로 40개 이상 등 개수 하한과, 허용목록 `web/lib/manager-catchall-routes.ts` 대조 | BFF 6개를 지우면 하한에 걸릴 수 있음. 현재 값은 시험을 돌리지 않아 모름 | 시험을 돌려 여유를 확인한 뒤 하한 조정 |
| `test/harness/test_case_action_callers.py:70,107` | 같은 허용목록으로 Case 동작 호출처 검사 | `assign` 훅 정리(묶음 A)에서 `PostgresManagerService` 생성자가 바뀔 때 | 허용목록과 같이 확인 |
| `test/unit/api/test_plan40_route_gate_coverage.py:139-146`, `test_plan40_feature_flags.py`, `test_feature_gate_families.py` | 게이트 범위와 경로 문자열 | `reassign-requests`, 지운 route 문자열을 직접 적은 줄 | 해당 줄 삭제 |
| `test/unit/deploy/test_plan40_flag_deploy_wiring.py:121-142` | `ASSISTANT_CONVERSATION`을 포함한 플래그 배포 일치 | G에서 플래그를 지울 때 | G와 함께 고침 |
| `test/harness/test_domain_import_order.py:37-40` | `entities/assistant`, `ports/assistant`, `api/assistant`를 import 순서 검사 대상으로 등재 | G에서 파일을 지울 때 | 항목 삭제 |
| `test/harness/test_clean_arch_boundaries.py`, `test_langchain_ecosystem.py` | AST import-guard, LangChain 생태계 규약 | B0에서 모듈을 옮기고 모델 호출 코드를 지울 때 | 새 위치가 규칙을 지키는지 검사. 규칙 위반이 나오면 코드를 고침 |
| `test/harness/test_harness_selfcheck.py` 미러 센서 | `.claude/`와 `.codex/prompts/`의 바이트 동일 | 에이전트 명령 파일이 옛 단계를 언급하면 두 쪽을 같이 고쳐야 함 | 이 트리에서 옛 단계 이름을 쓰는 `.claude`·`.codex` 파일을 찾지 못함(검색 0건) |
| `web/lib/surfaces.test.ts:67-84` | 정적 라우트가 동적 `[surface]`를 가리지 않는지 | `owner`, `hq` 키를 지우는 경우 | R5-24 결정에 따름 |
| `test/security/test_manager_intelligence_privacy.py` 외 보안 시험 | 옛 해석 모듈의 개인정보 보호 | 모듈이 삭제 대상 | 파일마다 읽고 삭제 또는 native 모듈로 이동. 읽지 않았음 |
| `test/security/test_assistant_scope.py` 및 `test/security`의 보안 기준선 센서 | 질문 패널 범위 검사 | G에서 삭제 | 보안 시험 개수 기준선 상수를 함께 낮춤. 이 트리에서 상수의 현재 이름과 값은 확인하지 못함 |
| `test/conftest.py:65,80` | 시험 DB 정리 표 목록 | 지운 표가 목록에 남으면 정리 SQL이 실패 | 해당 줄 삭제 |

### 7.2 문서

| 문서 | 고칠 내용 |
|---|---|
| `AGENTS.md` | 첫머리 '현재 인수인계' 블록(PLAN70 Phase 6 미결 서술)과 라우팅 표의 'PLAN68 옛 단계 파이프라인' 행. Phase 8 완료 뒤 상태로 갱신 |
| `CLAUDE.md`(프로젝트) | 같은 인수인계 문단 |
| `docs/agents/execution-status.md` | `:20`, `:22`의 PLAN68/PLAN70 진행 서술 |
| `TESTING.md` | `:14-60` K/U 작업별 시험 표(삭제할 시험 파일 이름 다수), `:1229-1260`(`_manager_wakeups`, `ConsumeManagerWakeups`, K06 재확인 등 옛 단계 설명), 그 밖에 `manager` 문자열이 74곳. `TESTING.md`는 102KB이므로 `grep -n`으로 시험 파일 이름 단위로 대조 |
| `docs/release/plan68/HANDOFF_next_agent_*.md`, `docs/release/plan68/implementation-status.json`, `acceptance-matrix.json`, `execution-log.jsonl` | 옛 구조를 설명하는 이력. 사전검토 3개(`phase8-manifests/`)와 `r5-pipeline-map.md`는 보존. `acceptance-matrix.json`은 7.1의 센서가 읽으므로 수정 대상 |
| `docs/plans/PLAN_68C_agent_manager_verification.md` | 검증 명령에 삭제될 시험 이름이 있음(260, 298, 497, 536행, 인벤토리 §9.4) |
| `scripts/README.md:67,87,109-110` | `seed_manager_demo.py`, `manager_test_profile.py`, `run_manager_demo.py`, `manager_demo_gateway.py` 설명. 이 파일들은 유지되므로 '옛 시연' 설명만 정리 |
| `.env.example`, `e2e/.env.example`, `playwright.manager.config.ts:29` | 삭제하는 플래그 항목과 사용법 주석(3.2절 C-3) |
| `docs/specs/autonomous_manager_contract.md`, `docs/design/autonomous-manager-agent-design-20261007.md` | 이 조사에서 읽지 않음. 옛 단계 설명이 남아 있을 수 있음 |
| `docs/qa/endpoints.json` 등 QA 인벤토리 | route를 지워도 실패하지 않지만 낡은 항목이 남음(인벤토리 §9.2) |

### 7.3 플래그 총괄

| 구분 | 이름 |
|---|---|
| 삭제 | `MANAGER_INSTRUCTION_CONFLICTS_ENABLED`, `MANAGER_INTENT_FAMILIES_ENABLED`, `MANAGER_RESPONSIBILITIES_ENABLED`, `MANAGER_SOURCE_EVENTS_ENABLED`, `MANAGER_WAKEUPS_ENABLED`(`MANAGER_WAKEUPS_PER_TENANT`, `MANAGER_SOURCE_EVENTS_PER_TENANT`, `MANAGER_REASSESSMENT_MAX`도), `MANAGER_REASSESSMENT_ENABLED`, `ASSISTANT_CONVERSATION`(G) |
| 조건부 삭제 | `MANAGER_DECISIONS_ENABLED`(직원 연락 준비의 옛 Decision 경로를 정리한 뒤) |
| 유지 | `AGENT_MANAGER_CONVERSATION`, `MANAGER_CONVERSATIONS_ENABLED`, `MANAGER_MESSAGE_PROCESSING_ENABLED`, `MANAGER_INTENTS_ENABLED`, `MANAGER_RUN_ADMISSION`, `MANAGER_AGENT_ENABLED`, `MANAGER_NATIVE_ROUNDS_ENABLED`, `MANAGER_MORNING_CHECK_ENABLED` |
| 사용자 결정 | `MANAGER_AGENT_ENABLED`를 항상 켜진 것으로 만들지 |

운영 GitHub 변수와 배포 환경 값은 읽지 못했습니다. `ASSISTANT_CONVERSATION`이 GitHub 변수에 등록돼 있으면 사람이 정리해야 합니다.

## 8. 회귀 시험과 복귀 방법

이 절의 시험 이름은 m19에 있는 파일입니다. 이 조사에서는 하나도 실행하지 않았습니다. 프로젝트 규칙(`docs/HARNESS_PROTOCOL.md`)대로 묶음마다 바뀐 파일과 영향받는 디렉터리의 집중 시험만 돌리고, 전체 스위트(`pnpm run verify:full`)와 매니저 Playwright 전체(`pnpm run e2e:manager`, 11개 명세)는 계약을 바꾸는 시점과 마지막에 1회씩 돌립니다.

### 8.1 묶음별 RED 시험과 회귀 시험

| 묶음 | 먼저 쓸 RED 시험 | 회귀로 통과해야 하는 기존 시험 |
|---|---|---|
| B0 | 옮긴 심볼의 새 위치 import를 고정하는 단위 시험. 옛 위치에서 import하면 실패하는 grep 센서 | `test/integration/test_autonomous_manager_intents_pg.py`, `test_manager_agent_followups_pg.py`, `test_manager_agent_operational_inputs_pg.py`, `test_manager_native_rounds_pg.py`, `test_manager_wakeup_claims_pg.py`, `test_manager_source_inbox_pg.py`, `test/unit/infrastructure/test_manager_agent_composition.py`, `test/harness/test_clean_arch_boundaries.py` |
| A | 지운 route가 404이고 OpenAPI에 없다는 시험. `assign`이 재할당 훅 없이 성공하는 시험. 3번 단건 조회가 하던 '다른 소유자는 404'를 목록 route로 확인하는 시험 | `test/unit/api/test_manager_api.py`, `test_manager_intents_api.py`, `test_manager_conversation_routes.py`, `test_openapi_types_generation.py`, `test_plan40_*`, `test/integration/test_native_manager_intent_private_review_pg.py`, 웹 `manager-bff.test.ts`, `ManagerConversationSurface.*.test.tsx`, `ConnectionsBoard.test.tsx` |
| C | `MANAGER_AGENT_ENABLED` 없이도 native 조립이 만들어지는 시험. 지운 플래그를 설정해도 영향이 없다는 시험. `ManagerMessageRuntime`의 남긴 필드만으로 tick driver가 도는 시험 | `test/unit/infrastructure/test_manager_agent_composition.py`, `test_manager_conversations_composition.py`, `test_manager_staged_admission.py`, `test/unit/test_manager_plan70_demo.py`, `test_checkpointer_setup.py`, 매니저 Playwright 전체 |
| D | **D-05**: Case를 `stop`·`takeover`로 바꾼 뒤 active 약속이 0개이고 `reason_code='case_left_monitoring'`인 PG 시험(현재 `test_manager_next_check_owner_pg.py:159`). **8.1**: 근무·마진·지원사업 Case 갱신이 성공하는 PG 시험. **native 쓰기**: family 트리거 제거 뒤 자율 초안 INSERT, 접수 INSERT, 기각 INSERT가 성공하는 시험. **약속 binding**: 각 purpose별 `agent_wakeup_commitments` INSERT 성공과 거부 시험. **8.2**: `run_queue.claim_due()`가 동작하는 시험. **catalog 조회**: 4.6절 1번 질의가 0행 | `test/integration/test_manager_case_api_pg.py`, `test/security/test_manager_case_persistence_security.py`, `test/integration/test_manager_next_check_owner_pg.py`, `test_manager_agent_*_pg.py`, `test_manager_deadline_native_graph_pg.py`, `test_manager_native_responsibility_controls_pg.py`, 직원 연락 시험 10개(`test/integration/test_manager_contact_*_pg.py`: `preparation`, `preparation_api`, `prepared_stage`, `product_approval`, `direct_approval_fence`, `aggregate_dispatch_fence`, `app_delivery`, `runtime_link`, `reviewed_period`, `reviewed_time`), `test/harness/test_governance_manager_scope.py` |
| E | 지운 BFF가 라우트 목록에 없다는 시험 | 웹 vitest 전체(`manager-evidence-routes.test.ts`, `policy-version-routes.test.ts`의 남는 부분, `briefing/route.test.ts`) |
| F | 문서 링크 검사 | `test/harness` 문서 센서 |
| G | 6.2절 표의 조회 5종을 매니저 run으로 묻고 같은 숫자·근거가 나오는 시험. 권한 철회, 다른 매장, 자료 없음, 근거 투영의 반대 대조 | 지우기 전까지 `test_answer_store_query.py`, `test_assistant_scope.py`, `test_assistant_conversation.py` 단언을 새 도구 시험으로 옮김 |

D의 PG 시험은 두 상태의 DB에서 모두 통과해야 합니다. (1) 처음부터 모든 migration을 적용한 새 DB, (2) m19 상태 DB에 옛 단계 행을 몇 개 넣은 뒤 새 migration만 적용한 DB. 두 번째가 '옛 행이 남은 운영 DB'를 가장 가깝게 흉내 냅니다. 이 DB는 전용 로컬 DB여야 하고 hosted DB에 향하면 안 됩니다(`e2e-control.md` §B).

### 8.2 '초록'이 증명하지 못하는 것

- 위 시험이 모두 통과해도 'native 경로가 옛 경로와 같은 동작을 한다'는 것은 증명되지 않습니다. 시험은 native 코드가 자기 계약을 지키는지를 봅니다. G71-NATIVE-REPLACEMENT의 `evidence`는 지금 비어 있습니다.
- 정적 스캔은 plpgsql 본문의 표 참조를 실행 없이 찾은 것입니다. DROP 뒤 실제 호출에서 처음 발견되는 오류가 있을 수 있습니다. 4.6절 질의와 PG 시험이 필요합니다.
- 운영 DB의 행 수와 배포 환경 변수는 읽지 못했습니다.

### 8.3 복귀 방법

| 시점 | 복귀 방법 | 한계 |
|---|---|---|
| B0, A, E, F | `git revert` | 데이터 변화 없음. A 이후 `generated.ts`도 같이 되돌림 |
| C 이전 | `MANAGER_AGENT_ENABLED=false`로 옛 조립(`runtime.py:1131,1594`)에 돌아감. 플래그 기본값이 false이므로(`.env.example:58`) 지금 옛 경로가 기본입니다 | 운영은 `MANAGER_RUN_ADMISSION=dev`를 거부하므로 어느 경로도 운영에서는 닫혀 있습니다(6.5절) |
| C 직후 | 플래그로 되돌릴 수 없습니다. C를 적용하기 전 커밋에 태그를 두고 `git revert`로 되돌립니다 | 되돌려도 D를 이미 적용했다면 표가 없어 옛 경로는 쓸 수 없습니다 |
| D 적용 뒤 | **되돌릴 수 없습니다.** DROP은 forward-only migration이므로 down이 없습니다. 복구는 DROP 전에 뜬 백업(대상 17개 표의 `pg_dump`)뿐입니다 | PLAN70이 적은 'D 전에 Phase 5~7의 새 경로가 기본 경로로 동작하고 관련 Playwright가 통과했는지 확인' 조건이 유일한 안전장치입니다. 이 조사는 그 조건이 성립하는지 확인하지 못했습니다(G71-NATIVE-REPLACEMENT 증거 없음) |
| G | 입구 교체와 삭제를 별 커밋으로 둡니다 | 6.5절의 운영 개방 증거 없이 삭제 단계를 실행하면 운영 질의 기능이 사라집니다 |

권고: D는 C보다 최소 한 번의 릴리스 뒤에 적용합니다. 이는 PLAN70이 적지 않은 제안이며 사용자 결정 사항입니다.

## 9. 확인하지 못한 것

### 9.1 사용자 결정이 필요한 것

| # | 결정 | 이 manifest의 권고 | 근거 절 |
|---|---|---|---|
| 1 | Phase 8 완료 조건 '중간 산출물 테이블 19개 제거'(PLAN70 83행)를 17개로 낮출지, 아니면 나머지 6개의 대체를 먼저 만들지 | 17개를 먼저 지우고 6개는 대체가 생길 때 지움 | 4.2 |
| 2 | 직원 연락 준비(`POST /v1/vacancies/{id}/contact-preparations`)의 옛 Decision 경로를 폐기할지, native로 완전히 옮길지, 유지할지. 결정 원장 4개 표와 업무 근거 표의 삭제가 이 결정에 걸려 있음 | 먼저 운영·로컬 DB에서 native 결속이 없는 준비 행이 있는지 확인한 뒤 정함 | 4.2, 3.2 C-1 |
| 3 | `agent_wakeup_claims`를 새 계약으로 옮길지(사전검토의 계획) 아니면 native의 공유 표로 인정하고 목록에서 뺄지 | 목록에서 뺌. 이미 native가 5개 Python 모듈과 SQL 함수 5개로 쓰고 있음 | 4.2 |
| 4 | `MANAGER_AGENT_ENABLED`를 항상 켜진 것으로 만들고 옛 조립을 지우면 플래그로 복귀할 수 없음을 받아들일지 | C 적용 전 커밋에 태그를 두고 D는 한 릴리스 뒤로 미룸 | 3.2 C-2, 8.3 |
| 5 | `[surface]` 키 `owner`, `hq`, `ManagerBriefingSurface`, 관련 e2e 2개 처분 | 결정 필요. 대체 경로는 `/today`, `/manager` | 2.2 R5-24 |
| 6 | 5절 route 묶음 A~F 중 사용자 질문(F는 질문 전에 상세 응답 대조 필요), 9번 `connections`는 유지 통보 | 5.3절 문안 그대로 | 5 |
| 7 | 8.7의 두 가지: owner·hq_admin의 다중 매장 읽기를 매니저 도구가 허용할지, 버튼 문구. 그리고 운영 개방 증거 없이 삭제하지 않는 것 | 6.3절 | 6 |
| 8 | 목록 밖 후보를 이번 migration에 포함할지: 옛 반복 책임 계열 4개 표(`agent_responsibilities`, `agent_responsibility_commands`, `agent_accepted_responsibility_snapshots`, `agent_accepted_responsibility_links`) | 포함 여부를 PLAN70에 추가 | 4.5 |
| 9 | 지울 표에 운영 행이 있을 때 사용자 반환·보존 의무 | `agent_message_interpretations`, `agent_manager_plan_results`, `agent_manager_message_item_results`는 반환 대상으로 분류돼 있음. 운영 행 수를 먼저 확인 | 7.1 |

### 9.2 목록 밖 후보 (등급 5·PLAN70 표에 없는 것)

- `infrastructure/evaluation/manager_admission_scenario.py`와 시험 `test_manager_admission_scenario.py`, `test_feature_eval_manager_admission_pg.py`: 옛 단계 시나리오 평가. 삭제 후보.
- `infrastructure/runtime/manager_decision_runtime.py`, `persistence/manager_recurring_acceptance_owner.py`, `persistence/manager_responsibility_repository.py`, `persistence/manager_responsibility_round_store.py`: 옛 책임·결정 사슬.
- `agent_responsibilities` 계열 표 4개(위 8번).
- SQL 함수 약 32개와 트리거 16개(4.3절).
- `ManagerMessageRuntime`의 옛 필드 7개(3.2절 C-2).
- `scripts/dev/run_manager_demo.py`의 `tick`과 `scripts/seed/seed_manager_demo.py`의 `seed_manager_demo()` 본문(파일은 유지).
- `src/domain/value_objects/model.py:29`의 `"assistant_query"` 모델 목적(G).
- `PostgresRunlessSpendLedger`(G에서 지우지 않기를 권고).

### 9.3 이 조사에서 확인하지 못한 것

#### 실행으로만 알 수 있는 것

- 운영·로컬 DB의 행 수, 실제 `pg_depend`, 함수 overload 시그니처, 뷰, DO 블록과 동적 SQL이 만드는 객체. 정적 정규식 스캔(4.1절)의 한계입니다.
- 어떤 시험이 지금 통과하는지. 이 조사는 시험을 실행하지 않았습니다. 따라서 '시험이 있다'는 사실만 있고 '통과한다'는 사실은 없습니다.
- native 경로가 옛 경로와 같은 결과를 내는지(G71-NATIVE-REPLACEMENT 증거 없음).
- 배포 환경 변수, GitHub 변수와 시크릿에 옛 플래그나 `ASSISTANT_CONVERSATION`이 등록돼 있는지.

#### 읽지 못한 것

- 45개 시험 파일의 본문. 분류는 파일 이름과 import 기준입니다(3.2절 C-4). 53개 시험 파일이 표 이름을 언급하는데, 그 사용이 정리 SQL인지 단언인지는 읽지 않았습니다.
- `docs/specs/autonomous_manager_contract.md`, `docs/design/autonomous-manager-agent-design-20261007.md`, `docs/release/plan68/expanded-acceptance-matrix.json`의 옛 단계 서술과 시험 참조.
- `runtime/manager_case_control.py`가 옛 단계 전용인지 공유인지.
- `manager_source_event_store.py`의 `PostgresSourceEventPublisher`(`:385`), `PostgresSourceDataCases`(`:409`)의 native 사용 여부.
- `parts.build_manager_message_processing_repository`(`parts.py:1437`)와 `build_manager_intents_service`의 native 간접 사용 여부.
- `use_cases/manager_intents.py`가 `ManagerIntentFamilies`, `ManagerRecurringItemOutcome`을 어떻게 쓰는지(`main.py`, `manager_intents.py`의 import).
- `agents/prepared_decision_seam.py:129`, `api/product_approvals.py:338`의 `manager_contact_preview` 소비 경로와 생산자 유무.
- 5.1절 10번 `GET /v1/manager/action-receipts/{id}`의 응답 필드를 업무 상세 응답이 모두 대신하는지.
- 5.1절 3번 단건 초안 조회의 '다른 소유자는 404' 보장을 목록 route가 같은 방식으로 주는지.
- 6.1절 `proposal` 응답 유형을 `answer_store_query.py` 밖에서 만드는지, 6.2절 `STORE_MARGIN`의 두 계산 경로(`rate_rows`, `margins_from_cursor`)가 항상 같은 숫자를 내는지.
- 답변 문장의 숫자 인용 검사에 해당하는 매니저 쪽 센서.
- `test_security_gate_scope.py`의 기준선 상수 현재 이름과 값.

#### 입력 사실과 달랐던 것

- 의뢰서의 'migration 최고 0233'은 이 트리에서 0226입니다. 번호가 빈 자리가 많고 0186~0226 중 다수가 추적되지 않은 후보 파일입니다(1.2절). 다른 후보 트리에 0227~0233이 있을 수 있으나 확인하지 못했습니다.
- 사전검토(2026-10-09, `e036b9b1`)와 달라진 사실: `GET /v1/manager/connections`에 제품 호출이 생김, `app.restrict_manager_case_update`에 native 로직이 들어감, `agent_wakeup_claims`를 native가 씀, `new_source_receipt`와 `missing_readiness_requirements`는 이미 제거됨, `cancel_wakeup`을 native가 씀.

#### 방법상 한계

- 도달성 분석은 `ast`로 import 문을 읽었습니다. 문자열로 조립한 경로, `importlib`, 패키지 `__init__` 재수출은 따라가지 못했습니다. 재수출을 거치는 도메인 포트·엔티티는 심볼 단위로 따로 확인했습니다.
- 3.2절의 모듈 목록은 TYPE_CHECKING import도 연결로 센 보수적 변형으로 얻었습니다. 앞선 조사 단계에서 TYPE_CHECKING을 제외한 변형은 42개를 얻었고, 두 값이 다른 원인은 모듈 단위로 비교하지 않았습니다. 이 차이를 줄이려고 조립 함수가 가져오는 모듈은 `parts.py`, `runtime.py`의 함수 단위로 따로 확인했습니다(`persistence/manager_message_run_read`는 native 조립이 쓰므로 목록에서 뺌).
- `web/`의 호출처는 `fetch(`, 경로 문자열 검색으로 찾았습니다. 문자열을 조립해 부르는 호출은 놓칠 수 있습니다.
- 저장소 밖 호출자(다른 서비스, 운영 스크립트)는 볼 수 없습니다.

