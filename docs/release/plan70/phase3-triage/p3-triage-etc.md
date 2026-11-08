> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# Phase 3 3.1 분류 확정: 다(재설계)·라(보류)·사(외부 조치) 묶음

기준: 브랜치 `codex/plan70-agent-manager`, HEAD `fbb25dc7`, 작성일 2026-10-08. 읽기 전용 조사이며 시험은 실행하지 않았습니다. GitHub 설정은 `gh variable list`로 읽기만 했습니다.

## 요약 표

| 번호 | 초기 분류 | 확정 분류 | 현재 상태(한 줄) | 처리안(한 줄) |
|---|---|---|---|---|
| D-04 | 다 | **가로 변경** | 쓰기(`insert_source_receipt`)와 읽기(`_step`)가 이미 출처를 검증함. 목록 전제가 틀림. 남은 것은 쓰기 쪽 시험 부재와 시험 전용 팩토리 `new_source_receipt` | 쓰기 거절 PG 시험 1개 추가, 팩토리 정리. PLAN_70 6.2에 읽기 쪽 격리 유지 문장 추가 |
| D-05 | 다 | 다 유지 (계획서 누락 3건) | 업무 중지는 DB 트리거 0153이 약속을 닫음(목록 서술은 업무 단위에서 틀림). 책임 중지 API는 없음. `cancel_wakeup`은 시험만 부름 | 6.6·7.3·8.1 문장 보강. Phase 3에서 `.env.example`에 `MANAGER_RESPONSIBILITIES_ENABLED=false` 1줄. 코드 차단 불필요 |
| D-06 | 다 | 다 유지 (5.6 보강) | `missing_readiness_requirements` 호출 0건. 실제 관문은 `manager_message_worker_configured()`이고 결정 서명 설정을 요구함 | 5.6에 세 결정(호출 여부, `outer_graph` 승격 여부, 관문 설정 목록) 명시 |
| D-27 | 다 | **마로 변경** | 패널 호출 사슬은 그대로. 계획에 화면 이동 작업이 없고 센서(`assistant-surfaces.test.ts`)가 이동을 막음 | 5.7과 7.6 문장 정정. 코드 변경 없음 |
| D-43 | 라 | 라 유지 | 보존 청소 훅은 운영에서 항상 죽은 분기(주입 호출자 0, 구현체 0). 결정 6과 일치 | 코드 변경 없음. M4 선행 조건 문장을 PLAN_68A에 추가 |
| D-46 | 라 | 라 유지 | `agent_soft_memory` purpose를 쓰는 코드 0건 확인됨. 운영에서 purpose 분기까지 닿는 경로가 사실상 없음 | D-43과 함께 M4에서 재사용 또는 DROP 결정 |
| D-21 | 사 | 사 유지 (레포 안 일부 가능) | 두 스크립트가 어느 Dockerfile에도 없고 Job 정의도 없음. 감시 미실행 시 소스가 항상 '정지'로 판정됨 | COPY 2줄, env 문서 2키, 포장 시험을 레포에서 처리. 법령 범위 결정, 시크릿, Job·Scheduler, 배포는 사람 |
| D-38 | 사 | 사 유지 (레포 안 일부 가능) | `NEXT_PUBLIC_OAUTH_PROVIDERS`가 ARG·build-arg에 없어 운영 번들에 버튼 0개 | Dockerfile·워크플로·장부·센서를 레포에서 처리. 카카오 콘솔과 GitHub 변수 등록은 사람(콘솔이 먼저) |
| D-40 | 사 | 사 유지 | `production`에 변수 2개뿐. 기본값 없는 필수 36개 누락(파생 19, 직접 15, 겸용 2) | 레포 변경 없음. 보고서 문장으로 사람에게 전달 |

판정 요약: 확정 분류가 바뀌는 항목은 D-04(다 → 가)와 D-27(다 → 마) 둘입니다. 어느 항목도 Phase 3에서 코드로 임시 차단할 필요는 없습니다(근거는 D-05 절). PLAN_70에 추가할 문장은 맨 끝 '계획서 보강 문장 모음'에 모았습니다.

## D-04 출처 검증이 실제 경로에 없음 (초기 분류 다)
- 현재 상태: 목록의 전제가 HEAD에서 맞지 않습니다. 실제 영수증 생성 경로가 이미 출처를 검증합니다.
  - 쓰기: `insert_source_receipt`(`src/infrastructure/persistence/source_event_receipts.py:107-108`)가 INSERT 전에 `is_supported_receipt_source(source)`를 호출하고, 미지원 출처는 `InvalidValue("this source does not publish manager receipts")`로 거절합니다. 호출처 3곳(`src/infrastructure/api/finance.py:1666`, `:1874`, `src/infrastructure/api/schedules.py:2736`)은 상수 `MENU_COSTS_SOURCE`, `SALES_SOURCE`, `SCHEDULE_VACANCY_SOURCE`만 넘깁니다.
  - 읽기: `_step`(`src/application/use_cases/consume_manager_source_events.py:103-113`)이 미지원 출처를 `unsupported_source`로 격리합니다. 시험이 있습니다(`test/unit/application/test_consume_manager_source_events.py:163-173`, `test/integration/test_manager_source_inbox_pg.py:358`).
  - DB는 형식(`^[a-z]...\.[a-z]...$`)만 검사합니다. 알 수 없는 출처를 읽기 실패 대신 격리하려는 의도적 설계입니다(`src/infrastructure/persistence/migrations/0150_source_event_receipts.sql:10-13` 주석).
  - 행 복원 `_decode`(`src/infrastructure/persistence/manager_source_event_store.py:84`)는 검증하지 않고 생성자를 직접 부릅니다. 이것이 맞습니다. 이미 저장된 행의 미지원 출처는 읽은 뒤 `_step`이 격리해야 하기 때문입니다.
  - 남은 사실은 둘입니다. 첫째, `new_source_receipt`(`src/domain/entities/source_event_receipt.py:122`)는 `src/` 호출자가 0건이고 시험 3파일의 `_receipt` 보조(`test_consume_manager_source_events.py:38`, `test_manager_event_mapping.py:54`, `test_source_event_receipt.py:49`)만 부릅니다. 둘째, 쓰기 쪽 거절(`insert_source_receipt`의 미지원 출처)을 직접 재는 시험이 없습니다(`test`에서 해당 문구와 호출 검색 결과가 `test_margin_entry_manager_events_pg.py:124`의 monkeypatch 하나뿐입니다).
- 분류: **변경(다 → 가)**. 이유: 재설계로 얻을 판단이 남아 있지 않습니다. 검증은 이미 있고, 부족한 것은 쓰기 쪽 시험과 사용되지 않는 팩토리 정리입니다. 두 일 모두 Phase 5~7을 기다릴 이유가 없습니다.
- 계획서 확인(PLAN_70):
  - 6.2는 '원천 영수증을 만드는 실제 경로가 출처 검증을 거칩니다(D-04)'라고 적습니다. 이 문장은 이미 참이므로 구현 작업이 아니라 시험 작업입니다. 해결 작업이 비어 있는 것은 아니지만, 6.2가 놓친 위험이 있습니다. Phase 6의 깨우기 use case가 `consume_manager_source_events`를 대체하면 읽는 쪽 검사(`unsupported_source` 격리)가 함께 사라질 수 있습니다. 쓰기 쪽 검사는 남더라도, DB가 출처를 막지 않으므로(위 `0150` 주석) 읽는 쪽 검사는 쓰기 경로를 거치지 않고 들어온 행에 대한 두 번째 방어입니다. **계획서 보강 필요**(아래 문장).
  - 6.2에 추가할 문장 제안: '깨우기 use case는 원천 영수증을 대상 업무에 연결하기 전에 `is_supported_receipt_source`로 출처를 검사하고, 미지원 출처는 run을 만들지 않고 영수증을 `unsupported_source`로 격리합니다. 쓰기 쪽 `insert_source_receipt`의 미지원 출처 거절도 시험으로 고정합니다.'
