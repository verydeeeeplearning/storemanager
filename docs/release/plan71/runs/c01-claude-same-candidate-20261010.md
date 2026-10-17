# C01 같은 후보 검증 기록 (Claude, 2026-10-10)

이 기록은 PLAN71 P71-C01(PLAN70 Phase 6 같은 후보 검증·수리)의 결과입니다. 사용자는 2026-10-10 Claude 세션에서 `/goal plan 70~71 작업 진행하자`로 재개를 지시했습니다. 따라서 [중지 인계](../HANDOFF_next_agent_20261010_stopped.md)의 미완성 상태에서 작업을 이어받았습니다.

## 1. 최종 후보

최종 후보는 `p71-claude-c01-cand4`입니다. HEAD `e036b9b1575cd2786ac126712387906d92522945`와 미커밋 변경 207개 파일(`docs/`·`tmp/` 제외)로 구성되며, manifest digest는 `c4c51223088a9af74f2b3e55b869e2ff381771bf07873c2b23fa6103d83d0eb0`입니다. 파일별 sha256은 W의 `tmp/p71-claude-c01-cand4-manifest.json`에 있고, digest는 정렬한 `경로, NUL 문자, sha256, 줄바꿈` 순서로 이은 줄들의 sha256입니다.

후보는 네 번 고정했습니다.
- cand1(200개 파일): 브라우저·PG·플래그 끈 회귀를 처음 통과한 후보입니다.
- cand2: verify:full의 ruff 형식 검사 때문에 시험 파일 3개의 형식만 바꾼 후보입니다.
- cand3: cand2의 verify:full 센서 실패 9건을 고친 후보입니다. verify:full, PG 묶음, 플래그 끈 회귀는 통과했지만, 브라우저 1건이 하네스 lease 때문에 실패했습니다.
- cand4: cand3에서 `e2e/manager/harness.ts`의 lease 값 하나만 바꾼 후보입니다.

§3의 네 실행은 모두 cand4에서 다시 실행한 결과입니다. 앞선 후보의 통과 숫자는 참고로만 남기고 합산하지 않습니다.

## 2. 이번 재개에서 수리한 것

| 문제 | 실제 원인 | 수리 |
|---|---|---|
| 마감 graph PG 시험 `ModelCallBlocked` | 시험 고정 응답이 모델 텍스트로 `None`을 넘겼고, 게이트웨이 계약은 `str`만 받습니다. 생산 usage 검사는 정상입니다 | 시험 fixture의 텍스트를 `""`로 수정했습니다. 기존 composition 시험과 같은 형태입니다 |
| 마감 알림 RED 시험이 없는 helper를 import | 매니저가 꺼져 있을 때 보낸 run 없는 알림을 브리핑이 읽지 못했습니다(PLAN70 6.9 공백) | `manager_deadline_briefing.py`와 `DeadlineNoticeItemDTO`를 추가했습니다. `today()`는 수신자 본인 앞 알림만 읽습니다. Case ID·버전·실행 버튼은 타입에서 금지합니다. 원천 마감일 변경, 공고 TTL, 원천 보존 기한, F06 자격 상실, 같은 사건의 native Case 카드 표시 중 하나라도 해당하면 카드를 만들지 않습니다 |
| 알림함 연결 | 웹이 새 필드를 몰랐습니다 | 생성 타입, 브리핑 가드, `DeadlineNoticeList`를 연결했습니다. 공고 상세는 링크의 `storeId`를 받고, 접근 목록에 없는 매장이면 다른 매장으로 바꾸지 않고 거절합니다 |
| `/v1/manager/activity`·`/questions` 게이트 누락 | Phase 6 새 라우트가 제품 플래그 매핑 밖에 있었습니다 | `MANAGER_CASES_READ`로 매핑하고, 완료 확인 기록 POST는 `MANAGER_CASE_CONTROLS`로 분류했습니다 |
| 웹 센서 3건 | 새 활동 화면의 셸 목록 미등재, 로딩 문구 `aria-busy` 누락, 폰트 서브셋 낡음 | 목록 갱신, `aria-busy` 추가, 서브셋 재생성 |
| 예정 확인의 `ask_owner`가 브라우저에서만 실패 | 실제 tick worker는 claim한 mgr01 agent run을 `created` 상태로 실행합니다. 그런데 자기 run을 멈출 때 `_stop_runs`가 `created`를 실행 전 상태로 보고 즉시 취소하며 lease를 지웠습니다. 따라서 영수증 commit 트리거의 현재 lease 조건이 실패했습니다 | live lease가 있는 `created` run은 즉시 취소하지 않고 중지 요청만 기록합니다. 실제 graph로 `created`·`running` 두 경우를 검사하는 PG 시험(`test_manager_scheduled_question_graph_pg.py`)을 추가했습니다 |
| 브라우저 시험 기대값 | 정본 상태 기계와 다른 기대가 있었습니다. 관찰 중 업무의 '중지' 메뉴, 인수 후 담당자 종류, 진행 중 업무 중지 후 `cancelled`, native 업무의 '관찰 중' 라벨이 해당합니다 | 시험을 정본 규칙에 맞췄습니다. 중지·인수는 `needs_takeover`, 약속 종료, 새 run 0건을 단언합니다. 라벨은 서버 lifecycle에서 고릅니다 |
| verify:full 센서 9건(cand2) | Phase 6 변경이 전체 게이트를 한 번도 지나지 않았습니다 | 아래 표 |
| 브라우저 `agent-activity` 1건(cand3) | 스위트의 첫 메시지 run이 10.03초 걸렸고, 브라우저 하네스의 메시지 lease가 10초였습니다. 따라서 claim이 만료되어 checkpoint에 `IllegalTransition('message processing claim is stale')`이 남았습니다. 같은 실행의 다른 메시지 run은 5.6~5.8초였습니다. 제품 기본 lease는 120초이므로 제품 결함이 아니라 하네스의 시간 설정 문제입니다 | 하네스 lease를 실측 첫 run 시간의 약 3배인 30초로 바꾸고 근거를 주석에 적었습니다. 기대값은 바꾸지 않았습니다 |

