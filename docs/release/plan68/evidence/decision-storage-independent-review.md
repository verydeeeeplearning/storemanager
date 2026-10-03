# Decision storage independent review — 2026-10-03

Scope: 실제 `manager_decision_repository.py`, runtime binding reader, migration0141/0143, composition와 app-role PG 회귀. 실제 worker/dispatch/mgr01/UI readiness는 범위 밖이다. 두 lane은 공유 파일 수정이나 PG 실행을 하지 않았다.

## 발견과 수정

| lane | 발견 | 수정·검증 |
|---|---|---|
| security | HIGH: raw app INSERT가 bound audit의 type/payload ref/policy/origin/time을 충분히 확인하지 않았다 | app raw DML 철회. guarded 함수와 SQL structural/audit checks. 올바른 proof가 있어도 잘못된 audit를 거절하는 5개 PG 반례 |
| security/architecture | HIGH/BLOCK: raw app head/selection/audit triplet로 Python current policy/runtime/subject/source guard를 건너뛸 수 있었다 | DB canonical full-body·transaction·principal/auth-context proof가 필요한 두 SECURITY DEFINER 함수. explicit private tenant keys, app 권한 상승/키 접근 금지, FORCE RLS scoped writer |
| architecture | BLOCK: source basis read 이후 새 fact가 commit될 수 있었다 | repository와 raw DB source INSERT trigger가 동일 correlation lock. 실제 PG publisher의 advisory wait와 commit 이후 stale selected reader를 확인 |
| architecture | hardening: writer의 key UPDATE grant가 불필요하게 넓었다 | writer key SELECT만 유지. verifier와 operator key mutation trigger의 동일 tenant-key lock으로 교체 직렬화. tenant identity 변경 차단 및 writer role/privilege PG 회귀 |

## 최종 판정

- **security: COMMENT, CRITICAL/HIGH/blocker 0.** 마지막 key 변경 fence/읽기 전용 key privilege와 expired-latest guard도 다시 읽고 새 blocker가 없음을 확인했다. source/test Ruff와 repository mypy는 통과했으며 PG는 root가 담당했다.
- **architecture: CLEAR — 이번 decision persistence/selected-head boundary에 한정.** full body/caller/transaction proof, 실제 producer/runtime/policy reader, CAS/audit, source publication fence를 확인했다. key 운영 문서와 worker/dispatch/approval/UI 미완 표기 유지 권고는 최신 체크포인트에 반영했다.

이 verdict는 전체 PLAN68 완료·운영 출시 승인이나 실제 효과 실행 인수가 아니다. 최종 source hash와 root PG 결과는 `decision-storage-candidate.json` / `decision-storage-final.xml`을 따른다. 중간 테스트 실패 및 이전 후보 결과와 합산하지 않는다.
