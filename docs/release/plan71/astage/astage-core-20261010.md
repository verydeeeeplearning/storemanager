# A단계 조사: 핵심 영역 (P71-F001~F007, P71-F019)

조사 대상: `C:/Users/aquap/.codex/worktrees/p71-p7h` (W 후보 m9 복사본). 읽기 전용 정적 조사.

## 목차 (진행 상태)
- [x] P71-F001
- [x] P71-F002
- [x] P71-F003
- [x] P71-F004
- [x] P71-F005
- [x] P71-F006
- [x] P71-F007
- [x] P71-F019
- [x] 영역 요약과 B단계 후보

## P71-F001 · 지속 대화와 질문·업무 접수

조사 기준 트리: `p71-p7h` (HEAD `e036b9b1`, 미커밋 변경 다수). 아래 경로는 모두 이 트리 루트 기준입니다. 별도 표시가 없으면 정적 확인(코드와 시험 파일을 읽음)이며 시험은 실행하지 않았습니다.

사용자 결과: 점주가 같은 대화로 돌아와 질문과 업무 요청을 섞어 말해도, 질문은 조회 결과로 답받고 업무는 검토 초안으로만 만들어지며, 점주가 검토해 접수한 항목만 저장된 업무(Case)가 되고 같은 요청을 다시 보내도 접수 수가 늘지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 대화·메시지: `POST/GET /v1/manager/conversations`, `POST /v1/manager/conversations/{id}/messages`(`src/infrastructure/api/manager_conversations.py:263,284,299,307,343`), 서비스 `ManagerConversations`(`src/application/use_cases/manager_conversations.py:48`, `append` `:145`)가 `client_message_id`+`Idempotency-Key`+`expected_version`으로 접수하고 `request_hash`에 본문 해시를 넣음(`:176-185`). 저장소는 `src/infrastructure/persistence/` 의 대화 저장소. 화면 문맥은 `selected_store_id`만 전달합니다(`:167-175`). 실행 입력은 `PostgresManagerMessageInputSource`(`manager_message_input.py`)가 동결. 에이전트 도구 `manager_propose_intents`(`src/infrastructure/agents/tools/manager_propose_intents.py:80`)가 초안 원천을 만들고 근거 projection을 읽음(`autonomous_manager_intents.py:221-224`). | 있음·연결됨 | `src/infrastructure/composition/manager_agent.py:41-216`이 조립하고, 메시지 worker는 `build_manager_agent_message_runtime`(`:322`)으로 tick에 연결됩니다. 접수 API는 처리기가 준비되지 않으면 503(`manager_conversations.py:228-235`). |
| compute | 질문/업무 구분과 복수 업무 분리는 모델 판단입니다. 코드가 강제하는 것은 도구 인자 모양뿐입니다: 항목 1~20개, `kind` ∈ task/responsibility/check, `feature_id` ∈ F03/F05/F06(`manager_propose_intents.py:41-48`), 반복은 유한 일정(`:33-38`). 모호성은 `ambiguity_codes=()`로 항상 비어 저장됩니다(`autonomous_manager_intents.py:253`). 시스템 프롬프트가 '날짜나 근거가 없으면 먼저 질문'을 요구합니다(`manager_agent.py:45-56`, 도구 설명 `manager_propose_intents.py:134-137`). | 있음·연결됨 (구분 품질은 평가 공백) | 모호함을 코드로 표시하는 필드가 없어, 모호한 요청을 초안으로 만들지 않고 질문으로 돌리는 것은 프롬프트에만 의존합니다. F03/F05/F06 밖 업무(예: 다른 기능)는 초안으로 만들 수단이 없고 텍스트 답변만 가능합니다(정적 확인). |
| prepare | 초안: `PostgresAutonomousManagerIntents.propose`(`autonomous_manager_intents.py:294-429`)가 `producer_run_id+tool_call_id`로 멱등 처리하고(`:322-337`), 같은 호출을 다른 내용으로 보내면 conflict(`:329-330`), 메시지 하나에 최대 20개(`:344-345`). 목표 묶음은 `goal_title`로 `goal_id`를 만듭니다(`:313-317`). 검토 조회 `review_drafts`(`:446`)와 API `GET /v1/manager/intents`(`src/infrastructure/api/manager_intents.py:466`). 질문은 `manager_answer`로 대화에 게시. | 있음·연결됨 | 초안은 Case를 만들지 않습니다(`test_manager_agent_composition_pg.py:596-597`에서 확인 가능한 설계). |
| act | 접수: `confirm`(`autonomous_manager_intents.py:644-967`). 한 트랜잭션에서 (1) 키 재사용 시 `request_hash` 대조 후 원 영수증 반환(`:660-670`), (2) 목표 항목은 전체 검토를 요구(`:681-689`), (3) 현재 정책·검토 버전·미리보기 해시·원천 해시 재검증(`:701-755`), (4) 항목마다 Case와 `agent_accepted_intent_snapshots` 생성, (5) `agent_intent_commands`/`agent_accepted_intent_links`/`manager_goals` 기록. API `POST /v1/manager/intents/confirm`, `/{id}/confirm`(`manager_intents.py:623,640`), 거절 `/dismiss`(`:486`). | 있음·연결됨 | 기대 결과 '접수 항목=저장 업무=중복 없음'의 코드 근거는 `snapshot_id=uuid5(intent, version)`, `case_id=uuid5(snapshot)`(`:790-791`)로 결정적이며, 시험 `test_concurrent_different_command_keys_accept_same_work_once`(`test_manager_intent_acceptance_pg.py:300`)가 다른 키 동시 접수의 1회 보장을 다룹니다. |
| verify | PG 시험(정적 확인, 함수 수는 Grep 집계): `test_manager_conversations_pg.py` 13, `test_manager_conversations_api_pg.py` 14, `test_manager_intent_acceptance_pg.py` 17, `test_manager_intents_api_pg.py` 11, `test_manager_intents_api_replay_pg.py` 3, `test_manager_intent_dismissal_pg.py` 13, `test_manager_intent_restore_pg.py` 9, `test_manager_message_recovery_pg.py` 3, `test_manager_agent_composition_pg.py` 3(질문 `:489`, 업무 초안→접수 `:557`, 한도 `:632`). 응답 유실 재전송: `test_append_commit_then_response_loss_replays_the_committed_receipt`(`test_manager_conversations_pg.py:353`), `test_confirm_killed_after_commit_is_answered_by_the_same_receipt_on_retry`(`test_manager_message_recovery_pg.py:274`). 평가 시나리오: `src/infrastructure/evaluation/manager_admission_scenario.py:209`의 `view-001.admission.normal`/`confirm-replay` 2개와 `test/integration/test_feature_eval_manager_admission_pg.py:250,269`. 웹 vitest: `web/components/ManagerConversationSurface*.test.tsx`(재전송 `ManagerConversationSurface.test.tsx:157,179`), Playwright: `e2e/manager/tests/agent-conversation.spec.ts` 4개, `agent-intake.spec.ts` 3개. | 평가 공백 | 모든 에이전트 시험은 스크립트된 대역 모델(`gateway_for`)로 도구 호출을 고정합니다(`test_manager_agent_composition_pg.py:490-520`). 질문과 업무가 섞인 한 메시지, 모호한 요청, 업무 두 개 이상 분리를 실제 상태로 확인하는 시험이 없습니다. 평가 시나리오 레지스트리에도 view-001은 admission 2개뿐이고 `view-001.edge`(메시지 키 재전송 뒤 접수 수 불변)에 해당하는 시나리오 실행기가 없습니다. |
| 화면 | `/manager`(`web/app/manager/page.tsx`)의 `ManagerConversationSurface`(`web/components/ManagerConversationSurface.tsx`, 795줄). BFF `web/app/api/manager/{conversations,intents,intents/confirm,intents/dismiss}`. 보내기·재전송은 같은 `client_message_id`와 Idempotency-Key를 재사용(`:250-254`), 확인은 `POST /api/manager/intents/confirm`(`:362`), 거절 `dismiss`(`:396-402`). | 있음·연결됨 | 질문 패널은 `ManagerQuestionsPanel`(F004/F005 영역의 `ask_owner` 질문)이며 이 화면의 일반 질문 답변과 구분됩니다. |

분류 요약: 있음·연결됨 5(source, compute, prepare, act, 화면), 평가 공백 1(verify). 결함은 확인하지 못했습니다.

결함과 평가 공백
- 평가 공백: 질문/업무/복수 업무/모호함 구분은 모델 판단이고, 코드는 도구 인자 모양과 사람 접수만 강제합니다. 시험은 전부 스크립트 모델이어서 '어떤 입력에서 초안이 아니라 질문이 나오는가'를 측정한 것이 없습니다.
- 평가 공백: `ManagerProposalItem.feature_id`가 F03/F05/F06 세 값으로 닫혀 있어(`manager_propose_intents.py:44`) 그 밖의 업무 요청이 들어오면 모델이 어떻게 처리해야 하는지(질문으로 거절할지) 정하는 계약과 시험이 없습니다.
- 평가 공백: '재방문 평가 연결'. 대화 목록 API(`manager_conversations.py:284`)와 웹 복원 시험(`ManagerConversationSurface.restore.test.tsx`)은 있으나, 재방문 후 같은 대화에서 새 메시지를 보내 초안·접수가 이어지는 흐름을 평가 시나리오로 묶은 것이 없습니다.
- 정리 대상 겹침(결함 아님): `test/integration/test_manager_message_tick_e2e_pg.py:263,282,345,387,457,513`는 옛 interpret/plan 단계 파이프라인 시험이며 PLAN70 Phase 8(8.4) 제거 대상입니다. F001 기준선 시험으로 쓰면 안 됩니다.

외부 조건
- 로컬 구현과 스크립트 모델 평가에는 외부 조건이 없습니다(대장 `external_condition` '공통만'과 일치). 실제 모델 호출로 구분 품질을 측정하려면 모델 공급자 계정·예산 예약이 필요하고 C03/C08(Langfuse) 규칙은 유지됩니다. 이 조사에서 모델을 호출하지 않았습니다.

다음 B단계 후보
1. 혼합 요청 접수 계약 시험 먼저 추가(RED). 변경 파일: `test/integration/test_manager_agent_composition_pg.py`(또는 신규 `test_manager_agent_intake_mixed_pg.py`), 필요하면 `src/infrastructure/agents/tools/manager_propose_intents.py`. 하위 계약: 기존 대화·멱등 접수·현재 권한. 시험: 한 메시지에서 `manager_answer` 1건과 `manager_propose_intents` 2건(F03, F05)이 나오고 접수 전 Case 0, 확인 뒤 Case 정확히 2, 같은 키 재확인 뒤 불변. 끝나면 확인할 상태: `agent_intent_drafts`=2, `manager_cases`=2, `agent_accepted_intent_snapshots`=2. 겹침: `manager_propose_intents.py`는 F002(목표 묶음)와 같은 파일입니다.
2. `view-001.edge` 평가 시나리오 실행기 추가. 변경 파일: `src/infrastructure/evaluation/`에 admission 시나리오와 같은 형식의 새 실행기, `test/integration/test_feature_eval_manager_admission_pg.py` 확장. 시나리오: 응답 유실 가정으로 같은 `client_message_id`+키를 다시 보낸 뒤 `agent_conversation_messages`와 `agent_accepted_intent_snapshots` 수가 불변. 하위 계약: 대화 멱등 접수. 겹침: `src/infrastructure/evaluation/`는 F002~F007 평가 시나리오와 같은 디렉터리라 공용 등록부 충돌에 주의합니다.
3. 모호 요청 처리 계약 고정. 변경 파일: `src/infrastructure/agents/manager_agent.py`(`MANAGER_SYSTEM_PROMPT`) 또는 도구 설명, 신규 평가 케이스. 대상/기간/수치가 없는 요청에서 초안 0건이고 질문 1건만 남는지를 스크립트 모델이 아니라 상태로 확인하려면 실제 모델 평가(외부 조건)가 필요하므로, B단계에서는 스크립트로 계약 형태만 고정하고 품질 측정은 C단계로 넘기는 것을 권합니다. 겹침: `manager_agent.py`는 PLAN70 Phase 7·8 편집과 겹칠 수 있습니다.

사용자 결정이 필요한 질문
- F03/F05/F06 밖 업무 요청(예: 다른 기능 영역)을 초안으로 받을지, 텍스트 안내로만 응답할지 정해 주십시오. 현재 코드는 후자만 가능합니다.

## P71-F002 · 목표 계획과 업무 묶음·진척

