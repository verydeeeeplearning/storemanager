# PLAN68 M3 다음 구현 범위

이 문서는 M2 전체 검증 중 수행한 읽기와 K08-B 순수 도메인 분담 결과를 기준으로 한 후속 계획이다. M3 구현 완료나 게이트 통과 기록이 아니다. 원본 main과 다른 프로젝트·프로필·DB는 변경하지 않는다. 사용자 지시의 PLAN68 전체 계속 진행 범위와 외부 승인 보류를 유지한다.

## 현재 사용할 수 있는 근거

- K08-A는 기존 next-action/decision 원장과 실제 source·bounded agent에 연결돼 있다. 고정 모델과 실제 모델 품질 게이트는 구분한다.
- K08-B의 `manager_instruction_conflicts.py`는 현재 Case field writer·정책·version·stop epoch·검토한 원하는 값의 hash를 대조하는 순수 판단이다. 새 권한 서열을 만들지 않으며, 같은 행동의 양측 refs와 직원 typed 제약을 보존한다. 신규 단위 27건을 포함한 관련 58건 통과다.
- `ManagerIntentRepositoryPort`는 초기 메시지의 publication과 read만 소유한다. `publish`는 live claim과 초기 draft version 1에 결속돼 있으므로, 완료된 intake의 revision writer로 재사용할 수 없다.
- `agent_intent_revisions`와 current_version은 저장돼 있지만 현재 production publication은 version 1만 작성한다. 테이블 존재를 초안 교정 완료로 해석하지 않는다.
- 기존 승인함·approval/outbox·case control·receipt의 권위는 유지한다. 새 승인 원장이나 직접 dispatcher를 만들지 않는다.

## 다음 작은 구현 단위

1. K08-B의 서버 명령 매핑과 conflict port/CAS를 연결한다. action·writer·원하는 값 hash는 서버의 닫힌 명령 계약에서 산출한다. 현재 membership·매장·업무 권한을 다시 확인하며, 순수 DTO의 생성 성공을 쓰기 권한으로 믿지 않는다. 충돌 기록은 양측 요청·권한·영향 행동·version을 보존한다. 낮은 권한 override는 거절하고 정당한 충돌만 해당 행동을 HOLD한다. 사람의 조정자와 명시 resolution이 없으면 자동 승자를 선택하지 않는다.
2. Responsibility의 현재 writer 계약을 별도로 확인한다. Case field CAS를 Responsibility 변경 권한으로 사용하지 않는다. 직원은 본인 배정 요청에만 가능/불가/정정을 기록하며 개인 사유 원문을 기본 수집·공유하지 않는다.
3. K08-C의 human revision 포트와 immutable version history를 추가한다. 초기 publication의 claim 계약을 완화하지 않는다. 새 후보·교정은 현재 owner/store·원본과 교정 메시지의 참조·현재 head/CAS·새 preview hash에 결속한다. 옛 버전과 승인·완료 이력은 보존한다. 검토 전 candidate와 채택한 head를 구분한다.
4. K09에서 기존 approval source에 정확 목적·대상·채널·내용·기한·후속 횟수·발신 주체·basis/version을 결속한다. 하나라도 바뀌면 새 검토를 요구한다. 유일한 열린 결정 ID/version이 없는 자연어 긍정은 승인이 아니다. 외부 발송을 켜지 않고 실제 outbox envelope와 hash·중복 승인 1행을 합성 DB에서 대조한다.
5. K10/K11과 U06~U10을 같은 업무 projection에 연결한다. 중지·재개·인계의 현재 epoch와 실제 자식 결과를 보존하고, 계획 준비·사람 확인·공급자 확인을 서로 다른 증거 수준으로 표시한다. 자동 완료 조건의 충족을 별도 원천·receipt·현재 version으로 대조한다.

## 검증과 병렬 경계

계약·forward migration·port RED를 먼저 작성하고 필요한 최소 구현을 한다. PG pytest는 `storeos_k05`의 한 세션만 사용한다. 브라우저는 별도 `storeos_dev_plan68_e2e`와 3120/8120이다. src 전체가 runtime executable digest에 결속되므로, 서로 다른 파일을 담당하더라도 runtime E2E와 전체 gate 동안 src 변경은 동결한다. 순수 단위 준비와 문서 검토만 해당 기간 병렬 진행한다.

K08-B의 실제 CAS·현재 권한·직원 개인정보, K08-C의 stale head·다른 탭 교정·옛 승인 거절, K09의 payload/hash/outbox 일치, K10의 stop race, K11의 독립 completion oracle를 각 owning 시험으로 검증한다. scoped GREEN 뒤 묶음의 새 전체 gate와 verify/simplify review를 받는다. 외부 모델 L2·실기·3D 모델 자산·채널·배포·LAB·파일럿 게이트는 별도로 유지한다.


## 2026-10-05 current 통합 checkpoint — 역사 본문 보존

