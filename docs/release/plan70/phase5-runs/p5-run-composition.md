# Phase 5 공통 조립과 검증 진행 (2026-10-09)

## 현재 상태

사용자는 PLAN_70의 모든 Phase를 끝낼 때까지 진행하고, 독립 작업은 병렬로 수행하도록 지시했습니다. Phase 5는 전체 품질 게이트·실제 PG·브라우저와 복구 시험 수리를 확인해 완료했습니다. 아래는 구현 중의 실패·수리 이력을 포함하며 마지막 완료 판정 절을 따릅니다. 현재 작업은 별도 작업 트리의 Phase 6이며 Phase 6~8도 계속 범위에 포함합니다.

`MANAGER_AGENT_ENABLED`로 새 메시지 pass와 driver를 선택합니다. 새 경로는 실제 서비스 주체와 접수자, 매장, 원문 기한을 고정한 run을 사용합니다. 답변·초안·기억 도구는 정책·할당량·감사를 거쳐 실제 handler를 호출하고, 읽기 도구는 별도 adapter의 같은 정책 경계를 사용합니다. 조사 하위 에이전트에는 읽기 도구만 제공합니다.

API의 업무 접수도 같은 새 저장 계약을 조립합니다. 실제 producer run과 검토 snapshot, 접수 영수증, Case를 연결하고 옛 결정 원장을 만들지 않습니다. 기존 접수 snapshot의 원시 JSON과 초안 검토 해시는 유지합니다. 새 접수 snapshot은 전용 subtype으로 저장·복원합니다.

요청 시간 한도 안에서 다음 조각을 바로 처리하는 것을 구현 기본값으로 삼았습니다. 남은 창이 부족하면 checkpoint를 남기고 다음 요청에서 이어갑니다. 요청 창은 `ContextVar`로 분리하며, 새 요청 밖에서는 실행을 거부합니다. 이 기본값을 사용자의 확정 결정으로 기록하지 않습니다.

기억 만료는 tick의 테넌트별 유지보수에 연결했습니다. owner가 권한을 잃어도 만료 본문을 지우며, 실패는 tick 결과에 집계합니다. 승인된 행동 기억은 매 모델 호출 전에 현재 승인 상태로 다시 읽습니다. source 준비 시각의 한국 날짜는 조회 조건의 해석에만 제공하며 승인 권위를 만들지 않습니다.

## 실제 검사

서로 다른 실행의 통과 건수를 최신 후보의 전체 통과로 합산하지 않습니다.

| 검사 | 실제 결과 |
|---|---|
| 새 초안·접수 provenance와 legacy 정확한 바이트 | 신규 subtype 부재 RED 이후 관련 도메인 71 passed. subtype 저장·복원과 legacy 골든 27 passed |
| 새 API provenance·포트 계약·정책 | 관련 73 passed. run 상태 포트 추가 후 공용 계약·조립 62 passed |
| 새 runtime/API 분기와 기존 graph 조립 | RED 이후 관련 조립 26 passed. 부모 전용 정책 middleware 연결 후 agent 조립 29 passed |
| 요청 창·개방 조건 | RED 6 failed·1 passed 이후 관련 28 passed. 접수 보존 설정 누락 RED 2 failed 이후 개방 조건 26 passed |
| 기억 유지보수 | 미지원 키워드 RED 2 failed 이후 12 passed |
| 완료 영수증과 실제 실행 상태·API | 새 주입 인자 RED 2 failed 이후 application·포트 65 passed. API 공개 필드 검사 갱신과 early-answer 지연 시험 후 관련 94 passed |
| 합성 DB 경계 | Python RED 1 failed·3 passed, 웹 RED 2 failed·7 passed 이후 Python 8 passed·웹 9 passed |
| 전체 정적 게이트 | `pnpm run verify:static`: 잠금·Ruff 검사·포맷 검사 통과, mypy 739 source files 통과 |

PG는 `storeos_k05`의 명시적인 loopback admin/app DSN으로 한 프로세스씩 실행했습니다. 시험·원본·migration을 실행 도중 바꾸지 않았습니다.