- 처리안:
  1. Phase 3(가): `insert_source_receipt`가 `"pos.sales"` 같은 미지원 출처에 `InvalidValue`를 내고 `agent_source_event_receipts`에 행을 남기지 않는 PG 시험 1개(RED가 아니라 현 동작 고정). 위치 제안: `test/integration/test_manager_source_inbox_pg.py` 또는 `test_margin_entry_manager_events_pg.py`.
  2. Phase 3 또는 Phase 6: `new_source_receipt` 삭제. 시험 3파일의 `_receipt`가 `SourceEventReceipt` 생성자를 직접 부르게 합니다(Phase 2 명세 a1 §2.3의 '수정만' 지시와 같습니다). `SUPPORTED_RECEIPT_SOURCES`와 `is_supported_receipt_source`는 `insert_source_receipt`와 `_step`이 쓰므로 남깁니다.
  3. 목록 D-04의 서술('실제 경로에 없음')을 정정합니다(마).
- Phase 3 임시 차단: 필요 없습니다. 쓰기 호출처 3곳이 모두 상수 출처이고 쓰기 쪽 검증이 이미 동작합니다. 사용자 피해 경로가 없습니다.
- 확인과 추정: 확인: 위 `파일:줄`을 모두 직접 읽었습니다. 추정: 없음. 시험은 실행하지 않았습니다.

## D-05 중지 요청이 약속을 닫지 못함 (초기 분류 다)
- 현재 상태: 목록의 서술('중지 요청을 받아 약속을 닫는 실행 경로가 없다')은 업무(Case) 단위에서는 틀리고, 반복 책임 단위에서는 맞습니다.
  - 도메인 함수 `cancel_wakeup`(`src/domain/entities/wakeup_commitment.py:217`)은 `src/` 호출자가 0건입니다. 시험만 부릅니다(`test/unit/domain/test_wakeup_commitment.py`, `test_wakeup_claim.py`).
  - 업무 중지·인계는 DB 트리거가 약속을 닫습니다. `POST /v1/manager/cases/{id}/stop`(`src/infrastructure/api/manager.py:2323`) → `ManagerCaseControl.control`(`src/infrastructure/runtime/manager_case_control.py:59`)이 Case lifecycle을 monitoring 밖으로 옮기면, 트리거 `manager_case_cancels_monitoring_wakeup`(`src/infrastructure/persistence/migrations/0145_manager_wakeup_commitments.sql:105`)이 `app.cancel_wakeups_when_case_leaves_monitoring()`(0153의 `0153_manager_reassessment_purpose.sql:47-58`이 최신 본문)로 `purpose IN ('case_monitoring_recheck','case_reassessment')`의 active 약속을 같은 트랜잭션에서 `cancelled`(reason `case_left_monitoring`)로 닫습니다. PG 시험이 있습니다(`test/integration/test_manager_next_check_owner_pg.py:139-160`, takeover 경로).
  - 반복 책임 단위는 중지 경로가 없습니다. 책임을 조회·중지하는 API route가 `src/infrastructure/api`에 없습니다(`src/infrastructure/api/manager.py`의 responsibilit 일치는 import 한 줄뿐, 확인). 책임 상태기계(`src/domain/entities/manager_responsibility.py:88-89`의 `STOP_REQUESTED`, `STOPPED`)와 저장소의 `compare_and_set`(`src/infrastructure/persistence/manager_responsibility_repository.py:192`)은 있으나 부르는 운영 코드가 없습니다. 다만 SQL이 중지된 부모의 회차를 막습니다(`0172_manager_responsibility_rounds.sql:191-197`, 'a stopped or changed parent opens no round').
  - 진행 중인 run에 대한 중지 요청은 그래프 1회 실행이 끝난 뒤에야 반영됩니다(설계 §4.11 5번). Phase 4.4가 다룹니다.
- 분류: **유지(다)**. 해결 작업은 Phase 4.4·4.9, 6.4, 6.6, 7.3, 7.1에 나뉘어 있습니다. 다만 목록의 설명을 '업무 단위는 DB 트리거가 닫고, 책임 단위 중지 경로와 새 확인 약속의 중지 처리가 없다'로 정정해야 합니다(마).
- 계획서 확인(PLAN_70):
  - 6.4: '업무를 중지하면 진행 중인 run의 다음 도구 호출이 거부되고, 그 업무의 재개 약속이 닫힙니다(P7, D-05)'. 시험 문장으로는 맞습니다.
  - 7.1: '중지된 책임은 회차 없음(P7)', 7.3: '책임 조회·중지 API: 중지 CAS(409) ... 중지와 회차가 경합하면 한쪽만 성공'. 설계 §4.7은 '중지하면 반복 약속을 취소하고'라고 적지만 7.3에는 약속 취소 문장이 없습니다.
  - **계획서 누락 3건.**
    1. 6.6('재개 약속 원장에 에이전트 확인 목적을 추가합니다')는 새 목적이 약속 닫기 트리거의 목적 목록에 들어가는지 적지 않습니다. 현재 트리거는 목적 2개만 닫습니다(`0153_manager_reassessment_purpose.sql:55`). 새 목적을 목록에 넣지 않으면 중지한 업무의 새 확인 약속이 active로 남아 P7을 어깁니다. 추가할 문장: '6.6 migration은 `purpose` CHECK와 `app.cancel_wakeups_when_case_leaves_monitoring()`의 목적 목록에 새 목적을 함께 넣고, 업무를 중지·인계하면 새 목적의 active 약속이 0개가 되는 PG 시험을 둡니다(`test_manager_next_check_owner_pg.py:139` 방식).'
    2. 7.3에 약속 취소가 빠졌습니다. 추가할 문장: '책임 중지가 성공하면 같은 트랜잭션에서 그 책임의 반복 확인 약속을 `cancelled`로 닫고(reason `responsibility_stopped`), 닫은 뒤 tick이 회차를 열지 않는 PG 시험을 둡니다.'
    3. 8.1·8.3이 '공용 Case 트리거 4개'를 한꺼번에 정리 대상으로 적습니다. 그 4개 중 `manager_case_cancels_monitoring_wakeup`은 중지·인계가 약속을 닫는 유일한 DB 장치이고, 약속 원장 테이블은 23개 유지 목록에 남습니다(설계 §4.8). r5 §4.1 15행은 이 트리거를 'DB guard로 남는다'고 적고 §4.2 1번은 4개를 모두 먼저 지우라고 적어 증거 문서끼리 어긋납니다. 추가할 문장: '8.1 시험에 `manager_case_cancels_monitoring_wakeup`을 지운 뒤에도 중지가 active 약속을 닫는다는 단언을 넣거나, 이 트리거만 8.3에서 지우지 않는다고 명시합니다.'
- Phase 3 임시 차단: **코드 차단은 필요 없습니다.** 근거: (a) 운영에서 매니저 메시지 접수는 열리지 않습니다(`MANAGER_RUN_ADMISSION=dev`가 운영에서 기동 실패: `src/infrastructure/composition/parts.py:907-913`, `.env.example:73-79` 주석, r2 §4.1 첫 행). (b) 책임 접수는 `MANAGER_RESPONSIBILITIES_ENABLED`가 켜져야 하는데(`src/infrastructure/composition/parts.py:1192`, `_flag_enabled`는 기본 꺼짐 `:935-936`) 이 키는 `deploy/`, `.github/`, `.env.example` 어디에도 없습니다(`git grep` 확인). 따라서 중지할 수 없는 책임이 운영에서 만들어질 수 없습니다. 그래도 한 줄은 권장합니다. `.env.example`의 96행 부근(`MANAGER_SOURCE_EVENTS_ENABLED` 위)에 `MANAGER_RESPONSIBILITIES_ENABLED=false`와 주석 '책임 조회·중지 API(PLAN_70 Phase 7) 전에는 켜지 않는다'를 둡니다. 이 줄은 Phase 1 기준선의 기존 실패 `test_env_key_parity.py`(8.1절, 이 키가 `.env.example`에 없어 실패)도 함께 고칩니다. 센서는 키 존재만 보므로 값은 `false`여도 됩니다(`test/harness/test_env_key_parity.py:_documented_keys`, 확인).
- 처리안: 위 누락 3건을 PLAN_70에 반영하고, `.env.example`에 키 1줄을 Phase 3에서 추가합니다. `cancel_wakeup` 함수는 Phase 6에서 중지 use case가 쓰게 하거나(트리거를 지우는 경우), 트리거가 남으면 Phase 8에서 지웁니다.
- 확인과 추정: 확인: 위 `파일:줄`을 직접 읽었습니다. 추정: 운영 배포에서 `MANAGER_RESPONSIBILITIES_ENABLED`가 꺼져 있다는 점은 레포의 배포 설정에 키가 없다는 사실에서 도출했습니다. hosted Cloud Run의 실제 환경 변수는 읽지 못했습니다. 시험은 실행하지 않았습니다.

