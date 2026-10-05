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
