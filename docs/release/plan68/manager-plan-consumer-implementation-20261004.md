# PLAN68 재시작 가능한 계획 소비·개인 후보 저장 — 2026-10-04

중단 시점의 계획 생산자 다음 경로를 구현했다. 실제 DB의 고정된 계획 실행 기록에서 원래 메시지·완료된 해석·업무 근거를 읽고, 현재 자료와 위임 정책으로 같은 검토 초안을 재구성한다. 모델이 만든 계획 후보는 개인 저장소에 한 번 저장하며 이후 소비자는 그 결과를 재사용한다.

이 증분은 개인 계획 후보의 복원·저장까지다. **mgr01 실행 허용, 기본 tick/메시지 worker 연결, 초기 Decision·검토 초안 게시, 메시지 처리 완료, 실제 업무 집행은 아직 미연결**이다. 테스트의 실행 기록은 명시적인 synthetic provenance이며 실제 common factory의 admission 성공 증거가 아니다.

## 구현

- `RunContextResolver.resolve_reference`는 성공적으로 완료된 mgr01 기록만 실행 lease 없이 읽는다. 실제 고정 정책의 예산은 유지하고 일반 `resolve`의 staged admission 검사는 유지한다. `PostgresRunStateStore`가 DB의 `termination_reason`을 보존하도록 수정했다.
- `ManagerPlanSourcePort`와 `PostgresManagerPlanSource`는 실제 child 실행의 identity/policy/lease/version/중지 상태를 확인한다. 성공한 원 해석을 참조로 복원하고 현재 개인 메시지 claim·본문 hash·자료 version/hash·매장·영업일·초안 preview·위임 정책을 다시 비교한다. 변경된 자료를 기존 preview에 덮어쓰지 않는다.
- `ManagerPlanConsumer`는 자료 복원→저장된 후보 조회→필요할 때 bounded 모델 호출→자료 재검증→개인 후보 저장 순서로 동작한다. 모델 호출은 DB transaction 밖에서 한다. 결과의 `manager_plan_prepared`는 해당 실행 단계의 완료이며 업무 완료나 메시지 처리 완료가 아니다.
- `ManagerPlanResultsPort`, `PostgresManagerPlanResults`, forward migration0149는 입력·preview hash와 실제 producer version에 결속된 immutable 후보를 저장한다. 현재 메시지 generation/처리 lease와 실행 lease를 commit 시 재검증한다. 과거 producer version은 같은 고정 자료의 실행 reclaim에서 재사용할 수 있고 미래 version은 거절한다.
- DB는 정확한 후보 필드 집합, 허용 행동·결과·근거·도구 위험, 빈 도구 인자, 고유한 자료 요청, 대기 조건과 timezone이 있는 재확인 시각을 검증한다. 재확인 시각은 실제 근거 관측 시점 이후여야 한다. 개인 RLS와 만료를 유지하며 Decision·draft·outbox를 쓰지 않는다.
- composition root에 opt-in source/results/consumer builder와 plan 전용 tick 분기를 추가했다. 실제 소비자가 없으면 명시적으로 거절하며 donor/workflow 경로로 우회하지 않는다. 기본 production caller는 아직 연결하지 않았다.

## 검증과 리뷰

최종 수치는 [source/check snapshot](evidence/manager-plan-consumer-candidate.json)과 아래 XML을 따른다.

- [실 DB 시험](evidence/manager-plan-consumer-pg-final.xml): **39 passed, 0 skipped**, session58776 terminal0. 원 자료/현재 권한/lease/version/중지/parent 종료 사유 변화 거절, 모델 호출 중 권한 철회, 후보 한 번 저장, 새 소비자와 실행 reclaim의 모델 중복 호출 방지를 검증한다. raw app INSERT 반례18개와 정상 wait/recheck/missing-input 왕복3개를 포함한다.
- [단위·계약·privacy·selector·아키텍처 시험](evidence/manager-plan-consumer-unit-final.xml): 115 passed, 0 skipped. plan 분기가 추가되어 기존 stage 변조 테스트의 기대 오류를 현재 분기 계약에 맞췄다. 거절 조건은 유지했다.
- source/관련 테스트 Ruff 통과, format639개 확인, `mypy src` 634개 통과, 루트 OpenAPI current. 웹 화면은 바꾸지 않았다.
- 독립 security review의 MEDIUM(raw INSERT로 잘못된 후보 저장), LOW(import order)를 수정했다. 필수 tool_name을 빼도 저장되던 문제를 [RED](evidence/manager-plan-results-raw-red.xml)로 먼저 재현했다. 새 SQL 검사에서 변수/컬럼 이름 중복을 실제 PG가 검출하여 qualified alias로 고쳤다. [중간 실패](evidence/manager-plan-results-sql-alias-failure.xml)는 보존한다.
- 최종 코드 검토는 scoped architecture CLEAR / security APPROVE, 잔여 issue0이다. [리뷰 기록](evidence/manager-plan-consumer-independent-review.md). 리뷰 Agent는 PG/pytest를 실행하지 않았으며 실제 시험 결과는 root 실행 증거다.
- [넓은 harness](evidence/manager-plan-consumer-harness.xml)는 **685 passed, 7 failed, 2 skipped**, session21674 terminal1이다. 기존 삭제 문서 citation5/scan1/PLAN66 source1이며 국소 성공과 별개다. [전체 gate 로그](evidence/manager-plan-consumer-full-gate.log)는 기존 docs/tmp lint182에서 중단되어 후속 full backend/web/build/security를 실행하지 못했다. 기존 삭제 문서를 복원하거나 실패 센서를 제외하지 않았다. 두 검사는 마지막 새 소비자 reclaim 테스트 추가 전 시작했으며 해당 추가 검증은 최종 PG39에서 통과했다.

PG fixture는 세션 schema DROP/각 테스트 TRUNCATE를 사용하므로 모든 PG 세션을 직렬로 실행했다. 전용 synthetic DB `127.0.0.1:55468/storeos_plan68_intake`만 사용했고 실제 고객, 외부 모델, 발신, 배포는 호출하지 않았다.

## 다음

저장된 계획 후보를 실제 runtime artifact/정책/근거에 결속한 최초 `ManagerNextAction`·audit와 기존 개인 intent publication transaction에 연결한다. 여러 항목의 부분 실패, 질문/미지원 답변, 메시지 settlement·중단/재시작/reclaim, 기본 API/worker/tick caller·active sensor를 인수한 뒤 mgr01 admission을 판단한다. 단순 후보 checkpoint를 최종 판단이나 실행 권한으로 취급하지 않는다.

Muse 이미지 기반 UI/UX는 PLAN_68B §7에, 기존 브랜드를 유지한 3D 마이파이소 캐릭터는 U01~03/VIS01~02에 반영되어 있다. 실제 새 화면·3D 자산·voice 구현은 남아 있다. 전체48/SMB12/PLUS5/Seamless·책임/wakeup/dispatch/완료/보고/개선·LOCAL/PILOT/EXPAND와 기존 GCP·시크릿·Kakao·LAB 보류를 유지한다. task 상태2complete/6in_progress/1verification/39pending, native goal ACTIVE다.