사용자 결과: 점주가 여러 업무를 하나의 목표로 묶어 한 번에 검토·접수하고, 접수 뒤에는 목표 아래 각 업무와 반복 회차의 실제 상태·결과 기록·점주 확인 여부를 사실 수로 보며, 한 업무가 중지되거나 인계되어도 목표 전체가 달성된 것처럼 표시되지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 목표 묶음 선언: 도구 `manager_propose_intents`의 `goal_title`과 항목 목록(`src/infrastructure/agents/tools/manager_propose_intents.py:73-77,83-100`). 저장 `agent_manager_intent_proposals`·`agent_intent_drafts.goal_id`(`src/infrastructure/persistence/autonomous_manager_intents.py:313-317,368-414`). 접수 시 `manager_goals` 행(제목, `item_count`, 보존 기한) 기록(`:936-960`), 각 Case는 `goal_ref='manager-goal:<id>'`로 생성(`:813`). 진척 읽기 원천은 `manager_goals`·`manager_cases`·`agent_accepted_intent_snapshots`(`src/infrastructure/persistence/manager_goal_progress.py:51-81`). | 있음·연결됨 | 목표 단위 접수는 전 항목 검토를 요구합니다(`require_complete_goal_review`, `autonomous_manager_intents.py:681-689`). |
| compute | 도메인 `src/domain/entities/manager_goal_progress.py`: `classify_goal_item`(`:31`, 종료 상태가 우선, `needs_takeover`·`awaiting_approval`·`user_attention=decision`은 판단 대기)와 `GoalProgress.counts/open_items`(`:142-147`). 목표 달성 속성은 의도적으로 없음(시험 `test_the_goal_has_no_achievement_attribute_even_when_every_child_is_done`, `test/unit/domain/test_manager_goal_progress.py:87`). | 있음·연결됨 | 한 자식의 중지·인계가 달성으로 읽히지 않는다는 인수 조건은 이 분류와 시험 `test_real_case_states_become_fact_counts_and_the_goal_row_never_changes`(`test/integration/test_manager_goal_progress_pg.py:148`)가 다룹니다. |
| prepare | 읽기 API `GET /v1/manager/goals/progress`(`src/infrastructure/api/manager_goal_progress.py:112`), 서비스 `ManagerGoalProgressService.list`(`src/application/use_cases/manager_goal_progress.py:34`), PG 어댑터 `PostgresManagerGoalProgress.page`(`src/infrastructure/persistence/manager_goal_progress.py:102`). 원접수자에게만 제목·항목 요약·종류·결과 기록·점주 확인을 줍니다(`:138-194`, `_goal` `:203`). 회차 요약 포트 `ManagerGoalRoundReadPort`(`src/domain/interfaces/ports/manager_goal_progress.py:28`). | 미배선 (회차) / 있음·연결됨 (자식 업무) | `build_manager_goal_progress_service`가 `rounds`를 넘기지 않아(`src/infrastructure/composition/parts.py:795-807`) API의 `rounds`는 항상 null이고, `Grep`으로 `ManagerGoalRoundReadPort`의 구현체를 찾지 못했습니다. 이 트리에는 이미 `agent_manager_native_rounds`(`src/infrastructure/persistence/manager_native_rounds.py:226`)가 회차마다 자식 Case를 기록하므로 포트를 채울 원천은 있습니다. |
| act | 읽기 전용입니다. 목표를 바꾸거나 닫는 쓰기 경로가 없습니다(시험 `test_writes_are_not_routed`, `test/unit/api/test_manager_goal_progress_api.py:179`). | 있음·연결됨 | 목표 달성을 쓰는 곳이 없다는 점이 설계 결정입니다(`manager_goals`에 완료 계약 없음). |
| verify | 단위 도메인 8·응용 8·API 6, PG `test/integration/test_manager_goal_progress_pg.py` 13(원접수자 열람, 상태 변화, 타 관리자 비공개, 회수된 membership, 만료 보존, 위조 Case 미계상, 매장 범위, 결과·점주 확인), 접수 `test/integration/test_autonomous_manager_intents_pg.py:157`(목표 전체 원자 접수), `:213`(부분 검토 거절). Playwright `e2e/manager/tests/agent-goal-progress.spec.ts`(작성만). 웹: `web/lib/manager-goal-progress.test.ts`, `web/components/ManagerGoalProgressPanel.test.tsx`, `web/app/api/manager/goals/goals-routes.test.ts`. | 평가 공백 | 7.9 기록(`docs/release/plan70/phase7-runs/p7-9-goal-progress-20261010.md` §6)이 Playwright 미실행과 회차 미구현을 인정합니다. 이 트리에서 `agent-goal-progress`를 실행한 증거를 `docs`·`e2e`에서 찾지 못했습니다(Grep). |
| 화면 | `/manager/work`(`web/app/manager/work/page.tsx`)의 `ManagerGoalProgressPanel`(`web/components/ManagerGoalProgressPanel.tsx`). BFF `web/app/api/manager/goals/route.ts`. 문구 정본 `web/lib/manager-goal-progress.ts`(반복 책임 항목에 "회차 기록은 아직 연결되지 않았어요" 표시). 목표 접수 검토 화면은 `ManagerConversationSurface`(F001 참조). | 있음·연결됨 | 정적 확인. 화면에 '다음 행동'(예정된 다음 확인 시각)을 보여 주는 칸은 없습니다. |

분류 요약: 있음·연결됨 4(source, compute, act, 화면), 미배선 1(prepare의 회차 요약), 평가 공백 1(verify). 부분 신규 1(다음 행동 연결: 코드 없음, prepare 칸에 포함).

결함과 평가 공백
- 미배선: 회차 요약 포트의 구현체와 composition 연결이 없습니다. 회차 자식 Case는 `source_type='manager_native_round'`로 생성되어(`manager_native_rounds.py:410`) `goal_ref`는 목표와 같지만 진척 질의가 `source_type='manager_intent'`만 고르므로(`manager_goal_progress.py:65`) 목표 항목 수에 섞이지 않습니다. 이 분리는 올바르며, 회차는 포트로만 합쳐야 합니다.
- 신규: '다음 행동' 연결. 진척 질의가 `manager_cases.next_check_at`·`due_at`을 읽지 않고(`manager_goal_progress.py:62-63`), `GoalItemProgress`에도 해당 필드가 없습니다. 작업표 구현 차이 '목표별 결과·미결·다음 행동 연결' 중 '다음 행동'은 코드가 없습니다.
- 평가 공백: 완료 확인의 '거절' 기록 구분 불가(기존 reader가 긍정만 반환, 7.9 기록 §6). 회차 합산 시 '확인 거절 후 새 회차'를 구분할 수 없습니다.
- 평가 공백: 목표 항목 수만큼 세션을 여는 비용(결과 기록 확인이 원접수자 항목마다 호출, 7.9 기록 §6). 최대 20항목×50목표 한도 안에서 성능을 측정한 시험은 없습니다.
- 평가 공백: 평가 시나리오 `view-002.normal/edge`는 레지스트리에 없습니다(Grep: `src/infrastructure/evaluation`에는 view-001 admission만 있음).

외부 조건
- 없음(공통만). 003(회차)·005(결과) 선행 의존은 내부 기능입니다.

다음 B단계 후보
1. 회차 요약 포트 구현과 연결. 변경 파일: 신규 `src/infrastructure/persistence/manager_goal_round_summaries.py`(읽기만: `agent_manager_native_responsibilities.origin_case_id`→`agent_manager_native_rounds.child_case_id`→`manager_cases.lifecycle`로 `recorded`/`completed` 계산), `src/infrastructure/composition/parts.py`의 `build_manager_goal_progress_service`(1곳), 신규 PG 시험 `test/integration/test_manager_goal_round_summaries_pg.py`. 하위 계약: `GoalRoundSummary(recorded, completed)`의 의미를 먼저 고정(recorded=회차 witness 수, completed=자식 Case `resolved` 수 제안). 시험: 실제 native 접수→회차 2개 생성→하나 resolved일 때 `recorded=2, completed=1`, 중지된 책임의 이전 회차는 보존, 타 관리자는 회차 미조회. 확인할 상태: `/v1/manager/goals/progress` 응답의 반복 책임 항목 `rounds`가 null이 아니고 화면에 회차 수 문구가 나옵니다. 겹침: `parts.py`와 `composition/manager_agent.py` 인접부는 통합 담당 소유(PLAN71 §5)이며 F003 후보와 같은 파일입니다. 신규 마이그레이션은 필요 없습니다(추정, 필요 컬럼 확인 완료).
2. 다음 행동 필드 추가. 변경 파일: `src/domain/entities/manager_goal_progress.py`(`GoalItemProgress`에 선택 필드), `src/infrastructure/persistence/manager_goal_progress.py`(`_CASES`에 `next_check_at` 추가), `src/infrastructure/api/manager_goal_progress.py`(DTO), `web/lib/manager-goal-progress.ts`, `web/components/ManagerGoalProgressPanel.tsx`, `web/lib/api/generated.ts`(재생성). 시험: 도메인·API·PG 3개와 웹 vitest 1개. 확인할 상태: 진행 중 항목에 예정된 다음 확인 시각이 표시되고 종료 항목에는 없습니다. 겹침: `generated.ts`는 병합 충돌 지점(7.9 기록 §7).
3. `agent-goal-progress.spec.ts`를 Phase 7 품질 게이트에서 실제 실행하고 결과를 대장에 기록. 변경 파일 없음(실행 증거만). 후보 1이 끝난 뒤에 해야 회차 문구가 확정됩니다.

사용자 결정이 필요한 질문
- '회차 완료'의 정의: 자식 Case가 `resolved`이면 완료로 셀지, 점주 확인까지 있어야 완료로 셀지 정해 주십시오(후보 1의 하위 계약).

## P71-F003 · 반복 책임과 아침 점검

사용자 결과: 점주가 맡긴 반복 책임이 허용 시각마다 올바른 회차 한 개로 열려 점검 결과를 남기고, 밀린 회차는 최신 한 개로 합쳐지며, 점주가 중지하면 그 뒤에는 새 회차가 열리지 않고, 매장마다 기본 아침 점검이 하루 1회 제안과 앱 안 기록만 만듭니다.

작업표 '전체 완료 전 연결'에는 P70 7.1~7.3·7.6~7.8·7.10이 들어 있습니다. 이 트리에는 7.1~7.3·7.7·7.6(화면)이 있고 7.8·7.10(기본 아침 점검)은 없습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 반복 선언(유한 일정, `restart_mode=latest_only`)은 도구 `manager_propose_intents`의 `schedule`(`src/infrastructure/agents/tools/manager_propose_intents.py:33-38`)과 접수(F001). 접수 트랜잭션 안에서 `PostgresManagerNativeResponsibilities.adopt_in_transaction`(`src/infrastructure/persistence/manager_native_responsibilities.py:131-252`)이 부모(`agent_manager_native_responsibilities`)와 첫 `RESPONSIBILITY_ROUND` 약속을 만들고, 이미 접수된 선언은 `adopt_pending`(`:254-290`, 최대 100건)이 인수합니다. 연결 지점은 `activate_accepted`(`src/infrastructure/composition/manager_agent.py:157-165`). 마이그레이션 `0192_plan70_native_responsibilities.sql`, `0193_plan70_native_round_runs.sql`. | 있음·연결됨 (플래그 뒤) | 모두 `MANAGER_NATIVE_ROUNDS_ENABLED`(`manager_agent.py:219-221`)가 켜져야 조립됩니다. `.env.example:60`은 `false`이고, 배포·e2e 설정에서 이 플래그를 켜는 곳을 `Grep`으로 찾지 못했습니다. 기본 아침 점검의 원천(매장 설정, 점주 off)은 없습니다. |
| compute | 순수 계산 `src/domain/entities/manager_native_responsibility.py`: 회차 키(snapshot·stop epoch·순번), `plan_native_round`, 최신 slot 합치기(`latest_reviewed_slot` 재사용), 업무 날짜 `native_round_business_date`=slot의 한국 날짜(`:50-53`), 중지 부모는 회차 없음. | 있음·연결됨 | 시험 `test/integration/test_manager_native_rounds_pg.py` `:129`(밀린 회차 합침), `:194`(기간 종료 뒤 wake는 회차 없이 약속 소진), `:258`(입력은 slot 날짜). |
| prepare | 회차 열기 `PostgresManagerNativeRounds.ensure_due`(`src/infrastructure/persistence/manager_native_rounds.py:102-167`, `_open_round` `:194-388`): 부모 잠금→약속·claim 확인→자식 Case(`source_type='manager_native_round'`, `:402-439`)→`agent_manager_native_rounds` 증인→서비스 run과 wake·바인딩→claim 연결→다음 약속→부모 버전 +1을 한 트랜잭션에서 처리합니다. tick의 due pass는 `build_native_due_pass`(`manager_agent.py:266-304`)가 인수→후속 확인→회차 순으로 실행하고 `consume_manager_native_rounds`(`src/application/use_cases/consume_manager_native_rounds.py:18-59`)가 claim을 처리합니다. 회차 run은 도구 `manager_grant_context` 등 읽기와 `record_result`로 비공개 결과를 남깁니다(`test/integration/test_manager_native_round_graph_pg.py:208-268`). | 있음·연결됨 (플래그 뒤) | 정적 확인. `PostgresManagerNativeRounds`의 stop 경합, 중복 claim, 서비스·접수자 권한 철회 시험이 있습니다(`test_manager_native_rounds_pg.py:143,170,213`). |
| act | 중지·조회: `PostgresManagerNativeResponsibilityControls`(`src/infrastructure/persistence/manager_native_responsibility_controls.py:72-428`, `stop` `:118`, 약속 취소 `_cancel_promises` `:201`, 자식 Case 중지 `_stop_cases` `:227`). API `GET /v1/manager/responsibilities`, `GET /{id}`, `POST /{id}/stop`, `POST /{id}/resume`(재개는 거절)(`src/infrastructure/api/manager_responsibilities.py:100,121,138,170`). 화면 `web/app/manager/responsibilities/page.tsx`, `web/components/ManagerResponsibilitiesSurface.tsx`. | 있음·연결됨 (플래그 뒤) | stop 시험: `test_manager_native_responsibility_controls_pg.py:140`(CAS·재생·재개 없음), `:164`(약속 닫힘, tick이 회차 안 열음), `:185`(stop 전 claim도 회차 없음), `:208`(진행 중 run·자식 Case 취소), `:232`(stop과 회차 경합 한쪽만 성공). |
| verify | PG 시험: 인수 `test_manager_native_responsibilities_pg.py` 8, 회차 `test_manager_native_rounds_pg.py` 7, 그래프 `test_manager_native_round_graph_pg.py` 2, 제어 `test_manager_native_responsibility_controls_pg.py` 8. 조립 단위 `test/unit/infrastructure/test_manager_native_rounds_composition.py` 4. 웹 `web/components/ManagerResponsibilitiesSurface.test.tsx` 6. Playwright `e2e/manager/tests/agent-responsibilities.spec.ts`(조회 1개 작성만 미실행, 중지 흐름은 `test.fixme` `:27`). | 평가 공백 | 아래 평가 공백 참조. 작업표의 평가 초점 '회차 누락·중복·무의미한 알림' 중 누락·중복은 PG 시험이 있고, 무의미한 알림(앱 안 알림이 실제 변화 없이 반복되지 않는가)을 확인하는 시험은 없습니다. |
| 화면 | 반복 책임 목록·상세·중지 확인 `/manager/responsibilities`. 맡긴 일(`/manager/work`)에서 링크. 아침 점검 화면은 없음. | 있음·연결됨 (아침 점검은 신규) | 기본 아침 점검은 `Grep`(`default_morning`, `morning_settings`, `아침 점검`)에서 `src/domain/services/default_automations.py:78`의 exe01 기본 자동화(09:30 KST, 'mgr01'이 아님)만 찾았습니다. |

