# Spec: hq-dashboard — Phase 1 본사 웹 최소 대시보드

> 상태: **계획 스텁** (앱 미구현). 실제 selector는 앱 생성 후 `/e2e-gen`이 라이브 검증.
> 정렬: **PLAN_23 Phase 1** · PLAN_25 W8A.

## Flow
- id: `hq-dashboard` / 시작 경로: `/dashboard`
- 한 줄: MVP 4개 카드와 승인 큐 진입점을 확인한다.

## 기대결과
- EXE-01, MON-02, MON-03, PEO-01 상태 카드가 표시된다.
- 승인 대기 항목이 있으면 approval queue로 이동할 수 있다.
- cross-tenant 데이터는 화면에 보이지 않는다. 격리 자체는 backend pytest가 강제한다.