## D-06 readiness 평가기 호출 없음 (초기 분류 다)
- 현재 상태: 결함이 HEAD에도 그대로 있습니다(Phase 2에서 이 함수는 건드리지 않았습니다).
  - `missing_readiness_requirements`(`src/domain/services/capability_catalog.py:408`)는 `src/` 호출자가 0건이고 `test/unit/domain/test_capability_catalog.py:110`(mon03 대상)만 부릅니다.
  - mgr01의 요구 목록은 `("runtime_artifact", "manager_sources", "manager_consumer")`입니다(`capability_catalog.py:156`). `manager_sources`와 `manager_consumer`를 '충족'으로 표시하는 코드가 없습니다(`git grep` 확인). 이름이 가리키는 단계 consumer는 Phase 8에서 지워지므로 요구 이름 자체가 낡습니다.
  - 실제 개방 관문은 이 목록이 아니라 `manager_message_worker_configured()`입니다(`src/infrastructure/composition/parts.py:939-952`). 호출처: 대화 접수 개방(`src/infrastructure/api/main.py:370`, `parts.py:723`), 재확인·메시지 조립(`parts.py:1294`, `:1317`, `src/infrastructure/composition/runtime.py:1569`). 이 함수는 `MANAGER_DECISIONS_ENABLED`와 `MANAGER_DECISION_VALIDATION_KEYS_JSON`을 요구합니다(`parts.py:918-932`). 설계 §5가 결정 서명(HMAC)을 쓰지 않는다고 했으므로, 새 경로에서도 이 관문이 서명 키를 요구하면 새 경로가 불필요한 설정에 막힙니다.
  - `src/infrastructure/runtime/artifacts.py:283-300`의 `validate_readiness`는 `agent_run_enabled`(결정 방식에 `outer_graph` 포함, `capability_catalog.py:96-98`)인 capability에만 `runtime_artifact`와 `active_sensor` 요구를 강제합니다. mgr01은 `typed_model`, `bounded_inner_agent`만 가져(`:153`) 대상이 아닙니다.
- 분류: **유지(다)**, 단 5.6의 문장이 너무 짧아 해결 작업으로 부족합니다.
- 계획서 확인(PLAN_70): 5.6 '`mgr01` readiness 평가를 새 경로 기준으로 정합니다(D-06)'. 5.8 '플래그로 새 경로를 선택합니다'. **계획서 보강 필요.** 5.6이 정하지 않은 결정이 셋 있습니다.
  1. 평가기를 부를지, 지울지. 현재 개방 관문이 `manager_message_worker_configured()` 하나로 동작하므로, 두 번째 평가기를 만들면 관문이 둘이 됩니다(메모리 '한 스위치가 두 일을 켠다'와 같은 모양).
  2. mgr01을 `outer_graph` 목록에 올릴지. 올리면 `test/unit/infrastructure/test_capability_catalog_parity.py:46-53`이 mgr01에 `active_sensor` 요구와 등록된 sensor를 요구하고(`CapabilitySensorRegistry`는 `AGENT_RUN_CAPABILITY_IDS` 전체로 만들어짐, `src/infrastructure/kernel/capability_sensors.py:279-291`), `validate_readiness`(`parts.py:156`)가 운영 `RUNTIME_ARTIFACT_MANIFEST_JSON`의 mgr01 항목이 없으면 기동을 실패시킵니다. 올리지 않고 staged 승인(`STAGED_ADMISSION_CANDIDATES`, `capability_catalog.py:396`)을 유지하면 이 둘이 필요 없습니다.
  3. `manager_message_worker_configured()`가 새 경로에서 무엇을 요구할지. 결정 원장을 지우는 5.10·Phase 8 이후에는 `MANAGER_DECISIONS_ENABLED`, `MANAGER_DECISION_VALIDATION_KEYS_JSON`을 빼야 합니다.
  - 5.6에 추가할 문장 제안: '5.6 mgr01 readiness: (a) `manager_message_worker_configured()`를 새 경로의 단일 개방 관문으로 두고 결정 서명 설정(`MANAGER_DECISIONS_ENABLED`, `MANAGER_DECISION_VALIDATION_KEYS_JSON`)을 새 경로 선택 시 요구하지 않게 합니다. (b) mgr01은 `outer_graph`에 올리지 않고 staged 승인을 유지하며, 올리기로 바꾸면 `active_sensor` 요구, sensor 등록, 운영 manifest 항목을 같은 커밋에서 함께 추가합니다. (c) `missing_readiness_requirements`와 mgr01의 `manager_sources`·`manager_consumer` 요구는 호출처를 만들지 않으면 지우고, 시험(`test_capability_catalog.py:110`)은 mon03 대신 남은 capability로 옮깁니다.'
- 처리안: Phase 5.6에서 위 세 결정을 확정하고 시험으로 고정합니다(관문 시험은 `test/unit/infrastructure/test_manager_conversations_composition.py:72-83`처럼 설정 키마다 빠지면 닫히는지 단언하며, 이 시험의 `_WORKER_ENV`가 결정 서명 키도 고정하므로 관문을 바꿀 때 함께 고칩니다). Phase 3에서 할 일은 없습니다.
- Phase 3 임시 차단: 필요 없습니다. 이 항목은 공백이 있어도 사용자 피해로 이어지지 않습니다. 개방 관문 `manager_message_worker_configured()`가 코드로 동작하고 mgr01은 운영에서 staged로 닫혀 있습니다.
- 확인과 추정: 확인: 위 `파일:줄`을 직접 읽었습니다. 추정: mgr01을 `outer_graph`에 올리면 운영 기동이 manifest 항목을 요구한다는 결과는 `parts.py:135-160`과 `artifacts.py:283-300`을 읽고 도출했습니다. 실행해 보지 않았습니다. 시험은 실행하지 않았습니다.

## D-27 BFF 고아로 본 호출이 화면 이동으로 바뀔 위험 (초기 분류 다)
- 현재 상태: 위험의 전제는 HEAD에도 있으나, 이것은 결함이 아니라 '미래 변경이 호출처를 없앨 수 있다'는 경고이며 Phase 2에서 모양이 바뀌지 않았습니다.
  - 호출 사슬: `AssistantPanel`(`web/components/assistant/AssistantPanel.tsx:142`) → `askAssistant`의 `fetch('/api/assistant/conversation')`(`web/lib/assistant-transport.ts:146`) → BFF(`web/app/api/assistant/conversation/route.ts:13`) → 백엔드 `POST /v1/assistant/conversations`(`src/infrastructure/api/assistant.py:233`). 웹 호출처는 이 패널 하나입니다(`git grep` 확인).
  - 패널은 `AppShell`만 올립니다(`web/components/AppShell.tsx:186`). `AgentOwnerShell`은 패널을 올리지 않는다고 적고(`web/components/AgentOwnerShell.tsx:8-9`) 쓰는 화면은 `/manager`, `/manager/work`, `/manager/context` 3개뿐입니다(`web/app/manager/page.tsx:3`, `work/page.tsx:4`, `context/page.tsx:4`).
  - 이미 이동을 막는 센서가 있습니다. `web/lib/assistant-surfaces.test.ts:95-113`이 `AppShell`의 패널 렌더, `AgentOwnerShell`의 패널 부재, `AgentOwnerShell` 사용 화면이 정확히 위 3개임을 고정합니다. 패널 화면을 `AgentOwnerShell`로 옮기면 이 시험이 실패합니다. 브라우저 spec `e2e/tests/assistant-panel.spec.ts`도 있습니다.
  - 맡긴 일 상세 `/cases/[caseId]`는 `AppShell`을 씁니다(`web/app/cases/[caseId]/page.tsx:4,58`). 따라서 매니저 흐름의 업무 상세에서도 패널이 계속 뜹니다.
