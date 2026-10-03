# PLAN68 메시지 입력·모델 호출 재검증 — 2026-10-04

이전 실제 업무 source/tool 연결에 이어 **접수된 private message를 현재 권한·claim으로 읽고 검증 가능한 모델 입력으로 만드는 경로**를 구현했다. 전체 48개 작업과 SMB/PLUS·Seamless·LOCAL/PILOT/EXPAND 목표를 유지한다. mgr01 실제 실행 생성·프로필·소비자·결과 게시·새 화면은 아직 인수하지 않았다.

## 구현

- `ManagerMessageInputSourcePort`와 immutable snapshot을 추가하고 ports 단일 표면·runtime contract sentinel에 등록했다. snapshot은 user message, tenant/conversation/source, processing owner/generation/lease, retention, normalized body/hash, verified store targets를 결속한다. 본문은 snapshot repr에 나오지 않는다. 이 DTO 자체는 인가 증거가 아니며 실제 adapter가 현재 상태를 읽는다.
- Postgres adapter는 기존 processing repository의 current access·conversation→claim lock 순서를 사용한다. private owner와 conversation이 일치하는 content/hash/expiry 및 현재 매장 이름을 짧은 transaction에서 읽는다. 모델 호출 중 transaction을 유지하지 않으며 receipt 상태를 완료로 바꾸거나 결과를 게시하지 않는다.
- input factory는 실제 message sequence/created_at의 basis와 lease/content/conversation의 가장 이른 expiry, owner/generation·scope·target mapping을 얼린다. 개인 body ref·actor ID·canonical store UUID를 별도 metadata로 model payload에 전달하지 않는다. 사업 이름 label과 server `option_ref`로 여러 매장을 구별하고 canonical target reference는 digest에 결속한다. label은 bounded sanitized store business name이며 직원 이름을 조회하지 않는다. 원문 text는 현재 intake의 normalized-summary 규약을 재사용하며 일반 원문/PII 처리·파기 인수는 K15에 남는다.
- `validate_interpretation`은 frozen value를 그대로 신뢰하지 않고 실제 private source·current membership·claim·store names를 다시 읽는다. 원래 preparation time과 더 짧은 expiry만 보존한 canonical input을 전체 비교해 text/evidence/target alias/claim 변경을 거절한다. 이 검증은 message interpretation용이며 workload planning의 추가 사실은 해당 실제 source owner 검증이 필요하다.
- `GatewayManagerIntelligence`의 기존 LangChain per-model-turn middleware에 current source validator를 연결했다. production `build_manager_intelligence`는 enabled 상태에서 callable validator가 없으면 거절한다. component constructor의 optional hook은 독립 모델 경계 테스트용이며 실제 producer/worker는 production builder와 실제 source validator를 공급해야 한다.
- source builder는 supplied processing owner를 재사용한다. flag off는 dependencies를 읽지 않고 None이다. source preparation과 model hook을 등록했지만 실제 graph run producer/selector·worker나 canonical draft publication을 만들었다고 주장하지 않는다.

## 검증

- 최초 새 PG source test는 module 미구현으로 RED였다. 실제 claim/source/version/name/expiry/current revocation·tampered input과 multi-store alias binding을 GREEN으로 만들었다.
- model payload의 `token` key가 기존 secret 검사에 걸리는 반례를 확인했다. 검사기를 약화하지 않고 server 선택 참조를 뜻하는 `option_ref`로 바꿨다. 기존 real StaticModelGateway/ToolStrategy 경계도 nonempty business label로 통과한다.
- 실제 DB source load 이후 revoked이면 controlled provider **0회**다. 첫 framework model turn에서 실제 membership을 철회하면 다음 provider call은 차단돼 총 **1회**다. real LangChain + synthetic PG + controlled provider의 L1 증거이며 live model/실 mgr01 run 품질 증거는 아니다.
- 최종 source/기존 processing PG: **34 passed, 0 failed, 0 skipped**, session2332 terminal0. [XML](evidence/manager-message-input-pg-final.xml). 신규 source 13case와 기존 claim/reclaim/retry/retirement 회귀다.
- 최종 모델/privacy/ports/DI/기존 manager tools: **89 passed, 0 failed, 0 skipped**, terminal0. [XML](evidence/manager-message-input-unit-final-current.xml). 이전 88회는 새 port signature/nonempty label 확인 전이며 최종89가 이를 대체한다. 숫자를 합산하지 않는다.
- 전체 harness 및 관련 경계: **774 passed, 7 failed, 2 skipped**, session84774 terminal1. [XML](evidence/manager-message-input-harness-final.xml). 실패7개는 기존 삭제된 고객 문서를 읽거나 참조하는 검사다. 삭제를 복원하거나 센서를 제외하지 않았다.
- source/변경 test Ruff·format622파일 통과, mypy671파일 통과, OpenAPI TypeScript current. web 파일을 바꾸지 않았으며 이전 UI E2E를 새 화면 인수로 세지 않는다.
- `verify:full` 초기 실행에는 새 sentinel의 line length 1건이 추가됐고 이를 수정했다. 재실행은 기존 문서/tmp 생성기 lint **182건**에서 중단했다. 전체 backend/web/build/security 후속 stage는 실행되지 않았다. [최종 로그](evidence/manager-message-input-full-gate-final.log).
- 독립 architecture **CLEAR**, security **APPROVE**, scoped issues0. [검토](evidence/manager-message-input-independent-review.md). 전체 K04/mgr01 readiness는 WATCH다.

[현재 source hash·명령·결과](evidence/manager-message-input-candidate.json)를 따른다. 모든 검사 handle은 종료했다. PG는 전용 synthetic 127.0.0.1:55468에서 직렬로 실행했으며 live provider·실 고객·외부 발신·배포는 호출하지 않았다.

## 다음 연결

현재 canonical message/input digest를 실제 mgr01 runtime artifact/profile·run producer·active sensor/graph selector에 연결한다. workload planning의 실제 normalized source basis를 공급하고, 해석·초기 계획 후보를 canonical draft/preview/Decision/publication owner로 commit하는 message lease consumer를 구성한다. producer input digest와 publication/confirm의 출처를 결속하고 hard-exit/restart 복구·actual production caller를 인수한 뒤 intake를 판정한다.

책임/wakeup·원천 사건·승인·중지·완료·선제 보고·개선·Muse UI/3D MyPAISO·voice 및 전체 확장 인수는 계속 남아 있다. K04/전체 계획 완료로 올리지 않고 native goal ACTIVE와 기존 GCP·시크릿·Kakao·LAB 보류, 사용자 변경·문서 삭제를 유지한다.
