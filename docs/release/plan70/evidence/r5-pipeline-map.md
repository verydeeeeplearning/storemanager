# PLAN68 매니저(mgr01) 파이프라인 단계 지도와 자율형 설계 분류

작성일: 2026-10-07
상태: 완료 (절 0~5)

## 0. 범위와 근거 표기 규칙

이 문서는 `codex/plan68-u05` 브랜치 작업 트리를 읽고 작성했다. 레포 파일은 수정하지 않았고, 시험·DB·서버는 실행하지 않았다. 줄 수는 `wc -l` 결과이며, 작업 트리의 미커밋 변경(다른 세션 작업)이 반영된 값이다. 예를 들어 `0177_manager_round_head_runtime_repin.sql` 은 아직 추적되지 않은 파일이지만 목록에 포함했다.

근거 표기는 두 가지로 구분한다. '확인'은 해당 `파일:줄`을 직접 읽어 확인한 사실이다. '추정'은 이름·주석·호출 관계에서 추론했지만 본문을 끝까지 따라가지 않은 판단이다. 분류(절 3)는 설계 판단이므로 사실 표와 분리해 적는다.

전제 사실 3가지를 먼저 적는다.

1. mgr01 은 운영에서 실행될 수 없다. `MANAGER_RUN_ADMISSION=dev` 일 때만 run 이 허용되고, 운영에서 이 값을 주면 기동이 실패한다(확인: `src/infrastructure/composition/parts.py:898-912`, `src/infrastructure/composition/runtime.py:2764-2765`). 따라서 매니저 파이프라인을 지워도 운영 데이터 이전 부담은 없다(추정: 운영 DB 에 mgr01 행이 없다는 전제).
2. 모델 호출은 이미 LangChain `create_agent` + `ToolStrategy` 로 한다. 단계마다 그래프를 새로 만들고 한 번 `invoke` 한다(확인: `src/infrastructure/agents/manager_intelligence.py:201-265`). interpret·plan 은 도구 없이 호출하고(확인: 같은 파일 `:191-199`, `:267-268`, `:310-311`), reassess 만 실제 도구와 기록 middleware 를 붙인다(확인: 같은 파일 `:365-410`).
3. 매니저 업무 도구 4개는 이미 커널 도구로 등록돼 있다. `manager_schedule_context`(F03), `manager_margin_evidence`·`manager_margin_compute`(F05), `manager_grant_context`(F06)이다(확인: `src/domain/services/manager_workload_catalog.py:16-23`, `src/infrastructure/kernel/policy_hook.py:301-310`, 실행은 `src/infrastructure/runtime/tool_execution.py:293-330`).

## 1. 단계 표

진입 코드는 tick 이 단계를 시작하는 자리와 run 구동 분기를 함께 적었다. tick 한 번의 순서는 메시지 pass → 원천 사건 pass → 재개 약속 pass(재확인·재판단·회차) → `run_tick`(run 구동) → 메시지 pass 재실행이다(확인: `src/infrastructure/composition/runtime.py:3169-3175`, `:3210`). run 구동 분기는 `manager_stage` 값으로 갈린다(확인: `runtime.py:1715-1762`).

