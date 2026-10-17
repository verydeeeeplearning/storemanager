# Phase 6 활동 기록 구현 및 검증

작성일은 2026-10-09입니다. 작업 위치는 `codex/plan70-phase6` 워크트리입니다. 원래 작업 폴더는 수정하지 않았습니다.

## 구현 범위

매장별 활동을 읽는 도메인 계약, 포트, 사용 사례, Postgres 어댑터와 GET API를 추가했습니다. 화면은 기존 매니저 셸을 사용하며, 맡긴 업무 화면의 보조 링크에서 `/manager/activity`로 이동합니다. 상단의 세 목적지는 그대로 유지하고 활동 화면에서는 맡긴 업무를 활성 목적지로 표시합니다.

활동에는 감사 이벤트, 종료된 실행, 열린 업무, 예약된 확인, 현재 승인 대기와 현재 점주 질문을 포함합니다. 표시 문구는 고정된 도메인 어휘입니다. 업무 제목, 제안 내용, 질문 본문, 행위자, 원시 체크포인트는 응답에 넣지 않습니다. 예약 기록에는 실제 예정 시간을 따로 표시하며 업무 완료로 표현하지 않습니다.

현재 사람의 tenant, 역할과 매장 권한을 앱 DB 역할에서 검증합니다. 승인 목록은 기존 `PostgresProductApprovalService.list_pending`의 검토 권한 검사를 재사용합니다. 질문은 원래 점주와 현재 업무 버전, 판단 대기 상태, 영수증의 정확한 질문 참조와 보존 시간을 모두 확인합니다. 승인 목록을 기다린 뒤 권한을 다시 확인하고 활동 메타데이터를 읽으므로, 대기 중 만료된 질문을 앞서 읽은 시간으로 되살리지 않습니다. 질문 표가 없는 DB에서는 그 분기만 닫고 기존 활동을 제공합니다.

커서는 HMAC으로 검증하며 tenant, 행위자, 역할, 매장, 페이지 크기와 조회 시점을 묶습니다. 공개 토큰에는 행위자와 tenant의 원문을 넣지 않습니다. 시간과 고유 원천 ID를 함께 사용하며 DB의 `C` 정렬과 서버 정렬을 일치시킵니다. 원천의 현재 상태와 권한은 매 페이지 다시 확인합니다.

## 실제 실행한 검증

Python 명령은 `PYTHONUTF8=1`로 실행하고 PG 관련 환경변수를 제거했습니다. 의존성은 `uv run --frozen --no-sync`로 사용했습니다.

- 최초 RED: `uv run --frozen --no-sync pytest test/unit/application/test_manager_activity.py -q`에서 구현 모듈이 없어 수집 오류 1건을 확인했습니다.
- GREEN: `uv run --frozen --no-sync pytest test/unit/application/test_manager_activity.py test/unit/api/test_manager_activity_api.py test/unit/infrastructure/test_manager_activity_read.py -q`가 21건 통과했습니다. 기존 Starlette/httpx 사용 중단 예정 경고 1건이 있습니다.
- `uv run --frozen --no-sync mypy`로 활동 생산 소스 6개를 검사했고 문제가 없었습니다.
- 활동 소스 6개, 전용 단위 시험 3개와 PG 시험 1개의 `ruff check`, `ruff format --check`가 통과했습니다. 신규 PG 시험의 import 순서와 긴 함수 선언을 고친 뒤 10개 파일의 형식을 확인했습니다.
- 최초 웹 RED: `pnpm exec vitest run lib/manager-activity.test.ts`에서 구현 모듈이 없어 시험 파일 1개가 실패했습니다.
- GREEN: `pnpm exec vitest run lib/manager-activity.test.ts components/ManagerActivitySurface.test.tsx app/api/manager/activity/activity-routes.test.ts`가 3개 파일, 10건 통과했습니다.
- 전용 화면, parser, GET route와 관련 시험에 scoped ESLint를 실행했습니다. 동기 effect 상태 변경 경고는 조회 함수를 분리해 해결했습니다.
- `pnpm exec tsc --noEmit`과 `pnpm exec tsc --noEmit -p ../e2e/tsconfig.json`이 통과했습니다.
- 완료 조건·점주 질문 화면을 결선한 뒤 활동, 완료 확인, 질문과 기존 대화·상세 회귀를 함께 검사했습니다. 앞서 적은 Vitest 경로 17개를 한 번에 실행해 87건이 통과했습니다(37.18초). 기존 JSDOM의 문서 이동 미지원 안내가 출력됐으며 실패는 없었습니다. 이 묶음은 scoped 웹 단위 시험이며 실제 브라우저 게이트가 아닙니다.

## 작성했으나 실행하지 않은 검증

`test/integration/test_manager_activity_pg.py`에는 실제 앱 역할, 혼합 원천, 커서, 역할 변경·철회, privileged 연결 거부, 취소된 약속 제외와 실제 질문 원천 시험을 작성했습니다. 질문 시험은 실제 서명된 CHECK 접수, native 실행과 도구 영수증을 사용하는 다른 작업자의 fixture를 재사용합니다. 원래 점주의 가시성, 승인 목록 대기 중 자연 만료, 사람의 실제 업무 재개 후 지난 질문 제외를 검사합니다.

`e2e/manager/tests/agent-activity.spec.ts`에는 실제 접수·검토·실행 이후 활동 목록과 공개 응답, 업무 링크, 모바일 폭을 검사하는 흐름을 작성했습니다. 읽기 표면 목록에도 활동 화면을 추가했습니다. PG, Playwright, 시드, DB 생성·변경과 마이그레이션 적용은 실행하지 않았습니다. 실제 PG·브라우저 게이트는 coordinator가 수행합니다.

## 남은 확인

현재 승인 원천은 기존 검토함의 조회 한도를 그대로 사용합니다. 이 작업에서 별도의 승인 정책이나 권한 규칙을 만들지 않았습니다. 전체 게이트와 실제 PG·브라우저 결과는 coordinator 검증 후 기록해야 합니다.
