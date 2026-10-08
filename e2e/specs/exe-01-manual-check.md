# Spec: exe-01-manual-check — EXE-01 매뉴얼 사진 인증 (웹 UI)

> 상태: **계획 스텁** (앱 미구현). 실제 selector는 앱 생성 후 `/e2e-gen`이 라이브 검증.
> 정렬: **PLAN_03 (EXE-01)** · SPEC §12.2. 대시보드 UI는 PLAN_23(Phase 2).
> ⚠️ 백엔드 전체 루프(업로드→판정→알림→Learn)는 `test/e2e/test_exe01_loop.py`(pytest)가 담당. 본 spec은 **웹 UI 표면**만. (2026-10-08 개정: test/e2e/test_exe01_loop.py 는 PLAN_70 Phase 2 C4 에서 지웠습니다.)

## Flow
- id: `exe-01-manual-check` / 시작 경로: `/m/check` (모바일웹 매직링크)
- 한 줄: 직원이 모바일웹으로 사진 업로드 → 관리자 대시보드에 이행 상태 반영.

## 사전조건
- 인증: 직원 세션(`/api/test/session`, role=staff). 매직링크 업로드 페이지 접근.
- seed: `seedTo('exe01:manual-defined')` — 공간×시간 체크리스트가 정의된 매뉴얼 1개 + 대상 매장.

## 단계 (사용자 관점)
1.1 직원 모바일웹 `/m/check` 진입 → 오늘 체크리스트 항목이 보인다.
1.2 항목 선택 → 사진 첨부 → 업로드 → "업로드 완료" 표시.
1.3 (관리자) 대시보드 진입 → 해당 매장/항목이 **완료**로 갱신, captured_at 표시.
1.4 누락 항목은 **미완료**로 남고 알림 표시(opt-out 미설정 시).

## 기대결과
- 업로드 후 상태가 complete로 갱신(서버 captured_at·무결성 해시 기록은 백엔드 검증).
- 흐림/누락 사진은 invalid로 표시되고 재요청 안내.

## 성공/실패 기준
- 성공: 업로드 → 관리자 대시보드 반영 → 미완료 알림 노출.
- 실패: 업로드된 사진의 타임스탬프가 변경 가능하게 보이면 → **실패 유지**(SPEC §12.2 MUST, 앱/백엔드 버그).

## mock 필요 의존성
- magiclink-email (server). Vision 판정은 백엔드 — UI E2E는 결과 표시만 확인.