| # | 단계 | 진입 코드 | 관련 테이블 | migration | 모델 호출 | 주요 파일(줄 수) |
|---|---|---|---|---|---|---|
| 1 | 메시지 수신·처리 | API `POST /v1/manager/conversations/{id}/messages` `api/manager_conversations.py:304-333`. tick pass `runtime.py:3169` → `RunManagerMessages.run` `application/use_cases/run_manager_messages.py:60` → `ProcessManagerMessage.execute` `application/use_cases/process_manager_message.py:56`. due 조회는 SQL `app.due_manager_messages`(0141) | `agent_conversations`, `agent_conversation_stores`, `agent_conversation_contents`, `agent_conversation_messages`, `agent_message_processing`, `agent_conversation_commands`, `agent_manager_message_run_requests`, `agent_manager_message_item_results`, `agent_manager_worker_heartbeats` | 0139, 0140, 0141, 0142, 0143, 0146, 0149 | 없음 | `api/manager_conversations.py`(357), `use_cases/manager_conversations.py`(232), `entities/manager_conversation.py`(392), `ports/manager_conversations.py`(234), `persistence/conversation_repository.py`(691), `persistence/conversation_access.py`(63), `services/conversation_cursor.py`(199), `use_cases/run_manager_messages.py`(95), `use_cases/process_manager_message.py`(131), `persistence/manager_message_processing.py`(483), `persistence/manager_message_input.py`(173), `entities/manager_message_input.py`(92), `persistence/manager_message_run_handoff.py`(220), `persistence/manager_message_settlement.py`(217), `persistence/manager_message_item_results.py`(213), `entities/manager_message_item_result.py`(110), `runtime/manager_run_producer.py`(198), `persistence/manager_worker_heartbeat.py`(59), 포트 4개(148) |
| 2 | 해석(모델) | run 생성 `persistence/manager_message_run_handoff.py:129-151` → `runtime/manager_run_producer.py:110`(`manager_stage="interpret"` `:133`). 구동 `runtime.py:1755-1762` → `runtime/manager_interpretation_consumer.py:38` → `agents/manager_intelligence.py:267` | `agent_message_interpretations` | 0140, 0142(함수 재정의), 0169(함수 재정의) | interpret 1회. 도구 없음, `ToolStrategy(ManagerInterpretationOutput)` | `runtime/manager_interpretation_consumer.py`(61), `persistence/manager_interpretation_repository.py`(247), `entities/manager_interpretation.py`(92), `agents/manager_intelligence.py`(467, 3단계 공용), `entities/manager_intelligence.py`(297), `runtime/manager_instructions.py`(228), 포트 2개(69) |
| 3 | 업무 근거(work evidence)·업무 원천(work sources) | 해석 직후 `manager_interpretation_consumer.py:54-56`, plan 준비 `manager_message_run_handoff.py:204`. 원천 읽기 `runtime/manager_work_sources.py:47`(`read`), `:291`(`observe`) | `agent_manager_work_evidence` | 0140, 0169 | 없음 | `persistence/manager_work_evidence.py`(355), `entities/manager_work_evidence.py`(103), `runtime/manager_work_sources.py`(303), `services/manager_workload_catalog.py`(29), 포트(37) |
| 4 | plan(모델) | run 생성 `manager_message_run_handoff.py:153-217` → `manager_run_producer.py:33`(`manager_stage="plan"` `:74`). 구동 `runtime.py:1746-1754` → `runtime/manager_plan_consumer.py:36` → `agents/manager_intelligence.py:310` | `agent_manager_plan_results` | 0140, 0142 | 항목마다 plan 1회. 도구 이름만 고르고 실행하지 않음(`manager_intelligence.py:413-467` 검증) | `persistence/manager_plan_preparation.py`(125), `entities/manager_plan_preparation.py`(58), `persistence/manager_plan_source.py`(169), `persistence/manager_plan_results.py`(174), `runtime/manager_plan_consumer.py`(57), 포트 2개(66) |
| 5 | intent draft·revision·family·publication | 게시 `persistence/manager_message_settlement.py:65` → `persistence/manager_plan_publication.py:37`, `:85`(초안 + 최초 결정 + 답변). 정정 `api/manager_intents.py:487`(`/{id}/corrections`) → `persistence/manager_intent_family_repository.py:375`, 채택 `api/manager_intents.py:536` → 같은 파일 `:510`. 기각 `api/manager_intents.py:443` → `persistence/manager_intent_acceptance_repository.py:656` | `agent_intent_drafts`, `agent_intent_revisions`, `agent_intent_publications`, `agent_intent_publication_items`, `agent_intent_dismissals`, `agent_intent_families`, `agent_intent_correction_reservations`, `agent_intent_family_candidates`, `agent_intent_family_adoptions`, `agent_accepted_intent_family_provenance` | 0140, 0143, 0144, 0156, 0169 | 없음(정정은 새 대화 메시지를 만들어 단계 1·2·4를 다시 거침, 확인: `manager_intent_family_repository.py:460-480` 가 `ConversationMessage` 를 만들고 `_append` 한다) | `persistence/manager_plan_publication.py`(297), `runtime/manager_review_answer.py`(103), `persistence/manager_intent_repository.py`(633), `entities/manager_intent.py`(228), `use_cases/manager_intents.py`(90), `api/manager_intents.py`(614), `persistence/manager_intent_family_repository.py`(621), `entities/manager_intent_family.py`(365), `use_cases/manager_intent_families.py`(66), 포트 2개(146) |
| 6 | 검토·접수(일회, 반복) | API `POST /v1/manager/intents/confirm` `api/manager_intents.py:578`, `:595` → `use_cases/manager_intents.py:69` → `persistence/manager_intent_acceptance_repository.py:375`. 일회 접수 본체 `:768-997`, 반복 접수 `persistence/manager_recurring_acceptance_owner.py:70`. 서명 SQL `app.append_accepted_manager_intent`, `app.append_accepted_manager_responsibility`(`persistence/manager_decision_repository.py:220-239`) | `agent_intent_commands`, `agent_accepted_intent_snapshots`, `agent_accepted_intent_links`, `agent_accepted_responsibility_snapshots`, `agent_accepted_responsibility_links`, `agent_responsibilities`, `agent_responsibility_commands` | 0139, 0140, 0144, 0169, 0170, 0173 | 없음 | `persistence/manager_intent_acceptance_repository.py`(1109), `entities/manager_intent_acceptance.py`(232), `persistence/manager_recurring_acceptance_owner.py`(258), `entities/manager_recurring_acceptance.py`(128), `entities/manager_recurring_intent.py`(103), `persistence/manager_recurring_metadata.py`(26), `persistence/manager_accepted_goal_projection.py`(63), `persistence/manager_responsibility_repository.py`(359), `entities/manager_responsibility.py`(277), 포트 2개(251) |
| 7 | Case 생성 | 일회 접수 안에서 `manager_intent_acceptance_repository.py:900-941` → `persistence/manager_case_repository.py:372`(`create_in_transaction`). 반복 회차 자식은 단계 13 | `manager_cases`, `manager_case_events`, `manager_case_links` | 0051(공용), 0147·0151(트리거 재정의) | 없음 | `persistence/manager_case_repository.py`(743), `entities/manager_case.py`(1305, 공용), `persistence/manager_case_projector.py`(269, 공용), `services/manager_case_projection.py`(144, 공용) |
| 8 | 결정 서명·head·selection | `persistence/manager_decision_repository.py:220`(`_commit`, HMAC 서명 후 SQL 함수 호출), `:461`(`append_in_transaction`), `:915`(`select_in_transaction`). 실행 핀 해석 `runtime/manager_decision_runtime.py` | `agent_action_decisions`, `agent_action_heads`, `agent_decision_selections`, `manager_decision_signing_keys`, `agent_manager_events` | 0139, 0142, 0154, 0170, 0171, 0174, 0177(미추적) | 없음 | `persistence/manager_decision_repository.py`(996), `entities/manager_next_action.py`(350), `entities/manager_responsibility_decision.py`(57), `runtime/manager_decision_runtime.py`(200), `persistence/manager_event_repository.py`(155), `entities/manager_events.py`(166), `persistence/manager_repository_access.py`(183), `services/manager_authority.py`(136) |
| 9 | wakeup(commitment·claim) | 등록 `persistence/wakeup_repository.py:108`, `:136`(호출처: `api/manager.py:1598`, `runtime/manager_recheck_consumer.py:257`, `:402`, `persistence/manager_source_event_store.py:431`, `persistence/manager_reassessment_store.py:520`, `persistence/manager_responsibility_round_store.py:417`). 소비 `runtime.py:3171` → `use_cases/consume_manager_wakeups.py`(claim → 대상 해석 → run 생성 → 연결) | `agent_wakeup_commitments`, `agent_wakeup_claims` | 0145, 0147, 0153, 0158, 0170, 0172 | 없음 | `persistence/wakeup_repository.py`(339), `persistence/wakeup_claim_repository.py`(229), `entities/wakeup_commitment.py`(249), `entities/wakeup_claim.py`(231), `persistence/manager_wakeup_store.py`(407), `use_cases/consume_manager_wakeups.py`(94), 포트(132) |
| 10 | recheck(모델 없음) | run 생성 `runtime/manager_recheck_runs.py`. 구동 `runtime.py:1717-1725` → `runtime/manager_recheck_consumer.py:128`. 원천 읽기 `:324-373`, 판정 `services/manager_recheck.py:89`(`decide_recheck`) | `agent_manager_recheck_results` | 0148, 0152, 0175 | 없음 | `runtime/manager_recheck_consumer.py`(436), `runtime/manager_recheck_runs.py`(58), `services/manager_recheck.py`(130), `services/manager_source_read_state.py`(79) |
| 11 | reassess(모델) | 재확인이 원천 변경을 보면 예약 `manager_recheck_consumer.py:375-410`. run 생성 `runtime/manager_reassess_runs.py`. 구동 `runtime.py:1726-1736` → `runtime/manager_reassess_consumer.py:27` → `use_cases/reassess_manager_case.py:58` → `agents/manager_reassessment_judge.py` → `agents/manager_intelligence.py:365` | `agent_manager_reassessment_results` | 0153, 0154, 0171 | reassess 1회. 실제 도구 호출 + 기록 middleware(`agents/middleware/manager_reassess_tools.py`) | `use_cases/reassess_manager_case.py`(95), `persistence/manager_reassessment_store.py`(680), `agents/manager_reassessment_judge.py`(54), `agents/middleware/manager_reassess_tools.py`(83), `runtime/manager_reassess_consumer.py`(40), `runtime/manager_reassess_runs.py`(54), `services/manager_reassessment.py`(100), `entities/manager_reassessment.py`(166), 포트(137) |
| 12 | 원천 사건(source events) | 영수증 기록 `persistence/source_event_receipts.py:90`(호출: `api/finance.py:1663`, `:1871`, `api/schedules.py:2780`). 소비 `runtime.py:3170` → `use_cases/consume_manager_source_events.py:81`, `:103` | `agent_source_event_receipts`, `agent_manager_events` | 0150, 0151, 0168, 0176 | 없음 | `persistence/source_event_receipts.py`(127), `entities/source_event_receipt.py`(262), `persistence/manager_source_event_store.py`(474), `use_cases/consume_manager_source_events.py`(149), `services/manager_event_mapping.py`(142), 포트(98) |
| 13 | 반복 책임 회차 | 부모 약속 소비 `runtime.py:3171`(`round` pass) → `runtime/manager_round_runs.py`. 구동 `runtime.py:1737-1745` → `runtime/manager_round_consumer.py:25` → `persistence/manager_responsibility_round_store.py:267`(`open_round`) | `agent_responsibility_rounds`(+ `agent_responsibilities`) | 0172, 0173, 0174, 0175, 0176, 0177(미추적) | 없음 | `persistence/manager_responsibility_round_store.py`(489), `services/manager_responsibility_round.py`(351), `runtime/manager_round_consumer.py`(35), `runtime/manager_round_runs.py`(52), 포트(178) |
| 14 | 직원 연락 준비·승인·outbox·영수증 | 준비 API `POST /v1/vacancies/{id}/contact-preparations` `api/schedules.py:4924-4937` → `api/schedules.py:3324` → `persistence/manager_contact_preparations.py:195`. run 구동 `runtime.py:1768-1796`(`product_preparation` 분기, `prepared_decision_for`) → 연락 갈래 `runtime.py:2140-2147` → `runtime/contact_prepared.py:31`. 승인 `api/product_approvals.py:309-347`. 발송 `outbox/aggregate_dispatch.py` → `outbox/manager_contact_app.py:47`. 직원 회신 → 단계 12 | `manager_vacancy_contact_preparations`, `manager_vacancy_contact_runtime_links`, `manager_vacancy_contact_receipts`, `manager_vacancy_contact_availability_observations`, `approval_requests`(열 2개 추가) | 0157, 0163, 0164, 0165, 0166, 0168 | 없음 | `persistence/manager_contact_preparations.py`(757), `persistence/manager_contact_links.py`(74), `outbox/manager_contact_app.py`(291), `runtime/contact_prepared.py`(97), `services/manager_contact_preview.py`(566), `services/manager_contact_delivery.py`(197), `services/manager_contact_selection.py`(120), `services/manager_contact_markers.py`(24) |
| 15 | Case 제어(중지·인계·재배정) | API `POST /v1/manager/cases/{id}/stop`·`/takeover` `api/manager.py:2323-2340` → `api/manager.py:1608` → `runtime/manager_case_control.py:59`(승인 취소 `:173`, run 중지 `:208`, outbox 취소 `:330`). 재배정 `api/manager.py:2259` → `persistence/manager_instruction_conflict_repository.py` | `manager_case_events`, `manager_reassign_heads`, `manager_reassign_requests`, `manager_reassign_audit`(+ `graph_runs`, `approval_requests`, `outbox` 갱신) | 0155(재배정), 0145·0153(약속 자동 취소 트리거) | 없음 | `runtime/manager_case_control.py`(371), `persistence/manager_case_stop_projection.py`(152), `services/manager_case_stop_progress.py`(68), `persistence/manager_instruction_conflict_repository.py`(487), `services/manager_instruction_conflicts.py`(349), `use_cases/manager_instruction_conflicts.py`(19), 포트(221), `api/manager.py`(2343, 공용) |

