# U08 직원 요청 → 점주 검토 → 직원 결과 — Mac mini 로컬 증거

2026-10-05 UTC. 기준 HEAD `136cc69470f3155b1980f8f6626f152a5ba1571c`, branch `codex/plan68-u05`. 인계받은 직원 권한 보강과 로그인 복귀는 보존했다. 현재 범위는 기존 직원 이견 API와 점주 fairness-review API의 실제 수직 흐름이다. 전체 U07/U08/M3 인수로 승격하지 않는다.

## 동작과 경계

점주가 기존 Case의 **직원 근무 요청 검토**를 누르면 기존 매장 선택 API의 성공 뒤 해당 매장 검토 화면으로 이동한다. 서버는 기존 현재 역할·매장 권한을 다시 확인한다. 새로운 공유 조회는 최신 직원 요청 ID·접수시각·결과만 반환하며, 직원 ID·개인 사유·reviewer·후보 순위는 반환하지 않는다. 기존 저장 artifact의 payload는 변경하지 않았다.

점주는 결과와 검토 내용을 명시적으로 입력한다. 기존 review 저장과 Case transition을 같은 PostgreSQL transaction에서 commit한다. 최신 이견을 Case 잠금 뒤 다시 읽고, 이미 검토된 이견에 다른 명령을 쓰거나 종결·취소된 Case에 새 검토를 쓰면 거절한다. 정확한 기존 멱등 명령은 원 receipt를 반환하며 과거 Case 전이를 다시 적용하지 않는다. 응답 유실 시 UI는 같은 command/key로만 재전송한다.

직원 `/me`와 요청 UI에는 최신 **본인** 이견에 연결된 결과만 표시한다. 새로운 이견이 생기면 과거 결과를 현재 결과처럼 보여주지 않는다. 검토 receipt는 근무 확정·외부 연락 완료 증거가 아니다.

실제 브라우저 화면 점검에서 긴급 알림 12건이 본문 높이를104px로 줄이는 문제를 발견했다. 목록 내부 스크롤로 높이를 제한해 모든 알림 링크와 신고 고지를 유지했다. 마지막 긴급 링크 접근 및1024×768/1366×768/1440×900 본문 공간을 확인했다. [점주 화면](evidence/owner-review-20261005/owner-result.png), [직원 화면](evidence/owner-review-20261005/staff-result.png).

## 실제 검증

| 검증 | 실측 | 증거 |
|---|---|---|
| 원자 저장·권한·replay·privacy PG RED | 15 failed/2 passed | [RED](evidence/owner-review-20261005/red.txt) |
| 해당 PG GREEN | 17 passed/0 skipped, exit0 | [GREEN](evidence/owner-review-20261005/green-result.json) |
| BFF/직원 parser RED→GREEN | 22 failed/92 passed →114 passed | [RED](evidence/owner-review-20261005/web-red.txt), [GREEN](evidence/owner-review-20261005/web-green.txt) |
| importable UI scaffold RED | 23 failed/46 passed | [RED](evidence/owner-review-20261005/ui-red.txt) |
| 관련 UI/BFF/parser 최종 | 8 files/193 passed, exit0 | [GREEN](evidence/owner-review-20261005/ui-green-v2.txt) |
| 관련 기존 API/권한/격리/architecture PG | 165 passed/0 skipped,125.30s, exit0 | [관련](evidence/owner-review-20261005/related-result.json) |
| typecheck/scoped ESLint/mypy/Ruff | exit0; owning mypy1source | [타입](evidence/owner-review-20261005/typecheck-v2.txt), [lint](evidence/owner-review-20261005/lint-v2.txt), [mypy](evidence/owner-review-20261005/mypy.txt) |
| 첫 실제 staff→owner→staff browser | 1 passed/retry0,11.3s | [첫 흐름](evidence/owner-review-20261005/browser.txt) |
| 본문 가림 geometry RED | 1 failed, 본문104px | [실패](evidence/owner-review-20261005/layout-red.txt) |
| 수정 뒤 동일 흐름 + 세 점주 해상도/모든 알림 접근 | 1 passed/retry0,9.6s | [최종 브라우저](evidence/owner-review-20261005/layout-green-v2.txt), [DB/geometry oracle](evidence/owner-review-20261005/review.json) |
| 관련 공통 셸/CSS 센서 | 5 files/113 passed,exit0 | [레이아웃](evidence/owner-review-20261005/layout-unit.txt) |

UI 첫 GREEN은 시험 hook이 `vi.fn`을 반환해 cleanup으로 호출되는 작성 오류6건이 있었다. hook만 수정해 동일 기대를 유지했다. 해당 [실패 로그](evidence/owner-review-20261005/ui-green.txt)를 보존했다. 초기 fixture type 오류도 fixture 타입만 수정했다. 테스트 수는 포함 관계가 있어 합산하지 않는다.

브라우저는 기존 승인된 loopback55468 합성 DB와 fixture identity, 실제 Next BFF/FastAPI/app-role PostgreSQL을 사용했다. route/fetch 응답 mock을 사용하지 않았다. 실제 review payload hash·대상/owner binding·직원 latest result를 확인했으며 외부 effects와 shift facts delta는0이다. 고정 모델의 품질·실 공급자·실기기 검증은 아니다. [소스 SHA](evidence/owner-review-20261005/source-manifest.json), [시험 코드 보존](evidence/owner-review-20261005/review.spec.ts.txt).

이 시점 새 전체 `verify:full`은 아직 실행 전이다. 이전 로그인 묶음의 실패·센서 보정은 [U07 문서](u07-login-return-resumed-20261005-macmini.md)를 따른다. 다음은 현재 source를 동결한 literal full이다. 문의 승인·실 연락 producer·최종 근무표 확정→당사자 확인, 본사/점주 충돌, 기존 raw artifact 조회/RLS privacy, K10 책임 제어, 전체49작업·21요구·release gate는 미완이다. 외부 발송·권한 확대·운영 rollout 보류는 유지한다.
