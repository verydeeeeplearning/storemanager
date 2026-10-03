# PLAN68 구현 체크포인트 — 2026-10-03

이 기록 이후의 현재 진척은 [메시지 처리 저장 후속](message-processing-implementation-20261003.md)과 실행 대장을 따른다. 아래 표·검사 수는 이전 체크포인트 시점의 기록이다.

사용자 요청에 따라 현재 구현과 이후 재개 지점을 기록했다. 전체 범위는 **48개 작업·20개 요구·M0~M6** 그대로다. 현재는 **M0 계약 및 M1 대화 저장/API의 부분 구현**이며 자율형 매니저 전체 완료는 아니다.

## 구현 표시

| 상태 | 작업 | 구현된 범위 | 남은 범위 |
|---|---|---|---|
| ✅ 완료 | C01 | HEAD/기존 변경/lock/schema/실행 경로/환경 기준선, 검사 결과와 실패 분류 | 후속 변경의 검증은 각 작업에서 수행 |
| ✅ 완료 | C02 | 로컬 제품 SPEC·결정 대장, 기존 query-only/권한/승인 경계 유지 | 명시된 외부값은 해당 후속 단계에서 확정 |
| ◐ 진행 | C03 | 기존 계획·외부 보류·인수 경계 기록 | 실제 후속 caller·gate 연결 대사 |
| ◐ 진행 | K01 | 대화·처리 receipt·책임·stop epoch·다음 행동·정본 근거·사건 계약, 현재 actor 포트 | mgr01의 실제 graph/tool/artifact/sensor 조립 계약 완결 |
| ◐ 진행 | K02 | migration 0139, 개인 대화 PG/RLS·원자 저장·멱등·CAS·DB 상태 가드 | 책임·결정·사건·의도/업무 연결의 저장 |
| ◐ 진행 | K03 | 실제 FastAPI·서비스·DI·현재 권한 resolver·메시지 cursor·OpenAPI | 대화 목록, 실제 처리 소비자와 재시작 인수 |
| ◐ 검증 중 | U01 | 메시지/업무/예약/완료의 순수 TS projection·enum/라벨 parity | K01 최종 계약과 실제 화면 연결 재검증 |
| ◐ 진행 | Q01 | RED/GREEN·실 PG·실 API·실패 분류, 20개 요구 추적 대장 | 전체 게이트 재검증·후속 인수 센서 |
| ☐ 미착수 | 나머지 40개 작업 | 일부 공통 계약을 선행 준비했으나 작업 완료 증거 없음 | K04~K18, U02~U16, Q02~Q10, C04 |

체크한 **구현 범위**와 큰 작업의 **전체 완료**를 구별한다. 현재 작업 단위 완료는 C01/C02이고, K01~K03 및 U01/Q01을 전체 완료로 처리하지 않았다.

## 실제 코드·API

- `manager_conversation.py`: 개인 소유자·현재 scope·보존 만료, 정제 본문 참조, 접수/처리 구분, lease 세대·재시도 상한·권한 철회/만료 종료.
- `manager_responsibility.py`, `manager_next_action.py`, `manager_events.py`: 책임 상태·중지 barrier, 정본 근거/정책/admission, 사건 replay 충돌. 실제 효과·완료 권위를 대체하지 않음.
- `0139_agent_conversations.sql`: conversations, stores, contents, messages, processing, commands의 **신규 표 6개**. owner·현재 역할/멤버십·전체 매장·만료 RLS, 복합 FK, counter/terminal 가드.
- `conversation_repository.py`, `conversation_access.py`: 실제 app-role 저장·조회·원자 append·현재 권한·private content 검증. Owner/HQ의 tenant-wide 권한 유지.
- `application/use_cases/manager_conversations.py`, `api/manager_conversations.py`, main/composition: 실제 생성·상세·메시지 조회·접수 연결. DB 오류 본문 비노출, 정상 응답 private/no-store.
- `web/lib/manager-conversation-contract.ts` 및 생성 API 타입: 순수 화면 상태 계약. **새 manager 화면/BFF는 아직 없다.**