표의 경로는 `src/` 아래 경로를 줄여 적었다. `api/`·`persistence/`·`runtime/`·`outbox/`·`agents/` 는 `src/infrastructure/` 아래이고, `entities/`·`services/`·`value_objects/` 는 `src/domain/` 아래이고, `ports/` 는 `src/domain/interfaces/` 아래이며, `use_cases/` 는 `src/application/` 아래이다. `ports/manager_responsibilities.py`(178)는 단계 6 과 13 이 함께 쓰므로 두 행에 모두 적었다.

조립 코드도 단계별로 나뉘어 있다. 메시지 단계 조립은 `runtime.py:1109-1263`, 재확인은 `:1287-1341`, 재판단은 `:1344-1435`, 회차는 `:1438-1488`, 원천 사건은 `:1491-1558` 이다(확인). 단계마다 환경 변수 스위치가 따로 있다. 예를 들어 `MANAGER_INTENTS_ENABLED`(`runtime.py:1004`, `:1052`), `MANAGER_WAKEUPS_ENABLED`(`:1300`), `MANAGER_REASSESSMENT_ENABLED`(`:1360`), `MANAGER_RESPONSIBILITIES_ENABLED`(`:1450`), `MANAGER_SOURCE_EVENTS_ENABLED`(`:1501`)이다.

## 2. 단계 간 데이터 흐름

아래 그림은 '어떤 행이 생기거나 바뀌면 다음 단계가 깨어나는가'를 적은 것이다. 화살표 왼쪽은 깨우는 행이고, 오른쪽은 그 행을 읽는 단계다. 사람이 개입하는 자리는 `[사람]`으로 표시했다.

```
[사람] 메시지 입력
  └─ agent_conversation_messages + agent_message_processing(status=pending)
        │  tick: app.due_manager_messages (0141) → 메시지 pass (runtime.py:3169)
        ▼
  agent_manager_message_run_requests(run_id 연결)  ── handoff.ensure (manager_message_run_handoff.py:129)
  graph_runs(capability=mgr01, manager_stage=interpret)
        │  tick: run_tick 이 run 을 claim → 분기 runtime.py:1755
        ▼
  agent_message_interpretations  +  agent_manager_work_evidence(항목별)
  graph_runs.status=completed
        │  다음 메시지 pass: handoff.advance 가 run 완료를 읽음 (manager_message_run_handoff.py:173-188)
        ▼
  graph_runs(manager_stage=plan) × 지원 항목 수   (지원 안 되는 항목은 pending → item_results)
        │  run_tick → 분기 runtime.py:1746
        ▼
  agent_manager_plan_results
        │  다음 메시지 pass: settlement (manager_message_settlement.py:65)
        ▼
  agent_intent_drafts/revisions/publications/publication_items
  + agent_action_decisions(subject=intent_draft, 최초 결정) + agent_manager_events
  + agent_manager_message_item_results + 답변 메시지 + agent_message_processing(status=completed)
        │
        ├─[사람] 정정 → agent_intent_families/correction_reservations/candidates → 새 메시지(단계 1부터 다시)
        ├─[사람] 기각 → agent_intent_dismissals (끝)
        └─[사람] 확인(confirm)
              ▼
  agent_intent_commands
  ├─ 일회: agent_accepted_intent_snapshots/links + manager_cases(next_check_at=NULL)
  │        + agent_action_decisions(subject=case) + agent_action_heads + agent_decision_selections
  │          │ [사람] resume-monitoring (api/manager.py:1572-1605)
  │          ▼
  │        agent_wakeup_commitments(purpose=case_monitoring_recheck, due_at)
  └─ 반복: agent_accepted_responsibility_snapshots/links + agent_responsibilities
           + agent_wakeup_commitments(purpose=responsibility_round)  (SQL 0170·0173 가 기록)
           + agent_action_decisions(subject=responsibility)

agent_wakeup_commitments(due_at <= now)
  │  tick: 재개 약속 pass (runtime.py:3171) → agent_wakeup_claims(claimed → linked)
  ├─ purpose=case_monitoring_recheck → graph_runs(manager_stage=recheck)  → recheck consumer
  │     결과: agent_manager_recheck_results + manager_cases 갱신
  │           + 다음 agent_wakeup_commitments(재확인) 또는 사람에게 인계 또는 resolved
  │           + 원천이 바뀌었으면 agent_wakeup_commitments(purpose=case_reassessment)
  ├─ purpose=case_reassessment  → graph_runs(manager_stage=reassess) → reassess consumer(모델)
  │     결과: agent_manager_reassessment_results + 새 agent_action_decisions/heads/selections
  │           또는 인계 또는 재예약
  └─ purpose=responsibility_round → graph_runs(manager_stage=round) → round consumer
        결과: agent_responsibility_rounds + 자식 manager_cases(monitoring)
              + 자식 head(고정 plan 복사) + 자식 재확인 약속 + 부모 다음 약속

[다른 화면] 메뉴 원가·매출 저장(api/finance.py), 직원 회신(api/schedules.py)
  └─ agent_source_event_receipts(같은 트랜잭션)
        │  tick: 원천 사건 pass (runtime.py:3170)
        ▼
  agent_manager_events + 대상 업무의 agent_wakeup_commitments 를 앞당김(재확인 due 이동)
        │  같은 tick 의 재개 약속 pass 가 바로 소비
        ▼  (위 recheck 경로)

[사람] 빈자리 연락 준비(api/schedules.py:4924)
  └─ manager_vacancy_contact_preparations + runtime_links + graph_runs(product_preparation)
        │  run_queue 가 링크·Case 상태를 확인하고 claim (kernel/run_queue.py:160-180)
        ▼
  approval_requests(manager_contact_preview) → [사람] 승인 → outbox
        ▼
  notification_deliveries + manager_vacancy_contact_receipts → 직원 회신 → 원천 사건 경로

[사람] stop/takeover (api/manager.py:1608)
  └─ manager_cases(lifecycle 변경) + manager_case_events
     + approval_requests 취소, graph_runs 중지, outbox 취소 (manager_case_control.py:173-371)
     + 트리거가 agent_wakeup_commitments 취소 (0145 app.cancel_wakeups_when_case_leaves_monitoring)
```

흐름에서 확인한 특징 4가지를 적는다.

1. 단계 사이의 연결은 모두 DB 행이다. 어떤 단계도 다음 단계를 직접 호출하지 않는다. 메시지 단계는 'run 완료'를 다음 pass 에서 읽고(확인: `manager_message_run_handoff.py:173-188`), 재개 약속 단계는 `due_at` 을 읽는다(확인: `consume_manager_wakeups.py` 머리 주석과 `run` 메서드). 그래서 해석 → plan → 게시가 끝나려면 tick 이 최소 2~3회 필요하다(확인: `runtime.py:3135-3137` 주석 '계획 run 구동과 게시는 다음 tick 부터다').
2. plan 은 사람이 검토하기 전에 실행된다. 사람은 해석 결과와 plan 후보가 함께 담긴 intent 초안을 보고 확인한다(확인: 게시가 최초 결정을 같은 트랜잭션에 쓴다, `manager_plan_publication.py:85-180`, `runtime.py:1151-1152` 주석).
3. 일회 업무는 접수 직후 자동 재확인 약속이 없다. 접수가 만드는 Case 의 `next_check_at` 은 NULL 이고(확인: `manager_intent_acceptance_repository.py:919`), Python 쪽 원장 등록 호출처 6곳 중 일회 업무의 첫 등록은 사람의 `resume-monitoring` 명령뿐이다(확인: `api/manager.py:1598`). 원천 사건이 data-waiting 업무를 앞당기는 경로(`manager_source_event_store.py:431`)는 이미 약속이 있는 업무를 대상으로 한다(추정: 0151 함수가 `active_commitment_id` 를 돌려준다).
4. recheck·round 는 모델 없는 run 이다. 그런데도 graph_runs 행, claim, 지시 참조(`MODEL_FREE_STAGES`, `runtime/manager_instructions.py:106-195`)를 만든다. 즉 run 은 '모델 실행 단위'가 아니라 '권한·감사 단위'로 쓰이고 있다(확인: `manager_round_consumer.py` 머리 주석).

