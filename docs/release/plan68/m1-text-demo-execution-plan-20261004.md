# PLAN68 M1 텍스트 시연 연결 실행 계획 · 2026-10-04

**Status**: In Progress
**Started**: 2026-10-04
**Last Updated**: 2026-10-04

## 개요

사용자 지시('계획대로 구현 진행하자', 2026-10-04)에 따라 [인계 문서](HANDOFF_next_agent_20261004.md)의 다음 순서 권고를 실행한다. 목표는 PLAN_68 §15.2의 M1 텍스트 시연을 개발·검증 환경에서 실제 경로로 재현하는 것이다. 이 문서는 PLAN_68·68A·68B를 대체하지 않으며, 그 계획 안에서 이번 구간의 순서와 결정만 기록한다.

### 성공 기준

- [x] 기존 실패 중 원인이 명확한 게이트 센서 2종(기능 플래그, 시험 DB 격리 목록)을 해소한다.
- [ ] 대화 목록 API와 메시지별 intent 초안 조회 API가 OpenAPI와 웹 타입에 반영된다.
- [ ] 개발·검증 환경에서 TASK 메시지 1건이 실제 run factory, 실행 허가, 소비자를 거쳐 해석, 계획, 게시까지 처리된다. 모델은 고정 응답 Gateway로 대체하고 '고정 모델 증거'로 표시한다.
- [ ] worker를 강제 종료한 뒤 같은 receipt로 복구되고, 게시가 1회만 일어난다.
- [ ] 운영(prod) 환경에서는 mgr01 실행 허가가 계속 닫혀 있고, 개발 허가 플래그가 켜져 있으면 기동이 실패한다.
- [ ] BFF와 U02~U04 최소 웹 화면이 503 상세 코드별 상태를 구분해 표시한다.

## 결정

| 결정 | 근거 | 대가 |
|---|---|---|
| 기능 플래그 `AGENT_MANAGER_CONVERSATION` 1개로 `/v1/manager/conversations`, `/v1/manager/intents`를 함께 잠근다. 운영 배포 자세에는 G68-PILOT 전까지 넣지 않는다. | 대화만 열리고 확정이 닫히면 사용자가 초안을 확정하지 못한다. | 두 표면을 따로 열 수 없다. |
| 대화 목록 커서는 기존 메시지 커서 코덱에 별도 메서드로 둔다. 서명 키는 `MANAGER_CURSOR_SECRET`에서 용도 라벨로 파생한다. | 생성자 변경 없이 두 커서의 MAC을 분리할 수 있다. | 목록 전용 인덱스는 이번에 추가하지 않는다. 대화 수가 늘면 `(tenant_id, owner_actor_id, updated_at DESC)` 인덱스가 필요하다. |
| mgr01 실행 허가는 카탈로그를 바꾸지 않고, composition이 주입하는 개발 한정 허가 집합으로 연다. | 카탈로그에 `outer_graph`를 추가하면 운영에서도 함께 열리고, 센서 단언과 고정 집합 시험이 깨진다. | 허가 경로가 2개(카탈로그, 개발 허가)가 된다. 개발 허가는 운영에서 기동 실패로 막는다. |
| 처리 대상 선택기는 새 migration의 좁은 권한 함수로 만든다. 번호는 main 기준 `0141`을 쓴다. | main이 기준선이다. | `wip/plan68-mixed-item`의 `0141_manager_mixed_item_results.sql`은 재개 시 `0142` 이후로 번호를 바꿔야 한다. |
| 모델 대체 수단은 기존 `ModelGatewayPort` 형태의 고정 응답 Gateway를 시험에서 주입한다. 새 parser나 agent loop를 만들지 않는다. | AGENTS.md §5, 인계 문서 규칙. | 이 시험은 실제 모델 품질을 증명하지 않는다. |

## 단계

### 1단계: 게이트 센서 복구 (완료, `bc23e057`)

- [x] `AGENT_MANAGER_CONVERSATION` 플래그와 매핑, 웹 allowlist, `.env.example`
- [x] `test/conftest.py` `_DB_TABLES`에 PLAN68 테이블 4개

### 2단계: 조회 API

- [x] RED/GREEN: 목록 커서(`test/unit/domain/test_conversation_cursor.py`), use case(`test/unit/application/test_manager_conversations.py`), PG API(`test/integration/test_manager_conversations_api_pg.py`)
- [x] `GET /v1/manager/conversations`, OpenAPI 타입 재생성
- [x] 메시지별 intent 초안 조회 `GET /v1/manager/intents?message_id=`(읽기 전용 포트 메서드 `review_drafts`, 처리 잠금 없음)
- [ ] intents 서비스 기본 조립: decision 저장소, 실행 아티팩트, 도구 레지스트리, case 저장소를 worker와 공유해야 하므로 4단계의 조립 함수에서 함께 처리한다.

### 3단계: 개발 한정 실행 허가