As of `2026-10-05T14:44:14.366397+00:00`. Primary HEAD `07a0e5b7291823859ac130e94921eb1dfe6a3c85` + 승인된 통합 delta; historical M3 HEAD `9d0e960864f2f0fc13b4aa2f5ee5e53618d9078d`. 이 추가 기록은 root/소유자의 실행 artifact를 읽어 연결하며 기존 본문·날짜·checkbox·실패/완료 이력을 다시 쓰지 않는다. 작성자 제품 실행0이다.

위 planned sequence·권한·외부 보류는 당시 계획으로 보존한다. port/revision를 다음에 작성한다는 문구는 production 통합 전 시점이다. 현재 좁은 K08-B/C backend source·저장 인수는 [K08 최초 actual53](../../../../evidence/plan68-m3-pg/k08-actual-pg-result.json)/[attention·K08 common isolation](../../../../evidence/plan68-m3-pg/q03-attention-k08-common-isolation-result.json), message clock은 [F2 Phase1](../../../../evidence/plan68-m3-pg/q03-message-phase1-passed-result.json)/[F2 Phase2](../../../../evidence/plan68-m3-pg/q03-message-phase2-new-pg-passed-result.json)/[F2 Phase3](../../../../evidence/plan68-m3-pg/q03-message-phase3-new-pg-passed-result.json), 직원 current 권한/응답은 [U08 R1 actual124](../../../../evidence/plan68-m3-pg/u08-a2-r1-narrow-passed-result.json)/[U08 R2 actual130](../../../../evidence/plan68-m3-pg/u08-r2-current-source-passed-result.json)를 따른다. actual correction producer/coordinator/shared prefix는 미완료이며 이 annotation으로 새 구현 범위를 승인하지 않는다. 당시 storeos_k05 검증 계획과 후속 M3 전용 합성 PG 인수는 구분한다.

[통합 full83857 최종 결과](../../../../evidence/plan68-integrated-current-full-web-failure/result.json)은 실제 exit1이다. 당시 source3005/digest `df6be10ac97219fb24988469d665704d71fe2de48fed11c1d32ccec493849b34`에서 backend10801passed/40skipped는 exit0, web2998passed/1failed/6skipped는 exit1이었다. [required47/expanded68 실제 node 결속](../../../../evidence/q03-current-backend-required-nodes-actual.json)의 base47/expanded68은 모두 실제 setup/call/teardown passed이며 전체 gate 승격과는 구분한다. 후속 source/test delta나 owning 수리 통과를 이 full의 통과로 바꾸지 않는다. 중간 literal full93943은 문서 링크4개 dangling citation 실패를 관측한 뒤 root가 중단했다. 실제 exit2/1failed1185passed31skipped/189.48초, 당시 frozen3007 변경0이며 통과가 아니다. [중단 및 링크4개 수리 기록](../../../../evidence/plan68-final-full-document-citation-repair.json)과 root가 통보한 owning sensor4passed/0.02초/exit0를 구분한다. Root는 네 TESTING evidence 링크만 고쳤으며 이를 제품 동작 수리나 전체 gate 통과로 바꾸지 않는다. [링크 수리 후 full79285 최종 결과](../../../../evidence/plan68-integrated-full-after-citation-repair-result.json)는 actual exit1이며 backend6failed/10842passed/40skipped/2365.19초로 종료했다. Frozen3007/digest `ada34bf4e8533f7182256b44ba8e43ad21e62f41f43e772607c30b7729451bd5` 변경0이다. [79285 node 결속 기록](../../../../evidence/q03-required-nodes-full79285-backend-failure-actual.json)의 required47/expanded68 개별 사례는 통과했으나 전체 backend 실패 때문에 metadata_valid/required_binding_complete는 false이고 gate 승격은 없다. Runner가 `DATABASE_URL`, `STOREOS_APP_DSN`, `STOREOS_SERVICE_DSN` 세 production DSN alias를 주입해 미구성 거절 시험에서 서비스를 실제 autowire한 환경 문제는 alias3만 제거했다. [환경 수리 owning6](../../../../evidence/plan68-unconfigured-owning-after-env-correction-result.json)는 root session85158 actual6passed/3.81초/exit0/변경0이다. 제품·시험은 바꾸지 않았고 검증용 합성 test profile과 실제 guard는 유지했다. [수정 runner](../../../../run_plan68_integrated_full_after_env_correction.py) SHA `51015f0e948218d25bff9c42d97c04dd46a539d67e1a50b82d2e8f2ae41cc8b1`로 같은 [동결3007](../../../../evidence/plan68-integrated-full-after-citation-repair-freeze.json)에서 새 literal full root session80891을 실행했다. [새 full 실행 기록](../../../../evidence/plan68-integrated-full-after-env-correction-result.json)의 started2026-10-05T14:37:45.367710+00:00, status running/exit null이며 최종 결과는 pending이다. Owning6을 전체 gate 통과나 미래 예상 통과로 바꾸지 않는다. G68-M2·task 완료·counts·holds는 유지한다.
