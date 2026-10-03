# PLAN68 종료 해석 인계·검토 초안·계획 실행 요청 — 2026-10-04

성공적으로 종료한 private interpretation의 근거를 현재 메시지 claim 아래에서 후속 계획이 읽고, actual source/current policy로 단발 업무 초안을 준비하도록 구현했다. actual common run factory에 보내는 계획 요청은 preview/source/evidence/policy를 고정한다. **mgr01 admission·실제 plan consumer·private material의 durable 저장/정확 재구성·Decision/게시·message settlement는 아직 미연결**이다.

## 구현

- `ManagerInterpretationRepositoryPort.for_planning`을 별도 읽기 표면으로 추가했다. live producer의 기존 정확한 lease/version 또는 successful completed producer만 허용한다. completed는 termination_reason=completed, closed lease, monotonic version, exact frozen identity/policy, no stop를 요구한다. current private membership/source/message generation/retention/claim을 먼저 검증하며 종료된 run을 다시 열지 않는다. get/save는 live-only를 유지한다.
- WorkEvidence의 planning_input은 이 read-only handoff와 두 번째 current private fence를 사용한다. failed/policy_denied/cancelled 종료는 인계할 수 없다. 실제 자료 reread/hash/latest version/expiry 검사는 유지한다.
- `PostgresManagerPlanPreparer`는 실제 planning input에서 현재 위임 정책을 compile하고 현재 private message content를 읽어 원래 objective에 결속한 task draft를 만든다. task+단일 매장만 대상으로 하며 질문/불명확한 대상은 None이다. UUID5와 evidence observation time을 사용해 같은 근거/정책의 초안을 재생성해도 ID/preview가 같게 했다.
- `ManagerPlanPreparation`은 typed input과 draft의 scope/message/owner/generation/basis/expiry/task kind/summary/targets/empty args를 비교한다. required assessment facts와 human attestation을 provisional completion guard로 유지한다. 임의 업무 목표를 조사 결과 하나로 완료했다고 판단하지 않는다. K11 objective-specific completion compiler 전까지의 검토 material이며 전체 자율 완료 의미의 최종 구현이 아니다.
- `PostgresManagerRunProducer.create_plan`은 actual WorkEvidencePort 입력을 다시 검증한 뒤 generation/item 안정 키와 compiled instruction/feature/date·input/source/evidence hash·original interpretation run·draft subject/preview/policy metadata만 common factory에 넘긴다. raw body/private content URI를 graph_runs authority에 넣지 않는다.
- common factory는 실제 policy freeze 후 preview의 ref/version/hash/compiled authorization digest가 같아야 INSERT한다. 변경되면 fail-closed다. mgr01의 기존 require_agent_run_capability를 유지해 actual producer의 새 run 생성은 계속 not enabled로 거절한다. fake allocator/등록으로 긍정 admission을 만들지 않았다.
- preparer의 opt-in parts/root builder와 port sentinel을 추가했다. 실제 default tick/API caller는 아직 공급하지 않는다.

## 검증

- completed producer에서 기존 get 경로가 stale claim으로 RED인 실제 PG 사례를 재현한 뒤 for_planning으로 성공 인계를 허용했다. 기존 get은 계속 거절하며 lease가 NULL/completed 상태 그대로다. unsuccessful termination3종은 인계하지 못한다.
- actual source/current-policy preview component3 통과 후 policy DTO 필드명 오류를 mypy/PG가 검출했다. ResponsibilityPolicyBinding의 실제 policy_ref/version/content_hash로 수정했다. provisional material의 동일 재생성, 원문 objective/업무 담당/basis/current scope, 질문의 task 변환0, revocation을 확인했다.
- 독립 security review HIGH: forged preparation의 item_index/objective_ref/intent_id/version/created_at을 producer가 충분히 검증하지 않았다. **실제 PG5 RED**, [XML](evidence/manager-forged-preview-red.xml). current claimed content와 deterministic subject/evidence index/version1/observed time을 producer에서 다시 비교하도록 수정했다. 최종 관련45에서 모두 factory 호출 전 거절한다.
- **최종 실제 synthetic PG45 passed/0skip**, session82267 terminal0. [XML](evidence/manager-plan-handoff-pg-final.xml). actual source/private handoff/preparation/producer request·legacy checkpoint/common factory를 검증했다. request capture는 controlled factory seam이고 actual factory는 staged rejection이므로 mgr runtime/admission 증거가 아니다.
- **최종 unit/ports/model/privacy/tick/consumer/preview-policy/donor/cleanarch109 passed/0skip**. [XML](evidence/manager-plan-preparation-unit-final.xml). source Ruff/format633/mypy682/root OpenAPI current 통과. web은 바꾸지 않았다. 마지막 forged-producer 수리는 PG45·focused static·독립 재검토의 증거다.
- 넓은 harness781passed/7failed/2skip, session60482 terminal1. [XML](evidence/manager-plan-handoff-harness.xml). 기존 deleted-doc citation5/scan1/PLAN66 reference1이며 사용자 삭제를 복원하거나 테스트를 제외하지 않았다. 이 broad 진단은 마지막 forged preview 수리 전이다.
- verify:full은 기존 docs/tmp lint182에서 중단했다. [로그](evidence/manager-plan-handoff-full-gate.log). 후속 full backend/web/build/security는 실행되지 않았다. 전체 release gate는 미통과다.
- 최종 독립 architecture CLEAR/security APPROVE issues0. [검토](evidence/manager-plan-handoff-independent-review.md). 실제 admission/default caller/plan consumer/material durability/downstream writer는 WATCH다.

모든 시험 handle은 terminal이다. 마지막 PG 검증은 이전 PG handle들의 terminal 확인 뒤 synthetic127.0.0.1:55468/storeos_plan68_intake에서 실행했다. 이후 PG는 session DROP/각 test TRUNCATE fixture 때문에 반드시 직렬 실행한다. 실 고객/live model/발신/배포는 호출하지 않았다. [현재 source/check snapshot](evidence/manager-plan-handoff-candidate.json)을 기준으로 재개한다.

## 다음

실제 plan consumer가 frozen request에서 original interpretation/message/evidence를 로드하고 current private claim/source를 검증한 뒤 동일 preparation을 정확 재생성해 preview/hash/policy를 비교하도록 연결한다. prepared material을 atomically 저장하는 대안과 정확 재구성의 trade-off는 현재 review WATCH다. source/policy 변화 시 임의 재판정으로 기존 preview를 덮어쓰지 않는다. canonical candidate→initial Decision/private publication·message settlement/복구·question/unsupported response·item-level failure lifecycle·actual artifact/sensor/default tick/API caller를 인수한 뒤 mgr01 admission을 판단한다.

전체48/SMB12/PLUS5/Seamless·책임/wakeup/source/lifecycle/dispatch/중지/완료/보고/개선·Muse UI/3D MyPAISO·voice·LOCAL/PILOT/EXPAND와 GCP/시크릿/Kakao/LAB 보류를 유지한다. task 상태2complete/6in_progress/1verification/39pending, native goal ACTIVE다. K04/전체 완료를 주장하지 않는다.