분류 요약: 있음·연결됨 5(source, compute, prepare, act, 화면의 책임 목록·중지), 평가 공백 1(verify), 신규 1(기본 아침 점검: 매장 설정, 점주 끄기, 하루 1회 멱등, 비용 한도, 화면. source·화면 칸의 일부). 결함은 확인하지 못했습니다.

결함과 평가 공백
- 신규: 7.8 기본 아침 점검. 읽기 검토(`docs/release/plan70/phase7-runs/p7-native-round-boundaries.md` 기본 아침 점검 절)가 `agent_manager_morning_settings`, source variant `default_morning`, 회차 키에 setting ID·epoch·KST 날짜 포함을 제안했으나 구현은 없습니다. 마이그레이션 번호 `0194`, `0195`는 p7a에 예약됐다가 이 트리에 파일이 없습니다(`ls` 확인: 0193 다음은 0196). 통합 담당이 번호를 정해야 합니다.
- 평가 공백: 앱 종료·worker 종료 뒤 같은 책임 재개. 실제 프로세스 강제 종료 시험 `test_manager_wakeup_hard_exit_pg.py:86`은 옛 recheck·message tick 헬퍼를 import하는 옛 파이프라인 시험이라(`:19-27`) Phase 8에서 제거되면 native 회차에는 대응 시험이 남지 않습니다.
- 평가 공백: 플래그가 꺼진 기본 상태. `MANAGER_NATIVE_ROUNDS_ENABLED=false`에서는 반복 선언이 접수되어도 부모·약속이 만들어지지 않습니다(`test_manager_native_rounds_composition.py:16`로 '닫힘'만 확인). 접수 응답이 이 사실을 사용자에게 알리는지 확인하지 못했습니다. PLAN70 Phase 7 Rollback은 '플래그로 반복 책임 접수를 닫는다(접수가 accepted로 응답하지 않음)'인데, 현재 코드는 접수는 성공하고 부모 인수만 건너뜁니다(`manager_agent.py:162`의 `if native_responsibilities is not None`이 거짓이면 `adopt_in_transaction`을 호출하지 않고, `autonomous_manager_intents.py:961-965`는 hook 호출만 합니다). 계획 문구와 다른 동작일 수 있어 확인이 필요합니다(추정).
- 평가 공백: 회차 자식 Case가 어떻게 종료되는지 불분명합니다. 그래프 시험의 회차는 `record_result`(비종결)로 끝나며 자식 Case 생애주기를 `resolved`로 올리는 경로는 이 시험에서 보이지 않습니다. 이 사실은 F002 회차 요약의 '완료' 정의에 영향을 줍니다.
- 평가 공백: Playwright 중지 흐름이 `test.fixme`이고 접수된 반복 책임을 시드하는 fixture가 없습니다(`agent-responsibilities.spec.ts:7-8,27`).
- 중복 코드(결함 아님): 옛 PLAN68 반복 책임 저장소 `src/infrastructure/persistence/manager_responsibility_repository.py`, `manager_responsibility_round_store.py`와 옛 시험 `test_manager_responsibility_rounds_pg.py`·`test_manager_round_*_pg.py`·`test_manager_recurring_*_pg.py`가 같은 트리에 있습니다. Phase 8(8.4) 제거 대상이며 F003의 기준선으로 쓰면 안 됩니다.

외부 조건
- 로컬 구현·시험에는 없습니다. 앱 종료 뒤 실제 자동 수행의 운영 인수는 worker와 Scheduler 배포가 필요하고 GCP 보류에 종속됩니다(대장 `external_condition` '있음', 운영 인수 시점만 해당). 보류를 해제하지 않았습니다.

다음 B단계 후보
1. 기본 아침 점검 최소 계약(7.8)의 RED 시험과 도메인 값. 변경 파일: 새 마이그레이션(번호 미정, 통합 담당 배정), `src/domain/entities/`에 설정 값 객체, `src/infrastructure/persistence/`에 설정 저장소, 신규 PG 시험(하루 1회, 점주 끄기 뒤 재시작해도 off 유지, 권한자 없음이면 run 0, 외부 효과 도구 없음). 하위 계약: native 회차 증인(`agent_manager_native_rounds`)의 source variant 확장은 사람 접수 불변식을 완화하지 않는 방식(기록의 '별도 typed parent source'). 끝나면 확인할 상태: 같은 매장·같은 날 점검이 `agent_manager_native_rounds`(또는 새 증인)에서 1행이고 off 뒤 0행. 겹침: PLAN70 7.8 본체이므로 `manager_native_rounds.py`, `composition/manager_agent.py`, 새 migration 번호가 통합 담당 소유 영역과 겹칩니다.
2. 접수된 반복 책임 시드 fixture와 Playwright 중지 흐름 실행. 변경 파일: `e2e/manager/fixtures/native-work.ts` 또는 새 fixture, `e2e/manager/harness.ts`의 API 환경에 `MANAGER_NATIVE_ROUNDS_ENABLED=1`, `agent-responsibilities.spec.ts`의 `test.fixme` 해제. 시험: 같은 spec. 확인할 상태: 중지 확정 뒤 DB `agent_manager_native_responsibilities.state='stopped'`이고 활성 `responsibility_round` 약속 0. 겹침: F007(활동 화면) fixture와 harness 공유.
3. native 회차의 프로세스 종료 복구 PG 시험. 변경 파일: 신규 `test/integration/test_manager_native_rounds_hard_exit_pg.py`(옛 `test_manager_wakeup_hard_exit_pg.py`의 방식을 가져오되 옛 헬퍼를 import하지 않음). 하위 계약: 회차 claim 재시도(`consume_manager_native_rounds`의 `max_attempts=3`). 확인할 상태: worker를 `ensure_due` 도중 종료한 뒤 다른 프로세스가 같은 회차 증인·자식 Case·run 1개로 수렴. 겹침: F004와 같은 시험 형식(F004 후보 2와 통합 권장), Phase 8 옛 시험 제거와 순서 조정 필요.

사용자 결정이 필요한 질문
- 기본 아침 점검 시각: 계획에는 '아침'만 있고 기존 exe01은 09:30 KST입니다. 같은 시각을 쓸지 정해 주십시오(읽기 검토의 권고도 같음).
- 플래그가 꺼진 상태에서 반복 책임 선언을 접수 단계에서 거절할지(계획 문구) 접수만 하고 활성화는 보류할지 정해 주십시오.

## P71-F004 · 새 자료·응답·예약에 따른 앱 밖 후속 수행

사용자 결과: 점주가 앱을 닫아 둔 동안에도 예약한 확인 시각, 새로 입력된 판매·원가 자료, 직원 회신, 지원사업 마감 점검, 점주 완료 확인이 같은 업무(Case)를 다시 깨워 재조회하게 하고, worker가 중간에 종료되거나 같은 사건이 두 번 와도 run과 효과는 한 번만 생깁니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 지원하는 원천 5종 `SUPPORTED_RECEIPT_SOURCES`(`src/domain/entities/source_event_receipt.py:34-43`): `finance.menu_costs`, `finance.sales`, `schedule.vacancy_replies`, `grant.deadline_alerts`, `manager.completion_confirmations`. 영수증은 원천 행과 같은 커밋에서 `insert_source_receipt`로 남습니다(호출처 `src/infrastructure/api/finance.py:1663,1871`, `src/infrastructure/api/schedules.py:2733`, 완료 확인은 `src/infrastructure/persistence/manager_agent_attestations.py`, 마감은 `manager_agent_deadline_sources.py`). 예약은 `CASE_AGENT_FOLLOWUP` 약속(도구 `schedule_check`, `src/infrastructure/agents/tools/manager_case_followups.py`). | 있음·연결됨 | 5종 밖의 새 원천은 `unsupported_source`로 격리됩니다(`consume_manager_agent_inputs.py:55-60`). 원천 확장은 코드 변경이 필요합니다. |
| compute | 수신 대상 결정 `app.manager_agent_receipt_targets`(SQL 함수)와 질의 날짜 `receipt_query_date`, 불일치 격리 `source_mismatch_in_transaction`(`src/infrastructure/persistence/manager_agent_case_wakeups.py:351-356,424-426`). 예약 시각 검증은 `case.next_check_at != current.due_at`이면 거절(`:134`). | 있음·연결됨 | 옛 자료 재사용 방지: wake의 `source_hash`와 `business_date`를 `agent_manager_wakeups`에 동결하고 같은 키 재생이 다른 원천이면 거절(`:259-267`). |
| prepare | 깨우기 준비: `consume_manager_agent_sources`/`consume_manager_agent_due`(`src/application/use_cases/consume_manager_agent_inputs.py:34,105`)가 claim→`ensure_source`/`ensure_due`→`_allocate`(`manager_agent_case_wakeups.py:220-338`)로 서비스 소유 run 1개와 `agent_manager_wakeups`·`agent_manager_case_run_bindings`를 한 트랜잭션에서 만듭니다. 이미 진행 중 run이 있으면 `waiting`(`:269-277`). 소진된 claim은 사람에게 인계(`:119-128`). 조립은 `build_native_due_pass`/`native_source_pass`(`src/infrastructure/composition/manager_agent.py:266,392`)가 tick의 `wakeup_pass`·`source_event_pass`에 연결. | 있음·연결됨 | `MANAGER_AGENT_ENABLED`가 켜지면 native 경로이고, 꺼지면 같은 파일 분기(`src/infrastructure/composition/runtime.py:1125-1135`)에서 옛 staged 경로로 갑니다. |
| act | 회차 안 행동은 읽기와 앱 안 기록뿐입니다: 비공개 결과 `record_result`, 질문 `ask_owner`, 인계 `handover`, 완료 `complete_case`, 다음 확인 `schedule_check`(`src/domain/services/manager_workload_catalog.py:30-36`). 실행기는 `ManagerAgentOperationalGraphRunner`(`src/infrastructure/agents/manager_operational_runner.py:42-289`): 매 모델·도구 호출 전 run 임대·현재 권한을 확인하고(`:131-139`), 종결 영수증이 있으면 END 체크포인트만 기록(`:159-183`), 새 claim이 이미 커밋된 종결 영수증을 이어받을 때는 실행 권한 없이 반영(`_finish_recovered` `:224-289`). | 있음·연결됨 | 승인이 필요한 외부 효과(직원 연락)는 F019 경로이며 이 기능은 외부 발송을 만들지 않습니다. |
| verify | PG 시험: `test_manager_agent_operational_inputs_pg.py` 6(예약 1 run, 원천 run의 현재 권한, 마감 알림 1 Case, 소진 claim 인계 등), `test_manager_agent_operational_recovery_pg.py` 1(`:39` 종결 커밋 뒤 새 claim이 모델 호출 없이 END), `test_manager_agent_check_recovery_pg.py` 5, `test_manager_agent_followups_pg.py` 9, `test_manager_confirmation_wakeup_pg.py` 7(`:152` 확인 뒤 새 run 1개, `:250` 부정 확인, `:379` 만료 원천), `test_manager_source_claim_commit_wait_pg.py` 1, `test_manager_source_inbox_pg.py` 15, `test_manager_agent_deadline_service_pg.py` 3, `test_manager_agent_repeated_action_graph_pg.py` 1, `test_manager_scheduled_question_graph_pg.py` 1. 단위 `test/unit/application/test_manager_agent_operational_wakeups.py` 4. 브라우저 `e2e/manager/tests/agent-margin-reobserve.spec.ts`(원가 저장→같은 업무 재확인), `agent-work-controls.spec.ts`. | 평가 공백 | 아래 참조. 작업표의 '앱 종료와 worker 재시작 뒤 같은 업무 재개'를 실제 프로세스 종료로 확인하는 native 시험은 찾지 못했습니다. |
| 화면 | 결과·예정: `/manager/work/[caseId]`(`web/components/ManagerCaseDetailSurface.tsx`), 비공개 질문 `ManagerQuestionsPanel`, 지연 표시는 대화 응답의 `processing_delayed`와 worker heartbeat(`test_manager_worker_heartbeat_pg.py` 7). | 있음·연결됨 | 정적 확인. 새 자료로 다시 깨어난 사실(원천 영수증 ID·시각)을 업무 상세에 보여 주는 칸은 확인하지 못했습니다(추정: 없음). |

