# PLAN68 M1 텍스트 시연 연결 실행 계획 · 2026-10-04

**Status**: In Progress
**Started**: 2026-10-04
**Last Updated**: 2026-10-04

## 개요

사용자 지시('계획대로 구현 진행하자', 2026-10-04)에 따라 [인계 문서](HANDOFF_next_agent_20261004.md)의 다음 순서 권고를 실행한다. 목표는 PLAN_68 §15.2의 M1 텍스트 시연을 개발·검증 환경에서 실제 경로로 재현하는 것이다. 이 문서는 PLAN_68·68A·68B를 대체하지 않으며, 그 계획 안에서 이번 구간의 순서와 결정만 기록한다.

### 성공 기준

- [x] 기존 실패 중 원인이 명확한 게이트 센서 2종(기능 플래그, 시험 DB 격리 목록)을 해소한다.
- [x] 대화 목록 API와 메시지별 intent 초안 조회 API가 OpenAPI와 웹 타입에 반영된다.
- [x] 개발·검증 환경에서 TASK 메시지 1건이 실제 run factory, 실행 허가, 소비자를 거쳐 해석, 계획, 게시까지 처리된다. 모델은 고정 응답 Gateway로 대체하고 '고정 모델 증거'로 표시한다.
- [x] worker를 강제 종료한 뒤 같은 receipt로 복구되고, 게시가 1회만 일어난다.
- [x] 운영(prod) 환경에서는 mgr01 실행 허가가 계속 닫혀 있고, 개발 허가 플래그가 켜져 있으면 기동이 실패한다.
- [x] BFF와 U02~U04 최소 웹 화면이 503 상세 코드별 상태를 구분해 표시한다. 근거: `manager-conversation-view.test.ts`(코드 6종 매핑), `conversation-routes.test.ts`(상세 코드 전달), `ManagerConversationSurface.test.tsx`(처리 준비 안 됨 표시).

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
- [x] intents 서비스 기본 조립: `build_default_manager_intents_service()`가 worker와 같은 방식으로 처리 저장소, 결정 저장소, case 저장소를 조립하고, `create_app`이 기본값으로 쓴다.

### 3단계: 개발 한정 실행 허가

- [x] `require_runtime_capability`와 `STAGED_ADMISSION_CANDIDATES`(도메인), `PostgresAgentRunFactory.create`와 `RunContextResolver.resolve`의 허가 집합 주입. 자동화 run과 shadow run은 계속 카탈로그 기준으로만 허가한다.
- [x] `manager_staged_admission()`: `MANAGER_RUN_ADMISSION=dev`이고 운영이 아닐 때만 `{mgr01}`. 운영에서 `dev`이면 기동 실패, 알 수 없는 값도 기동 실패

### 4단계: worker와 tick 연결

- [x] 처리 대상 선택기: `0141_manager_message_discovery.sql`의 `app.due_manager_messages`(유지보수 역할 전용, 메타데이터만 반환), 포트 `due_messages`, 어댑터
- [x] application `RunManagerMessages`: 소유자의 현재 접근 권한으로 worker를 실행한다. 권한 거절은 DB 조건으로 은퇴를 시도하고, 은퇴 조건이 없으면 오류로 남긴다.
- [x] `build_manager_message_runtime`: 개발 허가가 열려 있고 저장소, 결정 저장소, salt가 모두 있을 때만 조립한다. worker owner는 인스턴스마다 다르다.
- [x] `build_tick_runtime`: 기동 시 가장 먼저 허가를 검사하고(운영+dev면 실패), gateway 1개를 driver와 manager runtime이 공유한다. `run_tick` 앞뒤로 메시지 pass를 실행하며 tick 마감 시각을 지킨다.
- [x] API 준비 probe: `manager_message_worker_configured()`는 tick이 메시지 runtime을 조립하는 데 필요한 설정(허가, 플래그 3개, 상태 DB, 유지보수 DSN, salt, 실행 아티팩트 manifest, 보존 정책, 결정 검증 키, 원천 신선도)을 연결 없이 확인한다. 모델 Gateway 연결과 tick 실행 여부는 확인하지 않으므로, 실제 실행 여부는 후속 heartbeat 센서가 맡는다. 검토 API도 같은 probe가 참일 때만 조립한다.
- [x] intents 서비스 기본 조립(2단계 항목과 같음)
- [x] 개발 시드: 로컬 dev DB에 mgr01 라우트, 서명 키, 마진 원천, 매니저 도구 정책을 심는 스크립트(`d1716bda`). `scripts/seed/seed_manager_demo.py`, 고정 모델 Gateway, `scripts/dev/run_manager_demo.py`(api, tick). 브라우저 시연은 2026-10-04에 실 로컬 백엔드로 마쳤다(진행 기록 참조).
- [ ] 후속(설계 결정 필요): 만료된 대화와 전체 membership이 해지된 소유자의 receipt는 선택기에 나오지 않으므로 은퇴되지 않는다. 별도 은퇴 sweep 또는 선택기의 '은퇴 대상' 열이 필요하다.