## 3. 자율형 설계 분류 표

### 3.1 분류 기준

분류 4가지의 뜻을 먼저 정한다. 이 절의 분류는 설계 판단이며, 판단의 근거가 되는 사실에만 `파일:줄`을 단다.

- **(a) 남음**: 사람이 보거나 명령하는 제품 데이터, 또는 웹 BFF·API 계약이 읽는 데이터다. 에이전트 구조와 무관하게 남는다.
- **(b) 도구**: 에이전트가 루프 안에서 호출하는 함수가 된다. 지금의 단계 코드가 하는 일 중 '외부 사실을 읽거나 제품 데이터를 바꾸는 일'이 여기에 해당한다.
- **(c) 제거 가능**: 단계와 단계 사이를 넘기기 위해서만 존재하는 중간 산출물, 단계 run 생성·claim·연결 코드다. 에이전트 thread 의 checkpoint(LangGraph `PostgresSaver`)와 store(`PostgresTenantStore`)가 같은 역할을 한다. 두 부품은 이미 조립돼 있다(확인: `src/infrastructure/composition/runtime.py:2559-2563`).
- **(d) middleware·guard**: 모델 출력이나 도구 호출을 검사하는 규칙, 권한·예산·반복 상한 같은 보장이다. 에이전트 루프의 middleware 나 DB 제약·SQL 함수로 남는다.

판단에 쓴 사실 4가지를 먼저 적는다.

1. 웹이 호출하는 매니저 API 는 대화·메시지, intent 목록·confirm·dismiss, Case 목록·상세·사건·명령 8종, 브리핑, 연결, 정책, 실행 영수증이다(확인: `web/app/api/manager/` 아래 route 18개, Case 명령 목록 `web/app/api/manager/cases/[caseId]/[command]/route.ts:16-19`). intent 정정·family 채택(`api/manager_intents.py:487`, `:536`)과 재배정(`api/manager.py:2259`, `:2268`)은 웹 route 가 없다(확인: `web/app/api/manager/intents/` 에 `route.ts`, `confirm`, `dismiss` 만 있다).
2. Case 상세 계약은 결정 head 를 노출하지 않는다. 대신 다음 확인 시각·상태·약속 id, 재판단 대기 여부, 중지 진행 상태, 검토한 목표를 노출한다(확인: `src/infrastructure/api/manager_contracts.py:366-398`, 읽는 자리 `api/manager.py:1216-1290`).
3. 결정 서명은 권한 증명이 아니다. 코드 주석이 '저장소 검증만 증명하고 효과를 승인하지 않는다'고 적는다(확인: `persistence/manager_decision_repository.py:221-222`). 0155 머리 주석도 같은 취지로 '결정 증명은 저장소 검사를 증명할 뿐 승인이 아니다'라고 적는다(확인: `migrations/0155_manager_reassign_instruction_conflicts.sql:3`).
4. 재판단 단계는 이미 '모델 + 실제 도구 + 기록 middleware + 반복 상한'의 에이전트 형태다(확인: `agents/manager_intelligence.py:365-410`, `agents/middleware/manager_reassess_tools.py:1-15`, `services/manager_reassessment.py:85-99`). 다른 모델 단계(interpret, plan)는 도구 없이 구조화 출력 1회로 끝난다.

### 3.2 단계별 분류

