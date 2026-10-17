# F031 결과 연결의 실제 app 권한 보완

2026-10-13 · PLAN71 전체 완료 goal 진행 중

`attach_dossier_artifact`가 실제 app 역할에서 `deep_agent_results` 권한 오류를 내는 것을 새 PG 시험으로 재현했습니다. 기존 전이 시험은 이 훅에만 관리 계정 연결을 써서 오류를 가리고 있었습니다.

결과 행은 append-only이고 새 artifact의 FK가 그 결과를 보호합니다. 일반 SELECT 뒤 같은 트랜잭션에서 FK를 가진 artifact를 삽입하도록 수정했습니다. UPDATE 권한이 필요한 `FOR SHARE`는 제거했습니다. 결과 표의 UPDATE·DELETE 권한을 부여하지 않았으며 새 시험이 두 권한 모두 없음을 확인합니다. 현재 멤버십·역할·원천 버전·동의·보존·기한·Case CAS 검사를 유지합니다.

기존 관리 계정 서비스 대역을 제거하고 모든 전이 시험의 artifact 연결을 실제 app 서비스로 실행했습니다. 관련 PG 39건이 통과했습니다. 권한을 명시적으로 대조하는 추가 실행도 1건 통과했으며 앞선 39건과 합산하지 않습니다. 변경 두 파일의 ruff·format·mypy는 통과했습니다.

- [실패 로그](finish-20261013-f031-app-role/p71-finish-f031-app-attach-red-20261013.log): 실제 app의 `InsufficientPrivilege`
- [전체 전이 PG](finish-20261013-f031-app-role/p71-finish-f031-app-attach-pg-20261013.log): 39 passed, exit 0
- [권한 대조](finish-20261013-f031-app-role/p71-finish-f031-app-privilege-check-20261013.log): 1 passed, exit 0

소유 평가 DB `storeos_plan71_eval_resume_c07`만 사용했습니다. source는 `src/infrastructure/api/grants.py`, 시험은 `test/integration/test_dossier_transition_currency_pg.py`입니다. 외부 공급자·운영 DB·회원 역할을 변경하지 않았습니다.

이 수정은 연결 훅의 권한 결함을 닫았습니다. 워커가 완료 결과를 자동으로 준비실에 투영하는 운영 호출처, 유실·재처리, 동결된 과거 job의 회복, 비동기 추적은 아직 남습니다. 전체 64개 기능·7개 기반과 C04/C06/C10 인수를 유지하며 goal을 완료 처리하지 않습니다.