- 분류: **변경(다 → 마)**. 이유: PLAN_70의 어느 Phase도 화면을 `AppShell`에서 `AgentOwnerShell`로 옮기는 작업을 포함하지 않습니다. 따라서 '재설계로 해결할 결함'이 없고, 필요한 것은 5.7 문장을 실행 가능한 확인으로 바꾸는 계획서 정정입니다. 코드 변경은 없습니다.
- 계획서 확인(PLAN_70): 5.7은 '웹 계약: 접수 결과 복원이 결정 ID 없이 동작합니다. 대화 패널을 옮길 때 호출이 사라지지 않는지 확인합니다(D-27)'입니다. 앞 문장은 5.10·5.11과 이어지지만, 뒤 문장은 '옮기는 작업'이 계획에 없어 확인할 대상이 없습니다. **계획서 보강 필요(문장 정정).** 추가할 문장: '5.7 확인: 이 Phase는 `AppShell` 화면을 `AgentOwnerShell`로 옮기지 않습니다. `web/lib/assistant-surfaces.test.ts`(AgentOwnerShell 사용 화면 3개 고정)와 `e2e/tests/assistant-panel.spec.ts`가 변경 없이 통과하면 D-27을 닫습니다. 화면을 옮기기로 바꾸면 같은 커밋에서 `/v1/assistant/conversations`의 웹 호출처를 다시 세고, 0이면 `ASSISTANT_CONVERSATION` 플래그와 BFF를 함께 정리합니다.'
- 함께 확인할 계획서 항목: 7.6('웹: 책임 상세 화면과 중지 버튼')이 새 화면이 쓸 셸을 정하지 않습니다. `AgentOwnerShell`을 쓰는 새 화면을 `/manager/**`에 추가하면 `assistant-surfaces.test.ts:107-112`의 3개 고정 목록이 실패하므로, 7.6에 '셸 선택과 센서 목록 갱신'을 한 줄 넣는 편이 안전합니다.
- 처리안: 계획서 5.7과 7.6 문장 정정(마). Phase 3에서 코드 변경 없음.
- Phase 3 임시 차단: 필요 없습니다. 사용자 피해가 없고 센서가 있습니다.
- 확인과 추정: 확인: 위 `파일:줄`을 직접 읽었습니다. 추정: 7.6의 새 화면이 `AgentOwnerShell`을 쓸 가능성은 현재 계획서에 셸 지정이 없어서 추정입니다. 시험은 실행하지 않았습니다.

## D-43 soft memory 보존 청소 훅에 구현체가 없음 (초기 분류 라)
- 결정 6의 내용(확인): PLAN_70 §0.3 6행은 '이 계획에서는 남깁니다. PLAN68 M4 착수 때 매니저 기억 저장소로 다시 쓸지 정합니다'(`docs/plans/PLAN_70_autonomous_manager_agent.md:46`)입니다. 설계 §6 6행은 이유를 '제안 → 승인 구조가 이미 있습니다. 반면 공용 테이블에 연결된 트리거 3개가 지금도 실행되므로 계속 둘 경우 그 비용을 알고 둡니다'로 적고(`docs/design/autonomous-manager-agent-design-20261007.md:201`), §4.3은 이 계획의 기억 읽기를 `agent_store`로 구현한다고 정합니다(같은 파일 90행). Phase 2는 이 결정대로 표 3개를 남겼고 시험이 고정합니다(`test/integration/test_plan70_phase2_dropped_db_objects_pg.py:57-76`의 `_KEPT_TABLES`에 `agent_soft_memories`, `agent_soft_memory_events`, `soft_memory_retention_health`).
- 현재 상태: 결함이 HEAD에도 그대로 있고, 줄 번호만 바뀌었습니다.
  - 훅: `run_maintenance_sweeps`가 `retention_sweeper is not None`일 때만 `sweep_expired`를 부르고 실패 증거를 `record_retention_failure`로 남깁니다(`src/infrastructure/runtime/tick_maintenance.py:76-96`). 목록의 `:36-96` 중 호출은 76-84, 실패 기록은 87-96입니다.
  - 주입: `build_tick_runtime(memory_sweeper=None)`(`src/infrastructure/composition/runtime.py:2744`, `:2782`)을 넘기는 운영 호출자가 없습니다(`git grep sweep_expired|memory_sweeper`는 시험 `test/integration/test_tick_runtime.py:239`와 `test/unit/runtime/test_tick_maintenance.py`만 보여 줌). 구현체 클래스도 `src/`에 없습니다. 따라서 운영에서 이 분기는 항상 죽어 있습니다.
  - 표시: `/tick` 응답이 `soft_memory_retention_configured: retention_sweeper is not None`(`runtime.py:3391`)을 내므로 운영에서는 항상 false입니다. 거짓 양성이 아니라 정직한 false입니다(D-20의 `golden_eval_configured`와 다릅니다).
  - 준비 상태 영향 없음: 예전에 이 훅 때문에 운영 `/readyz`가 영구 503이었던 문제는 PLAN_47 B4가 의존을 지워 해소했습니다(`runtime.py:4175-4181` 주석).
  - DB: 청소 함수 `app.expire_soft_memories`(`0041_soft_memory_subject_authority.sql:368`)와 읽기 함수 `app.soft_memory_retention_ready`(`0046_soft_memory_retention_health.sql:168`)는 호출처 0건입니다. 트리거 `initialize_soft_memory_retention_health`(`0046:70`, `tenants` AFTER INSERT)는 테넌트 생성마다 한 행을 넣어 발화합니다.
- 분류: **유지(라)**. 보류가 여전히 맞습니다. 이유: (1) 이 결함은 소비자가 없는 기능의 미연결 부품이며 사용자 피해 경로가 없습니다(훅이 꺼져 있고, 데이터 쓰기도 없습니다: app 롤의 INSERT·UPDATE·DELETE 회수 `0041:482-483`). (2) Phase 5~8 어디도 soft memory를 만지지 않습니다(설계 §4.3 읽기는 `agent_store`, Phase 8 DROP 대상은 매니저 단계 테이블과 공용 Case 트리거 4개로 soft memory와 겹치지 않음). (3) 지금 지우면 결정 6과 PLAN_68B U11이 쓸 구조를 잃습니다. 반대로 지금 배선하면 소비자 없는 청소 작업을 운영에 켜는 일입니다.
- 계획서 확인(PLAN_70): 3.0 표가 '라: PLAN68 M4 착수 전 / D-43, D-46'(`PLAN_70:241`)로 적었고 §0.3·Phase 2 제외 항목(`:152`)과 일치합니다. 빠진 것은 결정이 M4 문서에 연결되지 않은 점입니다. PLAN_68A K14·K15(`docs/plans/PLAN_68A_agent_manager_contracts.md:495`, `:507`)는 'old soft-memory retention sweeper를 살아있다고 가정하거나 이름만 복구하지 않음'(K15 행동)만 적고 '결정 6을 먼저 정한다'는 선행 조건이 없습니다.
  - 추가할 문장 제안(PLAN_68A K14 Dependencies 옆, 또는 PLAN_70 Phase 3 3.6): 'M4 착수 전에 PLAN_70 결정 6을 확정한다. 재사용이면 D-43(`tick_maintenance.py:76-96` 훅의 구현체와 `build_tick_runtime(memory_sweeper=…)` 운영 주입, `soft_memory_retention_ready` 호출)과 D-46(동의 `purpose='agent_soft_memory'`를 쓰는 writer)을 함께 만든다. 삭제이면 트리거 3개(`restrict_soft_memory_approval`, `restrict_soft_memory_consent_update`, `initialize_soft_memory_retention_health`), 함수 10개, 표 3개를 트리거 → 함수 → 표 순서의 DROP migration으로 지우고, 그 전에 hosted DB 행 수를 사람이 확인한다(PLAN_44:641은 미확인).'
- 처리안: 코드 변경 없음. 위 문장을 PLAN_68A에 한 줄 추가하는 문서 작업(마)만 Phase 3에서 할 수 있습니다.
- 확인과 추정: 확인: 호출·주입·구현체 부재는 `git grep`으로 직접 확인했습니다. 추정: hosted DB의 `agent_soft_memories` 행 수가 0이라는 점(PLAN_44:641이 미확인이라고 적고 나도 확인하지 못함)과 M4 착수 시점. 시험은 실행하지 않았습니다.