분류 요약: 있음·연결됨 5(source, compute, prepare, act, 화면), 평가 공백 1(verify). 결함은 확인하지 못했습니다.

결함과 평가 공백
- 평가 공백: 실제 worker 프로세스 강제 종료 시험이 native 경로에는 없습니다. 유일한 프로세스 종료 시험 `test_manager_wakeup_hard_exit_pg.py:86`은 옛 recheck·message tick 시험 헬퍼에 의존합니다(`:19-27`). 이 헬퍼 파일들은 Phase 8(8.4) 제거 대상이라 제거 순서에 따라 이 시험이 깨지거나 사라집니다.
- 평가 공백: 중복 사건 뒤 효과 0. 개별 계약(`test_same_runtime_schedule_and_result_replay_have_no_duplicate_promises_or_receipts`, `test_manager_agent_followups_pg.py:241`; 같은 마감 알림 Case 1개 `test_manager_agent_operational_inputs_pg.py:182`)은 있으나 '같은 영수증을 두 worker가 동시에 처리 + 한 worker 종료'를 한 시나리오로 묶은 시험은 없습니다.
- 평가 공백: 원천 확장. 직원 회신(`schedule.vacancy_replies`)이 native run을 깨우는 PG 시험을 `test/integration/`에서 찾지 못했습니다(Grep: `schedule.vacancy_replies`는 `test_schedule_reply_receipts_pg.py`, `test_schedule_reply_source_events_pg.py`에만 있고 이는 영수증 저장 쪽입니다). 영수증 이후 native `ensure_source`까지의 연결은 F019 후보와 함께 확인해야 합니다.
- 평가 공백: 평가 시나리오 `view-004.normal/edge`는 레지스트리에 없습니다.
- 정리 대상 겹침(결함 아님): `test_manager_source_event_tick_e2e_pg.py`(7), `test_manager_recheck_tick_e2e_pg.py`, `test_manager_reassessment_*`, `test_manager_round_child_*`는 옛 파이프라인이며 F004 기준선이 아닙니다.

외부 조건
- 로컬 PG와 대역 모델로 확인 가능한 범위: 예약·영수증·복구 전체. 앱 종료 뒤 실제 자동 수행의 운영 인수는 worker·Scheduler 배포가 필요하며 GCP 접촉 보류에 종속됩니다(대장 `external_condition`). 새 자료 원천 중 직원 회신·지원사업 공고는 해당 공급자(알림 채널, 공고 수집) 조건을 상속합니다. 보류를 해제하지 않았습니다.

다음 B단계 후보
1. native 소스·예약 run의 프로세스 종료 복구 시험. 변경 파일: 신규 `test/integration/test_manager_agent_hard_exit_pg.py`와 하위 프로세스 worker 모듈(옛 `test_manager_wakeup_hard_exit_pg.py`의 방식, 옛 헬퍼 import 금지). 하위 계약: claim 임대 재획득과 `max_attempts=3`. 시험: `consume_manager_agent_sources`를 영수증 claim 뒤·`_allocate` 전후에서 종료 후 다른 프로세스가 처리, 같은 `agent_manager_wakeups` 1행과 run 1개. 끝나면 확인할 상태: `agent_source_event_receipts.status='done'`, `agent_manager_wakeups` 해당 영수증 1행, `graph_runs` 1개. F003 후보 3(회차 종료 복구)과 같은 하위 프로세스 틀을 공유하므로 한 작업으로 묶는 것을 권합니다. 겹침: 옛 hard-exit 시험 제거(Phase 8)와 순서 조정.
2. `view-004` 평가 시나리오 실행기. 변경 파일: `src/infrastructure/evaluation/`에 admission 시나리오 방식의 새 실행기, 시나리오 등록 지점(F001 후보 2와 같은 디렉터리). 시나리오: 판매 입력 영수증 → 같은 Case 재조회 1회, 중복 영수증 → run 수 불변, 워커 종료 가정은 후보 1의 실제 시험을 인용. 하위 계약: 평가에서 외부 효과는 시험 adapter로 차단(대장 `effect_policy`).
3. 업무 상세에 마지막 깨움 원천(종류·시각)을 보여 주는 읽기 필드. 변경 파일: `src/infrastructure/api/manager.py`의 Case 상세 DTO 또는 `manager_activity.py`, `web/components/ManagerCaseDetailSurface.tsx`. 이 후보는 F007과 파일이 겹치므로 F007 후보와 함께 결정합니다.

사용자 결정이 필요한 질문
- 없음. (원천 5종 밖을 추가할지는 F019/F027 영역 결정이며 이 기능에서는 현재 5종을 기준으로 둡니다.)

## P71-F005 · 근거 있는 결과·사람 확인·완료

사용자 결과: 점주가 업무의 확인 결과를 근거와 함께 읽고, 접수 당시 완료 조건을 직접 확인하거나 거절해 기록하며, 서버가 현재 정본 근거와 그 확인이 모두 맞을 때만 업무를 끝내고, 결과 기록이나 연락 전송을 해결로 오인하지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 결과 근거 읽기: 도구 `manager_*_context`/`manager_margin_*`(`src/infrastructure/agents/tools/manager_reads.py`)와 서버 재독 `ManagerWorkSources.read_from_cursor`(F05 마진, F03 근무, F06 지원사업). 완료 계약은 접수 때 고정: `CompletionContract(required_facts={'result:staffing_assessment'|'result:margin_assessment'|'result:grant_assessment'}, human_attestation_required=bool(완료 조건))`(`src/infrastructure/persistence/autonomous_manager_intents.py:262-265`, `src/infrastructure/persistence/manager_work_evidence.py:42-46`). 사람 확인 저장 `agent_manager_human_attestations`(마이그레이션 `0188_plan70_manager_human_attestations.sql`). | 있음·연결됨 | 완료 사실이 '평가를 마침'이지 '결원이 채워짐·지출 확정'이 아니라는 점이 이름으로 드러납니다(정적 확인). |
| compute | 완료 판정 `PostgresManagerAgentFollowups._completion_change_in_transaction`(`src/infrastructure/persistence/manager_agent_followups.py:481-562`): 서버가 projection의 `coverage=='complete'`와 `missing_inputs` 없음을 다시 읽고(`:514-517`), 사람 확인이 필요한 계약이면 `attestation.confirmed`, 접수자, 같은 `case_version`, 같은 계약 해시, 유효 시각을 모두 맞춰야 하며 하나라도 어긋나면 `PermissionDenied`(`:532-543`). 도메인 `complete_manager_agent_case`(`src/domain/entities/manager_agent_followup.py:140`)가 계약·증거 대조. | 있음·연결됨 | '원천 version 변경 뒤 옛 확인 거절': 확인은 `case_version`에 묶이고(`manager_agent_attestations.py:106-135,226-229`), 확인 뒤 Case가 바뀌면 `_latest` 조회가 맞지 않습니다. 시험 `test_another_contract_snapshot_or_case_version_cannot_borrow_human_confirmation`(`test/integration/test_manager_agent_attestations_pg.py:101`), `test_canonical_stop_changes_case_version_and_invalidates_prior_confirmation`(`:139`). |
| prepare | 결과 기록: 도구 `record_result`(`src/infrastructure/agents/tools/manager_case_followups.py:42`, 저장 `manager_agent_followups.py:382-447`)가 비공개 노트와 비종결 영수증을 남기고 업무는 닫지 않습니다. 결과 읽기: Case 상세 `GET /v1/manager/cases/{id}`의 `operational_result`(`src/infrastructure/api/manager.py:1270-1280`, 저장소 `src/infrastructure/persistence/manager_operational_results.py`). 확인 화면 조회 `GET /v1/manager/cases/{id}/completion-attestation`(`src/infrastructure/api/manager_agent_attestations.py:86`). | 있음·연결됨 | 완료 확인 조회는 접수 snapshot과 접수자 본인만 허용합니다(`manager_agent_attestations.py:60-103`). |
| act | 사람 확인 기록 `POST /v1/manager/cases/{id}/completion-attestation`(`manager_agent_attestations.py:108`): 본문에 `accepted_snapshot_id`, `contract_hash`, `expected_case_version`, `confirmed`(엄격 bool) 필수, 키 재사용은 같은 본문만 허용(`manager_agent_attestations.py:212-225`). 확인이 긍정이면 같은 트랜잭션에서 `manager.completion_confirmations` 원천 영수증을 남겨 새 run을 깨웁니다(`:274-293`, 시험 `test_manager_confirmation_wakeup_pg.py:152`). 서버 완료는 에이전트 도구 `complete_case`(`manager_case_followups.py:46`)뿐. | 있음·연결됨 | 모델 응답이 사람 확인을 대신하지 못합니다: `human_attestation_ref`는 저장소 reader가 돌려준 기록에서만 만들어집니다(`manager_agent_followups.py:519-549`). 시험 `test_actual_native_task_result_cannot_complete_while_required_human_proof_is_missing`(`test_manager_agent_followups_pg.py:454`), `test_source_readiness_cannot_fabricate_a_required_human_confirmation`(`:289`). |
| verify | PG: `test_manager_agent_attestations_pg.py` 8, `test_manager_confirmation_wakeup_pg.py` 7, `test_manager_agent_followups_pg.py` 9(완료 `:406`, 확인 없음 `:454`), `test_manager_operational_results_pg.py` 5, `test_manager_agent_action_choices_pg.py` 9(`:172` 확인 없는 완료는 성공 선택이 아님). API 단위 `test/unit/api/test_manager_agent_attestations_api.py` 5. 웹 `web/components/ManagerCompletionPanel.test.tsx` 4, `ManagerCaseDetailSurface.result.test.tsx` 3, `web/lib/manager-completion.test.ts` 3. Playwright `agent-completion-confirmation.spec.ts`, `agent-operational-result.spec.ts`. | 평가 공백 | 평가 시나리오 `view-005`는 없습니다. 또 아래 '회차 자식 Case' 항목은 시험이 없는 것이 아니라 코드가 막고 있는 자리입니다. |
| 화면 | 업무 상세 `/manager/work/[caseId]`의 `ManagerCaseDetailSurface`와 `ManagerCompletionPanel`(`web/components/ManagerCompletionPanel.tsx`), BFF `web/app/api/manager/cases/[caseId]/...`. 문구는 '확인 기록'과 '업무 완료'를 구분(시험 `ManagerCompletionPanel.test.tsx:57` 거절이 완료를 알리지 않음). | 있음·연결됨 | 정적 확인. |

분류 요약: 있음·연결됨 5(source, compute, prepare, act, 화면), 평가 공백 1(verify). 결함 후보 1(회차 자식 Case는 사람 확인을 받을 수 없음, 정적 추론)을 아래에 적습니다.

