# PLAN68 비공개 해석 실행·복구 증분 — 2026-10-04

메시지를 실제 current source로 복원해 bounded 모델로 분류하고, 같은 입력의 분류 결과를 재시작 후 다시 사용하도록 구현했다. canonical 실행 생성기·정책 공급자·tick selector를 재사용한다. **mgr01 outer admission은 계속 닫혀 있고 default tick production caller·후속 업무 계획/게시·메시지 완료는 미연결**이다.

## 변경

- 실제 PostgresPolicyProvider의 mgr01 interpret는 `manager.intake.v1`, `manager-dc-v1`, `metrics-only-v1`, manager_intake no-delegation, 도구0/A0행동0으로 고정한다. 업무 미정 해석에 F03 권한을 기본 배정하지 않는다. plan은 명시한 feature의 compiled instruction과 도구만 쓴다.
- 공통 run factory의 store_id=None 예외는 mgr01 interpret의 owner/HQ로 제한한다. plan/store_manager와 기존 capability는 매장 범위를 요구한다. workflow 차용을 막고 기존 require_agent_run_capability를 유지해 staged mgr01 실제 생성은 거절한다.
- PostgresManagerRunProducer는 현재 source를 검증한 뒤 공통 factory를 호출한다. 메시지+claim generation의 안정 키와 source digest·prepared/expiry·processor owner metadata만 저장한다. raw body/private content ref는 graph_runs에 넣지 않는다. restore는 frozen 시각·expiry와 현재 source/alias/권한을 다시 비교한다.
- final interpretation profile guard를 producer restore와 tick dispatch에 적용한다. stage/ref/feature·workflow·DCM·trace·delegation·tool/A0 drift는 실제 소비자 전에 거절한다. donor/업무 workflow로 떨어지지 않는다.
- 새 ManagerInterpretationSnapshot/RepositoryPort와 forward0147은 비공개 분류 checkpoint다. 질문/task/responsibility/change/stop·unsupported를 그대로 보존하며 특정 업무로 임의 매핑하지 않는다. IntentDraft·Case·Responsibility·Decision·외부 발신·processing 완료를 생성하지 않는다.
- PostgresManagerInterpretationRepository의 get/save는 **한 짧은 transaction 안에서** 현재 owner/membership·conversation·source body/hash·aliases·message generation/lease, 그리고 정확한 frozen runtime identity/policy·schema·run version/lease·stop을 검증한다. 모델 호출은 transaction 밖이다. source adapter의 같은 검증을 caller transaction에서 재사용하도록 분리했다.
- 동일 source/generation의 다른 items는 conflict다. cache도 source/scope/owner/expiry·target/due를 다시 검증한다. saved producer version은 현재 claimed version보다 미래일 수 없다. queue reclaim으로 current version이 증가했을 때 이전에 commit한 version을 재사용할 수 있어야 하므로 equality 대신 monotonic 검사를 쓴다.
- typed consumer는 current access→frozen input restore→검증된 cache→필요할 때만 실제 GatewayManagerIntelligence/create_agent/ToolStrategy→private commit 순서다. opt-in composition은 actual access resolver/source/Gateway를 제공하고 per-model-turn source validator를 연결한다. `DriveOutcome(done=True,manager_interpreted)`는 **해석 graph stage 종료**만 뜻한다.

## 검증

