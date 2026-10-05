# U08 최종 직원 권한 보호의 로컬 인수

2026-10-05. 로컬 체크포인트 `aa41a31042aca4f1129d92d2080527699f02f782` 뒤의 좁은 후속 변경이다. 제품 소스는 `src/infrastructure/api/schedules.py` 한 파일이며 SHA256은 `66c94b5409c34fa05ebfe07aa3cd6839000800faf63302487b128ab29ac50859`다. 외부 발송·운영 데이터·권한 부여·인증 설정·배포·push는 변경하지 않았다.

직원의 신규 철회와 이의 접수는 실제 Case 상태를 같은 트랜잭션에서 변경한 뒤 현재 membership와 employment를 마지막으로 검사한다. 이전 구현의 마지막 plain 조회는 조회 성공부터 commit까지 권한 회수를 막지 못했다. 이제 두 최종 호출에서만 기존 positive membership·staff 행을 `FOR SHARE OF membership, staff NOWAIT`로 보호한다. 성공한 행 잠금은 접수 commit까지 유지되며, 먼저 충돌하는 잠금이 있으면 native55P03만 기존409로 변환해 접수 artifact·Case·event를 모두 rollback한다. 조회0행은 기존403이고 다른 driver 오류는 그대로 전파한다. 초기 조회·다른 호출·정확한 과거 receipt 재조회는 기존 plain 경로다.

## 실제 검증

| 실행 | 결과 | 의미 |
| --- | --- | --- |
| 수정 전 owning 단위 | 2 failed / 92 passed, exit1 | 최종 native55P03가 기존409로 변환되지 않는 경계를 재현했다. |
| 수정 전 신규 PG | 8 failed, exit1 | 최종 조회 뒤 revoker가 접수201보다 먼저 commit하는4개와 incompatible UPDATE가 보유된 동안 접수201인4개를 실제 재현했다. setup/import 실패가 아니다. |
| 수정 후 owning 단위 | 94 passed / 0 skipped / 1 warning / 0.62초, exit0 | 최종 오류 변환·whole transaction rollback·기존 initial/replay/다른 오류 계약을 확인했다. |
| 수정 후 신규 PG v2 | 8 passed / 0 skipped / 1 warning / 9.15초, exit0 | 두 명령과 membership/employment 양 방향 commit 순서, 실제 blocking PID, exact409와 staged 기록 rollback을 확인했다. |
| 기존 관련 PG 5파일 v2 | 130 passed / 0 skipped / 1 warning / 103.11초, exit0 | Case 대기 중 권한 회수, source 변경, admission·self·schedule API를 원 기대 그대로 확인했다. |

실제 명령은 `uv run --frozen --no-sync pytest` 뒤 owning 파일 또는 관련5파일을 지정한 것이다. 관련 범위는 `test_schedule_vacancy_authority_wait_pg.py`, `test_schedule_vacancy_source_wait_pg.py`, `test_schedule_vacancy_admission_pg.py`, `test_schedule_self_pg.py`, `test_schedule_api_pg.py`다. Ruff lint·format과 owning source mypy도 통과했다. 동일 시험을 중복 합산하지 않는다.

root가 기존 전용 합성 DB `127.0.0.1:55468/storeos_plan68_m3_20261005`를 단독으로 사용했다. 실제 역할은 app/non-super/non-bypass다. 첫 GREEN의 기본 샌드박스 PG 접근 실패는 owning8·related130 setup errors로 기록하며 제품 시험 통과에 포함하지 않는다. 해당 기록을 보존한 뒤 승인된 접속으로 v2를 실행했고, 소스와 시험 기대를 바꾸지 않았다. 컨테이너 재시작·재설정은 없다.

작업루트 `evidence/u08-authority-nowait-green-qualified-actual.json` SHA256 `0a2b2d3e0124e1c455c51a1e620b57236fe7141818688c850e4ab39b03cb3970`이 정확한 명령·로그·source/test hash·node의3단계 outcome을 결속한다. 독립 판정 `u08-authority-nowait-green-pg-v2-final-independent-review.md` SHA256 `12c0d191445dd4f3cc1d79efd5e8b3fbc4605cf08ee947c75e69334610906aba`는 이 좁은 slice의 blocker0을 인정한다. 검토자는 시험을 실행하거나 primary를 변경하지 않았다.

## 남은 범위

이 인수는 성공한 기존 직원 권한 행의 마지막 조회부터 접수 commit까지의 보호다. queued actual acceptance/family 참가자 Phase2, 신규 source 행의 phantom·철회 source reservation, Store lifecycle 정책, 최초 Case 생성과 broad G1, 점주 검토 결과 연결, 전체 U08/M3는 미완료다. table lock 및 최종 검사 이전의 모든 잠금 대기를 없앴다는 뜻도 아니다. 전체 PLAN68 작업 수와 단계 완료를 자동 승격하지 않는다.