### 5단계: 종단 시험과 강제 종료 복구

- [x] TASK 1건 종단 PG 시험(고정 모델 증거): `test/integration/test_manager_message_tick_e2e_pg.py`. 실제 run factory, 개발 허가, tick claim, 두 소비자, 게시를 거친다.
- [x] 강제 종료 후 같은 receipt 복구 시험: 하위 프로세스가 claim 직후 `os._exit(137)`로 끝나고, 새 worker가 generation 2로 재claim해 답변, 초안, 결정을 각각 1건만 게시한다.
- [x] `0142_manager_live_run_statuses.sql`: factory run은 tick이 첫 단계를 구동하는 동안 'created' 상태로 남으므로, 3개 SQL fence와 Python fence 3곳의 실행 중 상태 집합을 커널 집합 5개로 맞춘다. lease, run_version, stop 조건은 그대로 적용한다.
- [x] 공개 decision writer(`append`)는 staged mgr01을 거절한다. mgr01 결정은 해석·계획 게시 트랜잭션 안(`append_in_transaction`)에서만 기록된다. 기존 실패 `test_public_writer_does_not_admit_manager_runs_without_real_runtime`가 이 수정으로 통과한다.
- [ ] 후속: claim을 잃은 generation의 run이 구동되면 receipt 전이에서 `IllegalTransition`('claim is stale')이 발생한다. 이 오류는 재시도하지 않는 `tool_error`로 분류되어 run은 failed로 종결된다. 동작은 안전하지만, 운영 지표에서 실제 도구 오류와 구분되지 않으므로 별도 종결 사유로 분류해야 한다(lease 2초 시험에서 관찰).
- [ ] 후속(K06 범위): 메시지 처리 receipt의 lease owner는 프로세스마다 다르므로, 다른 프로세스가 연 tick은 앞 프로세스가 잡은 메시지를 lease가 끝날 때까지(`MANAGER_MESSAGE_LEASE_SECONDS`, 기본 120초) `waiting`으로 건너뛴다. 또한 이어받을 때마다 attempts를 1 소모하므로, 기본 상한 3회에서는 해석과 계획 단계가 서로 다른 인스턴스로 3번 넘게 옮겨지면 메시지가 실패로 끝날 수 있다. 운영 `/tick`이 매번 다른 인스턴스로 라우팅되면 단계마다 최대 120초가 지연된다. 2026-10-04 매니저 E2E에서 tick을 프로세스마다 새로 실행했을 때 관찰했다. lease 만료 전 정상 인계 방식이나 소유자 고정 방식이 필요한지 K06에서 판단한다.

### 6단계: BFF와 U02~U04 최소 웹