| PG 실행 | 결과와 다음 조치 |
|---|---|
| native intent·runner·읽기·기억·보존 | 4 failed·23 passed·20 errors, 82.00초. 기억 14건, 읽기 4건, 러너 4건이 통과했습니다. intent fixture의 필수 예산 cap 누락과 보존 fixture의 admin checkpoint setup 누락을 수정했습니다. 제품 가드는 유지했습니다 |
| native intent·새 checkpoint 보존 재실행 | 2 failed·22 passed, 48.32초. native intent 18건과 보존 4건이 통과했습니다. 반복 초안 2건이 옛 분류 단계를 요구해 전방 0184를 추가했습니다 |
| native intent·실제 run 상태 조회 | 16 failed·17 passed, 63.28초. run 상태 조회 9건이 통과했습니다. 0184의 지역 변수와 원문 `body` 열이 충돌했습니다. 전방 0185에서 변수 이름을 명확히 했으며 재실행이 필요합니다 |
| 0185 적용·실제 실행 조립 | 2 failed·24 passed, 46.45초. native intent 24건이 모두 통과했습니다. 실제 실행 조립은 전체 초안 payload의 개인정보 차단과 완료 경계의 조각 한도 처리 문제를 드러냈습니다 |
| 얕은 모델 반환 적용·안전한 실패 진단 | 실제 실행 조립 1 failed·1 passed, 18.13초. 업무 제안→사람 접수→Case 생성은 통과했습니다. 질문 흐름의 최신·고정 checkpoint 모두 실제 최종 AI 답변, `source=loop`, `next=[]`, `tasks=[]`였고 source·lease·현재 권한도 유효했습니다 |
| 완료 경계 수정·명시 영업일 | 실제 실행 조립 2건과 날짜 읽기 6건, 총 8 passed·3 warnings, 28.34초. 모델 예산 원장·도구 할당량·감사·profile·기억·재실행 모델 호출 0을 검증했습니다. warnings는 테스트 클라이언트 및 프레임워크의 context 직렬화 경고입니다 |

