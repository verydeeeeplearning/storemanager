# PLAN68 K08-B 지시 충돌 도메인 준비

상태는 중간 구현이다. 사용자 승인된 PLAN68 전체 범위 안에서 부모가 분리한 순수 도메인 서비스와 단위 시험만 구현한다. K08-B 완료나 M3 게이트 통과를 뜻하지 않는다.

## 근거와 현재 갭

- `PLAN_68A_agent_manager_contracts.md` P68-K08은 같은 target/version의 정당한 지시를 보존하고, 충돌하는 action만 HOLD하며, 자료 읽기와 대안 준비를 계속하도록 요구한다. 역할 서열에 따른 자동 승자 선택은 없다. Q04의 이견 여정도 같은 규칙을 따른다.
- `manager_authority.py`의 `require_write_authority`는 필드별 정본 writer를 구분한다. HQ와 점주 사이의 권한 순위를 정의하지 않는다.
- `delegation_policy.py`의 `CompiledDelegationPolicy`는 상위 금지와 안전 overlay를 합친다. 새 지시나 직원 선호가 해당 금지를 완화하지 못한다.
- `ConversationAccess`는 현재 검증된 역할과 매장 목록을 담고, `ManagerRepositoryActor`는 현재 멤버십 재검증을 요구한다. 역사적 actor/ref만으로 권한을 부여하지 않는다.
- 충돌 포트, 저장소, resolution API, change 의도 writer는 아직 없다. 기존 responsibility와 case 상태에 HOLD를 추가하지 않는다. 미래 연결 지점의 제안은 아래에 남긴다.

## 이 단계의 범위

현재 매장 단위의 Case 필드 action을 대상으로 한다. Responsibility 변경은 별도 writer 계약이 없어 거절한다. 호출자가 정본 target/version/stop_epoch, 현재 compiled policy, 각 요청자의 현재 identity와 membership을 읽어 전달한다. 서비스는 frozen 요청과 현재 값을 비교하고, 동일 target/field/action의 정규화된 목표 값 hash가 다르면 양측 요청과 권한 참조를 보존한 HOLD 결과를 반환한다. 같은 값 hash여도 서로 다른 요청은 지우지 않는다. 이 값 hash는 전체 intent preview hash와 다르며 요청자·원문 참조 같은 메타데이터를 제외한 정본 field/action의 원하는 값에서 계산해야 한다.

직원 불가와 이의는 원문 사유를 받을 필드가 없는 typed 제약으로만 입력받는다. 직원은 조직 목표나 정본 상태를 바꾸는 지시를 발행할 수 없다. 이 판단은 실행 승인이나 발송 권한이 아니다. HOLD하지 않는 자료 읽기와 대안 준비도 기존 도구·개인정보·예산 검사를 별도로 통과해야 한다.

## 단계와 검증

1. RED: 새 단위 시험으로 HQ/점주 및 관리자 2명의 충돌, 동일 내용의 별도 요청 보존, 다른 action의 독립성, stale target/stop/policy, 철회·재결속·매장 범위, 정본 writer 침범, policy 금지 완화, 직원 override 거절과 사유 없는 제약을 확인한다.
2. GREEN: stdlib와 기존 domain만 사용하는 `manager_instruction_conflicts.py`를 작성한다. 공유 enum·포트·DB·웹은 수정하지 않는다.
3. 검증: 소유 단위 시험과 기존 authority/delegation 단위 시험, clean architecture 센서, 소유 파일 ruff/mypy만 실행한다. 부모가 전체 검사와 통합 검증을 담당한다.

## 남는 통합 계약