- [x] BFF 공용 헬퍼: `idempotencyKey`를 상류 `Idempotency-Key` 헤더로 보내고, `upstreamDetails` allowlist에 있는 상류 `detail` 코드만 응답에 싣는다.
- [x] BFF 라우트 5개(대화 목록·생성, 대화 상세, 메시지 목록·전송, 메시지별 초안, 일괄 확정)와 `conversation-routes.test.ts`
- [x] `/manager` 화면: 대화 시작, 메시지 기록, 전송(응답 유실 시 같은 ID와 키로 재확인), 처리 상태 문구, 초안 검토 카드, 확정 결과. 503 상세 코드별로 '기능 준비 중', '처리 준비 안 됨', '저장소 미연결', '일시 불가'를 구분한다.
- [x] U02 세 목적지 셸(매니저, 맡긴 일, 우리 가게)과 `/today` 진입 링크(`015682d2`). 열림 여부는 대화 목록 1건 조회 응답으로 서버가 정한다. 기능 꺼짐·미구성·권한 없음은 기존 셸 안내와 오늘 화면 링크로, 서버 장애는 셸 유지와 장애 안내로 구분한다. 셸이 열린 상태는 2026-10-04 브라우저 시연에서 확인했고, 3개 목적지의 320, 375, 768, 1366px 실측에서 가로 넘침이 없었다. 열린 셸의 Playwright spec은 `e2e:manager`로 추가했다.
- [ ] 실기 텍스트 smoke(iOS Safari, Android Chrome): 기기가 없어 '실기 텍스트 미검증'이다.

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
- 2026-10-04: 5단계. 종단 시험이 처음에는 'classification producer claim or frozen context is stale'로 실패했다. 원인은 실제 factory가 만든 run이 'created' 상태로 구동되는데 fence가 'planning', 'running'만 허용한 것이었다. 기존 PG 시험은 run을 'running'으로 직접 시드해서 이 차이를 드러내지 못했다. 독립 검증은 정적 검사, 지정 범위 7,013건 통과(실패 2건, 오류 13건은 알려진 항목), 함수 본문 1줄 차이, 재적용 멱등성을 확인했다. 검증이 지적한 decision 저장소의 상태 집합 불일치와 run 중복 단언 부재를 고쳤다. 강제 종료 시험은 처음에 모든 worker의 lease를 2초로 두어, 느린 tick에서 새 worker도 claim을 잃고 시도 한도에 도달하는 간헐 실패가 있었다. 따라서 죽은 worker만 짧은 lease를 쓰고 복구 worker는 기본 lease를 쓰도록 바꿨다.
- 2026-10-04: 5단계 후속과 6단계 검토. 백엔드 독립 검증은 PG 402건 통과, 기존 실패였던 공개 결정 기록 시험 통과를 확인했다. 지적 사항은 두 가지였다. 첫째, 준비 probe가 tick 조립 조건 일부만 확인해 메시지는 접수되지만 처리되지 않을 수 있었다. 둘째, 웹 변경과 Python 센서 7건(라벨 표 이름, QA 화면 목록, BFF 동적 경로 목록)이 어긋났다. 웹 독립 검증은 응답 유실 재확인이 최초 `expected_version`을 보존하지 않아 같은 키의 다른 요청(409)이 되고, 그 뒤 재전송으로 중복 접수가 생길 수 있음을 찾았다. 또한 이력을 첫 100건만 읽는 문제, 폴링이 실패 한 번으로 멈추는 문제, 확정·대화 시작 실패 뒤 재시도 수단이 없는 문제를 찾았다. 모두 고치고 시험을 추가했다.
- 2026-10-04: 알려진 제약(6단계). 매장을 바꾸면 화면을 다시 마운트하므로 미전송 초안과 접수 여부를 모르는 메시지가 확인 없이 사라진다. 대화 목록은 첫 100건에서 선택 매장의 대화를 찾는다. 전용 Playwright spec(`agent-conversation.spec.ts`, `agent-intake.spec.ts`)은 아직 없고, `readable-surfaces.spec.ts`는 fixture 모드에서 '저장소 미연결' 패널만 검사한다. U04의 후보 선택, 항목 수정, 취소는 구현하지 않았다.
- 2026-10-04: K04 혼합 항목(`a3052fce`). 한 메시지의 지원 업무는 계획 초안으로, 지원 범위 밖과 대상·결정·자료가 필요한 항목은 typed 항목 결과로 같은 트랜잭션에 게시한다. 마이그레이션 0143의 deferred 트리거가 초안과 항목 결과가 모든 항목을 정확히 1번 덮는지 commit 시점에 검사한다. 독립 검증은 높음 등급 결함 없이 중간 등급 2건을 찾았다. 첫째, 매장이 아닌 대상의 질문이 tick 마다 PermissionDenied 를 반복할 수 있었다. 둘째, 확인 필요 경로와 계획 0건 게시를 다루는 시험이 없었다. 두 건 모두 같은 커밋에서 고쳤다. 실행 도중 코드를 바꾼 넓은 범위 PG 실행은 결과가 섞여 중지했고, 영향 범위를 현재 코드로 다시 실행했다.
- 2026-10-04: U02 셸(`015682d2`). 단순화 검토가 결함 5건을 찾았다. 업무 목록이 꺼졌을 때 장애로 표시한 문제, 셸 안에 기존 화면으로 돌아가는 링크가 없던 문제, 매장 조회 실패를 미선택으로 표시한 문제, 목록 링크 터치 높이 문제를 고쳤다. 닫힘 안내 화면에서 '오늘' 이 현재 화면으로 표시되는 문제는 M1에서 AppShell 을 바꾸지 않는다는 ADR 때문에 보류했다.
- 2026-10-04: graft 코드 그래프 연결(`ad67e99e`, 사용자 요청). graft init 이 만든 `.ignore` 는 graft 카드를 ripgrep 검색에 다시 넣어 검색 결과를 오염시키므로 커밋하지 않고 사용자 결정을 기다린다.
- 2026-10-04: 알려진 제약(K04). 확신 있는 질문 답변, 지속 책임, 변경·중지 항목과 매장이 아닌 대상의 질문은 소유자가 없어 메시지가 대기한다. U04의 후보 선택, 항목 수정, 취소는 서버 명령(취소·수정)이 없어 아직 구현하지 않았다.
- 2026-10-04: Q02(`0827790e`). PLAN_68C §5의 7행을 기존 시험과 대조하고, 빠진 시험 23개를 추가했다. RLS는 app 역할 연결로 판정하고 양성 대조를 두었다. 계획서 단언과 다른 앱 동작은 없었다. PLAN_68C §5가 가리키던 시험 경로 3개는 존재하지 않아 실제 파일로 정정했다. 모바일 실기 smoke는 기기가 없어 미검증이다.
- 2026-10-04: U04 취소·수정. 의도 초안을 '접수하지 않음'으로 표시하는 명령(마이그레이션 0144)을 추가했다. 취소는 confirm과 같은 advisory lock을 쓰고, 취소된 초안은 그 항목만 확정되지 않는다. 수정은 PLAN_68B U03 규칙에 따라 '취소 + 새 발화'로 처리한다. 후보 선택은 초안 payload에 후보 목록이 없고 버전이 v1로 고정되어 M1에서 구현하지 않으며, K04 후보 반환과 K08 revision으로 넘긴다. 검증 중 PLAN68 PG 시험 DB가 5433이 아니라 55468 컨테이너라는 사실을 확인했고, 동시 작업의 충돌을 피하려고 같은 서버의 별도 DB(storeos_u04)에서 U04 PG 시험을 실행했다.
- 2026-10-04: M1 시연 시드(`d1716bda`). 55468 서버에 시연용 `storeos_dev`를 만들고, 실제 dev API와 CLI tick으로 대화 생성, 메시지 접수, tick 2회, 초안 조회, 확정과 Case 생성을 확인했다. 모델은 고정 응답 Gateway이므로 실 모델 증거가 아니다. mgr01 run 기록의 model_name은 허용 모델 정책 때문에 실 모델 이름으로 남으며, 초안 요약 접두어와 경고 로그로 구분한다. 시드는 테넌트 정책에 매니저 도구를 추가하므로, 그 DB에서는 `run_manager_demo.py api`로 dev API를 실행해야 한다.
- 2026-10-04: 브라우저 시연. 시연 시드를 넣은 `storeos_dev` 위에서 API와 웹을 실행하고, 시험 세션(owner)으로 접속했다. 먼저 `/today`의 매니저 진입 링크와 세 목적지의 현재 위치 표시를 확인했다. 다음으로 '오늘 상품별 마진을 확인해 주세요.'를 보내고 CLI tick을 2회 실행하자, 고정 모델 표시가 붙은 초안 카드와 버튼 3개가 나타났다. 또한 '접수하지 않기'를 누르면 '접수하지 않기로 했어요.'가 표시되고, 새로고침 뒤에도 서버 상태로 복원되었다. 마지막으로 세 목적지를 320, 375, 768, 1366px에서 측정한 12개 조합 모두 가로 넘침이 없었고, 이름 없는 링크와 버튼은 0개였다. 모델 응답은 고정 모델 증거이며, 실기 smoke는 여전히 미검증이다.
- 2026-10-04: 매니저 E2E(`pnpm run e2e:manager`). 기존 live 스위트는 5433의 `storeos_live`를 전제하고 매니저 허가를 켜지 않으므로, 별도 구성(`playwright.manager.config.ts`, 포트 3120·8120)을 추가했다. 실 API와 실 DB를 쓰고 모델만 고정 응답이며, tick은 spec이 하위 프로세스로 실행한다. 55468 서버의 `storeos_dev`에서 시드 1개와 고객 흐름 5개가 통과했고, 서버 로그의 Traceback은 0건이었다. 먼저 첫 실행은 전송 중에 새로고침해 메시지가 서버에 닿지 않았는데, 이는 M1 규칙(전체 새로고침 뒤 미접수 초안 미복원)과 일치하므로 시험이 서버 시각이 붙을 때까지 기다리도록 고쳤다. 다음으로 tick을 프로세스마다 새로 띄우면 lease owner가 달라 메시지가 진행하지 않았고, 이 관찰은 K06 후속 항목으로 기록했다. 마지막으로 전체 하네스 실행에서 U04 커밋의 `DISMISSED_LABEL`이 라벨 표 센서 밖에 있는 회귀를 찾아 대조 시험을 추가했다.
