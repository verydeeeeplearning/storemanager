# PLAN68 U05 Mac mini 중간 기록

2026-10-05 Mac mini에서 원본 main을 `2fb2894e37c73446129f5a00a3304fd9831323e3`에서 `9d0e960864f2f0fc13b4aa2f5ee5e53618d9078d`로 fast-forward했다. 원본 checkout은 깨끗했다. 구현은 `/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager`의 `codex/plan68-u05` 미커밋 변경이다. push·PR·배포는 수행하지 않았다.

사용자가 2026-10-05에 PLAN68 구현을 끝까지 계속하도록 지시했다. 승인된 U05 M2 기본 구현과 Q03부터 의존 순서로 진행한다. 기존 외부 게이트는 유지한다. 이 기록은 U05·M2·PLAN68 완료 판정이 아니다.

## 구현한 범위

- 도메인에 중단 진행과 다음 확인 표시 규칙을 추가했다. lifecycle와 canonical execution 상태는 유지한다.
- 상세 API가 tenant/store 범위의 run·outbox·aggregate child를 읽어 현재 중단 요청, 이미 실행한 결과, 결과 불명을 구분한다. 재개·계획 수정·재개방·담당자 배정·확인·수기 결과 기록 이전 중단을 현재 진행에 재사용하지 않는다. 서버가 이벤트에 저장한 case version으로 같은 시각의 순서를 판정한다.
- 다음 확인 약속은 원장과 consumer 설정·heartbeat가 함께 정상일 때 시각을 표시한다. run 카드의 임의 5분 뒤 시각은 제거했다.
- 상세에 기한, 필요한 결정과 역할·만료, 자료 시각·오래됨, 재판단 대기를 표시한다. 사람 확인과 외부 수신 확인은 별도 구역이다. 맡긴 일에서 연 상세의 복귀 경로와 409 후 새 상태·허용 액션 갱신을 연결했다.
- E2E 합성 DB 이름을 정확히 `storeos_dev_plan68_e2e`로 허용했다. 합성 run 정리는 전용 DB에서 `u05-e2e` 소유 lease에만 적용한다.

## 직접 실행한 증거

로그와 SHA-256 목록은 작업 루트의 `evidence/plan68-u05/manifest.json`과 `evidence/plan68-q03/manifest.json`에 보존한다. 서로 다른 범위의 숫자는 합산하지 않는다.

| 검사 | 결과 | 한계 |
|---|---|---|
| U05 표시·목록·복귀 단위 | 76 passed | 순수 표시·웹 view 범위 |
| 기존 중단·약속·aggregate와 새 상세 PG 최종 | 53 passed, 30.91초 | `/tmp/storemanager-u05-pg-closure.txt`; assign/acknowledge epoch 변형 포함 |
| 앞선 verify:web | 2862 passed, 6 skipped; 모바일 61 passed; 타입·lint·OpenAPI 통과 | Q03 하네스 보완 전 결과이며 최신 전체 결과가 아니다 |
| manager E2E 전체 | 11 passed, 약 1.6분, 재시도 0 | `/tmp/storemanager-plan68-manager-e2e-clock-final.txt`; UI·BFF·API·PG·고정 모델 |
| 시간 경계 PG | 52 passed, 29.41초 | `/tmp/storemanager-q03-clock-fence-canonical.txt` |
| 정책 철회·자료 만료·실제 worker hard exit/회복 | 6 passed, 50.00초, 1 warning | `/tmp/storemanager-q03-sleep-crash-final.txt`; 종료 시 pool deallocator 관측 별도 |
| 연결 환경 방어와 실제 patch/env 센서 | Python 43 passed, TS 8 passed | 실제 외부 profile 연결 없이 child 환경 복사/삭제/검증을 확인 |
| 최종 정적 검사 | uv.lock 실제 검사·Ruff·1895 files format·mypy 733 소스 통과 | `/tmp/storemanager-plan68-static-child-env-final.txt` |
| verify:full 진단 | exit 2; 2 failed, 2423 passed, 36 skipped | 실패·review 수리 항목 확인 뒤 소유 pytest에 SIGINT. gate 통과가 아니다 |

