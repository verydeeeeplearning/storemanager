# PLAN68 Q03 로컬 인수 계획

사용자의 PLAN68 계속 구현 지시를 따라 Q03의 현재 로컬 인수 공백을 확인한다. 정본은 PLAN68C §6이며 K08-A만 M2 범위에 포함한다. K08-B/C와 새 승인·부모 중단·직원 응답은 M3에서 이어간다. 이 문서는 인수 통과 기록이 아니다.

## 현재 증거와 공백

| 인수 기준 | 기존 소스·시험 | 이번에 확인할 공백 |
|---|---|---|
| claim/run/link 절단 뒤 회복 | `test_manager_wakeup_recovery_pg.py`의 BaseException 절단, K04의 실제 `os._exit(137)` 메시지 복구 | wake 단계의 실제 별도 PID 종료, 새 프로세스·lease 회복 뒤 회차당 run 1개·결과 1개 |
| 두 worker 경합·오래된 lease | wake claims/recovery PG | 현 코드의 새 실행 결과와 키·원장 대조 |
| 중복·역순 source 사건 | source inbox와 margin entry PG | 같은 scope/인과 키, 부분 commit, current authority 결과 대조 |
| 브라우저를 닫은 뒤 입력 보완·재관찰 | source event tick PG. 일부 resolve 시험은 human attestation을 제거하는 seam 사용 | `/store/margin` 실제 입력과 BFF/API commit→새 사건→실제 tick→같은 case의 새 자료 판정을 브라우저와 독립적으로 대조. 자동 완료를 인수하지 않음 |
| 다음 확인 등록·worker 지연 | U05의 실제 manager E2E, 원장·heartbeat PG | 미등록·지연 성공 오인 없음, stale 사용자 화면의 충돌·새 액션 갱신 |
| full gate | 테스트 격리·label parity·기존 pnpm pin 오류를 진단해 보완 중 | 최신 고정 코드에서 전체 센서/웹/빌드/보안. KP 확장 DB는 02:11 UTC 사용자 승인 후 별도 합성 DB에서 22건 통과 |

## 진행 순서

1. U05 확장 PG·기존 중단/약속/aggregate·DB 격리를 단일 세션에서 확인한다. 직접 구현한 기능과 gate 판정을 분리해 기록한다.
2. Q03 wake hard-exit 검증 파일을 추가한다. 자식 프로세스의 지정 절단점에서만 `os._exit(137)`을 호출하며 다른 프로세스는 종료하지 않는다. before claim, after claim, after run commit, after link commit을 원장과 별도 읽기로 대조한다. 재개 시점은 lease 만료로 판정한다.
3. 기존 새 자료 경로를 실제 입력 UI와 연결한 M2 재관찰 시험을 추가한다. demo Gateway의 고정 날짜가 현재 날짜 입력 화면과 맞지 않는 문제는 개발용 시험 설정으로만 해소하고 기본 시연 계약은 유지한다. 고정 모델과 실제 source/tool 기록을 분리한다. 사람 확인 필요 조건을 제거하지 않는다.
4. 기존 Q03 관련 회귀를 묶어서 재실행하고 closure matrix를 작성한다. 시험이 발견한 앱 결함은 앱 코드에서 수정하고 실패 단언을 제거하지 않는다.
5. verify/simplify 검토, TESTING·실행 대장·M2 gate 기록을 갱신한다. 실제 model L2·실기 모바일·hosted/파일럿이 미검증이면 그 상태를 유지한다. 이후 K08-B/C, K09~K11과 관련 M3 UI로 이어간다.

## 경계

핵심 PG는 `127.0.0.1:55468/storeos_k05`, 브라우저 E2E는 같은 격리 서버의 별도 `storeos_dev_plan68_e2e`다. PG pytest는 한 세션만 실행한다. 기존 dev/live/qa DB·다른 프로젝트·env 파일은 사용하지 않는다. 추가 KP 자원은 사용자 승인(2026-10-05 02:11 UTC)을 받아 전용 loopback 55469의 합성 kp DB로 구성했다. AGE/vector 어댑터 시험 22건을 직접 통과했다. 다른 프로젝트의 DB나 컨테이너는 변경하지 않는다. 외부 공급자 효과와 실제 모델 비용·인증·배포는 이번 로컬 검증에서 발생시키지 않는다.

## 완료 기준

각 절단 위치에서 실제 PID의 exit 137, 회복 후 동일 occurrence와 단일 run·단일 결과, 현재 인가·중복 방지, UI 입력 commit과 source receipt·재조회 hash의 독립 대조가 기록되어야 한다. L0/L1 증거를 L2·고객 효과로 확장해 표시하지 않는다. 완성된 마진 조사 결과·자동 완료는 U09/K11의 M3 인수다.
