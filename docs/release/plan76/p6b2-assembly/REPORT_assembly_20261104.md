# PLAN76 P6-B2 예약·dossier·전역 조립 검증

작성일: 2026-11-04 · 작업 위치: W · 상태: 로컬 연결·최종 전체 검사 확인, 운영 활성화/배포 미완료

예약 실행과 dossier의 실제 원장을 서울 API·별도 dispatcher·Native Server에 연결했습니다. dossier는 기존 parent run과 job을 사용하며, 가짜 graph run이나 사람 owner 기본값을 만들지 않습니다. 실제 모델의 판단 품질과 Cloud 운영 인수는 남습니다. P6 전체를 완료로 표시하지 않습니다.

## 구현한 경로

- 기존 `AutomationScheduler`와 `AutomationEventWorker`가 만든 실행을 현재 등록·플랫폼 서비스 계정·정책·코드 pin으로 접수합니다. 원격 lease의 세대는 한 번만 올리고 같은 실행의 대사에서 모델을 다시 시작하지 않습니다.
- 기존 `DossierResearchProducer`가 만든 job을 실제 parent run과 연결합니다. job UUID가 원격 실행 원장의 키이며, 실제 parent UUID·세대는 별도 필드로 대조합니다. 기존 로컬 worker는 원격 job을 회수하지 않습니다.
- 완료된 dossier는 기존 `GraphDossierDraft`·Storage·job 결과 저장·Case projection으로 반영합니다. job 완료와 원격 영수증은 같은 DB 트랜잭션으로 저장합니다. Case 반영이 실패하면 기존 영수증으로 재시도합니다.
- 부모의 Native 실행이 먼저 끝나도 자식 작업과 Case 반영이 끝날 때까지 부모를 완료하지 않습니다. 자식이 실패·취소되면 부모를 성공으로 표시하지 않습니다. 부모 중지 시 대기 중인 자식도 같은 결과 반영 트랜잭션에서 취소합니다.
- 이미 로컬에서 자식을 만든 부모는 전역 후보 조회와 접수 양쪽에서 재채택을 차단합니다. 같은 Native 결과의 후속 대사는 `ResultPending`으로 대기하며 새 start를 만들지 않습니다.
- 전역 factory가 실제 tenant·actor·run/job별 source·lease·result owner를 해석합니다. API 기본 진입점과 CLI 기본 진입점에서 같은 factory를 사용합니다. 기존 `create_app`의 명시적 주입 계약도 유지합니다.
- Native bootstrap은 서울의 현재 실행 권한·모델/도구·Store·heartbeat를 사용합니다. 비공개 Store RPC도 기존 namespace 격리와 호출 영수증을 재사용합니다. 보호 기억·공유 자료 쓰기·다른 매장 접근은 거부합니다.

`0384_remote_dossier_execution.sql`은 실제 graph/job FK, job backend, 결과 세대 계약과 새 RPC method를 반영합니다. 전역 서비스가 사람 소유 job을 대사할 때는 검증된 서비스 권한으로 완료 여부만 읽습니다. 비공개 실행 본문과 operation의 RLS를 넓히지 않습니다.

## 실제 실행과 대역의 경계

실제 구성은 독립 PostgreSQL 16.15, app 역할의 RLS, 설치된 LangGraph Native Server, 서울 FastAPI, 별도 프로세스의 CLI worker, 로컬 append-only Storage와 기존 Case 조회 API입니다. PG fixture는 테스트마다 스키마를 초기화하므로 각 시나리오의 DB 검증은 그 실행 당시의 assertion과 결과 파일을 근거로 합니다.

모델은 `StaticModelGateway`에 연결한 합성 응답입니다. 실제 `PostgresModelBudgetLedger`와 dossier 권한 검사는 거치지만 유료 provider를 호출하지 않았습니다. 응답의 `measured`·`provider-reported` 표시는 대역이 넣은 값이며 실제 과금·성능 측정으로 해석하지 않습니다. 합성 업무 시계는 2026-07-14이고 실제 lease·실행 시각은 2026-11-04입니다.