결함과 평가 공백
- 결함 후보(정적 추론, 실행 확인 안 함): 반복 회차의 자식 Case는 사람 완료 확인을 받을 수 없습니다. 이유: 확인 조회·기록은 접수 snapshot의 `case_id`가 확인 대상 Case와 같아야 하는데(`manager_agent_attestations.py:60-84`, `read_in_transaction` `:307-316`의 `s.case_id=c.case_id` 조건), 회차 자식 Case는 별도 Case(`manager_native_rounds.py:402`)이고 `source_ref`가 snapshot이 아니라 회차 키입니다. 회차 run의 `accepted_snapshot`은 부모 snapshot을 읽어 오지만(`manager_agent_operational_sources.py:245-246,424-441`), `complete_case`의 확인 조회는 자식 Case ID로 `read_in_transaction`을 부르므로 결과가 None이 됩니다. 따라서 완료 조건이 있는 반복 책임의 회차는 서버 완료로 갈 길이 없고, 그래프 시험의 회차도 `record_result`에서 끝납니다(`test_manager_native_round_graph_pg.py:208-268`). 읽기 검토(`p7-native-round-boundaries.md` '완료 근거')가 요구한 '회차 witness에 묶은 새 확인 schema'는 구현이 보이지 않습니다. 이 결함은 F002(회차 완료 수), F003(회차 종료)에도 영향을 줍니다.
- 평가 공백: 확인 '거절' 기록은 완료 판정 reader가 구분하지 않고(`read_in_transaction`은 긍정만 반환 `:337-343`), 목표 진척 reader도 같은 한계를 가집니다(F002).
- 평가 공백: '전송을 해결로 오인하지 않음'. 직원 연락 전송·승인·회신은 F019 경로이며, F005에서 `complete_case`가 연락 전송 영수증을 완료 근거로 받아들이지 않는다는 것을 직접 보이는 시험은 찾지 못했습니다(완료 사실이 `result:*_assessment` 하나뿐이라 구조적으로 막혀 있음, 정적 확인).
- 평가 공백: 결과 요약 문장이 근거와 일치하는지의 검증은 마진에서만 `ground_margin_explanation`이 있고 호출처가 시험뿐입니다(`finance` 영역 조사 F025 참조). `record_result`의 `summary`는 모델 자유 문장을 마스킹만 해서 저장합니다(`manager_agent_followups.py:388`).

외부 조건
- 없음(공통만). 사람의 실제 판정은 앱에서 점주가 직접 하는 별도 증거이며 모델 응답으로 대체하지 않습니다.

다음 B단계 후보
1. 회차 자식 Case의 사람 확인 경로(결함 후보 확정과 수정). 먼저 RED 시험: 완료 조건이 있는 반복 책임을 접수→회차 1개 열기→`complete_case` 호출이 거절됨을 PG로 확인. 변경 파일: 신규 마이그레이션(회차 witness를 가리키는 확인 컬럼 또는 별도 표, 번호는 통합 담당 배정), `src/infrastructure/persistence/manager_agent_attestations.py`, `manager_agent_followups.py`의 `_completion_change_in_transaction`, `src/infrastructure/api/manager_agent_attestations.py`(요청 본문에 round_id), `web/lib/manager-completion.ts`. 하위 계약: 확인은 부모 계약 해시·회차 ID·자식 Case 버전에 결속, v1 해시 보존. 끝나면 확인할 상태: 회차 자식 Case가 점주 확인 뒤 `resolved`가 되고 이전 회차 확인은 거절. 겹침: F002 후보 1의 '회차 완료'에 선행, F003, F007(활동 화면)과 파일이 겹치며 PLAN70 Phase 7 마감 후보에 가깝습니다.
2. `view-005` 평가 시나리오 실행기. 변경 파일: `src/infrastructure/evaluation/`(F001 후보 2와 같은 디렉터리). 시나리오: 정상은 근거와 긍정 확인이 맞을 때 `lifecycle=resolved`, 실패는 확인 뒤 Case 버전이 바뀌면 옛 확인 거절. 기존 PG 시험의 호출 순서를 시나리오 oracle로 재사용. 하위 계약: 현재 P6 결과·사람 완료 계약.
3. 거절 기록 구분 reader 추가. 변경 파일: `src/infrastructure/persistence/manager_agent_attestations.py`(최신 기록 반환 메서드), `src/domain/interfaces/ports/manager_agent_followup.py`, F002 목표 진척 어댑터. 시험: 거절 뒤 긍정 재기록, 긍정 뒤 거절. 겹침: F002 후보와 같은 어댑터 파일.

사용자 결정이 필요한 질문
- 반복 책임의 회차마다 점주 확인을 받을지, 접수 때 한 번 받은 확인을 책임 전체의 기간 동안 유효로 볼지 정해 주십시오. 읽기 검토는 '회차마다'를 제안했고 이전 회차 확인 재사용을 거절하는 방향입니다. 이에 따라 확인 알림의 빈도가 달라집니다.

## P71-F006 · 승인·수정·중지·인계·충돌 질문

사용자 결과: 점주가 에이전트가 만든 초안·준비본을 정확한 버전으로 승인하거나 거절하고, 내용을 고치려면 다시 검토를 받으며, 업무를 중지하거나 직접 인수하면 아직 실행되지 않은 승인·run·발송 대기가 모두 멈추고, 에이전트가 판단하기 어려운 지시 충돌은 질문으로 돌아옵니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 승인 대기 목록 `GET /v1/approvals`(`src/infrastructure/api/main.py:620`)가 `PostgresProductApprovalService.list_pending`(`src/infrastructure/api/product_approvals.py:271`)로 제품 제안(`pending_writes`)과 런타임 승인(`approval_requests`)을 합쳐 보여 줍니다. 승인 요청은 immutable 준비본의 `preview_hash`를 갖습니다(`_preview` `:54`). 직원 연락 승인은 F019 경로입니다. | 있음·연결됨 | 정적 확인. |
| compute | 결정 `POST /v1/approvals/{id}/decision`(`main.py:641`) → `decide`(`product_approvals.py:375-392`): 역할(owner·hq_admin·store_manager), `expected_preview_hash`, 대상 매장 범위를 확인하고 해시는 상수 시간 비교(`hmac.compare_digest` `:513`). 런타임 승인은 `PostgresApprovalProcessor.approve/reject`에 `approval_guard`를 넘겨 매장 범위, 필요 역할, 일정 승인의 입력 변경 여부를 같은 트랜잭션에서 다시 확인합니다(`:420-478`). | 있음·연결됨 | 승인 뒤 내용이 바뀌면 `ApprovalStateConflict`로 새 검토를 요구합니다(`:441-443,453-455`). |
| prepare | 중지·인계 준비: `PostgresManagerCaseControlCoordinator.control`(`src/infrastructure/runtime/manager_case_control.py:59-170`)이 Case를 잠근 뒤 연결된 승인·run·outbox를 모두 찾아 취소 가능 여부를 계산하고(`cancellation_confirmed` `:115-121`), 그 다음 Case 전이를 같은 트랜잭션에서 적용합니다(`:163-170`). 승인 취소 `_cancel_pending_approvals`(`:172-205`), run 중지 `_stop_runs`(`:207`), 발송 취소 `_cancel_outbox`(`:346`). 에이전트 측 질문·인계 도구는 `ask_owner`·`handover`(`src/infrastructure/agents/tools/manager_case_followups.py:50,62`), 저장 `_hold_in_transaction`(`src/infrastructure/persistence/manager_agent_followups.py:629-719`)이 같은 취소 헬퍼를 재사용. | 있음·연결됨 | 승인 후·발송 전 중지, 승인과 중지 경합, 크래시 후 중지 소비는 아래 시험이 다룹니다. |
| act | 사용자 중지·인계 `POST /v1/manager/cases/{id}/stop`, `/takeover`(`src/infrastructure/api/manager.py:2429,2438`), 재개 `/resume-monitoring`(`:2417`), 계획 수정 `/revise-plan`(`:2405`), 수동 결과 `/manual-result`(`:2393`). 초안 수정은 '거절 뒤 다시 맡기기'(`ManagerConversationSurface`의 edit→dismiss `web/components/ManagerConversationSurface.dismiss.test.tsx:162`)이고 정식 정정 API `POST /v1/manager/intents/{id}/corrections`는 호출처가 시험뿐입니다. | 있음·연결됨 (수정 API는 미배선) | `/corrections`, `/family/adoptions`, `reassign-requests`는 PLAN70 폐기 목록(`docs/release/plan70/dead-code-inventory-20261007.md` 등급 4, TEST_ONLY)에 올라 있고 Phase 8 처리 대상입니다. |
| verify | PG: `test_manager_case_approval_outbox_pg.py` 6(`:175` 연결 중지가 승인·run·outbox에 전파, `:219` 사건 실패 시 전부 롤백, `:271`·`:305`·`:366` 중지 소비), `test_product_approval_bridge.py` 18(제안·런타임 승인, 해시, 매장·테넌트 격리), `test_manager_contact_product_approval_pg.py` 11(`:97` 새 사실이 있으면 승인 거절, `:238` 중지 선행 시 승인 차단, `:250` 승인 커밋이 먼저면 중지가 뒤따름), `test_manager_contact_direct_approval_fence_pg.py` 11, `test_manager_contact_aggregate_dispatch_fence_pg.py` 8, `test_manager_instruction_conflicts_pg.py` 19(옛 PLAN68 배정 충돌), 단위 `test/unit/runtime/test_manager_case_control_agent_runs.py` 2. 웹 `ApprovalQueue*.test.tsx`(일괄·개별·유예·만료), Playwright `agent-work-controls.spec.ts`(중지·직접 인수, 다른 탭의 버전 충돌 시 최신 버전 재조회. 지시 충돌 시험은 아님). | 있음·연결됨 (충돌 질문은 결함 후보) | 아래 참조. |
| 화면 | 승인함 `web/components/ApprovalQueue.tsx`(`web/app/notifications/approvals/page.tsx`, `BriefingBoard.tsx`, `AlertDialogSection.tsx`에서 사용), 업무 상세의 중지·인계 버튼 `ManagerCaseDetailSurface.tsx`, 질문 `ManagerQuestionsPanel`. | 있음·연결됨 | 정적 확인. |

분류 요약: 있음·연결됨 5(source, compute, prepare, act, 화면), 평가 공백 1(verify). 부분 결함 후보 1(충돌 질문 표시가 저장에 반영되지 않음), 부분 미배선 1(초안 정정 API `/corrections`는 화면 호출처 없음).

결함과 평가 공백
- 결함 후보(정적 확인): 충돌 질문 표시가 효과가 없습니다. `ask_owner`의 `conflicting_instructions` 값은 인자 해시와 도구 스키마(`policy_hook.py:244`, `manager_operational_runner.py:330-336`)에만 쓰이고, `_hold_in_transaction`은 값에 관계없이 같은 `question` 보류를 기록합니다(`manager_agent_followups.py:572-580,629-719`). 도구 설명은 '지시가 충돌하면 판단 대기를 기록합니다'(`manager_case_followups.py:87-88`)라고 하나 충돌 질문과 일반 질문을 구분하는 저장 필드가 없습니다. `handover`에는 `instruction_conflict` 사유 코드가 있어(`:585-592`) 이쪽은 구분됩니다.
- 평가 공백: 두 사람의 서로 다른 지시가 실제로 들어왔을 때 어디서 감지되는가. 감지 로직 `assess_instruction_conflicts`(`src/domain/services/manager_instruction_conflicts.py:252`)는 Case 담당자 변경 요청에만 연결되어 있고(`manager.py:1489-1520`), 그 route는 폐기 후보 TEST_ONLY입니다. 즉 native 에이전트 경로에는 지시 충돌을 코드가 감지하는 곳이 없고 모델이 `conflicting_instructions`를 세워야 합니다.
- 평가 공백: '승인 후 내용 변경'은 직원 연락(F019)과 일정 승인에는 시험이 있으나, 일반 에이전트 초안(F03/F05/F06 업무) 접수에는 승인 단계 자체가 없고(`confirm` 한 번이 접수), 접수 뒤 선언 내용 변경은 새 초안이어야 합니다. 이 구분을 사용자에게 보이는 시험은 확인하지 못했습니다.
- 평가 공백: 평가 시나리오 `view-006`은 없습니다. 작업표는 '평가에서는 시험 adapter로 외부 효과를 차단'을 요구합니다.
- 평가 공백: 중지 후 '아직 실행되지 않은 효과' 0을 한 시나리오로 묶은 실제 프로세스 시험은 없고(위 개별 시험의 조합), 승인 직후 worker 종료는 F003/F004 후보의 프로세스 종료 시험과 같은 틀이 필요합니다.

외부 조건
- 없음(공통만). 평가에서는 시험 adapter로 외부 효과를 막습니다. 실제 발송 채널 조건은 F019에 둡니다.