| API | 현재 상태 |
|---|---|
| `POST /v1/manager/conversations` | 생성·멱등·현재 권한 확인 구현 |
| `GET /v1/manager/conversations/{id}` | 개인 대화 메타데이터 조회 구현 |
| `GET /v1/manager/conversations/{id}/messages` | 정제 본문·처리 상태·서명 cursor 조회 구현 |
| `POST /v1/manager/conversations/{id}/messages` | 원자 저장 구현. **실 processor 미준비 시 503** |
| `GET /v1/manager/conversations` | 목록 미구현 |
| 기존 `/v1/assistant/conversations` | 단발 조회 계약 유지 |

`MANAGER_CONVERSATIONS_ENABLED` 기본은 off다. 명시적인 `MANAGER_RETENTION_POLICY_REF`, `MANAGER_RETENTION_SECONDS`, `MANAGER_CURSOR_SECRET`가 필요하다. 코드의 기술적 기간 상한은 법적 보존기간 확정이 아니다.

**플래그만으로 intake를 열지 않는다.** 생산 composition은 실제 K04 처리 소비자를 아직 공급하지 않는다. 실 API→PG 시험의 readiness는 명시적인 controlled seam이며, 모델 처리나 업무 수행의 증거가 아니다.

## 확인한 검증

| 검사 | 결과 | 증거(이 폴더 기준) |
|---|---|---|
| 실 PG·RLS·실 API·표 격리 | **32 passed / 0 skipped** | `evidence/root-intake-pg-bundle.xml` |
| 서비스·API·DI·계약 회귀 묶음 | **97 passed**, 이후 헤더 시험 별도 추가 | `evidence/root-intake-unit-bundle.xml` |
| 최종 API 단위 | **45 passed** | `evidence/product-conversation-api-evidence.json` |
| 이전 도메인 묶음 | **189 passed**, 당시 소스 기준 | `evidence/root-contract-bundle-reviewed.xml` |
| 전체 웹 verify | **exit 0**, 웹 2698 passed/6 skipped, mobile 61·mock 7·타입/lint/OpenAPI 포함 | `evidence/root-intake-web-verify.log` |
| 전체 mypy | **649 source files 통과** | `evidence/root-intake-port-conformance.log` |
| import·OpenAPI·prod 조립 재검증 | **11 passed**, 실제 운영 배포 증거 아님 | `evidence/root-baseline-import-assembly-recheck.xml` |
| Windows 격리 실행 인코딩 | 반례 후 **2 passed** | `evidence/root-entry-encoding-green.xml` |
| 라벨 parity·등록·기존 회귀 | **42 passed** | `evidence/product-message-label-evidence.json` |
| 기존 대화 패널 브라우저 회귀 | **17 passed**(setup 1 + 기존 flow 16) | `evidence/root-assistant-e2e.json` |
| 안정화 후 awaiting_impl 수집 | **0 selected, 8829 deselected, exit 5** | `evidence/root-stable-awaiting-inventory.log` |

숫자는 겹치는 묶음이므로 합산하지 않는다. 기존 UI 회귀는 새 manager UI 인수가 아니며, awaiting_impl 0도 계획 미구현 0이라는 뜻이 아니다. 일부 로그는 로컬 ignored 산출물이므로 다른 checkout으로 인계할 때 함께 보존한다.

## 미완료 표시

- [ ] mgr01 실제 capability/graph/instruction/tool/artifact/sensor와 모델의 다음 행동 판단.
- [ ] 책임·결정·사건의 PostgreSQL 저장과 실제 호출자.
- [ ] 메시지 worker의 claim/reclaim·분류/답변·complete/fail·retirement·프로세스 재시작 복구.
- [ ] 의도 검토 확정→Case/지속 책임 접수·연결.
- [ ] 대화 목록·`/manager`·BFF·재방문·모바일 입력.
- [ ] M2 시간/자료/응답 기반 재개와 실제 다음 행동 변경.
- [ ] M3 승인·부모 중지·근무/마진/지원사업의 전체 흐름.
- [ ] M4 선제 보고·도달·개선/철회·반환/실제 파기.
- [ ] M5 실제 음성·실제 모바일 기기 인수.
- [ ] M6 비용·관측·전환/복구·파일럿·운영 인수.