평가용 정책·버전 bundle과 credential도 합성 자료를 실제 DB 계약으로 등록했습니다. Native 평가는 명시적으로 주입한 dependencies를 사용했으며 운영 artifact manifest의 코드 가용성 인수는 대신하지 않습니다. 기본 production factory는 실제 artifact resolver와 검토된 schema manifest가 없으면 닫힙니다.

자동 외부 tracing은 끈 상태이며 선택 sink는 `none`입니다. 허용된 합성 자료만 명시적 로컬 callback/RPC 기록으로 수신했습니다. 운영 감시나 외부 알림 수신을 검증한 것은 아닙니다.

코드는 브랜치 `codex/plan71-handoff-20261017`, HEAD `c87dc5a99ac2b3d7e78eb6ff5e8bd5374ffac0c5` 이후의 W 미커밋 상태입니다. 이전 매니저 묶음의 고정 소스 10,286개와 비교해 시작 시 기존 소스 변동이 없음을 확인했습니다. 공유 `.venv` 대신 P2 독립 환경을 재사용했고 lock과 패키지 버전을 바꾸지 않았습니다.

설치본은 LangGraph 1.2.11·API 0.13.3·SDK 0.4.2·CLI 0.4.33, LangChain 1.3.15·core 1.5.4, Deep Agents 0.7.5입니다. 구조화 출력 도구 schema는 설치본 `ToolStrategy.schema_specs`와 `OutputToolBinding`으로 생성했습니다. 모델 JSON을 직접 긁는 파서를 추가하지 않았습니다.

## Native 실행과 사용자 결과 대조

| 경로 | 실제 source / Native run | 기대와 확인 결과 |
|---|---|---|
| 예약 | `4b5691e2-8fd6-529b-9de0-5f2d186be869` / `01a1a4f1-6e8a-76f1-bc86-a610a078d9ae` | 실제 scheduler의 같은 시간 슬롯 재실행은 같은 원장 실행으로 합쳐졌습니다. Native start 1개, 실제 원장 completed·영수증을 확인했습니다. |
| dossier 정상 | `efe9307a-aaa6-5ea2-86e3-c9767896f2cf` / `01a1a4f6-1011-7181-a53f-a954b67a203c` | 실제 producer/job→Native→Storage→job 결과→Case `draft_ready`→기존 HTTP 조회를 확인했습니다. start·결과·artifact는 각각 1개입니다. |
| dossier 중지 | `c3fa6862-a8ed-55fb-bee5-ae75ce098511` / `01a1a4f7-31b9-7262-b2da-33c9ab5664ce` | 모델 응답 도중 기존 권한 경로로 중지했습니다. Native root 중지·PG cancelled·결과/초안 0개·Case의 기존 상태를 확인했습니다. |

예약 trace에는 model 2회, `retrieve_store_profile` 1회, 서울 Store search 1회가 있습니다. 합성 모델은 다른 매장 UUID를 제안했지만 실제 tool 인자와 Store namespace는 현재 매장 UUID였습니다. Store가 비어 있음을 받은 뒤 대역이 종료한 시나리오입니다. 실제 공고 탐색의 적절성이나 사업 성과를 검증한 것은 아닙니다.

정상 dossier의 입력에는 `safe-fact:a`와 그 출처 `https://x/1`이 있고, 응답은 이 참조를 `revenue`에 연결했습니다. 저장된 JSON·SHA-256 `083dcc0efa91a4570a135f20a4f3da876fd4a0243375e4d9bebcad210d92a545`·Case artifact의 출처와 참조가 일치합니다. 이 합성 fact는 F06의 원본 값 저장소에 시드하지 않았으므로 사용자 응답의 `field_previews.status`는 `unavailable`입니다. 초안 참조·상태 연결의 확인이며 최종 신청서 값의 인수로 세지 않습니다. 실제 제출·발송은 0회입니다.

예약은 14개, 정상 dossier는 6개의 시작 span이 모두 종료 수신됐습니다. 중지는 6개 시작 중 model span 하나의 종료 callback이 없습니다. 서울 RPC에는 합성 모델 응답 수신과 중지 후 전달 거부가 있고, Native root에는 `User interrupted the run`이 있습니다. 원장 취소와 초안 미생성을 함께 확인했습니다. 누락 span을 종료 수신으로 계산하지 않았습니다.