cand2의 verify:full 센서 9건은 다음과 같이 고쳤습니다. 기대값을 약하게 바꾸거나 시험을 건너뛴 항목은 없습니다.

| 센서 | 원인 | 수리 |
|---|---|---|
| `test_auto_loaded_context_stays_within_budget` | AGENTS.md와 CLAUDE.md에 날짜별 지시 문단이 쌓여 21,787바이트로 예산 20,000을 넘었습니다 | 두 파일에는 공통 인계로 가는 짧은 안내만 남겼습니다(18,761바이트). 중지 지시 이력은 이미 `HANDOFF_current.md`에 있습니다 |
| `test_the_unchecked_dynamic_list_matches_the_source` | 완료 확인 기록 BFF 경로가 공용 헬퍼에 자리인자로 넘어갑니다 | 같은 헬퍼를 쓰는 대화 경로와 같은 사유로 등재했습니다. 백엔드 경로는 생성 타입이 고정합니다 |
| `test_no_test_reads_a_database_dsn_without_a_default` | 새 PG 시험 3개가 `os.environ[...]`로 DSN을 읽었습니다 | 다른 PG 시험과 같은 기본값을 붙였습니다 |
| `test_ports_does_not_import_entities_at_runtime` | `ports/manager_agent_action_choices.py`가 실행 시점에 entities를 import했습니다 | 타입 전용 import를 `TYPE_CHECKING` 아래로 옮겼습니다 |
| `test_goal_ref_parity` 2건 | native 마감 Case의 목표 `goal:grant-deadline:<원천 UUID>`에 한국어 라벨이 없어 상세 첫 줄에 원문 UUID가 나갔습니다 | 웹에 ID가 붙는 목표용 접두어 표를 추가하고, 센서가 f-string 조각과 접두어 표를 정확히 대조하게 했습니다. vitest RED를 먼저 확인했습니다 |
| `test_scripts_are_runnable[manager_native_oracle.py]` | 스크립트를 단독 실행하면 `scripts` 패키지를 찾지 못했습니다 | 다른 e2e 스크립트와 같이 ROOT를 `sys.path`에 넣었습니다 |
| `test_the_purpose_vocabulary_is_closed_and_owned_by_the_ledger` | 닫힌 목적 어휘에 Phase 6의 `case_agent_followup`이 빠져 있었습니다 | 기대 집합에 추가했습니다. 소유자가 원장 하나라는 단언은 그대로입니다 |
| `test_manifest_covers_every_real_screen` | 새 `/manager/activity` 화면이 QA 화면 목록에 없었습니다 | 제목 '활동 기록'으로 등재했습니다 |