- [x] `require_runtime_capability`와 `STAGED_ADMISSION_CANDIDATES`(도메인), `PostgresAgentRunFactory.create`와 `RunContextResolver.resolve`의 허가 집합 주입. 자동화 run과 shadow run은 계속 카탈로그 기준으로만 허가한다.
- [x] `manager_staged_admission()`: `MANAGER_RUN_ADMISSION=dev`이고 운영이 아닐 때만 `{mgr01}`. 운영에서 `dev`이면 기동 실패, 알 수 없는 값도 기동 실패

### 4단계: worker와 tick 연결

- [x] 처리 대상 선택기: `0141_manager_message_discovery.sql`의 `app.due_manager_messages`(유지보수 역할 전용, 메타데이터만 반환), 포트 `due_messages`, 어댑터
- [x] application `RunManagerMessages`: 소유자의 현재 접근 권한으로 worker를 실행한다. 권한 거절은 DB 조건으로 은퇴를 시도하고, 은퇴 조건이 없으면 오류로 남긴다.
- [x] `build_manager_message_runtime`: 개발 허가가 열려 있고 저장소, 결정 저장소, salt가 모두 있을 때만 조립한다. worker owner는 인스턴스마다 다르다.
- [x] `build_tick_runtime`: 기동 시 가장 먼저 허가를 검사하고(운영+dev면 실패), gateway 1개를 driver와 manager runtime이 공유한다. `run_tick` 앞뒤로 메시지 pass를 실행하며 tick 마감 시각을 지킨다.
- [ ] API 준비 probe(`processing_ready`), intents 서비스 기본 조립, 개발 시드
- [ ] 후속(설계 결정 필요): 만료된 대화와 전체 membership이 해지된 소유자의 receipt는 선택기에 나오지 않으므로 은퇴되지 않는다. 별도 은퇴 sweep 또는 선택기의 '은퇴 대상' 열이 필요하다.

### 5단계: 종단 시험과 강제 종료 복구

- [ ] TASK 1건 종단 PG 시험(고정 모델 증거)
- [ ] 강제 종료 후 같은 receipt 복구 시험

### 6단계: BFF와 U02~U04 최소 웹

- [ ] BFF 라우트와 vitest, `/manager` 셸, 대화, 검토·확정 화면

## 위험

| 위험 | 가능성 | 영향 | 대응 |
|---|---|---|---|
| 개발 허가가 운영으로 새어 나감 | 낮음 | 높음 | 운영에서 플래그가 켜지면 기동을 실패시키고 단위 시험으로 고정한다. |
| worker owner 문자열 충돌로 인스턴스 2개가 같은 lease를 이어감 | 중간 | 중간 | 인스턴스별 owner를 쓰고, 강제 종료 복구는 lease 만료 후 재claim으로 검증한다. |
| 고정 모델 시험을 실제 모델 증거로 오인 | 중간 | 중간 | 시험 이름과 증거 문서에 '고정 모델'을 명시한다. |

## 진행 기록

- 2026-10-04: 1단계 커밋(`bc23e057`). 단위·하네스·보안·PLAN68 PG 범위 6,920건 통과, 실패 2건은 기존 실패(business_capability 기대값, dependabot SHA 센서).
- 2026-10-04: 대화 목록 API 구현. `web/package.json`의 `api:generate`/`api:check`는 시스템 Python(3.12)을 써서 `uv` 환경(3.13)과 다른 스키마 이름(`ManualPlanBody-Input`)을 만든다. 정본은 루트 `pnpm run api:check`(`uv run`)다.
- 2026-10-04: 2·3단계 검증. 독립 검증에서 정적 검사, Clean Architecture, 기능 확인(커서 교차 사용 거절, keyset 경계, 잠금 없는 초안 조회, 허가 기본 닫힘)은 통과했다. 차단 1건은 intents 라우트 추가 뒤 웹 타입을 재생성하지 않은 누락이었고, 재생성 후 루트 `pnpm run api:check`가 통과했다. 수정 후 관련 단위·PG 시험 2,026건 통과.
- 2026-10-04: 알려진 제약. 대화 수가 limit의 배수이면 마지막 페이지에도 `next_cursor`가 발급되고 다음 요청이 빈 목록을 반환한다. 중복과 누락은 없으며, 웹 클라이언트는 빈 페이지에서 멈추지 않아야 한다. `manager_staged_admission()`은 아직 기본 조립에서 호출하지 않으므로 4단계 전까지 `MANAGER_RUN_ADMISSION`은 효과가 없다.
- 2026-10-04: 4단계 검토. 단순화 검토가 결함 4건을 찾았다. (1) 결정 저장소가 꺼져 있어도 runtime이 조립되어 게시 단계에서 실패하는 문제, (2) worker 실행 중 권한 거절이 은퇴되지 않아 대기열 앞자리를 차지하는 문제, (3) 만료·전체 해지 receipt 미은퇴(후속으로 기록), (4) tick 마감 시각 미확인. 독립 검증은 모든 인스턴스가 같은 worker owner를 공유하는 위험과, tenant 회전 때문에 시각에 따라 실패하는 시험을 찾았다. (3)을 제외하고 모두 고쳤다.