E2E는 목록→상세→중단 요청→현재 단계 중단 소비→중단 확인→목록 복귀, 실제 heartbeat의 예정/지연 표시, 다른 탭 변경의 409 후 최신 상태·버전·액션을 관측했다. Q03는 실제 원가/판매 입력의 성공·부분 실패와 원천 receipt·새 재조회 hash를 독립 대조한다. 현재 접수 계약의 사람 확인 필요 조건은 유지하며 자동 완료를 인수하지 않는다.

전체 gate 진단 traceback의 두 실패는 정의 모듈 대신 composition 패키지를 patch한 시연 시험과 시연 영업일 env의 템플릿 누락이다. 정의 모듈 import/patch와 템플릿을 수정한 뒤 해당 센서가 통과했다. 실패 당시 frozen 2904 파일의 hash 변경은 0이었다. 수정한 manager E2E를 가짜 libpq 서비스 환경과 함께 다시 확인하고 새 고정 코드에서 전체 gate를 이어간다.

## 환경과 남은 검증

- 격리 postgres16 컨테이너 `storemanager-plan68-test`, loopback 포트 55468을 사용했다. PG pytest는 `storeos_k05`, E2E는 `storeos_dev_plan68_e2e`로 분리했다. 운영·기존 개발 DB와 env 파일은 변경하지 않았다.
- 프랜차이즈 demo seed가 내부 APP DSN 기본값 5433으로 연결을 시도해 거절됐다. 해당 포트 연결은 실패했고 기존 DB에 쓰지 못했다. 전용 E2E DB에 완료된 기본 합성 시드만 사용했다.
- 독립 verify가 발견한 다른 store outbox, 과거 중단 재활성화, dead letter의 false sent, aggregate 부분 완료 표시를 보완했다. 최종 독립 verify/simplify가 U05 경계를 확인했다. Q03 child 연결 환경의 B1은 수리 뒤 읽기 검토에서 닫혔다. simplify 권고는 보안 검증을 줄이지 않는 범위에서 반영했다.
- 다음은 수리 후 manager E2E와 새 전체 정적·센서·웹·빌드·보안 gate다. Q03의 실제 프로세스 종료·복구·새 자료 재관찰은 owning 시험으로 구현했다. 모든 로컬 gate가 닫힌 뒤 M3 K08-B/C의 실제 저장/CAS와 후속 UI를 이어간다.
- 실 모델·모바일 실기·실 직원 채널·음성·LAB·hosted rollout·고객 효과는 미검증이다. 로컬 통과로 이 게이트를 대체하지 않는다.

04:18 UTC 후속: 재사용한 E2E DB의 quota100/100은 진단 DB 이름으로 보존했다. 새 전용 합성 DB에서 같은 quota100과 가짜 libpq service 환경으로 manager 전체11 passed, 1.3분, 재시도0이다. 현재2905코드 파일을 고정한 새 `verify:full`을 `/tmp/storemanager-plan68-verify-full-final.txt`에 실행 중이며 최종 결과는 아직 없다.


2026-10-05T07:38:54.866856+00:00 최신 전체 게이트: 실제 literal `pnpm run verify:full` session38879 exit0이다. Backend9991/40skip,web2870/6skip,security1184(부분집합),static1896/mypy734,모바일61/mock7,타입/OpenAPI/Next build 통과다. 최신 manager browser11/retries0도 별도로 통과했다. 제품·시험 코드 변화0이고 빌드 생성 next-env 경로1만 바뀌었다. 정확한 로그 SHA·환경 플래그·정리 경고·미완료 범위는 `q03-full-gate-20261005-macmini.md`에 있다. awaiting_impl collection은10031deselected/0selected/exit5이며 미구현 마커 인벤토리0을 뜻한다. U05/Q03 전체 인수와 M2 게이트 판정은 별도 독립 기준 감사로 확인한다. 진행19/완료2/대기27/검증1이며 새 완료는 없다.