| 단계 | 대상 | 분류 | 이유 |
|---|---|---|---|
| 1 메시지 | `agent_conversations`, `agent_conversation_messages`, `agent_conversation_contents`, `agent_conversation_stores` | (a) | 웹 대화 화면이 읽는 원문과 보존 기간 데이터다(확인: `web/app/api/manager/conversations/` route 3개). 대화 id 를 thread id 로 쓰면 에이전트 thread 와 1:1로 연결할 수 있다(설계 판단). |
| 1 메시지 | `agent_conversation_commands` | (a) | API 명령의 멱등 키 영수증이다. 에이전트 구조와 무관하다. |
| 1 메시지 | `agent_message_processing` | (c), 상태 표시만 (a) | lease·generation·attempt 열은 메시지 단위 수동 큐다. 에이전트 run 이 그 역할을 맡으면 제거할 수 있다. 다만 웹이 '처리 중' 과 '처리 지연'을 표시하므로(확인: `api/manager_conversations.py:349-353`) 상태 값은 run 상태에서 파생해 남겨야 한다. |
| 1 메시지 | `agent_manager_message_run_requests`, `agent_manager_message_item_results` | (c) | 메시지 → 해석 run 연결과 '아직 처리 주인이 없는 항목' 결과다. 에이전트가 같은 thread 에서 바로 답하면 필요 없다. 0146 은 처리 주인이 없는 항목 때문에 메시지 전체가 영원히 대기하던 결함을 막으려고 추가됐다(확인: `migrations/0146_manager_item_owner_not_wired.sql:1-3`). 이 결함은 단계 분할 구조에서 생긴 것이다. |
| 1 메시지 | `RunManagerMessages`, `ProcessManagerMessage`, handoff, settlement, run producer | (c) | 단계 사이 넘기기 코드다. '메시지 1건 → thread 1회 호출' 진입점 하나로 바뀐다. |
| 1 메시지 | `agent_manager_worker_heartbeats` | (a) | tick 이 실제로 도는지를 접수 화면에 보이는 운영 신호다(확인: `migrations/0149_manager_worker_heartbeat.sql:1-6`). 에이전트도 tick 으로 깨어나면 계속 필요하다. |
| 2 해석 | `agent_message_interpretations`, 해석 consumer, `GatewayManagerIntelligence.interpret` | (c) | 해석은 에이전트 추론의 중간 결과다. 결과는 thread 메시지에 남는다. |
| 2 해석 | `ManagerInterpretationOutput` 스키마와 대상 토큰·모호성 코드·미래 시각 검사(`agents/manager_intelligence.py:68-98`, `:267-308`) | (b) 인자 스키마 + (d) | intent 초안을 만드는 도구의 인자 스키마로 옮긴다. 서버가 준 대상만 허용하는 검사는 도구 인자 검증(guard)이 된다. |
| 2 해석 | `runtime/manager_instructions.py` 의 단계별 지시 | (c), 일부 (d) | 단계별 프롬프트 5종은 에이전트 시스템 프롬프트 하나로 합친다. `require_private_*_context` 같은 run 정체성 검사(`:53-187`)는 middleware 의 `before_agent` 검사가 된다. |
| 3 근거·원천 | `PostgresManagerWorkSources`, 도구 4개 | (b) | 이미 커널 도구로 등록돼 있다(확인: `kernel/policy_hook.py:301-310`, `runtime/tool_execution.py:293-330`). 지금은 재판단만 실제로 호출한다. |
| 3 근거·원천 | `agent_manager_work_evidence` | (c), 설계 판단 필요 | 해석·plan·게시·접수가 같은 근거를 다시 읽으려고 고정한 snapshot 이다(확인: 테이블 참조 파일 6개, 절 1 표). 사람이 검토한 근거를 초안에 함께 고정하면 별도 테이블이 필요 없다. 다만 반복 책임은 접수 시 근거의 업무 날짜를 snapshot 에 복사하므로(확인: `migrations/0173_manager_responsibility_round_plan.sql:1-6`), 같은 정보를 초안이나 접수 snapshot 에 담아야 한다. |
| 4 plan | `agent_manager_plan_results`, plan 준비·원천·consumer | (c) | 항목마다 별도 run 으로 다음 행동 후보 1개를 만드는 단계다. 에이전트 루프에서는 다음 행동을 그때그때 고른다. |
| 4 plan | `_candidate` 검증(`agents/manager_intelligence.py:413-467`) | (d) | 근거를 지어내지 않았는지, 도구가 선택지 안에 있는지, 재확인 시각이 미래인지 검사한다. 도구 호출 검사 middleware 로 옮긴다. |
| 4 plan | `require_manager_preview_policy`, `require_private_plan_pins`(`runtime/manager_instructions.py:37-104`, 호출 `runtime/run_factory.py:462-467`) | (d) | run 의 정책 snapshot 이 허용하는 도구·위험 등급을 넘지 않는지 확인한다. 정책 middleware 로 남는다. |
| 5 초안 | `agent_intent_drafts`, `agent_intent_revisions`, `agent_intent_dismissals` | (a) | 사람이 목록에서 보고 확인·기각하는 대상이다(확인: `web/app/api/manager/intents/route.ts:7`, `confirm`, `dismiss`). 초안 생성은 에이전트 도구(b)가 된다. |
| 5 초안 | `agent_intent_publications`, `agent_intent_publication_items` | (c) | 메시지 1건의 초안 여러 개를 한 트랜잭션에 묶는 게시 단위다. 도구 1회 호출이 초안 묶음을 쓰면 별도 게시 테이블이 필요 없다. 다만 초안 → 원 메시지 연결은 초안 열로 남겨야 한다. |
| 5 초안 | `agent_intent_families`, `agent_intent_correction_reservations`, `agent_intent_family_candidates`, `agent_intent_family_adoptions`, `agent_accepted_intent_family_provenance` | (c) | 정정 요청을 새 메시지로 다시 해석하고, 그 결과를 원 초안의 후보로 채택하는 장치다. 웹 route 가 없다(사실 1). 같은 thread 에서 사람이 정정 메시지를 보내고 에이전트가 초안 수정 도구를 부르면 대체된다. |
| 5 초안 | 최초 결정(`agent_action_decisions`, subject=`intent_draft`, `manager_plan_publication.py:85-180`) | (c) | 사람 검토 전 plan 후보를 서명해 두는 행이다. 단계 4 와 함께 사라진다. |
| 6 접수 | `agent_intent_commands`, `agent_accepted_intent_snapshots`, `agent_accepted_intent_links` | (a) | 사람이 확인한 목표의 영수증이다. Case 상세의 `reviewed_goal` 이 읽는다(확인: `persistence/manager_accepted_goal_projection.py`, `api/manager.py:1252`). |
| 6 접수 | `agent_accepted_responsibility_snapshots`, `agent_accepted_responsibility_links`, `agent_responsibilities`, `agent_responsibility_commands` | (a) | 반복 책임은 웹 계약에 `responsibility_ids` 로 노출된다(확인: `web/lib/manager-conversation-contract.ts:33`, `:47`). |
| 6 접수 | `app.append_accepted_manager_intent`, `app.require_accepted_intent_bundle` 등 접수 SQL 함수 | (d) | '사람이 확인하지 않은 목표로 Case 를 열 수 없다'는 보장이다. 에이전트가 직접 Case 를 열지 못하게 하는 DB guard 로 남긴다. 단, 결정 서명(HMAC) 의존 부분은 (c) 와 함께 정리해야 한다. |
| 7 Case | `manager_cases`, `manager_case_events`, `manager_case_links`, `manager_case_repository` | (a) | 매니저 전용이 아니라 F02·F03·F05·F06·사고·고객 업무가 함께 쓰는 Case 저장소다(절 4). 에이전트는 Case 갱신 도구(결과 기록, 입력 요청, 인계)를 (b)로 받는다. |
| 8 결정 | `agent_action_decisions`, `agent_action_heads`, `agent_decision_selections`, `manager_decision_signing_keys` | (c) | '다음 행동'을 version·head CAS·실행 이미지 핀과 함께 서명해 두는 원장이다. 화면은 이 원장을 읽지 않는다(사실 2). 서명은 권한 증명이 아니다(사실 3). 에이전트 구조에서는 다음 행동이 checkpoint 에 남고, 동시성은 checkpoint version 이 맡는다. 회차 head 복사(0174)와 이미지 재핀(0177)은 이 원장 때문에 생긴 작업이다(확인: `migrations/0177_manager_round_head_runtime_repin.sql:1-6`). |
| 8 결정 | `runtime/manager_decision_runtime.py`, `services/manager_authority.py` | (c), 일부 (d) | 실행 이미지·도구 집합 digest 를 결정에 고정하는 코드다. 실행 시점 정책 검사는 ToolPolicyGateway 가 이미 맡으므로(확인: `agents/middleware/manager_reassess_tools.py:3-5` 의 '게이트웨이 인가' 순서) 결정 원장과 함께 제거할 수 있다. |
| 8 결정 | `agent_manager_events`, `manager_event_repository` | (a) | 보존 기간 정책이 걸린 업무별 감사 사건이다(확인: `runtime.py:1503-1506` 이 보존 설정 없이는 원천 사건 단계를 조립하지 않는다). 에이전트 도구 호출의 감사 기록 대상으로 남긴다. 설계 판단: Langfuse 추적은 국외이전·보존 정책이 다르므로 이 기록을 대신하지 않는다. |
| 9 wakeup | `agent_wakeup_commitments` | (a) + (b) | Case 상세가 다음 확인 시각·약속 id 를 읽는다(사실 2). 에이전트는 '다음 확인 예약' 도구로 이 행을 쓴다. LangGraph OSS checkpointer 는 미래 시각에 thread 를 깨우는 기능이 없으므로(추정: 설치본 확인 필요) 이 원장과 tick 소비자는 남아야 한다. |
| 9 wakeup | `agent_wakeup_claims`, `ConsumeManagerWakeups`, `manager_wakeup_store` 의 claim·handover | (c), 일부 (a) | claim 은 '약속 1회 → run 1개' 연결과 재시도 lease 다. run 생성에 약속 id 기반 멱등 키를 주면 graph_runs 의 lease 가 같은 역할을 한다(추정: `runtime/run_factory.py` 의 `idempotency_key`). 다만 `attention` 상태(시도 상한 뒤 사람 인계, 0158)는 화면 신호이므로 Case 쪽으로 옮겨야 한다. |
| 10 recheck | `agent_manager_recheck_results`, `ManagerRecheckConsumer`, `manager_recheck_runs` | (c) | 모델 없는 run 이 원천을 읽고 결과를 기록하는 단계다. 화면이 이 결과 표를 읽지 않는다(확인: 테이블 참조 파일이 `manager_wakeup_store.py`, `manager_recheck_consumer.py` 2개뿐). 에이전트가 깨어나 원천 도구를 부르고 판단하면 대체된다. |
| 10 recheck | `decide_recheck`(`services/manager_recheck.py:89-130`)의 완료·권한 상실·원천 낡음·회차 상한 규칙 | (d) | '완료 계약이 충족됐을 때만 resolved', '권한을 잃으면 원천을 읽지 않고 인계', '회차 상한이면 인계'는 모델에 맡기면 안 되는 보장이다. 깨어남 직후 실행되는 guard 또는 Case 종료 도구의 전제 조건으로 옮긴다. |
| 10 recheck | `classify_source_read`·digest 비교(`services/manager_source_read_state.py`, 0152) | (c) | 재판단을 예약할지 정하려고 이전 회차와 비교하는 장치다. 에이전트가 같은 thread 에서 이전 관측을 기억하면 필요 없다. |
| 11 reassess | `ReassessManagerCase`, `manager_reassessment_store`, `manager_reassessment_judge`, reassess consumer·runs, `agent_manager_reassessment_results` | (c) | 에이전트 루프 자체로 대체된다. 결과 기록은 사건(`agent_manager_events`)과 checkpoint 로 옮긴다. |
| 11 reassess | `manager_reassess_tools` middleware | (d) | 이미 middleware 다. 도구 선택지 제한, 호출 기록, 기록 상한을 맡는다. 에이전트 루프에 그대로 붙인다. |
| 11 reassess | `judge_reassessment` 반복 행동·상한 규칙(`services/manager_reassessment.py:85-99`), `ModelCallBudget`(`agents/manager_intelligence.py:226`) | (d) | 같은 행동 반복과 재판단 횟수 상한은 루프 middleware 로 남는다. |
| 12 원천 사건 | `agent_source_event_receipts`, `insert_source_receipt` | (a) | finance·schedules 의 저장 트랜잭션이 쓰는 outbox 다(확인: `api/finance.py:1663`, `:1871`, `api/schedules.py:2780`). 에이전트를 깨우는 입력으로 남는다. |
| 12 원천 사건 | `ConsumeManagerSourceEvents`, `manager_source_event_store` 의 Case 이동 | (c), 라우팅은 (d) | 영수증 → 사건 기록 → 재확인 약속 앞당김 단계다. 영수증이 대상 thread 를 직접 깨우면 단순해진다. 영수증이 어느 Case 에 닿는지 고르는 SQL(`app.manager_source_event_targets` 0151, `app.manager_round_child_source_event_targets` 0176, `app.manager_schedule_reply_targets` 0168)은 사람 세션 없이 좁게 조회하는 권한 장치이므로 guard 로 남긴다. |
| 13 회차 | `agent_responsibility_rounds`, round store·consumer·runs, `services/manager_responsibility_round.py` | (c) | 슬롯마다 자식 Case 1개를 멱등하게 열고, 고정 plan 을 자식 head 로 복사하는 장치다. 반복 약속이 에이전트를 깨우고, 에이전트가 '슬롯 키를 멱등 키로 쓰는 Case 열기' 도구를 부르면 대체된다. 회차 결정 복사·이미지 재핀(0174, 0177)은 결정 원장(단계 8)이 사라지면 필요 없다. |
| 13 회차 | 부모 반복 약속(`agent_wakeup_commitments` purpose=`responsibility_round`) | (a) + (b) | 단계 9 와 같은 원장이다. |
| 14 연락 | `manager_vacancy_contact_preparations`, `manager_vacancy_contact_receipts`, `manager_vacancy_contact_availability_observations`, `approval_requests.manager_contact_preview` | (a) | 승인 화면과 직원 앱 발송 영수증이 읽는 제품 데이터다(확인: `api/product_approvals.py:309-347`, `outbox/manager_contact_app.py`). |
| 14 연락 | `prepare` (`persistence/manager_contact_preparations.py:195`) | (b) | 지금은 사람이 근무 화면에서 호출한다(확인: `api/schedules.py:4924-4937`). 에이전트가 같은 함수를 도구로 부르면 승인 요청까지 만들고 사람 승인을 기다린다. 발송은 기존 승인·outbox 경로가 그대로 맡는다. |
| 14 연락 | `manager_vacancy_contact_runtime_links`, `runtime/contact_prepared.py`, run_queue 조건 | (d), 공용 | F03 근무표 승인(`schedule_approval_runtime_links`)과 같은 '서버가 고정한 준비 → run' 경로다(확인: `kernel/run_queue.py:160-180`). 매니저 구조와 무관하게 F03 공용 장치로 남긴다. |
| 15 제어 | `manager_case_control`, `manager_case_stop_projection`, stop·takeover API | (a) + (d) | 사람 명령과 화면 상태(`stop_progress`)다. 에이전트 구조에서는 중지 시 thread 도 멈춰야 하므로 '중지된 Case 에는 도구가 쓰지 못한다'는 guard 를 추가해야 한다. 약속 자동 취소 트리거(`app.cancel_wakeups_when_case_leaves_monitoring` 0145·0153)는 DB guard 로 남는다. |
| 15 제어 | `manager_reassign_heads`, `manager_reassign_requests`, `manager_reassign_audit`, `manager_instruction_conflict_repository`, `services/manager_instruction_conflicts.py` | (c), 설계 판단 필요 | 사람이 업무 담당을 바꾸자고 제안하는 장치다. 웹 route 가 없다(사실 1). 0155 는 제안 기록과 HOLD 만 있고 해결 권한은 없다고 적는다(확인: `migrations/0155_manager_reassign_instruction_conflicts.sql:1-3`). 사람이 thread 에 지시를 보내는 방식으로 대체할지 결정이 필요하다. |
| 공통 | `runtime.py:1715-1762` 의 `manager_stage` 분기, 단계별 조립 함수 5개(`runtime.py:994-1558`), 단계별 환경 변수 스위치 5개 | (c) | 단계 파이프라인 자체다. 에이전트 그래프 하나와 깨우기 입력(메시지, 약속, 원천 사건) 3종으로 줄어든다. |
| 공통 | ModelGateway, ToolPolicyGateway, `GatewayBoundModelFactory` 의 데이터 등급·국외이전 금지 설정(`agents/manager_intelligence.py:213-223`) | (d) | 모델·도구 경계의 보장이다. 그대로 남는다. |


