# Spec: mon-02-margin — MON-02 직접 원재료비 기준 상품 마진 (웹 UI)

> 상태: **계획 스텁** (앱 미구현). 실제 selector는 앱 생성 후 `/e2e-gen`이 라이브 검증.
> 정렬: **PLAN_05B (MON-02)** · SPEC §9.3. 백엔드 전체 루프는 `test/e2e/test_mon02.py`, 계산 불변식은 `test/unit/mon/test_margin_calc.py`. (2026-10-08 PLAN_70 개정: test/e2e/test_mon02.py 는 PLAN_70 Phase 2 C2 에서 마진 use case 와 함께 지웠습니다. 화면 흐름은 e2e/demo/tests/07-margin-drilldown.spec.ts 와 e2e/live/tests/04-margin-completion.spec.ts 가 확인합니다.)

## Flow
- id: `mon-02-margin` / 시작 경로: `/store/margin`
- 한 줄: 원가·판매량 입력 → 직접 원재료비 기준 상품 마진·로스 경보·파킹통장 적립액 참고 리포트 확인.

## 사전조건
- 인증: 운영자 세션(role=tenant 또는 store_mgr).
- seed: `seedTo('mon02:recipe-seeded')` — 메뉴/레시피 BOM, 원가, 판매량 입력 가능 상태.

## 단계 (사용자 관점)
1.1 `/store/margin` 진입 → 메뉴별 원가/판매량 입력 화면 표시.
1.2 원가·판매가·판매량 입력 → 직접원가 상품 마진·마진율 즉시 계산.
1.3 원가 상승 또는 판매량 감소 케이스 → 로스 구간 경보 표시.
1.4 파킹통장 적립액 리포트(L1, 면책 포함) 표시.

## 기대결과
- 직접원가 상품 마진/마진율/로스 경보가 deterministic 계산 결과와 일치하며 순이익·영업이익·정산으로 표시되지 않음.
- 파킹통장 적립액 리포트는 MON-01 `ParkingReserve` 단일 산식을 참조하고 세무 확정처럼 표시하지 않음.

> **2026-10-08 PLAN_70 개정.** 파킹통장 적립액 리포트(1.4)와 기대결과 둘째 줄의 `ParkingReserve` 참조는 PLAN_70 Phase 2 C2, C8a에서 코드와 함께 제거되어 현재 `/store/margin` 화면에 없습니다. Flow의 한 줄 설명과 성공/실패 기준에 나오는 파킹통장 리포트도 같습니다. `seedTo('mon02:recipe-seeded')`는 정의된 적이 없는 계획용 이름입니다.

## 성공/실패 기준
- 성공: 입력 → 계산 → 로스 경보 → 파킹통장 리포트가 화면에서 확인된다.
- 실패(MUST 위반): 세무 신고/확정 또는 자동 이체처럼 보이는 액션이 노출되면 실패.

## mock 필요 의존성
- 없음(Phase 1은 USER-INPUT 기반). POS 판매량은 Phase 2 mock 대상.