- `InstructionAction.name`과 `InstructionRequest.writer`는 모델 또는 클라이언트 입력을 그대로 쓰지 않고 정본 명령과 catalog에서 서버가 산출해야 한다. 같은 의미의 action을 다른 코드로 표현하면 충돌 key가 갈라지므로 실제 producer 연결 때 닫힌 action 매핑을 검증해야 한다.
- Responsibility 변경의 canonical field/writer를 먼저 포트에 정의해야 한다. Case 필드의 CAS 경로를 그대로 재사용하지 않는다.
- 현재 identity/membership과 정본 subject/policy를 같은 짧은 DB transaction에서 재검증하고, target version/stop epoch 및 conflict version을 CAS로 고정하는 conflict repository 포트가 필요하다. 순수 입력값은 영속 실행권을 주지 않는다.
- 충돌 요청과 양측 authority refs를 immutable하게 저장하고, 담당자·기한을 명시해야 한다. resolution은 현재 권한을 가진 사람의 명시 명령만 받으며 원래 요청을 덮어쓰지 않는다.
- 직원 제약 producer는 현재 직원 자신에게 결속된 업무/응답인지 조회해야 한다. 이 단계의 scope/identity 검사만으로 직원 개인 업무의 접근권을 인수하지 않는다. 현재 manager metadata resolver는 staff를 받지 않으므로 직원 경로는 별도 최소 권한 adapter가 필요하다.
- accept/revision와 K09 dispatch 직전에도 해당 action의 HOLD를 소비해야 한다. 자료 읽기에는 HOLD를 적용하지 않되 기존 tool gate를 유지한다.
- tenant 전체 지시는 기존 권한 resolver와 대상 매장 확장 계약을 확인한 뒤 추가한다. 이 단계는 tenant 전체 입력을 거절한다.
- private 발화·직원 사유 원문은 conflict payload나 감사 결과에 저장하지 않는다. 요청 ID와 검토 hash만 보존하며 원문을 여는 ACL은 전파하지 않는다.

외부 서비스, 실제 모델, 배포, PR, commit, push, 운영 데이터와 설정은 이 단계에 포함하지 않는다.

## 중간 검증 기록

- 첫 RED는 서비스 미존재로 인한 `ModuleNotFoundError`였다. 기록은 `/tmp/storemanager-k08b-red.txt`다.
- 첫 GREEN은 소유 단위 24건이었다. 이 기록은 `/tmp/storemanager-k08b-green.txt`이며 최종 숫자와 다르다.
- Responsibility에 Case writer를 재사용하면 안 된다는 시험을 추가해 `1 failed, 4 passed`를 확인했다. `/tmp/storemanager-k08b-writer-boundary-red.txt`에 실제 실패가 남았다. 구현은 매장 Case로 제한했다.
- 최종 소유 단위는 27건이다. 기존 delegation compiler·authority matrix·clean architecture를 함께 실행해 `58 passed in 0.26s`를 확인했다. 기록은 `/tmp/storemanager-k08b-scoped-green.txt`다.
- 소유 파일 ruff check 및 format check가 통과했다(`/tmp/storemanager-k08b-ruff.txt`). scoped mypy는 `1 source file`에서 통과했다(`/tmp/storemanager-k08b-mypy.txt`). 전체 static·웹·PG·E2E 게이트를 대신하지 않는다.
- 부모의 manager E2E와 전체 검사 전에 소스와 시험을 동결했다. 전체 게이트는 부모가 수행하며, 이 단계는 중간 체크포인트다.


## Historical M3 추가 기록 — 원문 3–23행

아래는 별도 checkout의 당시 기록을 원문으로 보존한 것이다. 현재 production/source/PG/gate 판정은 뒤의 current annotation을 따른다.

<!-- PLAN68 historical-M3 k08b-implementation-plan-20261005-macmini.md:3-23 -->
상태는 중간 구현이다. 새 `storemanager-m3` checkout에 서버 REASSIGN producer·immutable request/head 포트·Postgres adapter·0155와 실제 Case assign/CAS 경계 연결을 작성했다. 소스는 부모의 검토·실제 PG 인수를 위해 동결했다. K08-B 완료나 M3 게이트 통과를 뜻하지 않는다. 원래 `storemanager` checkout은 수정하지 않았다.

## 2026-10-05 production 첫 slice