## 4. 다른 capability 와 공유하는 코드·테이블

### 4.1 이름이 'manager' 지만 매니저 전용이 아닌 것

이 레포에서 'manager' 라는 이름은 두 가지를 가리킨다. 하나는 PLAN40(2026-07-17)에서 만든 공용 Case 저장소와 '매니저 홈' 화면이고, 다른 하나는 PLAN68(2026-10-04 이후)의 mgr01 파이프라인이다(확인: `git log --diff-filter=A` 로 `entities/manager_case.py`, `persistence/manager_case_repository.py`, `persistence/manager_case_projector.py`, `services/manager_case_projection.py`, `api/manager.py`, `value_objects/manager.py` 의 생성일이 2026-07-17 이다). 따라서 `manager_*` 이름으로 일괄 삭제하면 다른 capability 가 깨진다.

공용 Case 저장소를 쓰는 자리는 다음과 같다(확인: import 와 SQL 검색).

| 공용 자원 | 쓰는 곳(매니저 밖) | 관련 capability |
|---|---|---|
| `manager_cases`, `manager_case_events`, `manager_case_links`(0051) | `api/schedules.py:1247-1254`(열린 F03 Case 조회), `api/operation_sessions.py:1675`, `persistence/operation_session_versions.py:131`, `assistant/postgres_reader.py:150`, `kernel/run_queue.py:170` | F03(peo01), F02, 비서 화면, run 큐 |
| `entities/manager_case.py`(1305), `value_objects/manager.py`(117) | `api/finance.py`, `api/grants.py`, `api/schedules.py`, `api/growth.py`, `api/operations.py`, `api/internal_operations.py`, `api/customer_cases.py`, `api/incidents.py`, `api/operation_sessions.py`, `services/incident_case_projection.py`, `services/operation_session_case_projection.py`, `entities/customer_case.py` 등 | F05(mon02), F06(mon03), F03(peo01), F02, 사고, 고객 업무 |
| `services/manager_case_projection.py`(144), `persistence/manager_case_projector.py`(269, `PostgresFeatureCaseProjector`) | 위 API 9개 | 같음 |
| `services/manager_case_decisions.py`(151) | `api/grants.py`, `api/internal_operations.py` | F06(mon03) |
| `api/manager.py`(2343)의 브리핑·정책·연결·Case 명령 | 웹 `web/app/api/manager/briefing`, `cases`, `policies`, `connections`, `action-receipts`. 브리핑은 `approval_requests`, `graph_runs`, `outbox`, `store_metrics` 를 capability 구분 없이 읽는다(확인: `api/manager.py:1769-2052` 의 SQL 대상) | 전체 |
| `web/lib/manager-bff.ts`(1345) | 브리핑·Case·정책 BFF. `operation-reassign` 같은 F02 항목도 다룬다(확인: `web/lib/manager-bff.ts:491`, `:755`) | 전체 |

### 4.2 매니저만 지울 때 같이 깨질 위험이 있는 공유 지점

위험이 큰 순서로 적는다. '깨진다'는 판단의 근거가 코드 사실인지 추정인지 함께 적는다.

1. **PLAN68 migration 이 공용 Case 테이블에 건 트리거 4개.** `manager_case_cancels_monitoring_wakeup`(0145:105, `manager_cases` lifecycle 변경 후 실행), `manager_case_recheck_matches_ledger`(0147:194, 지연 제약 트리거), `manager_case_reassign_hold`(0155:357, `manager_cases` 갱신·삭제 전), `manager_case_assignment_hold`(0155:359, `manager_case_events` 삽입 전)이다(확인). 트리거 함수가 매니저 테이블을 어떻게 쓰는지는 다음과 같다(확인).
   - 약속 취소 함수는 Case 가 monitoring 을 떠날 때 `agent_wakeup_commitments` 를 갱신한다(`0153_manager_reassessment_purpose.sql:47-58`).
   - 재확인 일치 함수는 monitoring 상태에서 `next_check_at` 이 바뀔 때 `agent_wakeup_commitments` 를 읽는다(`0147_manager_wakeup_claims.sql:180-199`).
   - 재배정 HOLD 함수는 `manager_reassign_heads` 행 타입 변수를 선언하고(`0155_manager_reassign_instruction_conflicts.sql:309`), 같은 함수가 `manager_cases` 의 모든 UPDATE·DELETE 와 `manager_case_events` 의 모든 INSERT 에 걸려 있다(`:357-360`).

   plpgsql 본문은 호출 시점에 해석된다(확인: `0139_manager_conversation_foundation.sql:3-4` 주석). 따라서 테이블만 지우고 트리거를 남기면 다음 결과가 예상된다(추정: 실행해 보지 않았다). 재배정 HOLD 함수는 선언부의 행 타입을 찾지 못해, F02·F03·F05·F06 을 포함한 모든 Case 갱신과 사건 기록이 실패한다. 약속 취소·재확인 일치 함수는 monitoring 상태를 거치는 Case 의 전이만 실패시킨다. 따라서 매니저 테이블을 지우는 migration 은 이 트리거 4개를 먼저 지워야 한다.