다음 B단계 후보
1. 충돌 질문 구분 필드. 먼저 RED 시험: `ask_owner(conflicting_instructions=True)`와 False의 저장 결과가 달라야 한다는 PG 시험. 변경 파일: `src/infrastructure/persistence/manager_agent_followups.py`(`_hold_in_transaction`에 구분 전달), `src/infrastructure/persistence/manager_agent_case_notes.py`(노트 kind는 `result`·`question` 두 값으로 제한되어 있어 `:39`, 새 구분은 사유 코드 또는 kind 확장이며 확장하면 DB 제약 변경이 필요), `src/infrastructure/api/manager_agent_questions.py`의 DTO `kind`, 필요하면 새 마이그레이션(노트 종류 제약 확인 필요). 하위 계약: 기존 `question` 노트 종류와 호환. 끝나면 확인할 상태: 충돌 질문이 질문 목록에서 구분 표시되고 일반 질문은 그대로. 겹침: F004·F005와 `manager_agent_followups.py` 공유(3개 기능이 같은 파일을 만짐), `manager_agent_questions.py`는 F007 활동 화면과 인접.
2. `view-006` 평가 시나리오 실행기(승인 버전·중지 경합). 변경 파일: `src/infrastructure/evaluation/`(F001 후보 2와 같은 디렉터리). 기존 PG 시험 `test_manager_contact_product_approval_pg.py:238,250`의 순서를 oracle로 재사용하고 외부 효과는 adapter로 차단. 하위 계약: 현재 권한·immutable 준비본·정확한 승인·기존 outbox 대사.
3. 폐기 후보 route와의 관계 정리(코드 변경 없음, 결정 후 작업). `/corrections`, `/family/adoptions`, `reassign-requests`를 사용자 기능 '수정·충돌'의 일부로 되살릴지 Phase 8에서 지울지를 확정해야 이 기능의 '수정' 칸이 확정됩니다. Phase 8(8.4)과 직접 겹칩니다.

사용자 결정이 필요한 질문
- '수정'을 어떤 방식으로 제공할지: 현재처럼 거절 뒤 새로 말하기만 둘지, 초안 정정 API(`/corrections`)를 사용자 기능으로 되살릴지 정해 주십시오(등급 4 폐기 목록은 사용자 재확인을 요구합니다).
- 지시 충돌 기준: 서로 다른 점주·점장의 지시가 충돌할 때 에이전트가 코드로 감지해 질문하게 할지, 모델 판단에 맡길지 정해 주십시오.

## P71-F007 · 활동 이력과 업무·승인·예정 확인 통합 화면

사용자 결과: 점주가 한 화면에서 현재 매장의 업무 기록, 종료된 실행, 승인 대기, 예정된 다음 확인, 점주 확인 대기를 최신순으로 넘겨 보고, 페이지를 넘겨도 같은 업무의 현재 상태가 일관되게 보이며, 권한이 철회되면 이전에 본 내용이 사라지고 비공개 본문은 보이지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 읽기 원천 6종: Case 이벤트·감사 로그(`audit`), 종료된 실행(`run_finished`), 진행 중 Case(`case_active`), 예약된 확인(`followup_scheduled`), 점주 질문(`owner_question`), 승인 대기(`approval_pending`)(`src/infrastructure/persistence/manager_activity.py:31-82`, 감사 허용 action 8종 `:83-92`). 승인 대기는 기존 승인함 reader(`PostgresProductApprovalService.list_pending`)를 주입받아 합칩니다(`:119,162-182`, 조립 `src/infrastructure/composition/parts.py:775-792`). | 있음·연결됨 | 서비스는 `MANAGER_CURSOR_SECRET`이 있고 승인 reader가 있어야 만들어지며(`parts.py:781-786`) 없으면 API가 503 `activity_not_configured`입니다(`manager_activity.py:64-65`). |
| compute | 순서·페이지: 서버 서명 keyset 커서가 `as_of` 스냅샷과 위치를 담습니다(`src/domain/services/manager_activity_cursor.py`, 사용 `src/application/use_cases/manager_activity.py:34-72`). 서비스는 응답이 한 매장·스냅샷 이내·중복 없음·내림차순인지 다시 검사하고 어긋나면 `PermissionDenied`(`:47-65`). 라벨은 닫힌 어휘(`src/domain/entities/manager_activity.py:15-44,91-102`)이고 DTO에는 본문이 없습니다. | 있음·연결됨 | 정적 확인. 사용자 입력이 라벨·권한을 정하지 못합니다. |
| prepare | API `GET /v1/manager/activity?store_id&cursor&limit`(`src/infrastructure/api/manager_activity.py:50`): 운영 역할(owner·hq_admin·store_manager)만, 허용 쿼리 3개만(`:66-67`), `Cache-Control: private, no-store`. 웹 BFF `web/app/api/manager/activity/route.ts`가 `activityListQuery`로 쿼리를 다시 검증(`web/lib/manager-activity.ts:44-52`). | 있음·연결됨 | |
| act | 읽기 전용입니다(쓰기 경로 없음). | 해당 없음 | |
| verify | PG `test/integration/test_manager_activity_pg.py` 8(`:116` 혼합 피드·비공개 미포함, `:131` keyset 중복 없음, `:155` 매장·역할·철회 거절, `:171` 특권 연결 거절, `:179` 취소된 약속은 예정이 아님, `:203`·`:218`·`:236` 질문의 비공개·만료·재개 뒤 소멸), 단위 `test/unit/{api,application,infrastructure}/test_manager_activity*.py`, 웹 `ManagerActivitySurface.test.tsx` 4, `manager-activity.test.ts` 4, `activity-routes.test.ts` 2, Playwright `e2e/manager/tests/agent-activity.spec.ts` 1(최신순, 비공개 미노출, 320px). | 평가 공백 | 아래 참조. 평가 시나리오 `view-007`은 없습니다. |
| 화면 | `/manager/activity`(`web/app/manager/activity/page.tsx`)가 `ManagerActivitySurface`(`web/components/ManagerActivitySurface.tsx`)를 그립니다. 첫 페이지는 새로 읽고, '이전 활동 더 보기'는 커서와 같은 `as_of`일 때만 병합합니다(`:28-30`). 맡긴 일(`/manager/work`)·대화(`/manager`)와는 서로 링크로 이동합니다. | 있음·연결됨 (링크 결함 1) | 아래 결함. |

분류 요약: 있음·연결됨 4(source, compute, prepare, 화면), 해당 없음 1(act), 평가 공백 1(verify). 화면 칸에 결함 1(승인 항목 링크 `/inbox`), 기능 공백 1(반복 책임·직원 연락이 활동에 없음, 신규).

결함과 평가 공백
- 결함(정적 확인, 실행하지 않음): 승인 대기 항목의 '승인 내용 확인' 링크가 `/inbox`입니다(`web/lib/manager-activity.ts:82`). 웹에는 `/inbox` 라우트가 없고 동적 라우트 `app/[surface]/page.tsx`는 `surfaces`의 8개 키만 그리며 나머지는 `notFound()`입니다(`:48-50`, 8개 키는 AGENTS.md와 같음). `next.config.ts`에 이전 경로 재지정도 없습니다(Grep 0건). 승인함 화면은 `/notifications/approvals`입니다(`web/app/notifications/approvals/page.tsx`). 이 링크를 확인하는 시험이 없습니다(`manager-activity.test.ts`, `ManagerActivitySurface.test.tsx`에 승인 항목 href 단언 없음). 작업표 인수 '대화·상세·활동 화면이 같은 업무 상태를 표시'와 달리 승인 항목에서 막다른 길이 됩니다.
- 누락(기능 공백, 정적 확인): 반복 책임과 직원 연락은 활동에 나타나지 않습니다. `followup_scheduled`는 `subject_kind='manager_case'`이고 Case가 `monitoring`일 때만 보여 주므로(`manager_activity.py:61-66`) 반복 책임의 다음 회차 약속(`subject_kind='responsibility'`, `RESPONSIBILITY_ROUND`)은 빠지고, 감사 허용 action 목록(`:83-92`)에는 책임 인수·중지(`manager.responsibility.adopt` 등, 대상이 responsibility ID라 Case join에도 안 걸림 `manager_native_responsibilities.py:241-250`)와 직원 연락 준비·발송·보류가 없습니다. 반복 책임 화면(`/manager/responsibilities`)은 별도로 다음 회차 시각을 보여 주지만(`manager_responsibilities.py` DTO `next_round_at`), 통합 활동에서는 보이지 않습니다.
- 평가 공백(추정 결함 가능): 페이지를 넘기는 동안 상태가 바뀌는 항목. `case_active`는 Case의 현재 `updated_at`으로 위치를 정하고(`manager_activity.py:56-59`) 스냅샷 조건은 `occurred_at<=as_of`입니다(`:154`). 첫 페이지를 읽은 뒤 아직 읽지 않은 Case가 갱신되어 `updated_at`이 `as_of`를 넘으면 그 Case는 같은 스냅샷의 다음 페이지에서 사라집니다(누락). 현재 keyset 시험(`test_manager_activity_pg.py:131`)은 페이지 사이에 상태를 바꾸지 않습니다.
- 평가 공백: '권한 철회에서 비공개 본문 노출 방지'는 철회 뒤 같은 커서 요청 거절과 웹의 목록 비움(`ManagerActivitySurface.test.tsx:49`)으로 나뉘어 있고, 철회 직후 이미 열린 화면에서 다음 페이지 요청이 실제 DB 상태로 거절되는 한 흐름 시험은 확인하지 못했습니다.
- 평가 공백: 회차가 열리는 중에 만들어진 자식 Case 다수가 `case_active`에 각각 나타납니다(`manager_cases` 전부). 회차가 많은 책임에서 활동이 자식 Case로 가득 찰 수 있고 이를 묶어 보여 주는 규칙이 없습니다(추정, 시험 없음).

외부 조건
- 없음(공통만).

다음 B단계 후보
1. 승인 항목 링크 수정과 시험. 변경 파일: `web/lib/manager-activity.ts`(`href` 한 곳), `web/lib/manager-activity.test.ts`와 `web/components/ManagerActivitySurface.test.tsx`(승인 항목 href 단언 추가). 하위 계약: 승인함은 `/notifications/approvals`(실제 라우트 존재 확인 필요). 먼저 RED 시험으로 현재 링크가 존재하지 않는 라우트임을 보이고 수정. 끝나면 확인할 상태: 승인 항목을 누르면 승인함 화면이 열립니다(브라우저 확인). 가장 작고 독립적이라 첫 후보로 적합합니다. 겹침: F006(승인함 화면)과 라우트 이름을 공유할 뿐 파일 겹침은 없습니다.
2. 반복 책임 항목 추가. 변경 파일: `src/domain/entities/manager_activity.py`(`ActivityKind.RESPONSIBILITY_ROUND_SCHEDULED`와 라벨·허용 상태), `src/infrastructure/persistence/manager_activity.py`(SQL 한 갈래: `agent_wakeup_commitments`의 `subject_kind='responsibility'` active와 `agent_manager_native_responsibilities` 조인), `src/infrastructure/api/manager_activity.py`(DTO enum), `web/lib/manager-activity.ts`(닫힌 어휘 `LABELS`·prefix 검사), `web/lib/api/generated.ts` 재생성, 시험 4개 계층. 하위 계약: F003 회차 약속·부모 읽기 계약(`native_responsibilities`)을 읽기만. 끝나면 확인할 상태: 접수한 반복 책임의 다음 회차가 '예정 확인'으로 활동에 보이고 중지하면 사라집니다. 겹침: F003(반복 책임 화면), F002(`generated.ts`)와 같은 생성 파일.
3. 페이지 사이 상태 변경 시험(RED 우선). 변경 파일: `test/integration/test_manager_activity_pg.py`. 시나리오: 페이지 1 읽기 → 대상 Case 갱신 → 페이지 2 읽기에서 그 Case가 사라지는지 확인. 결과에 따라 `case_active`의 위치 기준을 `updated_at`에서 이벤트 시각으로 바꿀지 결정. 확인할 상태: 같은 스냅샷에서 누락도 중복도 없음.

사용자 결정이 필요한 질문
- 활동 화면에 반복 책임·직원 연락 이력을 넣을지(F003/F019와 연결) 정해 주십시오. 현재 활동은 Case 중심입니다.
- 활동 화면의 승인 항목은 같은 화면에서 처리할지 승인함 화면으로 이동시킬지 정해 주십시오(현재 의도는 이동).

## P71-F019 · 결원 조율과 승인된 직원 연락

사용자 결과: 점주가 접수한 결원 업무에서 에이전트가 연락 대상과 문구를 준비하면 점주가 정확한 내용을 승인하고, 승인 뒤에도 한국 시간 22:00~08:00에는 보내지 않다가 08:00 이후 한 번만 앱으로 전달되며, 직원의 실제 회신과 실제 근무 배정 변경이 전달·승인과 따로 확인됩니다.