전체 입력·응답·도구 인자/결과·operation ref·parent 연결은 [trace 검토](evidence/trace-review.json), 세 시나리오의 `*-trace.jsonl`·`*-rpc.jsonl`·`*-result.json`, [Storage 재조회](evidence/storage-readback.json)에 있습니다.

## 실패에서 확인한 원인과 복구

| 첫 불일치 | 원인과 수정 | 재확인 |
|---|---|---|
| 예약의 Store RPC가 503, 응답 영수증이 없음 | DB method CHECK에 `store.batch`가 없었습니다. 기존 영수증 원장에 새 method를 명시했습니다. 응답 불명 시 같은 호출을 다시 POST하는 보호는 유지했습니다. | 후속 예약의 Store search와 원장 완료를 확인했습니다. |
| 스키마 재초기화 시 함수 중복 오류 | fixture가 public만 초기화해 app 함수가 남았습니다. `CREATE OR REPLACE FUNCTION`으로 수정했습니다. | PG/Native 후속 fixture가 통과했습니다. Agent 행동 실패와 구분합니다. |
| dossier가 첫 모델 전에 blocking socket 오류 | Native async 경로에서 동기 heartbeat가 실행됐습니다. 공식 async middleware hook에서 동기 서울 조회를 thread로 넘겼습니다. async review/도구 경계도 같은 방식으로 처리합니다. | 정상 dossier의 모델·저장·Case 연결이 통과했습니다. blocking guard를 끄지 않았습니다. |
| dossier 모델 예산 예약이 `delegated parent is not model-callable`로 거절됨 | 자식 enqueue 직후 부모를 먼저 완료했습니다. 부모를 유지하고 기존 자식·Case 결과를 기다리게 했습니다. | 실제 Native dossier와 부모 대기·복구 PG 검사를 확인했습니다. 예산 liveness 보호는 유지했습니다. |
| 사용자 조회 503 | 검증 서버의 기존 `F06_DOSSIER_ROOM` 플래그가 빠졌습니다. 명시적 검증 조립에서만 설정했습니다. | 기존 조회 API 200과 정상·중지 결과를 대조했습니다. |
| 기존 dossier worker PG 회귀 실패 | 테스트 Storage 대역에 새 읽기 계약이 없었습니다. 해당 통합 검사는 실제 `LocalFileStorage`로 바꿔 저장·재조회합니다. | 기존 worker와 부모 수명주기 12개 재검사가 통과했습니다. 제품의 append-only 검사와 손상 거부를 완화하지 않았습니다. |
| OpenAPI 타입 계약 drift | 내부 heartbeat 경로와 RPC method 변경 뒤 웹 생성 타입을 재생성하지 않았습니다. 별도 사전 검사에서 발견해 실행 중인 전체 검사를 먼저 중단한 뒤 정본 생성기로 갱신했습니다. | OpenAPI check·웹 타입 검사와 최종 전체 재실행이 통과했습니다. Agent 행동 실패와 구분합니다. |

이전 실패 trace 발췌는 [실패 기록](evidence/failed-trace-excerpts.json)에 보존했습니다. 중지 시 전달 차단으로 생기는 RPC 오류는 정상 실행 실패와 구분합니다. 중복 외부 효과를 만들기 위한 재실행은 하지 않았습니다.

## 검사 기록