현재 어댑터 센서는 `ManagerMessageProcessingPort`, `ManagerResponsibilityRepositoryPort`, `ManagerDecisionRepositoryPort`, `ManagerEventRepositoryPort`의 미연결을 **실패로 유지**한다. 예외 목록으로 숨기지 않았다.

## 전체 게이트의 남은 문제

이전 전체 backend 검사는 **종료(exit 1)**: 8602 passed / 18 failed / 34 errors / 50 skipped. 새 K02 PG/API는 그 실행에 수집되지 않았고, 실행 중 소스 변경도 있었으므로 최신 후보의 최종 검사로 해석하지 않는다.

- 수정/재검증: domain import cycle·OpenAPI·라벨 parity·Windows 인코딩. prod artifact 조립도 새 프로세스에서 통과.
- 남음: 위 네 포트의 어댑터, 기존 삭제/누락 문서·증거 경로 7건, KP/AGE/pgvector DB 미준비 setup 오류 34건.
- `verify:full`은 기존 문서/임시 생성 스크립트 4파일의 ruff 182건에서 중단됐다. 사용자 작업을 임의 복원하거나 검사 상한을 완화하지 않았다.
- 종료 뒤 pool closed-stream 로그는 별도로 분류했다.

[전체 실패 분류](evidence/qa-backend-baseline-triage.json). **LOCAL/PILOT/EXPAND 모두 미통과.**

## 재개 지점과 환경

1. 이 파일, [48개 작업 대장](implementation-status.json), PLAN68A K01~K04를 읽는다.
2. **다음 코드:** 네 미연결 포트의 실제 저장/처리 어댑터와 mgr01 조립을 연결한다. 원 접수 scope·현재 권한·정본 근거·멱등 복구를 함께 검증한다.
3. 실제 모델/worker 준비 전 intake gate는 유지한다. 이후 실제 소비·kill/restart·중복·권한 철회 인수를 통과시킨다.
4. `/manager`·BFF·목록·입력은 기존 순수 projection과 생성 API 타입을 사용한다.
5. 전체 backend는 기존 실패 원인과 KP 환경을 정리한 뒤 새 후보에서 재실행한다. **끝난 78493 세션을 다시 기다리지 않는다.**

- HEAD `4a1712377e071e781c706c2e06f3a57ae63c3241`. **미커밋 상태**, 기존 사용자 변경 보존.
- **진행 중인 테스트 없음**, :3000 listener 없음. 이전 78493 및 새 35951/10495 등 종료 확인.
- 전용 PG container `storeos-plan68-db-20261003` 실행 중, id `a0a85f00bd0c4fcd9adbf6749e7cac8b2f4751c2b68e6adc9a9f7d6e411275bb`, PG16.15, **127.0.0.1:55468**.
- M1 DB **storeos_plan68_intake**, 새 표 6개 존재 확인. 이전 전체 DB **storeos_plan68_test**와 구별.
- conftest는 **DROP SCHEMA**를 한다. test DSN 3개(ADMIN/APP/SANDBOX_CONTROL)를 모두 동일한 전용 DB로 지정하고 host/port/DB를 검증한다. `.env`를 일반 pytest에 로드하지 않고, 같은 DB에 pytest를 동시에 실행하지 않는다.
- migration source head **0139**. 다음 번호는 재개 시 실제 목록을 재확인.
- 이전 build cache `.omx/plan68/build-cache-20261003` 보존.
- GCP 실제 작업·기존 시크릿 회전·Kakao·LAB 사인오프 보류 유지.
