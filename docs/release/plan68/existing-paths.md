# PLAN68 기존 경로와 C01/Q01 실측 기준선

작성 2026-10-03 KST. 대상은 HEAD 4a1712377e071e781c706c2e06f3a57ae63c3241 및 그 위의 공유 작업 트리다. clean commit 검증이 아니다. 최초 git status는 NUL 형식으로 433개 변경/미추적 항목을 기록했다. 원본·잠금 파일 해시·소스 fingerprint·비밀을 제외한 환경 메타데이터는 [baseline.json](baseline.json)을 따른다.

## 1. 수행한 검증

| 실행 | 실측 결과 | 해석 |
|---|---|---|
| awaiting_impl 전체 수집 | exit 2, 8,592 deselected, collection error 1건 | 동시에 작성 중인 test/unit/domain/test_manager_conversation_contracts.py가 아직 없는 src.domain.entities.manager_conversation을 import. RED 인벤토리를 0이라고 판정할 수 없음 |
| 기존 domain/runtime/harness 6파일 | exit 0, 91 passed, pytest 2.32초 | 기존 ManagerCase·runtime contract·automation scheduler·clean architecture·shared DB lock 센서 범위만 통과 |
| 로컬 환경 확인 | Docker local desktop-linux 응답. 127.0.0.1:5433/5434 TCP 닫힘 | PostgreSQL fixture를 실행할 준비가 되지 않음. 실 RLS·schema·checkpointer 미검증 |

실행 원본은 [수집 로그](evidence/qa-baseline-awaiting-impl.log), [수집 실행 메타데이터](evidence/qa-baseline-awaiting-impl.json), [국소 로그](evidence/qa-baseline-focused.log), [국소 JUnit](evidence/qa-baseline-focused.xml), [국소 실행 메타데이터](evidence/qa-baseline-focused.json)에 있다. 종료코드를 각각 보존했다. 수집 실패를 고치려고 다른 에이전트의 RED 파일을 수정하지 않았다.

두 pytest 명령은 uv run --frozen --no-sync --no-env-file로 실행했다. STORE_OS_LIVE_TESTS=0, QA_AGENT_LIVE=0, PYTEST_ADDOPTS 빈 값인 별도 shell에서 실행했으며 .env를 적재하지 않았다. DB fixture 실행·reset·migrate·seed·컨테이너 기동·외부 provider 호출은 하지 않았다. 광범위 전체 테스트는 통합 담당자가 묶음 끝에 직렬 실행한다.

## 2. 현재 존재하는 재사용 자산

| 영역 | 실제 경로·심볼 | 확인한 계약/제약 | P68 연결 |
|---|---|---|---|
| 대화 조회 | src/infrastructure/api/assistant.py; web/lib/assistant-transport.ts; web/components/assistant/AssistantPanel.tsx | 현재 단발 조회/화면 문맥. 브라우저 대화 이력만으로 영속 위임을 주장하지 않음 | K03/K04/U03/U04 |
| 업무 권위 | src/domain/entities/manager_case.py; test/unit/domain/test_manager_case.py | goal_ref, next_check_at, 근거·완료 계약·scope·상태 전이. 관련 기존 시험 통과 | K01/K04/K11 |
| 책임 제어 | src/infrastructure/runtime/manager_case_control.py | 기존 Case/run/approval/outbox 제어 접합부. 새 부모 책임 제어를 이미 제공한다는 뜻 아님 | K10 |
| 자동화 등록 | src/infrastructure/api/automation.py::_validate_shape | schedule/event 지원. goal automation은 명시 거부 | K05~K08 |
| 기존 예정 발화 | src/infrastructure/runtime/automation_scheduler.py::AutomationScheduler.run_once | cron 분 단위 event key, tenant 분리, AutomationEventWorker.handle로 전달. 현재 Case next_check 소비자로 확인한 것은 아님 | K05/K06 |
| 실행 진입점 | scripts/workers/run_automation_scheduler.py::main | 조립·provisioning 후 run_once. 실패와 미구성 종료코드가 분리됨. 이 기준선에서 실제 실행하지 않음 | K06/K18 |
| feature flag | src/infrastructure/api/feature_flags.py | absent/malformed/미등록은 disabled. MANAGER_CASES_READ/BRIEFING_READ/CONTROLS, AUTOMATION_GRAPH_RUNS, ASSISTANT_CONVERSATION 등이 실제 이름 | K01/K18 |
| 원가·판매 입력 | src/infrastructure/api/finance.py | /v1/finance/menu-costs, /v1/finance/sales-entries, 별도 margin-observations | K07/U09/Q03/Q04 |
| 소스 schema | src/infrastructure/persistence/migrations/ | 최초 snapshot 소스 head 0138_return_approved_selection.sql | K02; 실제 DB 적용 head는 별도 조회 필요 |
| pytest 안전 가드 | test/conftest.py; test/harness/test_shared_db_single_session.py | PG fixture가 파괴적 초기화 전 advisory lock. 이번 정적 센서만 실행, PG fixture는 호출하지 않음 | Q01/Q02 |
| 실제 로컬 웹 | playwright.live.config.ts; e2e/live/harness.ts | 별도 DB/서버·초기화가 필요. 이번 기준선에서 실행하지 않음 | Q04 |