작업표 '전체 완료 전 연결'의 P70 7.4(준비 도구)·7.5(결속 키)·7.7(야간 보류와 발송)은 이 트리에 들어 있습니다. 내용은 정적 확인이며 시험은 실행하지 않았습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 결원·후보·응답: `schedule_vacancies`, `schedule_vacancy_artifacts`, 후보 순위 `PostgresScheduleService._rank_candidates`(`src/infrastructure/api/schedules.py`), 결원 조회 `GET /v1/vacancies`, `/{id}`, `/{id}/coordination`, `/{id}/me`(`:4709-4760`). 직원 응답 `POST /v1/vacancies/{id}/responses/me`(`submit_vacancy_response` `:2748`, 가능·일부 가능·불가·질문 4종, 멱등키), 철회 `/withdrawals/me`(`:2886`), 이의 `/objections/me`(`:2994`). 응답 저장과 같은 트랜잭션에서 원천 영수증 `schedule.vacancy_replies` 기록(`_record_staff_reply_source` `:2728-2746`). | 있음·연결됨 | 직원 응답은 연락을 받은 직원인지가 아니라 '관련 후보'인지로 허용됩니다(`:2767-2769`). 연락과 회신을 잇는 필드는 응답 쪽에 없습니다. |
| compute | 에이전트 연락 준비 `PostgresManagerStaffContacts.prepare/_insert`(`src/infrastructure/persistence/manager_staff_contact.py:134-325`): F03·`peo01` 접수 Case, 검토 날짜 필요, 연락 기간은 결원 시작 전까지(`:236-237`), 접수된 주간 안(`_require_period` `:344-351`), 수신자는 현재 재직 직원이고 순위상 적격이며 이미 응답한 직원은 제외(`_require_recipients` `:353-394`), 채널은 앱 하나(`ContactChannel.APP` `:244`), 1회·후속 0. 야간 보류 순수 규칙 `src/domain/services/staff_contact_quiet_hours.py`(22:00 이상 08:00 미만, 해제 시각 계산, 검토 기간이 해제 전에 끝나면 만료)와 DB 함수 `app.staff_contact_quiet`/`release_at`(마이그레이션 `0196`). | 있음·연결됨 | 문구·대상·기간·Case 버전·실행이 바뀌면 `request_hash`/`prepared_hash` 불일치로 새 준비본이 필요합니다(`:168-172`). |
| prepare | 도구 `manager_prepare_staff_contact`(`src/infrastructure/agents/tools/manager_staff_contact.py:28-78`)가 run당 1회, 발송하지 않고 `pending_approval` 승인 요청을 만듭니다(`_stage` `:396-435`, 승인 행은 기존 `approval_requests`와 같은 스테이저). 준비본은 append-only 표 `manager_staff_contact_preparations`(`0196`)에 `prepared_hash`·집계 단계·`execute_before`와 함께 저장. 조립은 `build_manager_staff_contacts`(`src/infrastructure/composition/parts.py:1713`)와 `_drive_manager_agent`의 `staff_contacts` 도구 추가(`src/infrastructure/composition/manager_agent.py:568-577`). | 있음·연결됨 | 구 PLAN68 경로 `POST /v1/vacancies/{id}/contact-preparations`(`schedules.py:3277`, 표 `manager_vacancy_contact_preparations`)도 같은 파일에 남아 있습니다. 네이티브 조립은 `require_decisions=False`로 이 소유자를 만들며(`manager_agent.py:169-174`), Decision 저장소가 없으면 구 경로는 거절됩니다(`parts.py:1681-1684` 주석). Decision 저장소가 조립되는 환경에서 구 경로가 열려 있는지는 확인하지 못했습니다. |
| act | 승인: `POST /v1/approvals/{id}/decision`(F006)이 `manager_contact_review_guard`/`manager_contact_owner`로 연락 미리보기의 최신성·수신자·권한을 다시 확인하고(`product_approvals.py:429-443`), 승인 뒤 `record_grant_in_transaction`이 승인 증거를 남깁니다(`manager_staff_contact.py:610-630`). 발송: 집계 saga worker가 `PostgresStaffContactAppPublisher`(`src/infrastructure/outbox/staff_contact_app.py`)로 앱 알림 행 `notification_deliveries`와 수신자별 영수증 `manager_staff_contact_receipts`(`0197`)를 씁니다. 보류 중이면 `AggregateRetryableDispatchError`로 되돌려 시도를 쓰지 않고(`staff_contact_app.py:34-60`, `0198`의 `manager_staff_contact_deferrals`), DB 트리거가 야간 앱 알림 삽입을 거절합니다(`0197:6-19`). 조립: `build_aggregate_saga_worker`(`parts.py:2504-2590`)가 tick에 연결(`src/infrastructure/composition/runtime.py:3011-3013`). | 있음·연결됨 | 발송 결과는 'APP 내용 존재'(`app_available`)이며 직원이 읽었다는 증거나 회신이 아닙니다(`0197` 머리 주석). 외부 채널 호출은 없습니다. |
| verify | PG: `test_manager_staff_contact_native_pg.py` 14(`:401` 야간 승인 뒤 08:00에 1회 발송, `:439` 보류 중 claim 뒤 시작해도 시도 미소모, `:469` DB가 야간 앱 내용 거절, `:490` 야간에 끝나는 기간은 만료, `:510` 승인 뒤 Case 변경 시 발송 차단, `:523` 중지·인수가 미발송 연락 취소), `test_manager_contact_product_approval_pg.py` 11, `test_manager_contact_direct_approval_fence_pg.py` 11, `test_manager_contact_aggregate_dispatch_fence_pg.py` 8, `test_manager_contact_app_delivery_pg.py` 15(앱 내용 본인만 읽음, 중지, 발송 후 확인), `test_manager_contact_preparation_pg.py` 11 등, 도메인 `test/unit/domain/test_staff_contact_quiet_hours.py`·`test_staff_contact_binding.py`. 웹 `manager-contact-review*.test.*`, `ApprovalQueue.contact.test.tsx`. 직원 회신: `test_schedule_vacancy_response_authority_pg.py`, `test_schedule_vacancy_partial_response_pg.py`, `test_schedule_reply_receipts_pg.py`, `test_schedule_reply_source_events_pg.py`. | 평가 공백 | Playwright로 연락 승인을 확인하는 spec은 없습니다(`e2e`·`scripts` Grep 0건). 평가 시나리오 `view-019`는 없습니다. |
| 화면 | 점주: 결원 조율 `/ops/schedule/vacancies/[vacancyId]`(`web/components/VacancyCoordination.tsx`, 응답 기록은 확정 근무표가 아니라는 안내 `:39`), 공정성 검토 `VacancyFairnessReview.tsx`, 승인함의 연락 미리보기 `ApprovalQueue.tsx`+`web/lib/manager-contact-review.ts`. 직원: `/work/vacancies/[vacancyId]`(`web/lib/staff-vacancy.ts`). | 있음·연결됨 | 정적 확인. 연락이 야간에 보류되어 있다는 상태를 점주에게 보여 주는 칸은 확인하지 못했습니다(추정: 없음). |

분류 요약: 있음·연결됨 5(source, compute, prepare, act, 화면), 평가 공백 1(verify). 결함 1(네이티브 연락 회신이 매니저를 깨우지 않음, 정적 확인), 결함 후보 1(회신과 연락이 결속되지 않음).

결함과 평가 공백
- 결함(정적 확인, 실행하지 않음): 네이티브 연락에 대한 직원 회신은 매니저를 다시 깨우지 않습니다. 영수증 수신 대상 SQL 함수는 `schedule.vacancy_replies`를 구 PLAN68 표 `manager_vacancy_contact_preparations`에 조인합니다(`src/infrastructure/persistence/migrations/0187_plan70_operational_manager_wakeups.sql:130-143`). 네이티브 준비는 새 표 `manager_staff_contact_preparations`(`0196`)에만 쓰이고 구 표에는 쓰지 않습니다(Grep: 구 표 INSERT는 `manager_contact_preparations.py:292` 하나). 이 함수를 0191 이후 바꾼 마이그레이션도 없습니다(`manager_staff_contact_preparations`를 참조하는 파일은 0196·0197뿐). 따라서 네이티브 연락의 수신자가 응답해도 영수증은 대상 Case가 없어 `no_run`으로 끝납니다(`consume_manager_agent_inputs.py:82-84`). 작업표 정상 인수 '승인된 연락 뒤 실제 수락으로 배정 갱신'의 중간 고리가 끊겨 있을 가능성이 큽니다. 이를 보이는 PG 시험이 없다는 점(아래)도 이 판단을 뒷받침합니다.
- 결함 후보(확인 필요): 회신이 연락과 묶이지 않습니다. 응답 API는 연락을 받았는지와 무관하게 '관련 후보'면 허용하고(`schedules.py:2767-2769`), 연락 영수증과 응답의 연결 필드가 없습니다. 작업표 위험 '발송을 회신으로 오인'은 방향상 안전하지만(영수증 `app_available`은 회신이 아님), '회신 재생 구별'은 응답 멱등키(`_artifact_for_key`)로만 보장됩니다.
- 평가 공백: 직원 회신 → 매니저 새 run 전 과정을 PG로 확인하는 시험 없음. `test_manager_staff_contact_native_pg.py`에는 회신 시험이 없고, 영수증→run 시험들(`test_manager_agent_operational_inputs_pg.py` 등)에는 결원 응답 원천이 없습니다(Grep: `vacancy_replies`/`candidate_response`).
- 평가 공백: 실제 배정. 응답은 확정 근무표가 아니라고 화면이 명시하고(`VacancyCoordination.tsx:39`) 선택 제안 `propose_vacancy_selection`(`schedules.py:3194`)은 `state:'approval_required'` 기록만 남깁니다. 배정이 바뀌는 지점은 F018의 근무표 초안·승인 경로이며, 연락 회신에서 그 초안으로 이어지는 연결을 이 조사에서 찾지 못했습니다(추정: 사람이 새 초안을 만들어야 함).
- 평가 공백: 점주 화면의 보류 표시. 22~08시 보류 사실이 승인함·결원 화면에 나오는지 확인하지 못했습니다(도구 응답 `hold_rule` 문구는 모델에만 보입니다 `manager_staff_contact.py:65`).
- 평가 공백: 22~08시 경계의 서울 시간대 검증은 도메인 시험이 있으나 DST 없는 KST 고정이라 단순합니다. 경계값 시험이 DB 함수와 도메인 함수 양쪽에 있다고 `staff_contact_quiet_hours.py` 머리 주석이 말하며 두 곳이 한 시험에서 함께 고정되는지는 확인하지 못했습니다.
- 정리 대상 겹침(결함 아님): 구 연락 경로(`manager_contact_preparations.py`의 Decision 경로, `schedules.py:3277` API, `manager_vacancy_contact_preparations`, 시험 `test_manager_contact_preparation*`)는 PLAN68 파이프라인에 속하며 Phase 8(8.4) 제거 대상과 겹칩니다. 같은 클래스 `PostgresManagerContactPreparations`에 네이티브 `.native`가 붙어 있어(`parts.py:1707`) 제거 때 네이티브 승인·발송 검증 위임(`manager_contact_owner`)이 함께 깨지지 않게 순서를 정해야 합니다.

외부 조건
- 로컬에서 확인 가능한 범위: 앱 안 전달(`notification_deliveries`), 직원 시험 계정의 앱 응답, 야간 보류, 단일 발송, 승인·중지 경합. 외부 채널은 코드에 없습니다(`staff_contact_app.py` 머리 주석: Kakao나 외부 채널 없음). 대장은 '직원 연락의 외부 발송 채널, 카카오 보류, 대체 채널 없음'을 외부 조건으로 적었으며, 이 트리 기준으로는 앱 전달만 있으므로 실제 직원이 앱을 열어 응답하는 인수(실사용 확인)와 앱 밖 알림(push/Kakao)이 필요한 시점이 외부·사람 조건입니다. 카카오 보류를 해제하지 않았습니다.