- Native: 예약 1개 통과(`native-qualified-5.log`), dossier 정상·중지 2개 통과(`native-qualified-6.log`). 앞선 실패 로그를 덮어쓰지 않았습니다.
- 실제 PG: 관련 고유 62개 경로를 분할 실행으로 확인했습니다. 신규 owner·원장·권한·RLS·rollback/retry·parent/child 13개, 기존 관련 48개 중 47개 통과 후 Storage 대역 계약 실패 1건을 수정했습니다. 해당 worker와 부모 수명주기 12개 재검사가 통과했으며 새 부모 중지 검사 1개를 포함합니다. 이전 통과분을 중복 합산하지 않았습니다.
- 단위·구조 회귀: 관련 101개 통과. 보호 Store·다른 매장·공유 쓰기 거부, heartbeat의 현재 권한, 같은 Native 결과 재대사와 독립 업무 진행을 포함합니다.
- 코드 검사 통과. 타입 검사 1,069개 소스 통과. 변경한 설치본·lock은 없습니다.
- 검증용 Native/API 서버와 독립 PG를 종료했으며 이 묶음의 실제 PG 검사는 종료했습니다.
- 최종 `pnpm run verify:full`: **exit 0**. 2026-11-04 15:31:10 KST에 종료됐습니다. 소스·설정 10,303개와 Markdown 문서 727개가 검사 전후 동일했습니다. [고정 입력·종료 기록](evidence/full-gate.json)과 [전체 로그](evidence/checks/full-gate.log)를 정본으로 사용합니다.
- 전체 백엔드: 12,861 passed, 5,071 skipped, 1 xfailed, 342 warnings, 79 subtests passed, 2,238.52초입니다. State/KP DB는 포트 9로 명시해 건너뛰며, 실제 PG는 위 별도 검사 근거로 구분합니다.
- 전체 웹: 타입·린트 통과(0 errors, 35 warnings), 단위 4,682 passed·6 skipped, 모의 API/배포 설정 14개·모바일 회귀 61개, OpenAPI 계약 일치와 Next.js 빌드가 통과했습니다.
- 보안 재검사: 1,125 passed, 1,052 skipped, 15,756 deselected, 1 warning, 107.86초입니다. 브라우저·실기기 화면을 새로 실행한 검증은 아닙니다. 이번 실제 사용자 결과 대조는 기존 Case HTTP API까지입니다.

첫 전체 검사 시도는 위 OpenAPI drift를 확인한 뒤 소유한 검사 프로세스만 중단했습니다. 소스 10,303개와 문서 727개는 중단 전후 동일했습니다. [중단 기록](evidence/full-gate-incomplete-1.json)은 완료된 게이트나 백엔드 실패로 계산하지 않습니다. 최종 재실행 결과를 별도 정본으로 사용합니다.

검사 종료 뒤 이 문서와 공통 인계·계획의 결과 문구만 갱신했습니다. 최종 소스 재조회, lock·HEAD·검증 포트와 문서 해시는 [종료 확인](evidence/closeout.json)에 남깁니다. 이번 변경 소스와 인계 문서는 [검토용 묶음](evidence/source-bundle.zip), [파일별 해시](evidence/source-bundle-files.json)에서 확인할 수 있습니다. 이 ZIP은 W 전체나 독립 배포본이 아니라 이번 변경 파일 43개와 관련 문서의 묶음입니다.

## 남은 인수와 다음 작업

1. 기본 플래그는 OFF입니다. 검토한 코드/도구 schema manifest, 실제 배포 설정과 권한을 갖춘 운영 인수가 필요합니다. 전역 factory가 생겼다는 사실과 운영 활성화는 다릅니다.
2. `concierge`의 실제 승인 재개, `replay`의 canonical 실행 소유자, 생산 capability 및 실제 모델·도구의 통합 인수는 남습니다. `mgr01`의 dev admission을 production으로 바꾸지 않았습니다.
3. 만료·권한 철회 후 정리, 장시간 실행·24시간 공정성·재접속, Cloud checkpoint/Store 암호화·삭제·내구성·복구, 운영 경보 담당·수신 확인은 미인수입니다.
4. Vercel 대상 pin·배포, Terraform 구 web 선언, GCP 해제·Dedicated 비용/백업, 배포 후 trace/화면 대조·revision 복귀·P7 인수는 기존 경계 안에서 진행해야 합니다.

커밋·푸시·새 Cloud 자원·배포·유료 모델 호출은 하지 않았습니다. P0의 기존 무료 APAC probe, 공유 환경, PLAN71 미결과 기존 승인 경계를 유지합니다. 구체적인 조립·차단 조건은 [조립 계약](ASSEMBLY_global_20261104.md)을 따릅니다.
