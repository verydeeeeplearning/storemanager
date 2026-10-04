# PLAN68 M1 게이트 기록 (2026-10-04)

## 1. 판정

M1(텍스트 접수와 재방문)은 로컬 증거 기준으로 충족했다. 다만 실기 모바일 텍스트 smoke는 기기가 없어 '실기 텍스트 미검증'으로 남으며, 이 기록은 출시나 실제 고객 사용의 증거가 아니다. 판정 범위는 사용자 결정 D68-16에 따라 접수와 재방문까지이고, M1 종료 발화의 '자료가 부족하면 보완 뒤 다시 확인' 부분은 M2 첫 재관찰 인수에서 판정한다. 또한 모델은 고정 응답 Gateway이므로, 이 기록은 연결과 내구 계약의 증거이며 모델 품질의 증거가 아니다.

## 2. 근거가 된 종료 항목

독립 게이트 검토(2026-10-04)가 지적한 종료 항목 9개는 `m1-closure-gaps-20261004.md`에 있다. 먼저 1~8번은 e6b2ad0f, f47cf59f, 078ecf0f, df50598f, dbccdee0, cf48ee83, b468f0e9로 처리했다. 다음으로 9번(Q02 재실행)은 아래 3절의 실행으로 처리했다. 마지막으로 열린 셸의 aria-current 확인은 458353d8에서 추가하고 같은 재실행에서 통과했다.

## 3. Q02 재실행 결과

| 묶음 | 환경 | 결과 | 근거 파일 |
|---|---|---|---|
| manager PG 전체(test/integration/test_manager_*_pg.py와 test/security/test_manager_conversation_rls_pg.py) | 127.0.0.1:55468, 비공개 DB storeos_plan68_intake, STOREOS_REQUIRE_PG=1 | 444 passed, 0 skipped, 0 failed, 2033초 | `evidence/m1-q02-rerun-manager-pg.xml` |
| L0(PLAN_68C §5 첫 줄과 셋째 줄, test/unit의 domain·runtime·api·application·persistence, test/harness) | DB 없음 | 2841 passed, 8 skipped(PG가 필요한 시험) | `evidence/m1-q02-rerun-l0.txt` |
| 웹 vitest 전체 | node·jsdom | 2847 passed, 6 skipped | `evidence/m1-q02-rerun-web-vitest.txt` |
| Playwright manager suite(`pnpm run e2e:manager`) | 웹 3120, API 8120, 55468 storeos_dev(0145, 0146 적용) | 6 passed(seed 1, 고객 흐름 5), 재시도 0, 서버 Traceback 0 | `evidence/m1-q02-rerun-e2e-manager.txt` |

Playwright 1회차는 6개 중 1개가 실패했다. 그 이유는 dev 서버가 첫 요청에서 라우트를 컴파일하느라 메시지 전송이 5.5초, 목록 조회가 8.9초 걸려 기본 5초 대기를 넘었기 때문이다. 따라서 서버 접수 시각을 기다리는 단계에만 30초 한도를 주었고(458353d8), 2회차에서 6개가 모두 통과했다. 앱 동작의 결함은 확인하지 않았다.

## 4. 남은 한계

- 실기 모바일 텍스트 smoke(iOS Safari, Android Chrome)는 미검증이다. desktop Playwright의 320px 결과로 대체하지 않는다.
- 후보 목록 선택과 교정 메시지의 supersedes 연결은 K08로 옮겼다(D68-16).
- 질문, 지속 책임, 변경, 중지 항목은 소유자가 연결되기 전까지 owner_not_wired로 종결된다. 따라서 이 항목들은 M1에서 접수되지 않는다.
- worker liveness heartbeat는 K06이 소유한다(D68-17). 따라서 M1의 처리 준비 표시는 설정 존재만 반영한다.
- 실행 대장의 각 M1 작업은 계획서상 범위가 M1 이후까지 이어지므로(예를 들어 K02의 보존·파기는 K15) 상태를 완료로 바꾸지 않는다.