완료 checkpoint가 마지막 허용 단계에서 저장된 뒤 바깥 `GraphRecursionError`가 나오는 경우를
구분하도록 driver를 보강했습니다. 최종 AI 메시지, loop의 저장 경계, 다음 노드·잔여 task·interrupt
없음을 모두 확인합니다. 입력·대기 도구·실패 task는 완료로 바꾸지 않습니다. 신규 경계 시험은
1 failed·4 passed RED 이후 기존 driver·실행 한도·매니저 러너 회귀와 함께 62 passed입니다.
[공식 checkpoint 설명](https://docs.langchain.com/oss/python/langgraph/persistence)과 설치본 계약을
참고했고, 위 PG의 실제 저장 상태를 완료 판단의 근거로 삼았습니다.

새 합성 브라우저 DB `storeos_dev_plan70_e2e`를 만들고 185개 migration과 명시적인 admin
checkpoint setup을 적용했습니다. 표준 tenant·첫 매장·점주 users·tenant-wide owner membership도
추가했습니다. 시드 선행 검사는 tenant-wide owner도 인정하도록 고쳤고, 실제 시드가 성공해
합성 매장 2개를 준비했습니다. 보호된 옛 브라우저 DB는 건드리지 않았습니다.

첫 브라우저 실행은 5 failed·3 passed(5.0분, 종료 코드 1)입니다. 대화와 다매장 선택·멱등 재생은
동작했으나 새 시드의 서비스 주체가 0개여서 tick이 PermissionDenied로 run을 만들지 못했습니다.
또한 기억 화면이 표시용 한국어 역할 이름을 owner/hq_admin 코드와 비교해 숨겨졌습니다.
화면은 검증된 세션의 역할 코드로 조건을 바꿨고, 회귀 RED 2 failed·1 passed 이후 관련 웹 시험
16 passed입니다. 서비스 주체는 canonical ID로 없을 때만 추가하도록 시드를 보강합니다.
다매장 시험 뒤 단일 매장 시험이 같은 대화를 잘못 이어 쓰던 하네스도 실제 대화 생성 API로
범위를 명시합니다. 실패 trace와 screenshot은 test-results-manager에 저장됐습니다.

두 번째 브라우저 실행은 7 passed·1 failed(1.7분)입니다. 대화 4건과 업무 접수 2건이
통과했습니다. 기억 편집 시험은 입력란의 새 글자를 저장 완료로 오인해 바로 새로고침했고,
trace의 PATCH는 응답 전 중단 상태(`status=-1`)였습니다. 저장된 본문 단락을 기다리도록
시험을 고친 뒤 기억의 편집·복원·반려·재승인·적용·잊기 흐름이 통과했습니다
(세 번째 기억 전용 실행: seed 포함 2 passed, 20.2초, 종료 코드 0).

기존 `e2e/tests/assistant-panel.spec.ts`는 파일을 바꾸지 않고 실행해 seed 포함 17 passed
(16.3초, 종료 코드 0)였습니다. `assistant-surfaces.test.ts`도 앞선 웹 회귀에 포함돼 통과했습니다.

교차 검토 뒤 다음 경계를 보강했습니다.

- 새 Case의 공개 제목은 고정 문구이며, 이미 저장된 native Case도 목록·상세·브리핑에서
  같은 문구로 투영합니다. 원래 접수자만 검증된 비공개 목표를 읽습니다. 공개 투영은
  RED 1 failed·1 passed 이후 관련 API 26 passed입니다.
- 원래 목표 제목과 선언한 완료 조건을 검토 응답에 표시하고, 목표 묶음 전체를 한 번에
  접수합니다. 응답 유실 때 요청 본문과 멱등 키를 유지합니다. 기존 해시·snapshot 바이트는
  바꾸지 않았습니다. 웹 관련 113 passed와 생성 DTO 단독 타입 정리 후 64 passed입니다.
- 실제 조립의 모델 호출 한도를 frozen max_turns에 결속했습니다. 부모·조사 하위 호출의
  실제 provider 경계 시험을 추가했습니다.
- 기억 조회는 store·본문·승인 잠금 뒤 DB 시각으로 기한을 확인합니다. 실제 잠금이
  풀릴 때 이미 기한이 지난 사실·승인 규칙을 목록과 모델 문맥에서 모두 제외하고 본문과
  승인 미리보기를 파기합니다. 실제 PG RED 4 failed 뒤 기억 파일 18건이 통과했습니다.
- 비공개 검토 응답은 복사된 draft 기한과 함께 현재 원천 기한도 검사합니다. 원천 기한이
  나중에 짧아진 경우를 놓치던 결함을 실제 PG로 확인했습니다. 메시지·본문 표의 UPDATE
  권한을 늘리지 않고 기존 conversation 잠금과 원천 metadata 조회로 검사합니다.

검토 수리 PG 4개 파일은 1 failed·52 passed·3 warnings(121.96초)였습니다. 기억 18건,
실제 조립 5건(모델 한도 3건 포함), native 접수 24건은 통과했으며 원천 기한 1건이 실패했습니다.
원천 기한 보강 뒤 profile·조립·비공개 검토의 PG 3개 파일은 2 failed·13 passed(51.60초)였습니다.
추가 실패는 불변 표에 FOR SHARE를 시도해 생긴 권한 오류였습니다. 합법적인 기존 잠금
경계를 재사용한 뒤 비공개 검토 파일 6건이 모두 통과했습니다(19.52초). 서로 다른 수리 후보의
통과 건수를 최신 후보의 전체 통과로 합치지 않습니다.

첫 verify:full은 정적 검사 뒤 교차 검토 문제를 고치려고 센서 진행 중에 중단했습니다.
완료 게이트로 세지 않습니다. 이어 실행한 하네스는 5 failed·510 passed·2 skipped(167.14초)에서
상한으로 멈췄습니다. 조립 모듈의 직접 함수 import, 시험 DSN 기본값, provider 기본값 중복,
profile의 donor 직접 의존, 새 Postgres 조립의 표면 분류 누락을 확인하고 각각 수정했습니다.
실제 adapter 3개에는 포트 적합성을 mypy로 증명하는 함수를 추가했고, 센서는 이름만으로
적합성을 인정하지 않도록 강화했습니다. 실제 소비자가 없는 중복 깨우기 wrapper는 제거했으며
메시지 pass의 실제 깨우기 경로는 유지했습니다.

최신 전체 critical flow 실행은 `agent-conversation`, `agent-intake`, `agent-memory`의
seed 포함 9 passed(2.6분, 종료 코드 0)입니다. 목표 제목·완료 조건 확인, 부분 접수 거부,
2항목 전체 접수, 같은 요청 재생, 새로고침 복원을 실제 BFF·API·DB로 확인했습니다.
원천 기한과 불변 표 잠금 수리 후 비공개 검토 PG도 6 passed입니다.

## 전체 검증과 수리 기록

전체 품질 게이트의 첫 완료 실행은 정적 검사 통과 후 backend 센서에서 5 failed·8714 passed·3313 skipped·1 xfailed(720.79초, 종료 코드 1)였습니다. 이 실행은 웹·빌드·최종 보안 검사에 도달하지 못했습니다. 생략된 PG 시험은 별도 PG 검증으로 확인합니다.

실패한 다섯 경계는 시연 스크립트의 단독 import 경로, 새 기억 분류 라벨의 센서 등록, 읽기 전용 `memory_query` 도구 집합, 부모 전용 매니저 미들웨어 집합, 조회 도구의 선택 날짜 인자 계약입니다. 스크립트에 실제 루트 경로 초기화를 추가하고 기억 분류와 라벨의 일치 검사를 등록했습니다. 기존 권한 센서는 현재 도구·미들웨어 계약을 명시하도록 갱신했습니다. 라벨 센서의 미등록 상한과 도구 권한 제한은 완화하지 않았습니다. 관련 여섯 시험 파일은 117 passed(16.44초, 종료 코드 0)입니다.

- 매니저 critical flow와 기존 질문 패널 회귀는 위 실행에서 통과했습니다.

수리 후보의 전체 backend 센서는 8719 passed·3313 skipped·1 xfailed(688.25초)로 통과했습니다. 이어진 웹 게이트는 3 failed·3394 passed·6 skipped였습니다. 실제 누락인 기억 새로고침 버튼의 `aria-busy`와 목표 묶음의 CSS를 추가했습니다. 기존 직원 근무표 시험의 1건 실패는 같은 파일의 집중 실행과 다음 전체 웹 실행에서 재현되지 않았으며 해당 시험은 수정하지 않았습니다. 집중 웹 4개 파일은 30 passed입니다. 이후 `verify:web`은 타입·lint·웹 3397 passed·6 skipped, mock 센서 6 passed, 동결 직원 앱 61 passed, OpenAPI 계약 확인까지 통과했습니다(종료 코드 0). 이 결과는 아직 빌드와 최종 보안 검사까지 끝난 `verify:full`의 통과를 뜻하지 않습니다.

- Phase 5의 `verify:full`과 넓은 실제 PG 회귀를 확인합니다.

`0794ba08` 후보의 `verify:full`은 종료 코드 0으로 완료했습니다. 정적 검사(737 source files), backend 8719 passed·3313 skipped·1 xfailed(690.59초), 웹 3397 passed·6 skipped, mock 6 passed, 동결 직원 앱 61 passed, OpenAPI 계약, production 빌드(63개 정적 페이지), 최종 보안 검사 933 passed·905 skipped·10195 deselected(66.60초)가 통과했습니다. 실제 PG 회귀와 섞어 통과 건수를 합산하지 않습니다. 관련 integration/security 90개 파일을 같은 후보·로컬 전용 `storeos_k05`에서 순서대로 확인합니다. 그 실행이 끝날 때까지 Phase 5 완료 체크는 보류합니다.
- PLAN_70 체크리스트의 완료 표시는 실제 조립·PG·브라우저·전체 게이트 증거를 확인한 뒤 갱신합니다.

직원 연락의 야간 발송은 사용자 결정 7로 확정했습니다. 한국 시간 22:00~08:00에는 승인된 연락도 보류하며, Phase 7의 발송 경계와 시험에 반영합니다. Phase 6 독립 도메인·포트 준비는 실제 실행 완료로 표시하지 않습니다.

## Phase 5 완료 판정

광범위 PG 90개 파일은 2 failed·1037 passed·3 warnings(5510.08초, 종료 코드 1)로 끝났습니다. 실패한 2건은 기존 단계 파이프라인의 강제 종료 복구 시험에서 자식 worker가 예상 종료 코드 137 대신 3을 반환한 경우입니다. 단독 재실행은 각각 통과했지만 그 결과만으로 완료 처리하지 않았습니다.

합성 시험 worker의 모델 응답 뒤 2.25초 지연을 넣어 같은 실패를 재현했습니다(1 failed, call 52.02초). 실제 traceback은 해석 저장의 `_fence` → 입력의 `load_claimed_in_transaction` → `_require_claim`에서 `message processing claim is stale`을 기록했습니다. 기존 시험의 2초 메시지 lease가 강제 종료 지점에 도달하기 전에 만료됐습니다. 이 경로는 legacy consumer를 직접 호출하므로 새 `AgentGraphDriver`의 완료 경계와 무관합니다.

시험 메시지 lease를 30초로 맞추고, 2초를 넘는 실제 응답 지연을 시험에 남겼습니다. 운영 claim·권한·기한 가드와 40초 바깥 run lease, 실제 lease 만료 후 새 worker 복구, 동일 답변·초안·결정 1개 단언은 유지했습니다. 메시지 lease는 pass마다 갱신하며 tick heartbeat가 갱신하는 것은 graph run lease입니다. 이번 시험 수리는 메시지 heartbeat 구현을 뜻하지 않습니다.

수리 후 `test_manager_message_recovery_pg.py`, `test_manager_message_processing_pg.py`, `test_manager_message_input_pg.py`는 62 passed·1 warning(287.95초, 종료 코드 0)입니다. 로그는 `tmp/plan70-p5-message-recovery-repaired-20261009.log`에 있습니다. 종료 뒤의 pool 소멸자 logging 오류는 시험 요약과 별도로 남겼습니다. 원래 광범위 실행의 통과 숫자와 이 수리 실행의 숫자를 합쳐 최신 전체 통과로 표시하지 않습니다.

읽기 전용 체크리스트 감사는 5.1~5.18의 새 구현 누락을 찾지 못했습니다. 실제 native PG, 위의 넓은 회귀와 집중 수리, `verify:full` 종료 코드 0, 매니저 seed 포함 9건과 기존 질문 패널 seed 포함 17건의 실제 브라우저 통과를 근거로 Phase 5를 완료 처리합니다. Phase 6은 별도 작업 트리에서 구현·검증 중이며 전체 사용자 목표는 Phase 8까지 계속됩니다.