진단 근거는 다음과 같습니다. `ask_owner` 실패는 LangGraph checkpoint의 `__error__`에서 `CheckViolation('agent tool receipt has no committed Case event and result')`를 확인했습니다. 또한 scratchpad의 sitecustomize 진단으로 같은 트랜잭션 안의 run 상태가 `cancelled`이고 lease가 NULL임을 확인했습니다. 진단 장치는 W에 넣지 않았습니다.

## 3. cand4의 실행 결과

| 실행 | 로그(W) | 결과 |
|---|---|---|
| verify:full(PG DSN을 닫힌 포트 `127.0.0.1:9`로 지정, `STOREOS_REQUIRE_PG` 해제) | `tmp/p71-claude-c01-cand4-verify-full.log` | exit 0. ruff 통과, mypy 780개 파일 문제 없음, 백엔드 센서 9032 passed·3440 skipped·1 xfailed(610.95초), 웹 vitest 3441 passed·6 skipped, 모바일 node 시험 6·61 pass, 빌드 뒤 pytest 946 passed | |
| Phase 6 PG 묶음 25개 파일(인계 19개 + 영향 파일 6개) | `tmp/p71-claude-c01-cand4-pg.log` | 173 passed, 800.39초, PYTEST_EXIT=0 | |
| 플래그 끈 옛 경로 회귀 PG 9개 파일 | `tmp/p71-claude-c01-cand4-flagoff-pg.log` | 80 passed, 870.05초, PYTEST_EXIT=0(`MANAGER_AGENT_ENABLED` 해제) |
| 매니저 브라우저 6개 spec(업무 날짜 2026-10-10) | `tmp/plan71-claude-browser-cand4-20261010-093902.log` | 12 passed(seed 1 + 흐름 11), 7.6분, PLAYWRIGHT_EXIT=0 |

앞선 후보의 결과는 참고로만 남깁니다. cand1에서는 브라우저 12 passed, PG 묶음 173 passed, 플래그 끈 회귀 80 passed였습니다. cand3에서는 verify:full exit 0(백엔드 센서 9032 passed), PG 묶음 173 passed, 플래그 끈 회귀 80 passed, 브라우저 11 passed·1 failed(§2의 lease 문제)였습니다.

## 4. PLAN70 6.1~6.9 요구 감사

감사에 인용한 단위 시험 8개 파일은 cand4에서 따로 실행해 90 passed(exit 0, `tmp/p71-claude-c01-cand4-audit-unit.log`), 웹 시험 2개 파일은 17 passed(exit 0, `tmp/p71-claude-c01-cand4-audit-web.log`)였습니다. 같은 시험은 verify:full에도 포함됩니다.

