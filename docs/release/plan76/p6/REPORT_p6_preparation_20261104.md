# P6 배포 준비 1차 검증 기록

작성일: 2026-11-04 · 상태: 로컬 구현·전체 게이트 확인 · 실제 배포 미실행

웹 배포의 Vercel 서울 리전·자동 배포 OFF·환경별 대상 pin·빌드 전 격리/자격증명 검사를 구현했습니다. 기존 Cloud Run 웹 배포 job 2개는 비활성화하고 이력·복귀 코드를 보존했습니다. 전용 검사 CI와 로컬 verify:web을 연결했습니다. [배포·인수 절차](RUNBOOK_deployment_20261104.md)를 함께 따릅니다.

실제 매니저 lease·게시/terminal, 예약 service principal, dossier parent/job·결과 소유자와 Cloud 저장 인수는 미완료입니다. Terraform web 선언도 동결 상태로 남습니다. P6 전체 완료나 사용자 사용 가능 상태로 보고하지 않습니다. 프로젝트·API/Auth pin은 null이므로 실제 Vercel 빌드는 코드 2로 차단됩니다.

## 변경 근거와 관련 검사

먼저 Node 시험의 모듈 없음 RED를 확인했습니다. 구현 후 환경별 정상 pin·교차 환경 거절·위험 URL·비밀 키/미검토 public 변수·모의 설정·결제 키 환경·legacy anon 키·CLI 값 비노출을 확인했습니다. 공식 Vercel framework 자동 제공 변수를 유한 목록으로 허용하고 임의의 Vercel prefix 변수는 거절했습니다.

관련 배포 검사 486개, Node 검사 8개, 새 파일 ESLint가 통과했습니다. 기존 `/today` 브라우저 회귀는 인증 setup 1개·화면 4개가 통과했습니다. 브라우저 검사는 로컬 fixture를 쓰며 실제 업무 API·모델·Cloud를 연결한 시험이 아닙니다. 첫 Playwright 명령은 PowerShell 쉼표 인자 처리로 테스트 시작 전에 실패했고, 인자를 인용한 뒤 실제 실행했습니다.

제품 Agent 실행 코드를 바꾸지 않아 이 변경의 새 Native 제품 인수 run/trace는 실행하지 않았습니다. 전체 pytest의 대역 graph 회귀와 구분합니다. P5의 합성 Native 근거를 실모델 검증으로 합산하지 않습니다. CI는 작성만 했으며 원격 실행하지 않았습니다.

## 묶음 게이트와 재현 근거

전체 `pnpm run verify:full`이 exit 0으로 끝났고 소스 10,276개는 전후 동일했습니다.

커널: 12842 passed, 5038 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 1300.56s (0:21:40)

보안 재검사: 1121 passed, 1044 skipped, 15716 deselected, 1 warning in 84.86s (0:01:24)

웹: Tests  4682 passed | 6 skipped (4688). Node 14개(기존 mock 6개·신규 배포 8개), 모바일 61개·정적 검사·타입·OpenAPI·Next build도 통과했습니다.

DB 필요 검사는 loopback port 9의 명시적 비연결 프로필에서 건너뛰었습니다. 실제 PG·Cloud·모델·운영 인수를 뜻하지 않습니다. 소스 고정 범위에는 이번에 `.github/workflows`와 `infra/terraform`도 포함했습니다. 브라우저 dev 실행이 생성한 Next 타입 경로는 전체 검사 전에 P5 build 기준 해시와 정확히 일치하도록 정리했습니다.

[전체 게이트](evidence/full-gate.json)와 [로그](evidence/checks/full-gate.log), [배포 검사](evidence/checks/deploy-tests.log), [Node 검사](evidence/checks/node-tests.log), [브라우저 요약](evidence/browser-summary.json), [대상 미구성 차단](evidence/preflight.json)을 보존했습니다. [변경 소스](evidence/source-snapshot.zip)·[인계 기준](evidence/intake.json)·[최종 대조](evidence/final-readback.json)를 함께 봅니다. 키 값·환경 파일·브라우저 인증 상태는 bundle에 넣지 않았습니다.

설치 LangGraph CLI 0.4.33의 help는 `--deployment-type [dev|prod]`, 기본 dev입니다. 현재 공식 문서의 Serverless 표기와 구분해야 하므로 기본값으로 Dedicated를 만들지 않습니다. 이번에는 help 조회만 했습니다. 기존 psycopg_pool 종료 로깅 오류 32건을 확인했습니다. P5에도 있던 종료 경고이며 exit 0과 구분합니다. 실제 DB 수명·운영 인수는 미완료입니다.

