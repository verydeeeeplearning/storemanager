# Spec: mon-02-margin — MON-02 순마진 계산기 (웹 UI)

> 상태: **계획 스텁** (앱 미구현). 실제 selector는 앱 생성 후 `/e2e-gen`이 라이브 검증.
> 정렬: **PLAN_05B (MON-02)** · SPEC §9.3. 백엔드 전체 루프는 `test/e2e/test_mon02.py`, 계산 불변식은 `test/unit/mon/test_margin_calc.py`.

## Flow
- id: `mon-02-margin` / 시작 경로: `/margin`
- 한 줄: 원가·판매량 입력 → 순마진·로스 경보·파킹통장 적립액 리포트 확인.

## 사전조건
- 인증: 운영자 세션(role=tenant 또는 store_mgr).
- seed: `seedTo('mon02:recipe-seeded')` — 메뉴/레시피 BOM, 원가, 판매량 입력 가능 상태.

## 단계 (사용자 관점)
1.1 `/margin` 진입 → 메뉴별 원가/판매량 입력 화면 표시.
1.2 원가·판매가·판매량 입력 → 순마진·마진율 즉시 계산.
1.3 원가 상승 또는 판매량 감소 케이스 → 로스 구간 경보 표시.
1.4 파킹통장 적립액 리포트(L1, 면책 포함) 표시.

## 기대결과
- 순마진/마진율/로스 경보가 deterministic 계산 결과와 일치.
- 파킹통장 적립액 리포트는 MON-01 `ParkingReserve` 단일 산식을 참조하고 세무 확정처럼 표시하지 않음.

## 성공/실패 기준
- 성공: 입력 → 계산 → 로스 경보 → 파킹통장 리포트가 화면에서 확인된다.
- 실패(MUST 위반): 세무 신고/확정 또는 자동 이체처럼 보이는 액션이 노출되면 실패.

## mock 필요 의존성
- 없음(Phase 1은 USER-INPUT 기반). POS 판매량은 Phase 2 mock 대상.