2. **공용 Case 상태 전이 규칙이 매니저 버전으로 바뀌어 있다.** `app.restrict_manager_case_update` 는 0051 에서 만들었지만 0147:103 과 0151:78 이 다시 정의했다(확인). 0151 은 '데이터 대기 monitoring 전환' 분기를 추가했다(확인: `0151_manager_source_event_targets.sql:8-12`). 매니저 migration 을 되돌리듯 이 함수를 0051 본문으로 돌리면, 그 사이 다른 capability 가 기대하게 된 전이가 있는지 따로 확인해야 한다(추정: 0147·0151 변경은 monitoring 자기 갱신과 데이터 대기 분기에 한정된다고 주석이 적지만 전수 비교는 하지 않았다).
3. **run 큐의 공용 claim SQL 이 연락 테이블을 참조한다.** 모든 capability 의 run 을 claim 하는 SQL 이 `manager_vacancy_contact_runtime_links`, `manager_vacancy_contact_preparations`, `manager_cases` 를 OR 조건으로 조인한다(확인: `kernel/run_queue.py:160-180`). 이 테이블을 지우면 모든 run claim 이 실패한다(추정: SQL 오류는 실행 시점에 난다). 또한 빈자리 연락은 mgr01 이 아니라 peo01 run 이다(확인: `runtime.py:1768-1772` 가 `product_preparation` run 의 capability 를 peo01 로 강제한다). 따라서 단계 14 는 이름과 달리 F03 제품 기능으로 보고 남겨야 한다.
4. **승인·발송 공용 경로가 연락 모듈을 import 한다.** `api/product_approvals.py`, `kernel/approval_reader.py`, `outbox/aggregate_dispatch.py`, `runtime/contact_prepared.py`, `api/schedules.py` 가 `services/manager_contact_preview.py`, `manager_contact_delivery.py`, `manager_contact_markers.py`, `persistence/manager_contact_preparations.py` 를 import 한다(확인: 절 1 조사의 import 검색). `approval_requests` 에는 0157 이 열 2개와 갱신 제한 트리거(0157:71)를 추가했고, 0166 은 `notification_deliveries` 에 unique 제약을 추가했다(확인: `0166_manager_vacancy_contact_receipts.sql:3`).
5. **원천 영수증이 F05·F03 저장 트랜잭션 안에서 기록된다.** 메뉴 원가·매출 저장(`api/finance.py:1663`, `:1871`)과 직원 회신 저장(`api/schedules.py:2780`)이 `insert_source_receipt` 를 같은 트랜잭션에서 부른다(확인). `agent_source_event_receipts` 를 지우고 호출을 남기면 mon02 의 원가·매출 저장과 peo01 의 회신 저장이 실패한다(추정). 자율형 설계에서도 이 영수증은 에이전트를 깨우는 입력이므로 (a) 로 남기는 편이 안전하다(절 3).
6. **커널·정책 공용 파일 안의 mgr01 분기.** `services/capability_catalog.py:148-157`(mgr01 정의), `:397`(staged 후보), `kernel/policy_hook.py:220-223`·`:301-310`(매니저 도구 사양), `runtime/tool_execution.py:293-330`(매니저 도구 실행), `runtime/run_factory.py:181-191`·`:454-467`, `application/run_context.py:52-70`(`resolve_reference`), `policy/postgres_policy_provider.py:207-212`, `runtime/artifacts.py:30-36`, `composition/parts.py:388-391`(도구 등록)이다(확인). 이 파일들은 `services/manager_workload_catalog.py` 와 `runtime/manager_instructions.py` 를 import 하므로, 두 모듈을 지우면 공용 커널의 import 가 깨진다(확인: `postgres_policy_provider.py:211` 이 `manager_instruction` 을 호출한다).
7. **공용 예외 클래스.** `ManagerContractConflict` 는 `entities/manager_responsibility.py` 에 정의돼 있고 `api/product_approvals.py`, `api/schedules.py`, `kernel/approval_reader.py`, `outbox/aggregate_dispatch.py` 가 import 한다(확인). `manager_responsibility.py` 를 지우기 전에 예외를 공용 위치로 옮겨야 한다.
8. **공용 서비스 생성자가 PLAN68 부품을 만든다.** `PostgresManagerService.__init__` 이 재개 약속 원장, 검토 목표 투영, Case 제어, 재배정 저장소를 만든다(확인: `api/manager.py:826-848`). 이 서비스는 브리핑·정책·Case 명령 전체를 담당하므로, PLAN68 부품을 지울 때 생성자와 Case 상세(`api/manager.py:1216-1290`)를 함께 고쳐야 한다.
9. **매니저 원천 도구는 다른 capability 의 읽기 코드에 의존한다.** `runtime/manager_work_sources.py` 는 `api/finance.PostgresFinanceService`, `api/feature_entitlements.require_store_feature` 를 import 하고 근무·지원사업 테이블을 읽는다(확인: `runtime/manager_work_sources.py:20-23`, `:171`, `:248`). 의존 방향이 '매니저 → 다른 capability' 이므로 매니저를 지워도 다른 쪽은 깨지지 않는다. 반대로 이 코드는 에이전트 도구(b)로 남길 대상이다.
10. **tick 의 매니저 pass.** tick 은 매니저 runtime 이 없을 때(`None`)도 동작하도록 이미 분기돼 있고(확인: `runtime.py:1123-1125`, `:3064-3071`, `:3125`, `:3139`), 운영은 mgr01 허가가 닫혀 있어 항상 이 경로로 돈다(확인: 절 0 전제 1). 따라서 tick 쪽 제거 위험은 낮다.

### 4.3 capability 별 요약

| capability | 매니저와 공유하는 것 | 매니저만 지울 때의 영향 |
|---|---|---|
| peo01 근무(F03 근무표 확정·직원 확인·빈자리 연락) | 공용 Case 저장소, 빈자리 연락 테이블·모듈(단계 14 전체), 회신 영수증 기록, run 큐 claim SQL, `manager_schedule_reply_targets`(0168) | 단계 14 를 지우면 F03 빈자리 연락 기능이 사라진다. 연락 테이블을 지우면 run 큐가 깨진다. 근무표 확정(0160)·직원 확인(0161)·직원 정보 보호(0167) migration 은 매니저 테이블을 참조하지 않는다(확인: 세 파일에 `manager_cases`, `agent_*`, `manager_vacancy_*` 문자열이 없다). |
| mon02 마진(F05) | 공용 Case 저장소, 원가·매출 저장 시 영수증 기록, 매니저 도구 `manager_margin_*` 가 finance 계산기를 호출 | 영수증 테이블을 지우면 원가·매출 저장이 실패한다(추정). 마진 계산 자체는 매니저에 의존하지 않는다. |
| mon03 지원사업(F06) | 공용 Case 저장소, `services/manager_case_decisions.py`, 매니저 도구 `manager_grant_context` | 공용 Case 부품을 남기면 영향이 없다. MON-03 Deep Agents 경로는 mgr01 분기 뒤에서 별도로 돈다(확인: `runtime.py:1803-1812` 의 `workflow` 갈래와 그 뒤 도너 경로). |

## 5. 제거 가능 규모

규모는 절 3 의 분류를 파일 단위로 옮겨 `wc -l` 로 더한 값이다. 분류가 설계 판단이므로 숫자도 '대략'이다. 줄 수에는 주석과 docstring 이 포함된다.

### 5.1 비교 기준

