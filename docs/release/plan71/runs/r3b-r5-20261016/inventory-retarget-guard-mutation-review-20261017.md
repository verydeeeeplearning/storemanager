# `current_result_required` 가드의 변이 점검 (후보 5·6)

2026-10-17에 중지 checkpoint 이후 처음으로 실행한 변이 점검입니다. 대상은 재고 이동 뒤 결과 기록보다 확인 예약이 먼저 오는 경로를 막는 가드(`src/infrastructure/persistence/manager_agent_followups.py`의 `schedule_check`)입니다. 적용된 SQL 0343 이하와 SQL 변이 실행기는 건드리지 않았고, Python 소스 한 곳만 변이했습니다.

## 후보와 실행 방법

- 후보 5는 [중지 checkpoint](inventory-retarget-stopped-checkpoint-20261017.json)의 소스 60개와 같은 바이트입니다. 후보 6은 후보 5에서 시험 파일 하나(`test/integration/test_manager_inventory_pending_retarget_pg.py`)에 시험 2개를 더한 것이며, 나머지 59개 파일의 해시는 같습니다.
- 변이 하나마다 원본 바이트로 복원하고 60개 해시를 다시 대조했습니다. 두 실행 모두 `all_sources_restored: true`입니다.
- 변이 전 정상 시험은 후보 5에서 1개·1개·22개, 후보 6에서 2개·24개가 모두 통과했습니다(skip 0).
- 실행기와 증거: `tmp/r3b-r5-20261016/current_result_guard_mutations.py`, `current_result_guard_survivors_candidate6.py`, [후보 5 결과](inventory-retarget-guard-mutations-candidate5.json), [후보 6 결과](inventory-retarget-guard-mutations-candidate6.json).

## 후보 5 결과: 변이 11개 중 5개 검출

| 변이 | 결과 |
|---|---|
| 가드가 발동하지 않음 | 검출(시험 본문의 `IllegalTransition`) |
| 결과 기록 뒤에도 거절 | 검출(영수증 순서 단언) |
| 거절 사유 코드를 다른 값으로 바꿈 | 검출 |
| `record_result`가 효과 조회를 쓰지 않음 | 검출 |
| 대기 기록 조회가 항상 거짓 | 검출 |
| 효과 조회 조건 제거, 모니터링 상태 제외 제거, 내부 쓰기 권한 조건 제거, 재고 기능 조건 제거, 효과 조회의 run 조건 제거, 효과 조회의 case 조건 제거 | 6개 생존(좁은 시험과 넓은 시험 22개 모두) |

생존 6개는 모두 '가드가 필요 이상으로 발동하지 않는다'는 경계였습니다. 기존 시험은 가드가 발동해야 하는 쪽만 확인했습니다.

## 후보 6 결과: 시험 2개를 더한 뒤 생존 6개 중 2개 검출

추가한 시험은 다음 두 가지입니다.

1. 재고 이동 전에 확인 예약을 요청하면 `IllegalTransition`이 나오고, 존재하지 않는 결과를 기록하라는 `FollowupScheduleRejected`가 아니어야 합니다.
2. 같은 run에서 첫 확인 예약이 성공한 뒤 두 번째 확인 예약이 `FollowupScheduleRejected`로 거절되지 않아야 합니다(`FollowupLoopStopped`는 허용).

| 변이 | 결과 |
|---|---|
| 효과 조회 조건 제거 | 검출. 시험 1이 `IllegalTransition` 대신 거절 오류를 받음 |
| 모니터링 상태 제외 제거 | 검출. 시험 2에서 변이된 가드가 `current_result_required`를 던짐 |
| 내부 쓰기 권한 조건 제거 | **생존** |
| 재고 기능 조건 제거 | **생존** |
| 효과 조회의 run 조건 제거 | **생존** |
| 효과 조회의 case 조건 제거 | **생존** |

모니터링 상태 변이는 시험 본문에서 변이된 가드가 던진 오류로 실패했으므로 검출로 분류합니다. 실행기의 자동 라벨은 이 실패를 `unexpected_failure`로 적었습니다. 단언 문구(`AssertionError`)가 아니라 거절 예외가 본문으로 새어 나온 경우를 라벨이 몰랐기 때문이며, 실패 본문을 직접 읽어 분류했습니다.

## 남은 생존 4개 (동등하다고 증명하지 못함)

- **내부 쓰기 권한 조건, 재고 기능 조건:** 효과 행(재고 배분·재배분 기록)은 위임된 재고 도구만 만들기 때문에 이 두 조건은 효과 조회에 이미 포함된 것으로 보입니다. 그러나 이를 증명하는 시험이 없어서 동등하다고 적지 않습니다. 중복 방어층 후보입니다.
- **효과 조회의 run 조건:** 같은 Case를 이전 run이 이미 바꿨고 현재 run은 바꾸지 않은 경우, 변이는 `FollowupScheduleRejected`를, 원본은 `IllegalTransition`을 냅니다. 두 번째 run을 만드는 시험 장치가 없어서 재현하지 못했습니다. 이 갭은 열려 있습니다.
- **효과 조회의 case 조건:** 한 run이 여러 Case에 효과를 남길 수 있어야 달라집니다. 현재 도구는 run의 Case 하나에 묶여 있어서 run 조건이 있으면 사실상 중복으로 보이지만, 이 역시 시험으로 증명하지 않았습니다.

## 환경 사건

변이 점검을 마친 뒤 새 시험을 준비하던 중 Docker Desktop 엔진이 꺼져 PG(55570)가 내려갔습니다. 시험은 `STOREOS_REQUIRE_PG=1`에서 설정 단계 오류로 멈췄고 이를 시험 결과로 세지 않았습니다. 엔진과 소유한 컨테이너 `storeos-r1-pg-20261015`만 다시 시작했으며, WAL 복구를 거쳐 `storeos`, `storeos_dev`, `storeos_dev_plan70_e2e`가 모두 확인됩니다. 비정상 종료 뒤이므로 DEV·E2E의 migration 체크섬 283개는 다시 대조하지 않았습니다. 보존용 컨테이너는 시작하지 않았습니다.

## 아직 하지 않은 것

넓은 회귀(후보 6 기준 24개 통과는 변이 전 기준선), 실제 모델 L45, 브라우저 10개, clean `verify:full`은 실행하지 않았습니다. 0343은 인수되지 않았습니다.
