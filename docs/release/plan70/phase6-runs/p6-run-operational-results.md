# Phase 6 업무 상세의 보존된 확인 결과

2026-10-09에 Phase 6 워크트리에서 구현했습니다. 원래 작업 폴더는 수정하지 않았습니다.

## 구현

`ManagerOperationalResultReadPort`와 `PostgresManagerOperationalResults`를 추가했습니다. 실제 저장된 `agent_manager_operational_outputs`의 본문, 기록 시각과 불투명 결과 참조만 반환합니다. 원래 행위자, 현재 사람 역할·매장 권한, canonical Case와 immutable run binding, native 접수 원천 또는 지원사업 마감 원천의 보존 기한을 검증합니다. 앱 DB 역할에서 RLS를 적용하고 current Case를 잠근 뒤 본문 checksum과 최종 DB 시각을 확인합니다. 권한 없음, 만료, 표 부재와 변경된 Case 투영에는 결과를 반환하지 않습니다.

원래 wake/input의 짧은 기한은 작성 시점의 적법성만 확인하며 보존된 결과의 조회 기한으로 사용하지 않습니다. 후속 제어나 완료 처리가 Case version을 올려도, 앞서 기록한 본문은 원천과 결과의 보존 기한 안에서 읽을 수 있습니다. 현재 Case version보다 미래인 결과는 읽지 않습니다. 새 승인, 외부 수신 또는 업무 완료 사실을 만들지 않습니다.

`PostgresManagerService`에는 optional reader 주입을 추가했습니다. coordinator가 실제 parts 조립, 중앙 포트 export와 OpenAPI 타입을 연결했습니다. `CaseDetailDTO.operational_result`는 없거나 null인 옛 응답을 허용합니다. Case 상세 GET에는 `private, no-store`를 적용했고, 결과 본문은 다른 blocking 조회가 끝난 뒤 읽습니다.

업무 상세에는 기록된 확인 결과와 시각을 표시합니다. 현재 완료 근거는 기존 업무 상태 표시를 사용합니다. 새 결과 참조, 행위자, run 또는 checkpoint 값을 화면에 출력하지 않습니다. parser는 생성된 `CaseDetailDTO` 타입을 사용하며 잘못된 참조, 초과 본문, naive 시각과 새 내부 메타데이터를 거부합니다.

## 실제 검증

Python 명령은 PG 환경변수를 제거하고 `PYTHONUTF8=1`, `uv run --frozen --no-sync`로 실행했습니다.

- RED: `pytest test/unit/infrastructure/test_manager_operational_results.py -q`에서 구현 모듈이 없어 수집 오류 1건을 확인했습니다.
- GREEN: 전용 reader·API 시험은 11건 통과했습니다. 기존 `test/unit/api/test_manager_api.py`를 함께 검사한 최종 Python 묶음은 22건 통과했습니다.
- 새 생산 소스 5개를 `mypy`로 검사했고 문제가 없었습니다. 해당 소스, 전용 단위 시험 2개와 PG 시험 파일의 `ruff check`, `ruff format --check`도 통과했습니다.
- 최초 중앙 export에서 TYPE_CHECKING 포트의 runtime annotation 오류가 드러났습니다. coordinator가 빠진 future annotation import를 추가했고 해당 변경을 유지했습니다.
- 웹 RED: `pnpm exec vitest run components/ManagerCaseDetailSurface.result.test.tsx`에서 본문 표시와 엄격한 parser 시험 2건이 실패하고 옛 응답 시험 1건은 통과했습니다.
- GREEN: `pnpm exec vitest run components/ManagerCaseDetailSurface.result.test.tsx components/ManagerCaseDetailSurface.test.ts components/ManagerCaseDetailSurface.goal.test.tsx lib/manager-types.test.ts`가 4개 파일, 19건 통과했습니다.
- `pnpm exec tsc --noEmit`과 scoped ESLint가 통과했습니다.
- `pytest test/harness/test_declared_surface_has_a_runtime_path.py -k no_new_port_is_declared_without_an_adapter --tb=short`가 1건 통과했습니다. 포트의 실제 구조 증명과 mypy를 사용했고 센서 예외는 만들지 않았습니다.

## 작성만 한 PG 검증

`test/integration/test_manager_operational_results_pg.py`에 실제 native CHECK 원천과 output writer, 원래 점주의 본문 조회, 다른 점주의 거부, 현재 멤버십 철회, 원래 input의 자연 만료 뒤 조회와 native 접수 없는 실제 마감 원천의 결과 조회를 작성했습니다. 짧은 input 만료 시험은 30.1초를 실제로 기다리는 방식이며 immutable 원천·결과의 시각을 고치지 않습니다.

PG, 브라우저, 시드와 마이그레이션은 실행하지 않았습니다. 이 PG 시험의 실행 결과와 실제 deadline 화면의 브라우저 결과는 coordinator가 확인해야 합니다.
