# PLAN68 저장된 계획→최초 판단·검토 게시 — 2026-10-04

실제 저장된 개인 계획 후보를 고정 실행·현재 근거·정책·아티팩트에 결속된 최초 판단으로 변환하고, 기존 초안/판단/응답/메시지 완료 transaction에 연결했다. 개인 검토를 만들고 메시지 해석 처리를 끝내는 경로이며, **사용자가 업무를 수락했거나 업무를 실행·완료했다는 뜻은 아니다**.

## 구현

- manifest의 좁은 `mgr01` 아티팩트 조회를 실행 admission과 분리했다. private manager Decision은 실제 compiled manifest/model/prompt/executable/tool schema를 검증할 수 있다. `require_agent_run_capability`, active traffic registry, readiness와 기본 worker는 계속 닫혀 있다. 임의 domain capability를 아티팩트 목록에 허용하지 않았다.
- `ManagerDecisionRuntimeResolver`는 manager의 plan instruction/feature/intent_draft/private data/metrics-only trace/preview 정책을 검사한 후 실제 manifest와 실행 도구 registry에 결속한다. 실행 lease나 기본 control을 지어내지 않는다.
- source/results의 별도 `for_publication` 계약은 현재 live 계획 또는 성공적으로 완료되고 lease가 닫힌 계획만 읽는다. source/hash/preview/current policy/message claim은 유지하고, 일반 restore/get/save의 live-only 경계는 그대로다. actual cached row의 created_at을 최초 Decision/audit 시각으로 사용한다.
- `PostgresManagerPlanPublication`은 클라이언트가 준 후보를 받지 않고 실제 저장소에서 후보를 읽는다. stable UUID5 최초 판단/audit, 원 매장/업무/정책/전체 검토 basis, 실제 runtime/model/prompt/toolset/producer version을 만든다. read/compute의 인자는 기존 closed empty schema와 private plan result의 arguments/hash에 결속한다.
- 기존 `PostgresManagerIntentRepository.publish`의 transaction 안에 pre-insert guard를 연결했다. 메시지 claim·실행/중지·저장 후보·모든 interpretation 항목·latest private evidence·현재 실제 업무 projection·현재 위임/도구 정책을 다시 확인한다. 미처리 질문/책임/제어 항목이나 누락한 task를 메시지 DONE으로 숨기지 않는다. 현재 경로는 모든 항목이 준비된 task인 경우만 게시한다.
- 새 `margins_from_cursor`는 기존 마진 계산·권한·또래 비교 projection을 같은 cursor에서 재사용한다. 기존 API도 이 정본을 호출한다. 업무 source의 `read_from_cursor`는 동일 transaction에서 현재 사람/매장/기능 권한과 staffing/margin/grants 자료를 재검증해 중첩 message lock을 피한다.
- opt-in composition builder를 등록했다. 최초 Decision은 `INTENT_DRAFT`라 dispatch head로 선택할 수 없으며 Case·accepted work·outbox를 만들지 않는다. 답변 내용은 기존 prepared private assistant message 경계를 이용한다. 실제 답변 생성/항목별 worker orchestration은 후속 작업이다.

## 실제 검증

- 아티팩트 mgr01 결속이 없던 상태를 [unit RED](evidence/manager-plan-decision-artifact-red.xml)로, completed publication read/실 writer 부재를 [PG RED](evidence/manager-plan-publication-red.xml)로 확인한 뒤 구현했다. 첫 fixture import 오류는 수정하여 실제 부재로 실패하는 RED를 다시 실행했다.
- [관련 PG58](evidence/manager-plan-publication-pg-final.xml), session75654 terminal0: 실제 저장 후보→초안/최초 Decision/응답/DONE와 closed completed plan의 readonly 게시를 검증했다. 준비 이후 source/member/tools/stop/lease/version/미처리 항목 변화7종은 초안·판단·게시·outbox 0과 processing 유지로 rollback된다. 기존 plan source, private publication, actual common run factory의 staged rejection도 포함한다.
- [최종 source/finance PG40](evidence/manager-plan-publication-source-finance-pg.xml), session60399 terminal0: 같은 게시10종을 재검증하고 세 업무 source·마진 API/또래/공헌이익·finance RLS/security 회귀를 확인했다. 0 skipped이며 앞의58과 겹치므로 합산하지 않는다. 이 실행은 마지막 SQL 문자열의 Ruff 정리 이후다.
- [단위/포트/아티팩트/도구/selector/clean architecture91](evidence/manager-plan-publication-unit-final.xml) 통과. 별도 [finance 단위](evidence/manager-plan-publication-finance-unit.xml)는6 passed/4 skipped이며 skip된 DB 보안4개는 후속 PG40에서 실제로 통과했다.
- source/관련 tests Ruff와 format638 통과, `mypy src`635 통과, 루트 OpenAPI current. 웹은 변경하지 않았으며 새 manager UI나 동적 웹 인수를 이 숫자로 주장하지 않는다.
- 독립 architecture CLEAR / security APPROVE, 잔여 issue0. [리뷰](evidence/manager-plan-publication-independent-review.md). 리뷰는 read-only Ruff/mypy/소스 검토이며 실제 PG/pytest 실행 주체는 root다.
- [넓은 harness](evidence/manager-plan-publication-harness.xml)는685 passed/7 failed/2 skipped, session26443 terminal1이다. 기존 삭제 문서 citation5/scan1/PLAN66 source1이며 [전체 gate](evidence/manager-plan-publication-full-gate.log)는 기존 docs/tmp lint182에서 중단되었다. 이후 full backend/web/build/security는 실행되지 않았다. 삭제 문서와 실패 센서를 그대로 보존한다. 모든 시험 handle은 terminal이다. 최종 source/check 상태는 [snapshot](evidence/manager-plan-publication-candidate.json)을 따른다.

모든 PG는 전용 synthetic `127.0.0.1:55468/storeos_plan68_intake`에서 직렬로 실행했다. 실제 고객/외부 모델/발신/배포를 호출하지 않았다. synthetic frozen mgr01/manifest와 controlled 후보는 actual production admission·현장 사용 증거가 아니다.

## 다음 실제 연결

게시된 실제 계획의 인간 confirm을 검증한다. 기존 acceptance `_basis`는 message/event basis만 읽고 새 `manager-work-evidence`를 아직 수락하지 못하므로 actual current evidence/원 projection/권한/정책을 확인하는 경로를 연결해야 한다. 검토 만료와 처리 lease의 수명을 분리해 사람이 검토할 수 있는 명시적 TTL을 보존한다. 수락 후 snapshot의 수명은 개인 초안 삭제와 별개여야 한다.

그 뒤 실제 message worker의 분류→다중 계획→답변 생성→게시·응답 유실/중단/재시작/reclaim, 질문/미지원/항목별 실패와 기본 caller/active sensor를 인수하고 mgr01 admission을 판단한다. `decision.accepted` audit 이름만으로 draft를 업무 수락이나 dispatch로 해석하지 않는다.

전체48/SMB12/PLUS5/Seamless·지속 책임/재개/새 사실/승인/중지/완료/보고/개선·Muse UI/3D MyPAISO/voice·LOCAL/PILOT/EXPAND, 기존 GCP/시크릿/Kakao/LAB 보류는 유지한다. task2complete/6in_progress/1verification/39pending, native goal ACTIVE다. 이번 게시 경로는 K04 전체 인수 완료가 아니다.
