# PLAN76 실제 매니저 소유자 조립 계약

작성일: 2026-11-04 · 상태: 명시적 scoped binding 구현, 운영 전역 조립 미연결

`src/infrastructure/composition/manager_execution.py:build_manager_execution`은 기존 실제 매니저 wakeup·비공개 메시지 저장소를 받아 P3 실행 서비스와 P5 dispatcher의 동일 결과 소유자를 만듭니다. 실제 모델·도구 승인, 신규 운영 principal, 배포 활성화를 대신하지 않습니다.

1. 현재 환경의 app-role connection, 현재 acting actor의 tenant·actor·실제 role scope, 기존 `PostgresManagerAgentWakeups`, Native client factory, 서명 키·clock·flags를 전달합니다. 임의 service principal을 owner로 바꾸거나 가짜 lease·parent를 채우지 않습니다. `store_manager`는 실제 store ID도 전달합니다.
2. `AGENT_REMOTE_EXECUTION` 기본 OFF에서는 binding을 만들지 않습니다. 동작 검증 환경에서만 명시적으로 켭니다. `AGENT_REMOTE_DISPATCH`는 별도로 기존 worker composition이 검사합니다. bindings 누락 시 기본 CLI의 코드 2 거절은 유지합니다.
3. 공개 API의 `ExecutionRegistry.services`와 worker의 `DispatchBindings`에 같은 scoped 매니저 service/owner를 연결합니다. `binding.dispatch()`는 다른 tenant/actor의 신원 사용을 거절합니다. 운영 디렉터리에서 현재 신원을 해석하는 구성은 아직 작성하지 않았습니다. 합성 시험의 `bundle_for`를 production resolver로 사용하지 않습니다.
4. `0383`까지 migration을 승인된 대상에 적용해야 합니다. 원장·RLS와 현재 회원 grant를 함께 사용하며 DB superuser로 런타임을 우회하지 않습니다. 이번 migration은 독립 로컬 합성 DB에만 적용했습니다.
5. 모델·도구 port는 기존 P4 서울 서비스를 사용합니다. Agent Server의 context를 임의로 만들지 않고 `owner.context(record)`에서 원래 정책·acting identity·lease를 읽습니다. scoped Seoul store 계약도 유지합니다.
6. 원격 채택은 현재 로컬 미점유 run만 허용합니다. 실행 중 기존 로컬 tick으로 복귀시키지 않습니다. 같은 원격 실행의 재시도는 같은 operation·lease 소유자·버전·결과 키를 대사합니다. 완료 영수증은 Native에 접속하지 않고 읽습니다.
7. 승인 재개는 실제 승인 소유자의 검증 callback을 연결하기 전 거절합니다. 새 승인 UI나 owner 기본값으로 이 경계를 대신하지 않습니다.

한 거래의 순서는 현재 대화·회원 잠금 → 현재 graph run·원격 영수증 대조 → 실제 consumed Native operation 확인 → 기존 답변 게시 또는 실패 처리 → 기존 queue terminal 전이 → 결과 영수증입니다. 중간 실패 시 전체 rollback합니다. 결과 원장에는 답변 본문을 복제하지 않습니다.

재현은 [실제 PG 회귀 검사](../../../../test/integration/test_remote_manager_owner_pg.py)와 [로컬 Native 검사](../../../../test/integration/agents/test_plan76_manager_postgres_server.py), [검증 기록](REPORT_manager_postgres_20261104.md)을 따릅니다. Native 검사는 명시적인 `STOREOS_P6B_MANAGER_EVAL=1`과 독립 loopback 서버가 필요하며 기본 전체 검사에서는 실행되지 않습니다. 합성 모델·도구의 성공을 실제 운영 Agent의 판단 품질로 보고하지 않습니다.