- profile dispatch의 잘못된 trace/tool/delegation/A0/stage/feature 6개가 RED였다가 guard 추가 후 GREEN이다. 새 consumer·checkpoint adapter는 미구현 import RED 후 구현했다. policy의 초기 RED·수리와 이전 producer/profile PG17도 이번 연결의 선행 증거다.
- 독립 security 검토가 raw app INSERT의 forged target/cache 재사용 HIGH를 찾았다. 실제 PG 두 사례가 DID NOT RAISE로 RED였다. [RED XML](evidence/manager-interpretation-raw-item-red.xml). DB item schema/대상/due 검사와 cache 공통 검증을 추가한 뒤 최종 관련 묶음에서 둘 다 통과했다.
- **최종 실제 synthetic PG46 passed/0 failed/0 skipped**, session8944 terminal0. [XML](evidence/manager-interpretation-pg-final.xml). source/current policy/factory/delegation·private checkpoint/실 조립을 검증한다. run provenance는 명시한 synthetic fixture이며 실제 artifact/admission을 증명하지 않는다. controlled provider와 실제 LangChain/Gateway adapter/PG의 L1이며 live model L2가 아니다.
- cache 재시작/다른 items conflict·권한/alias/lease/version/stop 변경·raw app forged target·privileged cache corruption·RLS/UPDATE 거절·reclaimed current2/saved1·future saved version 거절을 확인했다. 실제 consumer DI의 모델 호출1/metrics_only/DCM009, 호출 중 revocation 뒤 저장0을 확인했다. 해석 후 processing은 PROCESSING이며 업무/Decision/outbox0이다.
- **최종 단위·도메인/ports·모델/개인정보·composition·donor/clean architecture106 passed/0 skipped**. [XML](evidence/manager-interpretation-unit-boundary.xml). PG와 합산하지 않는다.
- 넓은 harness/관련 묶음은 **778 passed/7 failed/2 skipped**, session35588 terminal1이다. [XML](evidence/manager-interpretation-harness.xml). 기존 삭제된 고객 문서 citation5/scan1/PLAN66 evidence1이다. 삭제를 복원하거나 검사를 제외하지 않았다. 이 실행은 마지막 cache hardening 전의 진단이며 현재 후보의 최종 부분 검증은 PG46/unit106/static이다.
- source 및 관련 tests Ruff 통과, format629파일·mypy677파일 통과. root `pnpm run api:check`는 current이며 web 파일은 수정하지 않았다. web 하위 api:check는 다른 Python으로 drift를 신고했으나 정본 root uv 명령으로 current를 확인했다. 생성 TypeScript를 덮어쓰지 않았다.
- **verify:full 미통과**: 기존 문서/tmp 생성기 lint182에서 중단, 후속 full backend/web/build/security는 실행하지 못했다. [로그](evidence/manager-interpretation-full-gate.log). 중간 시험의 fixture table명/stop shape·재실행 시 app function 잔존 문제는 table명/정상 stop shape/CREATE OR REPLACE로 수정했다. DB/센서 guard를 끄지 않았다.
- 독립 architecture CLEAR/security APPROVE issues0. HIGH 수리와 마지막 monotonic version 의미를 재확인했다. [검토](evidence/manager-interpretation-independent-review.md). 전체 runtime/worker/intake readiness는 WATCH다.

모든 test handle은 terminal이다. 다음 세션은 [source snapshot](evidence/manager-interpretation-candidate.json)을 확인하고 살아 있는 시험으로 오인하지 않는다. PG fixture는 session DROP public/각 test TRUNCATE를 하므로 전용 synthetic127.0.0.1:55468/storeos_plan68_intake에서 **직렬 실행**한다. 실 고객·live model·발신·배포는 호출하지 않았다.

## 다음 구현

현재 producer/profile/selector/typed checkpoint consumer를 actual artifact·active source sensor와 default tick assembly에 연결한다. classification checkpoint를 current private message claim 아래에서 후속 per-item planning에 인수하고, actual workload source의 normalized evidence→immutable draft/preview→frozen plan run→canonical Decision/private publication으로 연결한다. 질문/unsupported에는 업무 권한을 만들지 않고 별도 응답/clarification을 제공한다. source/message claim의 expiry·hard-exit·reclaim·최종 processing settlement 및 실제 API/worker caller를 함께 인수한 뒤 mgr01 admission을 판단한다.

이어서 책임/wakeup/source producer·dispatch/중지/완료/보고/개선·Muse UI/3D MyPAISO·voice와 전체48/SMB12/PLUS5/Seamless·LOCAL/PILOT/EXPAND를 진행한다. 기존 GCP·시크릿·Kakao·LAB 보류와 사용자 변경/삭제를 유지한다. 작업 상태는 **2complete/6in_progress/1verification/39pending**, native goal ACTIVE다. K04/전체 완료를 주장하지 않는다.