- 공개 입력은 Case UUID, expected Case version, 별도 expected conflict head version, assignee UUID, idempotency key뿐이다. 역할·writer·현재 policy/compiled hash·desired-value hash·원승인 범위를 호출자에게 받지 않는다.
- 실제 현재 human membership/role/store, canonical Case lifecycle의 `assign` 허용, 현재 delegation compiler와 금지 overlay, 실제 assignee catalog에서 서버가 요청을 생산한다. human epoch와 Case stop epoch는 기존 정본의 0을 사용한다. active/current membership 및 lifecycle/version 재검증이 권한을 결정한다.
- 첫 요청은 Case를 변경하지 않는다. 동일 old target의 다음 요청은 head CAS로 이어 붙인다. 원하는 assignee 역할/UUID만 해시하며 서로 다른 요청자의 원래 goal/canonical/approval refs를 각각 보존한다. 원래 approval refs는 provenance이며 새로운 승인 grant가 아니다.
- 실제 잠금 순서는 모든 진입점에서 Case → 현재 caller membership/store → 정렬된 기존 policy scope/revocation streams → head → 양측 membership/assignee → 실제 caller GUC 복원이다. 모델과 직원 개인 사유는 이 경로에 들어오지 않는다.
- Case repository의 `before(cursor,current_locked_case)`가 live CAS 전에 HOLD/current target을 검사한다. compatible 요청과 같은 desired value만 기존 assign을 허용하며, 같은 Case/event transaction에서 exact event/payload hash/request hash에 결속해 APPLIED receipt를 남긴다. unrelated version advance는 stale 실패이고 자동 rebase하지 않는다.
- SQL guard는 모든 owner 필드 변경·`case.assigned` event·pending Case DELETE를 방어한다. 기존 NOLOGIN/nonbypass `manager_decision_writer`의 tenant 관측 policy를 통해 app/admin의 비어 있는 manager/tenant GUC도 HOLD를 숨기지 못한다. prepare만 또는 Case/event만 커밋하는 partial transaction은 deferred constraint가 거절한다.
- exact historical Case command replay는 기존 현재 caller/store 검사를 유지하고 새 live HOLD 재평가만 건너뛴다. 새 request replay는 현재 membership/policy/target/TTL이 같을 때만 원래 immutable 요청을 반환한다.
- 원장 private metadata TTL은 숨겨지며 pending head는 expiry 때문에 자동 허용되지 않는다. APPLIED의 만료 metadata는 새 버전의 정당한 요청을 막거나 old target을 되살리지 않는다.

## 실제 검증과 미검증

- 소유 port/usecase 미존재를 확인한 실제 RED 후 신규 17건 GREEN, HTTP/Case callback 경계까지 신규 28건 GREEN이다.
- 기존 manager API/Case/domain 영향 범위를 포함한 109건, clean architecture 7건이 통과했다. 소유 Python 8파일 ruff/format 및 source 5파일 mypy가 통과했다.
- Postgres 회귀 31건은 collection만 했다. DB clock·RLS·proof·trigger·deferred atomicity·head CAS·queued revocation의 실제 PG 실행은 0회이며 아직 생산 인수 증거가 없다.
- 부모가 공유 export, runtime-contract sentinel, TESTING, POST control flag 및 composition을 소유한다. 서비스의 `instruction_conflicts=None`이면 신규 GET/POST는 503이다. 기존 assign은 pending head가 없을 때 기존 경로를 유지하며, pending head가 있으면 DB guard가 변경을 거절한다. 완전 연결 인수는 부모의 조립과 실제 PG 회귀 뒤에 판단한다.
- SCHEDULE_RECHECK와 Responsibility writer, 직원 자신의 응답 ACL, 명시 coordinator nomination/resolution API, K09 effect dispatch까지의 HOLD 소비, K15 purge/expired HOLD 조정은 구현하지 않았다. 지정 production source 없이 권한을 새로 만들지 않는다. HOLD는 unresolved로 보존한다.
- 상세 파일/hash·명령·제한은 `task-4/k08b-production-slice-progress.md`와 `task-4/k08b-production-slice-files.json`에 기록했다. 외부 effects/모델/운영 설정/PR/push/commit은 수행하지 않았다.
<!-- end historical-M3 -->

## 2026-10-05 current 통합 checkpoint — 역사 본문 보존

As of `2026-10-05T14:44:14.366397+00:00`. Primary HEAD `07a0e5b7291823859ac130e94921eb1dfe6a3c85` + 승인된 통합 delta; historical M3 HEAD `9d0e960864f2f0fc13b4aa2f5ee5e53618d9078d`. 이 추가 기록은 root/소유자의 실행 artifact를 읽어 연결하며 기존 본문·날짜·checkbox·실패/완료 이력을 다시 쓰지 않는다. 작성자 제품 실행0이다.