## D-46 `restrict_soft_memory_consent_update`의 purpose를 쓰는 코드를 확인하지 못함 (초기 분류 라)
- 결정 6의 내용: D-43 절과 같습니다(`PLAN_70:46`, 설계 §6 6행 `:201`). 이 항목은 결정 6이 '남긴다'고 한 트리거 3개 가운데 `consent_records`에 걸린 하나입니다.
- 현재 상태: 목록의 '추정'이 HEAD에서 '확인'으로 바뀝니다.
  - 트리거 함수는 `app.restrict_soft_memory_consent_update()`(`src/infrastructure/persistence/migrations/0041_soft_memory_subject_authority.sql:452`), 트리거는 `consent_records` BEFORE UPDATE(`:478`)입니다. 함수는 `current_user <> 'app'`이거나 이전·이후 `purpose`가 모두 `'agent_soft_memory'`가 아니면 곧바로 반환합니다(`:459-462`). 그 purpose일 때만 '검증된 본인만 철회 가능' 규칙을 적용합니다.
  - `'agent_soft_memory'`를 purpose 값으로 쓰는 곳은 migration 0041의 SQL 함수 안(`:84`, `:188`, `:339`)과 이 트리거(`:460`)뿐입니다. `src/`, `scripts/`, `test/`, `web/`에는 purpose 값으로 쓰는 코드가 0건입니다(`git grep` 확인: 일치는 문자열 `agent_soft_memory`가 아니라 표 이름이거나 문서뿐). 이 purpose의 동의를 만드는 writer는 없고, 그 동의를 소비하던 SQL 함수 5개(`insert_soft_memory_proposal` 등)도 호출처 0건입니다.
  - 트리거가 발화하는 조건: `src/`에는 `UPDATE consent_records`를 쓰는 문장이 없습니다(`git grep` 확인). `0125_consent_upgrade_current_contract.sql`의 UPSERT(`:3-11`)는 일회성 이관이고, view `current_consent_records`의 UPDATE 권한(`:44`)은 `SELECT … FOR SHARE`용이며 app의 직접 변경은 기반 트리거가 거절한다고 적습니다(`:41-43`). 따라서 운영에서 purpose 분기까지 닿는 경로는 사실상 없습니다(추정). 닿더라도 purpose 판정에서 즉시 반환하므로 동작에는 영향이 없습니다.
- 분류: **유지(라)**. 보류가 여전히 맞습니다. 이유는 D-43과 같고, 하나가 더 있습니다. 이 트리거는 공용 표 `consent_records`에 걸려 있지만 다른 purpose에는 아무 일도 하지 않으므로, 두는 비용은 행마다 조건 한 번 확인뿐입니다. Phase 7이 쓰는 직원 연락 승인은 `approval_requests`의 `target_kind`가 `soft_memory`가 아니므로 `restrict_soft_memory_approval`(`0041:448`)도 즉시 반환합니다(`:416`, 확인).
- 계획서 확인(PLAN_70): D-43과 같은 줄(`PLAN_70:241`)이 '라'로 둡니다. 빠진 선행 조건 문장은 D-43 절의 제안 문장 하나로 두 항목을 함께 닫습니다.
- 처리안: 코드 변경 없음. 재사용을 정하면 purpose `agent_soft_memory`의 동의 writer를 만들고(철회 규칙은 이 트리거가 이미 강제), 삭제를 정하면 D-43의 DROP 순서에 이 트리거를 포함합니다.
- 확인과 추정: 확인: purpose 값 사용처 0건, `UPDATE consent_records` 직접 문장 0건. 추정: 운영에서 purpose 분기까지 닿는 경로가 없다는 점(0125 주석에서 도출, 실행해 보지 않음), 운영 DB에 `purpose='agent_soft_memory'` 행이 없다는 점(hosted DB는 읽지 못함). 시험은 실행하지 않았습니다.

## D-21 법령·출처 감시 배치가 실행될 수 없음 (초기 분류 사)
- 현재 상태: 결함이 HEAD에도 그대로 있습니다. Phase 2는 이 두 스크립트를 사용자 결정 P2-Q10에 따라 보류했습니다(PLAN_70 §8.3 '사용자 결정으로 보류한 항목').
  - 두 스크립트는 있습니다: `scripts/workers/run_law_ingest.py`(법제처 → OKF `law_common`), `scripts/workers/run_source_watch.py`(소스 신선도 감시). 어느 Dockerfile에도 COPY되지 않습니다. `deploy/api/Dockerfile:15-30`의 scripts COPY 14줄과 `deploy/local/ingest-worker/Dockerfile:80-84, 97-101`에 두 파일이 없습니다(확인). `scripts/README.md:36-42`가 같은 사실을 적습니다.
  - Cloud Run Job 정의도 없습니다. `git grep`으로 `.github`, `infra`, `deploy`에서 `source-watch`, `law-ingest`를 찾으면 일치가 없고 `LAW_OC`는 `.github/workflows/live-adapter-checks.yml`의 참조뿐입니다(확인). 공고 인입 Job의 정의는 `.github/workflows/backend-deploy.yml:55, 567-590`(Job 배포, Scheduler 생성)에 있어 같은 모양의 선례가 있습니다.
  - 이 두 CLI가 `composition.ingest_corpus`, `ingest_law`, `run_source_watch`, `build_okf_ingest_adapter`의 운영 호출자 전부입니다(목록 서술, 두 스크립트가 import함을 확인). 그래서 지우면 안 됩니다.
  - 사용자에게 보이는 영향이 있습니다. `slo_violated(last_success=None)`은 True를 돌려주므로(`src/domain/agents/value_objects/source_health.py:12-19`), 소스 감시가 한 번도 돌지 않으면 `/tick`에 연결된 `run_source_health_check`(`src/infrastructure/composition/parts.py:1640`)가 매번 소스를 '수집 멈춤'으로 판정합니다. `docs/operations/REMAINING_WORK_20260906.md:996-998`(ext-pub-1)이 이를 출시 차단으로 올렸습니다(근거 문서의 서술이며 운영에서의 실제 경보 표시는 확인하지 못했습니다).
- 분류: **유지(사)**. 이유: 레포 안 변경은 가능하지만 Job, Scheduler, 시크릿, 법령 적재의 출시 범위는 레포 밖이거나 사용자 결정입니다. 다만 분류 안에서 '레포 안' 부분이 큽니다(아래).
- 레포 안에서 할 수 있는 변경(배포 없이 시험으로 확인 가능):
  1. `deploy/api/Dockerfile:27`(`run_sandbox_task.py` 줄) 뒤에 `COPY scripts/workers/run_source_watch.py /app/scripts/workers/run_source_watch.py` 추가. 소스 감시는 소유자 롤 DSN(`STOREOS_SERVICE_DSN` 또는 `STOREOS_MIGRATION_DSN`)만 필요하고 api 이미지로 충분합니다(PLAN_47 §2.1.3이 `--image <api digest>`로 적음, `docs/plans/PLAN_47_app_delivery.md:323`). 법령 적재와 달리 범위 결정이 필요 없어 먼저 할 수 있습니다.
  2. `deploy/local/ingest-worker/Dockerfile:81`(`run_okf_ingest_worker.py` 줄) 뒤에 `COPY scripts/workers/run_law_ingest.py /app/scripts/workers/run_law_ingest.py` 추가. 이 이미지는 OKF 어댑터 조립에 필요한 `src`와 임베딩 환경을 가집니다(`okf-1`이 이 이미지를 지목, `REMAINING_WORK:791`). **조건: 법령 적재를 출시 범위에 넣기로 사용자가 정해야 합니다**(ext-pub-1 본문, `:996`).
  3. `.env.example`에 `LAW_INGEST_TIERS`, `LAW_INGEST_MAX_ARTICLES`를 문서화합니다(`scripts/workers/run_law_ingest.py:71`, `:80`이 읽고 `.env.example`에 0건). 2번을 하면 이 스크립트가 `shipped_scripts_outside_src()`에 들어와(`test/support/deployed_code.py:67-75`) `test/harness/test_env_key_parity.py`가 두 키 누락으로 실패하므로 2번과 같은 커밋에서 합니다(`LAW_OC`, `KP_DATABASE_URL`, `OPENAI_API_KEY`, `OKF_INGEST_TENANT_ID`, `DATABASE_URL`, `STOREOS_SERVICE_DSN`은 이미 있음, 확인). `run_source_watch.py`가 읽는 키는 이미 문서화되어 있어(`.env.example:252-254`) 1번은 추가 문서화가 필요 없습니다.
  4. `scripts/README.md:36-42`의 '⚠️ 이미지에 없다' 두 행과 경고 문단을 1·2번 결과에 맞게 고칩니다(이 문구를 고정하는 시험은 없음, `git grep` 확인).
  5. 시험 추가: `test/unit/deploy/test_recurring_worker_packaging.py:8-15` 모양으로 `Path("scripts/workers/run_source_watch.py").resolve() in {p.resolve() for p in shipped_scripts_outside_src()}`(2번을 하면 `run_law_ingest.py`도). 이 시험이 COPY 누락을 배포 없이 잡습니다. 기존 시험도 함께 걸립니다: `test/unit/deploy/test_gate_scope_covers_the_image.py:60-67`(mypy 범위가 `scripts`를 덮음, `pyproject.toml:110`), `test/unit/deploy/test_executable_bundle_is_image_shared.py`(번들 파일 전부 복사, 추가 COPY는 영향 없음).
  - 주의: `deploy/api/Dockerfile`은 실행 digest 번들 파일입니다(`src/infrastructure/runtime/executable_digest.py:24`). 줄을 더하면 배포 시 계산되는 digest 값이 바뀝니다. 레포에 커밋된 digest 고정값은 없고(`git grep` 확인) 배포가 매번 계산하므로 문제가 되지 않지만, 로컬에서 digest를 고정해 둔 기계가 있으면 다시 맞춰야 합니다(메모리 'executable_digest 핀이 로컬을 깨뜨린다').
  - Job·Scheduler 정의(`backend-deploy.yml`에 `GRANTS_INGEST_JOB`과 같은 블록 추가, Terraform `infra/terraform/modules/runtime/main.tf:112-195`의 Job 목록)는 레포 파일이지만 다음 배포가 실제 리소스를 만들게 하므로 Phase 3 범위에서 제외하고 사용자 승인 뒤에 합니다. 별도 이미지를 쓰는 Job을 늘리면 `test/unit/deploy/test_executable_bundle_is_image_shared.py`의 `_SEPARATE_IMAGE_JOBS` 집합(`:41`, 단언 `:96`)도 함께 바꿔야 합니다.