| 요구 | 증거(시험) | 판정 |
|---|---|---|
| 6.1 도구: 다음 확인 예약 300초~366일·미래·monitoring 한정, 결과·완료 계약, 점주에게 묻기, 사람에게 넘기기 | 단위 `test_manager_agent_followup.py`(경계값 299/300/366일/+1초), PG `test_manager_agent_followups_pg.py`(예약 replay·완료 계약·사람 확인 위조 금지), `test_manager_agent_attestations_pg.py`(확인 기록 8건), `test_manager_scheduled_question_graph_pg.py`(실제 graph의 `ask_owner`) | 충족. cand4 PG 173 passed와 감사 단위 90 passed에 포함됩니다 |
| 6.2 due 약속과 원천 영수증이 run을 만들고, 사람이 맡은 업무는 깨우지 않으며, 미지원 출처는 `unsupported_source`로 격리 | PG `test_manager_agent_operational_inputs_pg.py`, 단위 `test_manager_agent_operational_wakeups.py`·`test_source_event_receipt.py`·`test_consume_manager_source_events.py` | 충족. 사람이 인수한 업무에 새 run이 열리지 않는 것은 브라우저 `agent-work-controls`의 인수 흐름(cand4 통과)이 단언합니다 |
| 6.3 반복 행동 한도 초과 시 사람에게 넘김 | PG `test_manager_agent_repeated_action_graph_pg.py`, `test_manager_agent_action_choice_graph_pg.py`, `test_manager_agent_action_choices_pg.py` | 충족. cand4 PG 묶음에 포함됩니다 |
| 6.4 중지하면 다음 도구 호출 거부, 재개 약속 종료 | PG `test_existing_human_control_stops_native_run_even_without_public_run_refs`, `test_agent_stop_mid_graph_pg.py` 3건, 브라우저 `agent-work-controls` | 충족. cand4 PG와 브라우저에 포함됩니다. live lease가 있는 `created` run의 중지 요청은 이번 재개에서 수리했습니다 |
| 6.5 지시 충돌 시 점주에게 묻고 판단 대기 | PG `test_question_is_private_current_decision_wait_and_has_no_fabricated_approval`, `test_manager_scheduled_question_graph_pg.py`(`conflicting_instructions`, `NEEDS_TAKEOVER`, 대기 질문 1건), 브라우저 `agent-owner-question` | 충족. cand4 PG와 브라우저에 포함됩니다 |
| 6.6 원장 목적 추가 migration, 중지·인계 시 새 목적 active 약속 0 | migration 0186 `purpose` CHECK와 취소 함수의 목적 목록, PG followups의 `purpose='case_agent_followup'` active 0 단언 4곳, 단위 목적 어휘 시험 | 충족. migration 0186은 적용된 파일이며 수정하지 않았습니다 |
| 6.7 도구 adapter·깨우기 경로를 플래그로 선택 | 단위 `test_manager_agent_composition.py`, 플래그 끈 옛 경로 회귀 PG 9개 파일 | 충족. 단위 composition 시험(감사 단위 90 passed에 포함)과 cand4 플래그 끈 회귀 80 passed |
| 6.8 활동 기록 API와 웹 화면, 매장 범위와 접수자 열람 규칙 | PG `test_manager_activity_pg.py` 8건, 브라우저 `agent-activity`, QA 화면 목록 | 충족. cand4 PG·브라우저·verify:full의 QA 화면 목록 센서에 포함됩니다 |
| 6.9 마감 점검을 원천 사건으로 기록, 매니저가 꺼져 있으면 단순 알림 | PG `test_manager_agent_deadline_service_pg.py`, `test_manager_deadline_native_graph_pg.py`, `test_grant_deadline_sweep_pg.py`(수신자 브리핑 카드·마감일 변경 철회), 단위 `test_manager_deadline_briefing.py`, 웹 `DeadlineNoticeList.test.tsx` | 충족. 매니저가 꺼진 경우의 단순 알림은 수신자 브리핑의 읽기 전용 카드로 연결했습니다(이번 재개의 수리) |

## 5. 환경 메모

- 브라우저 DB `storeos_dev_plan70_e2e`는 오늘 반복 실행으로 하루 run 한도(100)를 넘겨 `quota_denied`가 났습니다. 따라서 기존 DB를 `storeos_dev_plan70_e2e_claude_used_20261010`으로 이름만 바꿔 보존했습니다. 다음으로 같은 이름의 새 DB를 만들고 migration 191개, checkpointer, 기준선 3행(합성 테넌트, 성수점, 테넌트 전체 점주), `seed_manager_demo.py`를 적용했습니다. cand4 브라우저 전에도 같은 이유로 한 번 더 같은 절차를 적용했고, 이전 DB는 `storeos_dev_plan70_e2e_claude_used2_20261010`으로 보존했습니다. 보존 대상 DB 두 개(`storeos_dev_plan68_e2e`, `storeos_dev_plan70_e2e_preserved_20261010`)는 건드리지 않았습니다.
- Windows Git Bash의 `TZ=Asia/Seoul date`는 UTC 날짜를 냅니다. 따라서 브라우저 업무 날짜는 Python으로 계산했습니다.
- hosted DB, 외부 발송, push, PR, 배포는 하지 않았습니다.

## 6. C01 판정

PLAN71 P71-C01의 수용 기준(같은 후보의 exit code·전체 요약·PG/브라우저/전체 게이트·요구별 증거)을 cand4에서 모두 얻었습니다. 따라서 실행 대장에서 P71-C01을 `accepted`로 바꾸고 `phase6_candidate_guard`를 해제합니다. 결과는 실제 로컬 PG, 실제 graph, 고정 모델 응답으로 얻었으며 모델 품질이나 실제 공급자 연결의 증거가 아닙니다. 커밋은 아직 하지 않았습니다.
