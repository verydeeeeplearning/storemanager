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