- 사람이 해야 하는 일(레포 밖): (a) 법령 적재를 출시 범위에 넣을지 결정, (b) `LAW_OC`(법제처 OC 키)를 Secret Manager 항목으로 만들고 배포 배선에 연결(`REMAINING_WORK` okf-2: 로컬 `.env.local`에만 있고 운영 시크릿 목록에 없음), (c) `OKF_INGEST_TENANT_ID` 운영 값 결정(okf-3), (d) Cloud Run Job과 Scheduler 실제 생성(소스 감시는 하루 1회로 충분, PLAN_47 `:326`), (e) 이미지 빌드와 배포, (f) 호스팅 `KP_DATABASE_URL` 접근 확인.
- 사람에게 보고할 문장: '법령 적재(`run_law_ingest.py`)와 소스 감시(`run_source_watch.py`)는 코드가 있으나 어느 배포 이미지에도 들어 있지 않고 실행할 Cloud Run Job도 없습니다. 소스 감시가 돌지 않으면 운영에서 수집 상태가 항상 정지로 판정되므로, 레포 안의 Dockerfile COPY 추가는 제가 하고, 법령 출시 범위 결정, `LAW_OC` 시크릿 등록, Job·Scheduler 생성과 배포는 직접 해 주셔야 합니다.'
- 확인과 추정: 확인: Dockerfile COPY 부재, Job 정의 부재, env 키 누락 2개, `shipped_scripts_outside_src`가 COPY에서 파생됨, 선례 시험의 모양. 추정: 소스 감시 Job의 적정 이미지가 api 이미지라는 점(PLAN_47 문장에서 도출), 법령 적재의 적정 이미지가 ingest-worker 이미지라는 점(REMAINING_WORK 문장에서 도출), 운영 화면의 실제 경보 표시. 시험은 실행하지 않았습니다.