- `src/` 안에서 이름에 'manager' 가 들어간 비-migration 파일은 28,499줄이다. 여기에 이름에 'manager' 가 없는 PLAN68 부품(`wakeup_*`, `source_event_*`, `conversation_*` 9개)을 더하면 30,889줄이다(확인: `git ls-files -z` 기준, 미추적 파일 제외).
- 이 가운데 PLAN40 공용 Case 부품 8개(`api/manager.py`, `api/manager_contracts.py`, `entities/manager_case.py`, `value_objects/manager.py`, `persistence/manager_case_repository.py`, `persistence/manager_case_projector.py`, `services/manager_case_projection.py`, `services/manager_case_decisions.py`)가 5,704줄이다. 이 부품은 (a) 로 남는다(절 4.1). 따라서 PLAN68 몫은 약 25,200줄이다.

### 5.2 (c) 로 분류한 코드

| 묶음 | 파일 수 | 줄 수 | 내용 |
|---|---|---|---|
| (c) 확정 | 58 | 10,510 | 단계 1 넘기기 코드(handoff, settlement, item results, run producer, message input), 단계 2 해석 저장소·consumer, 단계 4 plan 전체, 단계 5 게시·답변 문구·family 전체, 단계 8 결정 원장·실행 핀, 단계 9 claim·소비 단계, 단계 10 recheck consumer·runs·원천 읽기 비교, 단계 11 재판단 use case·저장소·judge·consumer·runs, 단계 12 영수증 소비 단계, 단계 13 회차 전체 |
| (c) 설계 판단 필요 | 7 | 1,571 | `agent_manager_work_evidence` 관련 3개, 재배정(instruction conflict) 관련 4개 |
| 일부만 (c) | 6 | 2,225 | `persistence/manager_message_processing.py`(lease 부분), `agents/manager_intelligence.py`·`entities/manager_intelligence.py`(스키마와 `_candidate` 검증은 (b)·(d)로 이동), `runtime/manager_instructions.py`(정체성 검사는 (d)로 이동), `api/manager_intents.py`(정정·채택 route), `services/manager_authority.py` |
| 공용 파일 안의 조립·분기 | 1 | 약 590 | `composition/runtime.py:994-1263`(메시지 단계 조립), `:1287-1558`(재개 약속·재판단·회차·원천 사건 조립), `:1715-1762`(`manager_stage` 분기) |

(c) 확정 묶음에는 `persistence/manager_source_event_store.py`(474)를 통째로 넣었다. 이 파일의 대상 조회 부분은 SQL 라우팅 함수(d)를 호출하는 얇은 코드이므로, 새 구조에서도 수십 줄은 다시 필요하다(추정). 같은 이유로 `services/manager_recheck.py`(130), `services/manager_reassessment.py`(100), `agents/middleware/manager_reassess_tools.py`(83)는 (d) 로 남기고 (c) 합계에 넣지 않았다.

정리하면, (c) 확정과 설계 판단 대상을 합쳐 약 12,100줄(65개 파일)을 지울 수 있고, 일부 (c) 파일과 공용 조립 코드에서 약 1,000~2,000줄을 더 줄일 수 있다(추정: 일부 (c) 파일의 정확한 비율은 재지 않았다). 이는 PLAN68 몫 약 25,200줄의 절반가량이다. 남는 절반은 대화·초안·접수·Case·연락·원장·영수증처럼 화면과 다른 capability 가 읽는 (a), 이미 도구인 원천 코드(b), 그리고 guard·middleware(d)다.

시험 코드는 파일명 키워드로만 셌다. 제거 대상 단계의 이름이 들어간 시험은 65개 파일, 16,511줄이다(추정: 상한이다. `test_manager_case_decisions.py`, `test_source_event_receipt.py`, `test_schedule_reply_source_events_pg.py` 처럼 (a)·(d) 대상 시험도 섞여 있다). 이름에 'manager' 가 들어간 시험 전체는 173개 파일, 41,833줄이다.

### 5.3 (c) 로 분류한 테이블

PLAN68 이 만든 테이블은 47개다(0139 13개, 0140 11개, 0143·0144·0145·0147·0148·0149·0150·0154·0164·0165·0172 각 1개, 0155 3개, 0156 5개, 0166 2개, 0170 2개). 여기에 0051 공용 Case 테이블 3개가 따로 있다.

| 묶음 | 수 | 테이블 |
|---|---|---|
| (c) 확정 | 19 | `agent_manager_message_run_requests`, `agent_manager_message_item_results`, `agent_message_interpretations`, `agent_manager_plan_results`, `agent_intent_publications`, `agent_intent_publication_items`, `agent_intent_families`, `agent_intent_correction_reservations`, `agent_intent_family_candidates`, `agent_intent_family_adoptions`, `agent_accepted_intent_family_provenance`, `agent_action_decisions`, `agent_action_heads`, `agent_decision_selections`, `manager_decision_signing_keys`, `agent_wakeup_claims`, `agent_manager_recheck_results`, `agent_manager_reassessment_results`, `agent_responsibility_rounds` |
| (c) 설계 판단 필요 | 4 | `agent_manager_work_evidence`, `manager_reassign_heads`, `manager_reassign_requests`, `manager_reassign_audit` |
| 일부 열만 (c) | 1 | `agent_message_processing`(lease·generation·attempt 열) |
| 남음 (a) | 23 | 대화 4개와 명령 1개, intent 초안·revision·기각 3개, 접수 영수증·snapshot·연결 5개, 책임 2개, 사건 1개, 재개 약속 1개, heartbeat 1개, 원천 영수증 1개, 연락 4개 |

### 5.4 (c) 로 분류한 migration

migration 은 한 파일에 여러 단계의 객체가 섞여 있어 파일 단위로 나눴다. 대상은 0139~0177 가운데 매니저와 무관한 5개(0159, 0160, 0161, 0162, 0167)를 뺀 34개다. 0051 공용 Case migration 은 세지 않았다.

| 묶음 | 파일 | 줄 수 | SQL 함수 정의 수 |
|---|---|---|---|
| 전부 (c) | 14개: 0141, 0142, 0143, 0146, 0148, 0152, 0156, 0158(claim 의 사람 인계 재시도), 0171, 0173, 0174, 0175, 0176, 0177(미추적) | 1,671 | 26 |
| (c) 설계 판단 필요 | 1개: 0155(재배정, 공용 Case 트리거 2개 포함) | 400 | 8 |
| 일부 (c) | 7개: 0139, 0140(통합 파일), 0147(claim + 공용 Case 전이 규칙), 0153(재판단 목적 + 약속 binding), 0154(재판단 결과 + heartbeat), 0170(반복 접수, 결정 서명에 의존), 0172(회차 + 약속 binding + heartbeat) | 3,467 | 64 |
| 남음 (a)·(d) | 12개: 0144, 0145, 0149, 0150, 0151, 0157, 0163, 0164, 0165, 0166, 0168, 0169 | 1,358 | 21 |

migration 을 '지운다'는 말은 두 가지로 해석할 수 있다. 하나는 새 DROP migration 을 추가하는 것이고, 다른 하나는 배포 전 migration 파일 자체를 고치는 것이다. 이 레포는 2026-10-04 에 '배포한 적 없는' migration 을 통합한 전례가 있다(확인: `0139_manager_conversation_foundation.sql:1-6`). 0139 이후 migration 이 운영(hosted) DB 에 적용됐는지는 이 조사에서 확인하지 않았다. 어느 쪽이든 절 4.2 의 공용 Case 트리거 4개와 `app.restrict_manager_case_update` 본문을 먼저 정리해야 한다.

### 5.5 정리

- 단계 파이프라인 15단계 가운데, 단계 사이를 넘기기 위한 장치(메시지 handoff·settlement, 해석·plan 결과표, 게시 단위, family, 결정 원장, claim, recheck·reassess 결과표, 회차)가 (c) 이며 코드 약 12,100줄, 테이블 19~23개, migration 14~15개 규모다.
- 에이전트 도구(b)가 될 대상은 이미 있는 원천 도구 4개, 초안 작성, Case 갱신, 다음 확인 예약, 빈자리 연락 준비다. 이 중 원천 도구 4개만 지금 커널 도구로 존재한다.
- guard(d)로 남길 대상은 `_candidate` 검증, 재확인 완료·권한 상실·상한 규칙, 재판단 반복·상한 규칙, 정책 snapshot 검사, 접수 SQL guard, 원천 라우팅 SQL, 기록 middleware 다.
- 가장 큰 위험은 코드가 아니라 DB 다. PLAN68 migration 이 공용 Case 테이블에 건 트리거 4개, 공용 Case 전이 함수 재정의, run 큐 claim SQL 의 연락 테이블 참조가 매니저 밖 기능을 함께 깨뜨릴 수 있다(절 4.2 항목 1~3).
