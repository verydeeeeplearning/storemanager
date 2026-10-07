# Spec: mon-03-grant-hunter — MON-03 지원금 헌터 (웹 UI)

> 상태: **계획 스텁** (앱 미구현). 실제 selector는 앱 생성 후 `/e2e-gen`이 라이브 검증.
> 정렬: **PLAN_04 (MON-03)** · SPEC §9.4. 백엔드 전체 루프는 `test/e2e/test_mon03_loop.py`, 자동제출 금지(T3)는 `test/security/test_no_auto_submit.py`.

## Flow
- id: `mon-03-grant-hunter` / 시작 경로: `/store/grants`
- 한 줄: 매칭된 지원사업 목록 확인 → 신청서 초안 생성. **자동 제출 없음(T3)**.

## 사전조건
- 인증: 운영자 세션(role=tenant 또는 store_mgr).
- seed: `seedTo('mon03:catalog-seeded')` — 업종/지역 매칭되는 공고 N개(전역 카탈로그) + 테넌트 프로필.

## 단계 (사용자 관점)
1.1 `/store/grants` 진입 → 매칭된 지원사업 목록 + 마감 임박도(D-7/D-3) 표시.
1.2 항목 선택 → 상세(소관/접수기관·신청기간·상세URL) 확인.
1.3 "신청서 초안 생성" → 초안이 생성되어 표시(L1). confidence/근거(source_url·공고ID) 표시.
1.4 **자동 제출 버튼이 존재하지 않음**을 확인 — 제출은 사람이 외부에서 수행.

## 기대결과
- 매칭 목록 정확(업종·지역·매출 규모), 마감 임박도 정렬.
- 초안 생성 가능, 그러나 "제출/자격 확정" UI는 부재.

## 성공/실패 기준
- 성공: 목록 → 초안 생성 → 제출 경로 부재 확인.
- 실패(MUST 위반): '자동 제출' 또는 '자격 확정' 액션이 UI에 노출되면 → **실패 유지**(SPEC §9.4 T3).

## mock 필요 의존성
- grant-bizinfo-api (server, E2E_MOCK=1 고정 공고 목록)