src/infrastructure/runtime, src/application/automations, scripts/workers의 제한된 검색에서 next_check_at/follow_up_at 소비 경로를 확인하지 못했다. 이는 운영 전체의 부재 증명이 아니라 K05의 생산자/소비자 inventory를 완성해야 한다는 근거다.

첫 마진 slice는 사람이 /store/margin MarginEntryForm으로 오늘 동일 매장·영업일 메뉴원가/판매량을 보완하고, 성공 commit을 K07의 신규 durable event로 연결하는 범위다. 기존 API가 이 이벤트를 이미 발행한다고 기록하지 않는다. 비용만 저장된 부분 실패는 전체 자료 충족이 아니다. 인간 전용 margin-observations API를 Agent의 자율 쓰기 경로로 재사용하지 않는다.

## 3. 로컬 검증 환경

- 현재 process에 STOREOS_TEST_ADMIN_DSN/STOREOS_TEST_APP_DSN이 없어 conftest의 기본 loopback 127.0.0.1:5433/storeos가 선택된다. 자격증명은 이 문서에 기록하지 않는다.
- DATABASE_URL, STOREOS_LIVE_ADMIN_DSN, STOREOS_LIVE_APP_DSN, KP_DATABASE_URL도 최초 snapshot에서 미설정이었다. .env 및 web/.env.local의 존재만 기록하고 내용은 읽거나 출력하지 않았다.
- Docker context는 desktop-linux의 local endpoint였다. storeos-db, store-os-postgres-1, storeos-kp-db 및 PLAN66 관련 DB 컨테이너는 정지 상태였다.
- 실행 중인 lens-m2-local-postgres-1은 127.0.0.1:55433의 다른 프로젝트 자산이다. 연결·재사용·초기화하지 않았다.
- 3000/3100/8080/8100도 TCP 연결 불가였다. 이 검사는 포트 응답 여부일 뿐 모든 포트나 프로세스 부재 증명은 아니다.
- **실 DB의 schema head, checkpoint 설치, role/RLS, 데이터 소유권은 미검증**이다. 소스 마이그레이션 head를 실제 DB 적용값으로 대체하지 않는다.

다음 PG 시험 전에 통합 담당자가 독립 local DB/container의 소유와 DSN을 정하고, root가 직렬화한 절차에서 migrate/checkpointer 준비를 확인해야 한다. 기존 사용자 컨테이너·데모 데이터를 임의 기동/초기화하지 않는다. 로컬 실행 중인 임의 PostgreSQL에 시험을 보내지도 않는다.

## 4. Q01 현재 인수 범위와 남은 일

완료한 부분은 환경을 변경하지 않은 C01 snapshot, 실제 기존 6파일 국소 결과, 수집 실패의 정직한 기록, 기존 경로/외부 보류 분리다. **Q01 전체 Done은 아니다.**

1. K01/U01 계약이 안정된 뒤 awaiting_impl 수집을 다시 수행하고 실제 RED/future/backlog nodeid를 확정한다. 현재 수집 error는 진행 중 RED 구현과 분리 기록한다.
2. R68-01~20의 실제 test nodeid/owner/layer/활성 조건과 누락·skip을 결속한 requirements matrix를 완성해야 한다. 소유권은 통합 담당자와 조정한다.
3. Q01의 빈 suite/setup-only/all-skip/다른 SHA JUnit/누락 nodeid를 거절하는 집계 센서는 아직 구현·실행하지 않았다.
4. Playwright list 및 프로젝트/spec membership baseline, 실 PG 안전 대상·실 schema/checkpointer 준비는 아직 인수하지 않았다.
5. 공유 작업 트리가 계속 바뀌므로 이 baseline은 한 시점의 증거다. 최종 bundle 결과는 같은 후보의 새 fingerprint와 연결해야 한다.

## 5. 후속 준비 — 최초 기준선과 분리

최초 snapshot 이후 root가 별도 안전 확인을 거쳐 storeos-plan68-db-20261003과 새 volume을 생성했다. QA는 root가 전달한 container ID와 실제 inspect 결과가 같은지 확인한 뒤, 이 새 컨테이너의 storeos_plan68_test에 BEGIN READ ONLY로만 접속했다.

- 실제 PostgreSQL 버전: 16.15 (Debian 16.15-1.pgdg13+2).
- 바인딩: 127.0.0.1:55468 → 5432/tcp.
- 읽기 전용 조회 시점에 storeos_meta.schema_migrations, public.tenants, public.checkpoints는 모두 ABSENT였다.
- 접속 가능성은 확인했지만 schema/checkpointer/RLS 준비가 완료된 것은 아니다. QA는 migration/reset/seed를 실행하지 않았다.
- 증거: [별도 PG 후속 기록](evidence/qa-baseline-isolated-pg-followup.json). 최초 baseline.json의 '기존 포트 닫힘' 관측은 덮어쓰지 않았다.

root는 새 domain 계약의 후속 GREEN을 별도 수행 중이므로 초기 collection error는 현재 전체 수집 상태를 대신하지 않는다. 최종 파일 안정화 뒤 root가 다시 수집하고 전체 묶음을 직렬 검증한다. 준비 명령과 확인된 DSN guard 한계는 [로컬 PG 준비안](evidence/qa-baseline-local-pg-preparation.md)을 따른다.