다음 B단계 후보
1. 네이티브 연락 회신 → 매니저 깨우기 연결(결함 수정). 먼저 RED: `test/integration/test_manager_staff_contact_native_pg.py` 또는 신규 `test_manager_staff_contact_reply_wakeup_pg.py`에서 네이티브 연락 발송 후 수신 직원이 응답하면 `ensure_source`가 같은 Case에 run 1개를 만드는지 확인(현재 `no_run` 기대). 변경 파일: 새 마이그레이션(번호 통합 담당 배정)으로 `app.manager_agent_receipt_matches_case`/`manager_agent_receipt_targets`의 `schedule.vacancy_replies` 분기에 `manager_staff_contact_preparations` 조인 추가(0187 본문을 새 마이그레이션에서 `CREATE OR REPLACE`로 대체, 기존 마이그레이션은 수정하지 않음). 하위 계약: 018 대상/기간, 006 정확한 승인, 수신자가 준비본의 `recipient_ids`에 있는 직원일 것. 끝나면 확인할 상태: 영수증 1건 → `agent_manager_wakeups` 1행·run 1개, 재생 시 불변, 수신자 아닌 직원의 응답은 run 0. 겹침: 마이그레이션 번호·`0187` 함수는 F004(영수증 인입)와 공유, 구 표 조인 제거는 Phase 8 DROP과 순서 조정 필요.
2. 연락 승인 Playwright 흐름. 변경 파일: 신규 `e2e/manager/tests/agent-staff-contact.spec.ts`와 fixture(결원·후보·접수 Case 시드, 모델은 대역), `e2e/manager/harness.ts`. 시나리오: 준비 → 승인함에서 정확한 미리보기 승인 → 보류/발송 상태 확인(시간은 DB clock 대신 fixture로 08시 이후 구간 확보). 하위 계약: 승인 시점 최신성. 끝나면 확인할 상태: 승인 뒤 `manager_staff_contact_receipts` 1건, 직원 화면에서 해당 내용 확인. 겹침: F006(승인함), F003(시드 fixture 공통).
3. 점주 화면에 보류 상태 표시. 변경 파일: `src/infrastructure/api/product_approvals.py` 목록 응답의 읽기 필드, 또는 업무 상세 DTO, `web/lib/manager-contact-review.ts`, `ApprovalQueue.tsx`. 하위 계약: `manager_staff_contact_deferrals` 읽기 전용 조회. 확인할 상태: 보류 중인 승인된 연락이 '08:00 이후 전달 예정'으로 표시됨. 겹침: F006/F007 화면과 파일 공유.

사용자 결정이 필요한 질문
- '실제 배정'을 연락 회신 뒤 어떻게 반영할지: 지금처럼 점주가 새 근무표 초안을 만들어 승인(F018 경로)할지, 선택된 후보 한 명을 근무표 초안에 자동 반영하는 제안 단계를 둘지 정해 주십시오.
- 직원이 앱을 열지 않은 경우 앱 밖 알림이 필요한지(외부 채널 보류와 연결)를 정해 주십시오.


## 영역 요약과 B단계 후보

조사 범위: P71-F001~F007, F019. 기준 트리 `p71-p7h`(HEAD `e036b9b1`, `git status`에 미커밋 변경 다수: `.env.example`, `AGENTS.md`, `src/` 일부 등). 모든 판단은 정적 확인입니다. 시험·서버·DB는 실행하지 않았고 이 조사만으로 기능 완료를 표시하지 않습니다.

### 기능별 분류 개수

칸은 기능마다 source·compute·prepare·act·verify·화면 6개입니다. 괄호는 칸 안의 하위 항목이며 칸 수에 더하지 않았습니다.

| 기능 | 있음·연결됨 | 미배선 | 결함 | 신규 | 평가 공백 | 해당 없음 | 비고 |
|---|---|---|---|---|---|---|---|
| F001 지속 대화·접수 | 5 | 0 | 0 | 0 | 1 | 0 | 시험 전부 스크립트 모델. 질문/업무 구분 품질 미측정 |
| F002 목표 계획·진척 | 4 | 1 (회차 요약) | 0 | (다음 행동 연결) | 1 | 0 | `rounds`가 항상 null |
| F003 반복 책임·아침 점검 | 5 | 0 | 0 | (기본 아침 점검 7.8) | 1 | 0 | 모두 `MANAGER_NATIVE_ROUNDS_ENABLED` 뒤, 배포·e2e에서 켜는 곳 없음 |
| F004 앱 밖 후속 수행 | 5 | 0 | 0 | 0 | 1 | 0 | native 프로세스 종료 복구 시험 없음 |
| F005 결과·사람 확인·완료 | 5 | 0 | (후보 1: 회차 자식 Case 확인 불가) | 0 | 1 | 0 | 정적 추론, RED 시험으로 확정 필요 |
| F006 승인·중지·인계·충돌 | 5 | (`/corrections` API) | (후보 1: 충돌 질문 플래그 무효) | 0 | 1 | 0 | 폐기 후보 route와 겹침 |
| F007 활동 이력 통합 화면 | 4 | 0 | (1: 승인 링크 `/inbox` 없는 라우트) | (반복 책임·연락이 활동에 없음) | 1 | 1 (act) | 링크 결함은 정적 확정 |
| F019 결원 조율·직원 연락 | 5 | 0 | (1: 네이티브 연락 회신이 매니저를 깨우지 않음. 후보 1: 회신과 연락 비결속) | 0 | 1 | 0 | 앱 안 전달만 있음 |
| 합계(칸 기준) | 38 | 1 | 칸에 직접 매기지 않음 | 칸에 직접 매기지 않음 | 8 | 1 | 48칸 |

결함으로 표시한 항목: 확정(정적 확인) 2건 = F007 승인 링크, F019 회신 깨우기 단절. 후보(추가 확인 필요) 3건 = F005 회차 자식 Case 확인, F006 충돌 질문 표시, F019 회신-연락 비결속.

### 영역 공통 관찰

- 에이전트 시험은 모두 스크립트 모델(`gateway_for`)입니다. 도구·권한·복구의 코드 보장은 두껍지만 '어떤 입력에서 무엇을 하는가'는 측정된 적이 없습니다. 평가 시나리오 등록은 `view-001.admission.normal/confirm-replay` 2개뿐이고(`src/infrastructure/evaluation/manager_admission_scenario.py`), F002~F007·F019의 `view-00x.normal/edge`는 없습니다.
- 반복 책임·회차 경로 전체가 `MANAGER_NATIVE_ROUNDS_ENABLED`(기본 false) 뒤에 있습니다. `.env.example:60` 외에 이 플래그를 켜는 파일이 없습니다(배포·e2e Grep 0건). 따라서 Playwright 반복 책임 spec은 이 환경에서 아직 의미 있게 실행된 적이 없고, 중지 흐름은 `test.fixme`입니다.
- 옛 PLAN68 단계 파이프라인 시험이 이 영역의 일부 증거(프로세스 종료 복구, tick e2e, 회차 자식, 재확인)로 쓰이고 있습니다. 이 시험들은 Phase 8 제거 대상이므로 증거로 인용하지 말고 native 대응 시험을 만들어야 합니다.
- 사용자에게 보이는 상태와 코드 사이의 작은 끊김이 반복됩니다(활동의 `/inbox`, 충돌 질문 플래그, 회신 대상 SQL의 구 표 참조). 모두 '시험이 구조만 확인하고 종단을 확인하지 않는' 자리입니다.

### 영역에서 먼저 할 B단계 후보 3개

1. F019 후보 1: 네이티브 연락 회신이 매니저를 깨우도록 수신 대상 SQL을 새 마이그레이션으로 고치고 PG 시험으로 고정합니다.
   - 근거: 정적으로 확정된 결함이고 사용자 결과(회신 뒤 후속 판단)를 직접 막습니다. PLAN70 7.7이 요구한 '정확한 직원 회신의 새 run' 시험이 없습니다. 변경 범위가 마이그레이션 1개와 시험 1개로 작고, 구 표(`manager_vacancy_contact_preparations`)에 대한 조인을 걷어내므로 Phase 8 DROP의 선행 정리도 됩니다.
   - 필요: 마이그레이션 번호 배정(통합 담당), 0187 함수 본문 대체.
2. F007 후보 1: 활동 화면 승인 항목 링크 수정과 href 단언 시험을 추가합니다.
   - 근거: 정적으로 확정된 결함, 웹 파일 2~3개만 바꾸며 다른 기능과 파일이 겹치지 않아 병렬로 진행할 수 있습니다. 먼저 RED 시험으로 현재 링크가 없는 라우트임을 보입니다.
3. F005 후보 1의 RED 단계: 완료 조건이 있는 반복 책임의 회차 자식 Case가 `complete_case`에 도달할 수 없음을 PG 시험으로 확정합니다.
   - 근거: 결함 후보가 맞으면 F002(회차 완료 수), F003(회차 종료), PLAN70 7.9·7.10의 회차 결과 연결이 모두 이 정의에 막힙니다. RED 단계는 코드 변경 없이 끝나고 결과에 따라 수정 범위(마이그레이션 포함 여부)가 정해집니다. 사용자 결정(회차마다 확인할지)이 수정 단계 전에 필요합니다.
   - 이어서: F002 후보 1(회차 요약 포트 구현)은 위 정의가 정해진 뒤에 진행합니다.

그 외 즉시 가능하지만 우선순위를 낮춘 후보: F001 후보 1(혼합 요청 접수 시험), F004·F003 후보(프로세스 종료 복구 시험 통합), F006 후보 1(충돌 질문 구분 필드, 마이그레이션 필요 가능), F002 후보 2(다음 행동 필드).

### 같은 파일을 만지는 후보(병렬 시 충돌 지점)

| 파일 | 후보 |
|---|---|
| `src/infrastructure/composition/parts.py`, `src/infrastructure/composition/manager_agent.py` | F002 후보 1, F003 후보 1, F019 (통합 담당 소유 영역) |
| `src/infrastructure/persistence/manager_agent_followups.py` | F005, F006, (F004 간접) |
| `web/lib/api/generated.ts` | F002 후보 2, F007 후보 2 (병합 뒤 재생성) |
| `src/infrastructure/evaluation/` | F001·F004·F005·F006 평가 시나리오 후보(공용 등록부) |
| `src/infrastructure/agents/tools/manager_propose_intents.py` | F001, F002 |
| `e2e/manager/harness.ts`, 시드 fixture | F003 후보 2, F019 후보 2 |
| 새 마이그레이션 번호(0194·0195 공백, 0199 이후) | F003 7.8, F005 후보 1, F006 후보 1, F019 후보 1 |

### PLAN70 Phase 7·8 남은 항목과 겹치는 자리

Phase 7 (이 트리에는 7.1~7.7·7.9가 있고 7.8·7.10과 품질 게이트가 남음):

- 7.8 기본 아침 점검: F003의 신규 항목과 일치합니다. 7.10(기본 아침 점검과 목표 진척 구현)의 목표 진척 부분은 F002 후보 1(회차 요약 연결)입니다. 7.9 기록은 '회차 결과는 7.1~7.3 병합 뒤 연결'이라고 남겼고, 7.1~7.3은 이 트리에 있으므로 연결을 막는 것은 회차 완료의 정의(F005)뿐입니다.
- 7.7 요구 시험 중 '정확한 직원 회신의 새 run'은 F019 후보 1입니다. '기간 종료의 미검증 완료'(마지막 회차 뒤 별도 end-boundary cleanup)는 이 트리에서 확인하지 못했습니다(`manager_native_rounds.py`의 `_close_without_round`는 약속 소진만 하며 미검증 표시는 보이지 않음, 추정).
- Phase 7 품질 게이트: Playwright '반복 책임 접수 → 조회 → 중지'(F003 후보 2), '연락 승인'(F019 후보 2), `agent-goal-progress.spec.ts` 실행(F002 후보 3), `verify:full` 1회. 이 항목들은 위 후보와 같은 fixture·harness를 쓰므로 한 묶음으로 운영하는 것이 좋습니다.

Phase 8 (옛 파이프라인 제거):

- 8.2 run 큐 claim SQL: `src/infrastructure/kernel/run_queue.py:168`이 `manager_vacancy_contact_preparations`를 조인합니다. F019의 구 표 의존과 함께 정리해야 합니다.
- 8.3 DROP: 구 표 `manager_vacancy_contact_preparations`를 참조하는 DB 함수(0187의 수신 대상 함수)가 F019 결함의 원인과 같은 자리입니다. F019 후보 1이 이 조인을 먼저 걷어내면 DROP이 안전해집니다.
- 8.4 코드·시험 제거: F001의 `test_manager_message_tick_e2e_pg.py`, F003·F004의 `test_manager_responsibility_rounds_pg.py`·`test_manager_round_*_pg.py`·`test_manager_recurring_*_pg.py`·`test_manager_wakeup_hard_exit_pg.py`·`test_manager_source_event_tick_e2e_pg.py`, F006의 `reassign-requests`·`/corrections`·`/family/adoptions` route와 `manager_instruction_conflict*`, F019의 `PostgresManagerContactPreparations`의 Decision 경로·`POST /v1/vacancies/{id}/contact-preparations`, 그리고 `src/infrastructure/composition/runtime.py:1125-1135` 같은 `MANAGER_AGENT_ENABLED` 분기의 옛 쪽입니다. 제거 전에 native 대응 시험(F003/F004 후보 3, F004 후보 1)을 먼저 만들어야 증거가 끊기지 않습니다. 등급 4 route 제거는 사용자 재확인이 필요합니다(`HANDOFF_current.md` §3).
- 8.7 질문 패널 흡수: 이 영역에서는 F001의 질문/업무 구분 평가 공백이 선행 조건입니다. 질문 패널의 조회 기능을 매니저 대화가 대신하려면 F001 후보 1·3의 시험이 먼저 있어야 합니다.
