# Spec: peo-01-scheduler — PEO-01 AI 스케줄러 (웹 UI)

> 상태: **계획 스텁** (앱 미구현). 실제 selector는 앱 생성 후 `/e2e-gen`이 라이브 검증.
> 정렬: **PLAN_05 (PEO-01)** · SPEC §8.2. 근로기준법 위반 0건·룰엔진 결정성은 `test/unit/peo/test_labor_constraints.py`, 전체 루프는 `test/e2e/test_peo01_loop.py`.

## Flow
- id: `peo-01-scheduler` / 시작 경로: `/schedule`
- 한 줄: 근무 스케줄 생성 → 근로기준법 충족 확인 → 1-click 확정(L2).

## 사전조건
- 인증: 점장 세션(role=store_mgr 이상 — 확정 권한).
- seed: `seedTo('peo01:availability-seeded')` — 직원 가용시간·피크타임·매장 운영규칙(OKF).

## 단계 (사용자 관점)
1.1 `/schedule` 진입 → "스케줄 생성" → 제약 충족 draft가 표시된다.
1.2 인력 부족 시 **미충족 슬롯**이 명시되고 대체 인력 추천 표시.
1.3 충돌(중복 배정·휴게 미준수)이 있으면 경고 표시.
1.4 "확정"(1-click, L2) → 확정 전 승인 확인 → 직원에게 공유(모바일웹) 표시.

## 기대결과
- 생성 스케줄에 근로기준법 위반 경고 0건(위반 자체는 백엔드 룰엔진이 보장).
- 확정 전 사람 승인 단계가 강제됨(L2). 비-권한 계정은 확정 불가.

## 성공/실패 기준
- 성공: 생성 → 위반 0 → 확정 승인 → 공유.
- 실패(MUST 위반): 확정이 사람 승인 없이 자동 진행되거나, staff 권한으로 확정 가능하면 → **실패 유지**(SPEC §8.2).

## mock 필요 의존성
- (피크타임 POS는 Phase 1 직접입력 fallback) — 외부 mock 불필요. weather-kma는 본 flow 비사용.
