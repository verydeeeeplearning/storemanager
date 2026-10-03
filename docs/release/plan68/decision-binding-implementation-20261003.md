# PLAN68 판단의 배포·정책·관련 근거 결속 — 2026-10-03

이 기록은 12:27 UTC 후보의 이력이다. 후속 actual Decision 저장·선택 구현과 최신 검증은 [새 체크포인트](decision-storage-implementation-20261003.md)를 따른다.

전체 48개 기반 작업과 SMB/PLUS·Seamless 목표를 유지한다. 이번 구현은 다음 행동 판단의 검증 계약과 배포 binding reader다. **Decision 저장소·실 선택 transaction·실 소비자는 아직 없다.**

## 구현·수정

- `ManagerNextAction`에 필수 `runtime_artifact_ref`와 `compiled_authorization_digest`를 추가했다. 선택 guard는 현재 서버가 읽은 artifact·model·prompt·executable·toolset 및 전체 compiled authorization digest를 비교한다. 마지막 정책 행의 hash만으로 상위 정책·안전 철회 overlay 변경을 놓치지 않는다.
- 선택 guard의 `current_basis`는 해당 subject/observation scope의 **전체 관련 근거 집합**이다. 새 관련 근거가 추가돼도 이전 근거만 확인하면 통과하던 버그를 RED로 재현하고 exact reference-set 비교로 수정했다. 근거의 순서만 달라지는 것은 허용한다. 관련 집합의 완전성을 공급할 실제 source reader는 후속 구현이다.
- [배포 reader](../../../src/infrastructure/runtime/manager_decision_runtime.py)는 existing `RuntimeArtifactResolver.require`와 실제 executable registry를 재사용한다. frozen identity와 policy pin/tenant/model을 검사하고 exact schema ref와 실제 tool metadata·artifact digest에서 toolset digest를 만든다. 모델이 적어 준 이름을 배포 증거로 사용하지 않는다.
- read/context 및 명시적으로 검토한 순수 계산만 허용한다. R2/domain이라는 표지만으로 안전한 계산이라고 보지 않으며 notify/commit/propose 경로를 열지 않는다. 이 reader 자체는 도구 실행·정책 최신화·승인·예약을 하지 않는다.
- migration0142의 current-policy guard가 최신 정책 만료 후 과거 정책을 다시 고르던 버그를 실제 PG로 재현하고 수정했다. 기존 `PostgresDelegationPolicyRepository.compile_from_cursor`처럼 최신 effective version을 먼저 고른 후 만료를 차단한다. raw matching triplet의 expired-latest 우회도 차단하며 기존 초안의 stop barrier는 유지한다.
- domain 계약 sentinel과 회귀를 동기화했다. LangChain API·새 모델 호출·소비자·UI·feature admission을 이번 변경에서 추가하지 않았다.

## 검증

| 범위 | 결과 | 근거 |
|---|---|---|
| 판단/domain/runtime와 기존 책임/event/private PG/API/RLS·pool·architecture·table inventory 최종 묶음 | 299 passed, 0 skipped | [최종 XML](evidence/decision-binding-final.xml) |
| 최신 정책 만료·기존 책임 전체 PG 회귀 | 26 passed | [PG XML](evidence/decision-policy-expiry-green.xml) |
| 새 근거·배포·정책/domain/runtime 경계 | 103 passed | [경계 XML](evidence/decision-new-basis-green.xml) |
| runtime binding reader와 기존 artifact resolver | 15 passed | [reader XML](evidence/decision-runtime-resolver-green.xml) |
| 기본 전체 mypy | 654 source files 통과 | 최신 후보 |
| 영향 Ruff check/format | 7개 Python 파일 통과 | 새 source/test 및 계약 |
| `pnpm run verify:full` | 기존 문서/tmp generator lint182건에서 exit1 | [로그](evidence/decision-binding-full-gate.log) |

실 PG는 기존 전용 `127.0.0.1:55468/storeos_plan68_intake`, app role·3개 test DSN·REQUIRE_PG=1을 사용했다. session92463의 299건은 최종 묶음이며 중간 숫자와 합산하지 않는다. 이전 책임 체크포인트의 source hash는 이번 수정 이전 후보이므로 최신 검증은 이 기록을 따른다.

독립 code-reviewer는 추가 관련 근거를 무시하던 HIGH를 찾았고 수정 후 잔여 finding 0으로 **COMMENT**를 냈다. architect는 **WATCH**를 유지한다. 경계 코드는 개선됐지만 실제 graph_runs/subject/source/policy/head 결속이 없는 상태를 production selection이라고 할 수 없기 때문이다. 두 lane은 공유 파일 변경·PG 테스트를 하지 않았다. [리뷰 기록](evidence/decision-binding-independent-review.md)을 따른다.

## 다음 구현 — 추가 탐색 대신 이 경계부터 작성

1. **생산자 provenance**를 Decision 계약에 명시하고 실제 `graph_runs`에 FK로 결속한다. run ID/version을 모델의 자유 입력이나 audit 문자열에서 추정하지 않는다. `graph_runs.runtime_identity`, `policy_snapshot`, snapshot schema v4와 tenant/store/capability를 실제 row에서 적재하고 현재 requester/membership/service epoch를 검증한다.
2. **Decision repository와 schema**를 구현한다. immutable payload와 별도 head CAS/선택 receipt/audit를 같은 transaction으로 저장한다. 실제 current Case/Responsibility·source rows·정책 compiler·배포 reader를 소비하고 이 guard에 연결한다. 같은 요청 replay, stale parent/head/stop, 새 관련 source row, policy/runtime drift, expiry, restart를 app-role PG로 검증한다. blanket rejection이나 model의 basis 복사로 현재 상태 조회를 대신하지 않는다.
3. intent-draft subject에는 실제 private draft owner와 lifecycle이 선행해야 한다. fake authority registry나 미존재 FK를 만들지 않는다. 접수 후 snapshot/tombstone은 private 원문과 다른 수명으로 설계한다.
4. mgr01 실제 catalog/instruction/tools/artifact/sensor·모델/intent 소비자와 wakeup/canonical lifecycle을 이어서 연결한다. 현재 부품의 존재를 intake/worker readiness로 올리지 않는다. 기존 gate와 전체 SMB/PLUS·Seamless 요구는 계속 미완이다.

전체 목표는 active다. K01/K02는 진행 상태, 전체 인수·LOCAL/PILOT/EXPAND는 미검증을 유지한다. 기존 사용자 변경과 GCP·Kakao·LAB·시크릿 보류를 보존한다.