위 pure-domain 본문과 아래 이관한 M3 첫 production block은 각각 당시 기록이다. 이관 원문의 “원래 storemanager 미수정/PG0”는 당시 별도 M3 작성 시점의 설명이며 현재 primary 통합 상태를 뜻하지 않는다. production slice는 primary에 통합됐고 실제 B31을 포함한 [K08 최초 actual53](../../../../evidence/plan68-m3-pg/k08-actual-pg-result.json) actual53, event/CaseUPDATE RC/RR4를 포함한 [attention·K08 common isolation](../../../../evidence/plan68-m3-pg/q03-attention-k08-common-isolation-result.json) actual57 인수가 생겼다. SCHEDULE_RECHECK·Responsibility writer·명시 coordinator/HOLD resolution·넓은 shared prefix/모든 cross-writer lock 안전은 완료로 올리지 않는다.

[통합 full83857 최종 결과](../../../../evidence/plan68-integrated-current-full-web-failure/result.json)은 실제 exit1이다. 당시 source3005/digest `df6be10ac97219fb24988469d665704d71fe2de48fed11c1d32ccec493849b34`에서 backend10801passed/40skipped는 exit0, web2998passed/1failed/6skipped는 exit1이었다. [required47/expanded68 실제 node 결속](../../../../evidence/q03-current-backend-required-nodes-actual.json)의 base47/expanded68은 모두 실제 setup/call/teardown passed이며 전체 gate 승격과는 구분한다. 후속 source/test delta나 owning 수리 통과를 이 full의 통과로 바꾸지 않는다. 중간 literal full93943은 문서 링크4개 dangling citation 실패를 관측한 뒤 root가 중단했다. 실제 exit2/1failed1185passed31skipped/189.48초, 당시 frozen3007 변경0이며 통과가 아니다. [중단 및 링크4개 수리 기록](../../../../evidence/plan68-final-full-document-citation-repair.json)과 root가 통보한 owning sensor4passed/0.02초/exit0를 구분한다. Root는 네 TESTING evidence 링크만 고쳤으며 이를 제품 동작 수리나 전체 gate 통과로 바꾸지 않는다. [링크 수리 후 full79285 최종 결과](../../../../evidence/plan68-integrated-full-after-citation-repair-result.json)는 actual exit1이며 backend6failed/10842passed/40skipped/2365.19초로 종료했다. Frozen3007/digest `ada34bf4e8533f7182256b44ba8e43ad21e62f41f43e772607c30b7729451bd5` 변경0이다. [79285 node 결속 기록](../../../../evidence/q03-required-nodes-full79285-backend-failure-actual.json)의 required47/expanded68 개별 사례는 통과했으나 전체 backend 실패 때문에 metadata_valid/required_binding_complete는 false이고 gate 승격은 없다. Runner가 `DATABASE_URL`, `STOREOS_APP_DSN`, `STOREOS_SERVICE_DSN` 세 production DSN alias를 주입해 미구성 거절 시험에서 서비스를 실제 autowire한 환경 문제는 alias3만 제거했다. [환경 수리 owning6](../../../../evidence/plan68-unconfigured-owning-after-env-correction-result.json)는 root session85158 actual6passed/3.81초/exit0/변경0이다. 제품·시험은 바꾸지 않았고 검증용 합성 test profile과 실제 guard는 유지했다. [수정 runner](../../../../run_plan68_integrated_full_after_env_correction.py) SHA `51015f0e948218d25bff9c42d97c04dd46a539d67e1a50b82d2e8f2ae41cc8b1`로 같은 [동결3007](../../../../evidence/plan68-integrated-full-after-citation-repair-freeze.json)에서 새 literal full root session80891을 실행했다. [새 full 실행 기록](../../../../evidence/plan68-integrated-full-after-env-correction-result.json)의 started2026-10-05T14:37:45.367710+00:00, status running/exit null이며 최종 결과는 pending이다. Owning6을 전체 gate 통과나 미래 예상 통과로 바꾸지 않는다. G68-M2·task 완료·counts·holds는 유지한다.