## D-38 운영 로그인 화면에 OAuth 버튼이 0개 (초기 분류 사)
- 현재 상태: 결함이 HEAD에도 그대로 있습니다. 목록의 줄 번호는 조금 어긋나 있습니다.
  - `web/components/OAuthButtons.tsx:27`이 `process.env.NEXT_PUBLIC_OAUTH_PROVIDERS`를 읽고, 빈 값이면 `startableProviders`가 빈 배열을 돌려주어 컴포넌트가 `null`을 그립니다(`:29`). 빈 값 처리는 `web/lib/oauth-providers.ts:59`(`if (!raw) return [];`)입니다. 네이버(`custom-oidc`)는 값에 적어도 버튼이 생기지 않습니다(`oauth-providers.ts:79-88`의 `startableProviders`).
  - 이 키는 `.env.example:144`와 `web/.env.example:36`(=`kakao`)에만 있습니다. 배포 경로에는 없습니다: `deploy/web/Dockerfile:41-44`의 ARG는 `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, `NEXT_PUBLIC_TOSS_CLIENT_KEY` 셋뿐이고, `.github/workflows/web-deploy.yml:198-200`의 `--build-arg`도 같은 셋뿐입니다. `NEXT_PUBLIC_*`는 빌드 시점에 번들에 박히므로 런타임 환경 변수로 되살릴 수 없습니다(Dockerfile 머리말 `:3-6`).
  - 영향: 운영 로그인 화면에는 매직링크만 남습니다. 그런데 매직링크는 기존 사용자 전용(`shouldCreateUser: false`, `web/components/LoginForm.tsx:38`)이므로 신규 점주의 가입 경로가 0개입니다(`REMAINING_WORK_20260906.md:396-400`의 auth-2 검증자 정정).
  - 기존 센서가 이 공백을 못 잡습니다. `test/harness/test_web_env_key_parity.py`는 '웹이 읽는 키 ⊆ `web/.env.example`'만 단언합니다(`:71-77`, 확인).
- 분류: **유지(사)**. 이유: 코드 변경은 5곳 안팎이고 시험으로 고정할 수 있으나, 버튼이 실제로 동작하려면 레포 밖 선행 작업(카카오 provider 활성화, 콜백 주소 등록, GitHub 환경 변수 등록)이 먼저 있어야 합니다. 이 선행 작업 없이 배포하면 버튼이 눌러도 실패하는 화면이 나옵니다(`web/lib/oauth-providers.ts` 머리말 주석이 경고하는 상태).
- 레포 안에서 할 수 있는 변경(파일:줄, 바꿀 내용):
  1. `deploy/web/Dockerfile:44` 뒤에 `ARG NEXT_PUBLIC_OAUTH_PROVIDERS` 추가. `:45-47`의 `ENV` 목록에 `NEXT_PUBLIC_OAUTH_PROVIDERS=$NEXT_PUBLIC_OAUTH_PROVIDERS \`를 추가. `:59-60`(토스 키 검사) 뒤에 `RUN test -n "$NEXT_PUBLIC_OAUTH_PROVIDERS" || (echo "NEXT_PUBLIC_OAUTH_PROVIDERS build-arg is required" >&2; exit 1)`를 추가(빈 값이면 가입 경로 0개의 이미지가 되므로 빌드를 멈춥니다. 같은 이유로 Supabase·토스 키가 이미 이렇게 막혀 있음). `:19-23`의 로컬 빌드 예시에 `--build-arg NEXT_PUBLIC_OAUTH_PROVIDERS=kakao` 한 줄 추가.
  2. `.github/workflows/web-deploy.yml:55` 뒤에 `NEXT_PUBLIC_OAUTH_PROVIDERS: ${{ vars.NEXT_PUBLIC_OAUTH_PROVIDERS }}` 추가. `:72-73`의 필수 이름 목록에 `NEXT_PUBLIC_OAUTH_PROVIDERS` 추가. `:200` 뒤에 `--build-arg "NEXT_PUBLIC_OAUTH_PROVIDERS=${NEXT_PUBLIC_OAUTH_PROVIDERS}" \` 추가. 선택 강화: 토스 키 검사(`:88` 부근 `case`)처럼 `case`로 값의 모양을 검사합니다. 알 수 없는 이름은 번들에서 조용히 버려지고(`oauth-providers.ts:58-71`) `naver`만 적으면 버튼이 0개이므로, 쉼표로 나눈 이름 중 `kakao|google|apple` 하나 이상을 요구하는 것이 안전합니다.
  3. `scripts/ops/emit_github_variables.py:56` 부근 `UNDERIVABLE`에 `"NEXT_PUBLIC_OAUTH_PROVIDERS": "로그인 화면에 그릴 OAuth provider 목록(예: kakao). 콘솔에서 켠 provider 를 사람이 정하므로 Terraform 이 만들 수 없다."`를 추가(20자 이상 이유 필요). 안 하면 `test/unit/deploy/test_github_variable_coverage.py`의 `test_every_workflow_variable_has_a_supplier`가 새 `vars.` 이름 때문에 실패합니다.
  4. 새 센서 `test/unit/deploy/test_web_public_env_reaches_the_build.py`(이름 제안): `web/` 소스가 읽는 `NEXT_PUBLIC_*` 전부(`test_web_env_key_parity.py`의 `_READ` 정규식 재사용)가 `deploy/web/Dockerfile`의 `ARG`와 `web-deploy.yml`의 `--build-arg`에 모두 있는지 단언합니다. 예외는 `NEXT_PUBLIC_MOCK_BILLING` 하나이며 이유('부재가 곧 올바른 운영 동작: 모의결제 숨김', `REMAINING_WORK:550`)를 등재합니다. 1~3을 하기 전에 먼저 써서 `NEXT_PUBLIC_OAUTH_PROVIDERS` 누락으로 실패하는 것을 확인(RED)한 뒤 고칩니다. 대조 시험으로 '예외 목록에 없는 가짜 키를 넣으면 잡는다'를 함께 둡니다(빈 집합 통과 방지, 메모리 '빈 표가 거짓 초록을 가린다').
  5. 문서: `docs/operations/REMAINING_WORK_20260906.md:546-550`(web-wire-4)의 상태를 갱신합니다(Phase 3의 3.7).
- 배포 없이 시험으로 확인되는 범위: 4번 센서가 ARG와 `--build-arg`의 존재를, 3번이 변수 목록 장부를 잽니다. 여기까지는 `uv run pytest test/unit/deploy`로 확인됩니다. 한 단계 더 확인하려면 로컬 `docker build --file deploy/web/Dockerfile --build-arg NEXT_PUBLIC_OAUTH_PROVIDERS=kakao ...`로 이미지를 만들고 번들 안의 '카카오로 시작하기' 문자열을 찾을 수 있습니다(선택, 실행 시간이 긺). 확인되지 않는 범위: GitHub 환경 변수 값이 실제로 등록됐는지, 카카오 콘솔 설정이 맞는지, 배포된 로그인 화면에 버튼이 보이는지.
- 사람이 해야 하는 일(레포 밖, 순서가 중요): (a) 카카오 provider를 인증 콘솔에서 켜고 카카오 개발자 콘솔에 콜백 주소를 등록합니다(`GCP_ENVIRONMENT_STATUS.md:35`는 이 등록을 '아직 안 했다(PLAN_63 Phase A 미완)'고 적고, `PLAN_49_mypaiso_frontend.md:1147`은 켜기 전에 변수를 채우면 버튼이 실패한다고 적음). (b) 그 뒤에 GitHub `production` 환경 변수 `NEXT_PUBLIC_OAUTH_PROVIDERS=kakao`를 등록합니다. 레포 변경을 먼저 합치고 변수를 등록하지 않으면 다음 web 배포가 첫 검증 단계에서 멈춥니다. (c) web 배포를 실행하고 `/login`에 버튼이 보이는지 눈으로 확인합니다. 카카오의 이메일 필수 동의는 비즈 앱 심사가 필요하고 사용자가 보류했다는 점(auth-2)은 별건입니다.
- 사람에게 보고할 문장: '운영 로그인 화면에는 OAuth 버튼이 하나도 안 나옵니다. 배포 빌드가 `NEXT_PUBLIC_OAUTH_PROVIDERS`를 이미지에 넣지 않기 때문입니다. Dockerfile·워크플로 수정과 시험은 제가 하겠지만, 카카오 콘솔 설정과 GitHub `production` 환경 변수 등록은 직접 해 주셔야 하고, 변수는 콘솔 설정이 끝난 뒤에 등록해야 합니다.'
- 확인과 추정: 확인: ARG/build-arg 누락, 센서 한계, UNDERIVABLE 연동 시험. 추정: web-wire-2(OAuthButtons 재작성)와 겹쳐 일부가 재작업될 수 있다는 근거 문서의 판단(`REMAINING_WORK:550`)은 읽었으나 PLAN_63 Phase C의 실제 일정은 확인하지 못했습니다. 이 키가 환경 변수 방식으로 남는 한 ARG 추가는 재작업되지 않는다고 봅니다(추정). 시험은 실행하지 않았습니다.

## D-40 지금 상태에서는 배포가 첫 검증에서 멈춤 (초기 분류 사)
- 현재 상태: 결함이 HEAD와 현재 GitHub 설정에서도 그대로입니다. GitHub 설정은 읽기 전용 명령 `gh variable list`로 2026-10-08에 직접 읽었습니다(확인).
  - GitHub `production` 환경 변수는 `GCP_PROJECT_ID`(=`retired-project`, 2026-07-13 등록)와 `GCP_REGION` 2개뿐이고, 저장소 수준 변수는 0개입니다.
  - 배포 워크플로 두 개(`.github/workflows/backend-deploy.yml`, `web-deploy.yml`)가 `vars.`로 참조하는 이름은 60개입니다. 같은 줄에 `|| '기본값'`이 없어 비어 있으면 안 되는 이름은 37개이고, 그중 `production`에 실제로 있는 것은 `GCP_PROJECT_ID` 하나라서 36개가 없습니다. 이 36개 가운데 Terraform 출력에서만 파생되는 것이 19개, 사람이 값을 정해야 하는 것이 15개, 둘 다 가능한 것이 2개(`OUTBOX_DISPATCH_ENDPOINT`, `STOREOS_API_URL`)입니다(`scripts/ops/emit_github_variables.py`의 `derive()`와 `UNDERIVABLE`로 분류, 확인).
  - 사람이 값을 정해야 하는 15개 전부: `PLAN40_ENABLED_FEATURE_FLAGS`, `RUNTIME_ARTIFACTS_JSON`, `RUNTIME_BASELINE_ROUTES_JSON`, `RUNTIME_LIVE_DEPENDENCY_PROBES_JSON`, `SANDBOX_*` 4종, `LANGFUSE_OTLP_*` 3종, `GCP_OKF_INGEST_TENANT_ID`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, `NEXT_PUBLIC_TOSS_CLIENT_KEY`.
  - 멈추는 곳: `backend-deploy.yml:153`의 'Validate immutable production configuration' 단계가 `:158-187`의 필수 이름 목록을 순서대로 보고 첫 번째 빈 이름(`WIF_PROVIDER`, 곧 `GCP_WORKLOAD_IDENTITY_PROVIDER`)에서 `::error::… is required by the protected production environment`로 종료합니다. 목록 안의 `PLAN40_ENABLED_FEATURE_FLAGS`는 `:175`입니다(목록의 `:176`에서 한 줄 이동). 이 값의 예시 17개는 `deploy/gcp/production.env.example:25`에만 켜져 있습니다.
  - 근거 문서: 운영 환경은 한 번도 부팅에 성공한 적이 없습니다(`docs/operations/GCP_ENVIRONMENT_STATUS.md` §1). 이 변수 부족은 `scripts/ops/emit_github_variables.py` 머리말이 2026-09-03에 이미 같은 숫자(변수 51개 중 2개)로 기록한 상태이며, 이후 새 변수가 늘었을 뿐 해소되지 않았습니다.
- 분류: **유지(사)**. 이유: 원인이 레포의 코드가 아니라 레포 밖 상태(Terraform 미적용 인프라, GitHub 환경 변수 미등록, 계정 교체)입니다. 변수를 레포에서 대신 만들 수 없고, 만들어서도 안 됩니다(GitHub 설정 변경은 사람의 판단이 필요한 외부 변경, 이 스크립트의 머리말과 같은 이유).
- 레포 안에서 할 수 있는 변경: **필수 변경 없음.** 선택 사항은 있으나 권하지 않습니다.
  - 선택: 필수 이름 목록 검사(`backend-deploy.yml:158-187`)가 첫 누락에서 멈추므로 36개를 하나씩 고쳐야 알 수 있습니다. 누락을 모아서 한 번에 출력하도록 바꿀 수 있습니다. 그러나 `test/unit/deploy/test_release_target_reachability.py:29`가 `for name in PROJECT_ID REGION` 줄 모양을 고정하고, 어차피 사람은 `emit_github_variables.py`가 만드는 명령으로 한 번에 등록하므로 얻는 것이 작습니다. 대신 위 숫자 계산(읽기 전용)을 보고서에 싣는 것으로 충분합니다.
  - 연동: D-38을 구현하면 필수 이름이 `NEXT_PUBLIC_OAUTH_PROVIDERS` 하나 늘어 사람이 정할 변수가 16개가 됩니다. D-37(`ASSISTANT_CONVERSATION`을 운영 목록에 넣을지)이 정해지면 `deploy/gcp/production.env.example:25`를 같이 고친 뒤 `PLAN40_ENABLED_FEATURE_FLAGS`를 등록하도록 순서를 안내해야 합니다. `test/unit/deploy/test_plan40_flag_deploy_wiring.py`가 목록과 워크플로 배선의 일치를 배포 없이 시험합니다.
- 사람이 해야 하는 일(레포 밖): (a) 인프라 계정·프로젝트 상태 확정: 인계 문서 §2의 절차(새 구글 계정, 결제, 프로젝트 id 결정, Terraform 상태 버킷)가 끝났는지 확인합니다. 현재 `GCP_PROJECT_ID`가 계정 교체 전 프로젝트 `retired-project`로 되어 있으므로, 새 프로젝트가 만들어졌다면 이 값부터 새 id로 바꿔야 합니다(인계 문서 §1이 `retired-project`를 재사용할 수 없다고 적음, 실제 교체 여부는 확인하지 못함). (b) `terraform apply` 후 `uv run python scripts/ops/emit_github_variables.py --out set_github_variables.sh`로 명령 파일을 만들고, 값을 눈으로 확인한 뒤 실행해 파생 가능한 변수를 등록합니다(`GCP_ENVIRONMENT_STATUS.md:154`). (c) 파생할 수 없는 변수는 값을 정해 직접 등록합니다. 스크립트가 stderr로 이유와 함께 목록을 찍습니다. (d) 등록 후 backend·web 배포를 실행하고 검증 단계를 통과하는지 봅니다.
- 사람에게 보고할 문장: '배포 워크플로가 요구하는 GitHub 변수 36개(기본값 없는 것 기준)가 `production` 환경에 없어 배포가 첫 검증에서 멈춥니다. 그중 19개는 Terraform을 적용한 뒤 `scripts/ops/emit_github_variables.py`가 만든 명령으로 등록할 수 있고, 15개는 값을 직접 정해야 하며, 현재 `GCP_PROJECT_ID`가 계정 교체 전 프로젝트 값이라 먼저 확인이 필요합니다. 이 항목은 코드로 고칠 수 있는 결함이 아니라 인프라와 설정 작업이어서 제가 대신할 수 없습니다.'
- 확인과 추정: 확인: 변수 개수와 분류(워크플로 파싱과 `gh variable list` 읽기 전용 호출), 검증 단계 위치. 추정: `GCP_PROJECT_ID` 값이 낡았다는 점(인계 문서의 계정 교체 결정에서 도출, 새 프로젝트가 이미 만들어졌는지는 확인하지 못함). 같은 줄 기본값 판정은 `||` 존재 여부로 했으므로 여러 줄에 걸친 기본값은 놓쳤을 수 있습니다(추정). 시험은 실행하지 않았고 GitHub 설정은 읽기만 했습니다.

## 계획서 보강 문장 모음

PLAN_70 `docs/plans/PLAN_70_autonomous_manager_agent.md`에 넣을 문장입니다. 각 문장의 근거는 해당 항목 절에 있습니다.

| 위치 | 문장 또는 변경 | 항목 |
|---|---|---|
| 3.0 표 | D-04를 '다'에서 '가'로, D-27을 '다'에서 '마'로 옮깁니다. 그러면 다 2건(D-05, D-06), 가 11건, 마 15건입니다 | D-04, D-27 |
| 5.6 | 'mgr01 readiness: (a) `manager_message_worker_configured()`를 새 경로의 단일 개방 관문으로 두고 결정 서명 설정(`MANAGER_DECISIONS_ENABLED`, `MANAGER_DECISION_VALIDATION_KEYS_JSON`)을 새 경로 선택 시 요구하지 않게 합니다. (b) mgr01은 `outer_graph`에 올리지 않고 staged 승인을 유지하며, 올리기로 바꾸면 `active_sensor` 요구, sensor 등록, 운영 manifest 항목을 같은 커밋에서 함께 추가합니다. (c) `missing_readiness_requirements`와 mgr01의 `manager_sources`·`manager_consumer` 요구는 호출처를 만들지 않으면 지우고, 시험(`test_capability_catalog.py:110`)은 남은 capability로 옮깁니다.' | D-06 |
| 5.7 | '이 Phase는 `AppShell` 화면을 `AgentOwnerShell`로 옮기지 않습니다. `web/lib/assistant-surfaces.test.ts`(AgentOwnerShell 사용 화면 3개 고정)와 `e2e/tests/assistant-panel.spec.ts`가 변경 없이 통과하면 D-27을 닫습니다. 화면을 옮기기로 바꾸면 같은 커밋에서 `/v1/assistant/conversations`의 웹 호출처를 다시 세고, 0이면 `ASSISTANT_CONVERSATION` 플래그와 BFF를 함께 정리합니다.' | D-27 |
| 6.2 | '깨우기 use case는 원천 영수증을 대상 업무에 연결하기 전에 `is_supported_receipt_source`로 출처를 검사하고, 미지원 출처는 run을 만들지 않고 영수증을 `unsupported_source`로 격리합니다. 쓰기 쪽 `insert_source_receipt`의 미지원 출처 거절도 시험으로 고정합니다.' (D-04의 '실제 경로가 검증을 거칩니다' 문장은 이미 참이므로 시험 작업으로 읽습니다) | D-04 |
| 6.6 | 'migration은 `purpose` CHECK와 `app.cancel_wakeups_when_case_leaves_monitoring()`의 목적 목록에 새 목적을 함께 넣고, 업무를 중지·인계하면 새 목적의 active 약속이 0개가 되는 PG 시험을 둡니다.' | D-05 |
| 7.3 | '책임 중지가 성공하면 같은 트랜잭션에서 그 책임의 반복 확인 약속을 `cancelled`로 닫고(reason `responsibility_stopped`), 닫은 뒤 tick이 회차를 열지 않는 PG 시험을 둡니다.' | D-05 |
| 7.6 | '새 책임 상세 화면이 쓰는 셸을 정하고, `AgentOwnerShell`을 쓰면 `assistant-surfaces.test.ts`의 화면 목록을 같은 커밋에서 고칩니다.' | D-27 |
| 8.1·8.3 | '공용 Case 트리거 4개 중 `manager_case_cancels_monitoring_wakeup`은 중지·인계가 약속을 닫는 유일한 DB 장치이므로, 지운 뒤에도 중지가 active 약속을 닫는다는 단언을 8.1 시험에 넣거나 이 트리거만 8.3에서 지우지 않는다고 명시합니다.' | D-05 |
| Phase 3 작업 | `.env.example`에 `MANAGER_RESPONSIBILITIES_ENABLED=false`와 '책임 조회·중지 API(Phase 7) 전에는 켜지 않는다' 주석 추가(기존 실패 `test_env_key_parity.py`도 해소) | D-05 |
| Phase 3 작업 | D-04 쓰기 쪽 시험 1개와 `new_source_receipt` 정리 | D-04 |
| Phase 3 작업(사 분류의 레포 안 부분) | D-21 COPY·env 문서·포장 시험, D-38 Dockerfile·워크플로·`UNDERIVABLE`·`NEXT_PUBLIC_*` 빌드 도달 센서 | D-21, D-38 |
| PLAN_68A K14·K15 선행 조건 | 'M4 착수 전에 PLAN_70 결정 6을 확정한다. 재사용이면 D-43(보존 청소 훅의 구현체와 운영 주입, `soft_memory_retention_ready` 호출)과 D-46(동의 `purpose=agent_soft_memory` writer)을 함께 만든다. 삭제이면 트리거 3개, 함수 10개, 표 3개를 트리거 → 함수 → 표 순서의 DROP migration으로 지우고, 그 전에 hosted DB 행 수를 사람이 확인한다.' | D-43, D-46 |

사용자에게 보고할 항목은 D-21, D-38, D-40입니다. 보고 문장은 각 절의 '사람에게 보고할 문장'에 있습니다.
