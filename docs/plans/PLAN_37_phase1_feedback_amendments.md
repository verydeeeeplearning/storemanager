# PLAN_37 — Phase 1 제품 피드백 반영 (Amendments)

**Status**: Proposed Overlay · **Date**: 2026-06-25 · **Owner**: 동건(제품)+태환+민수
**출처**: 본사 운영총괄 + 현장 F&B 슈퍼바이저(권기현) 피드백, 2026-06-25.

> 신규 capability(PEO-02 출퇴근=PLAN_35, LAB-01 노무=PLAN_36)는 별도 문서. 본 문서는 **기존 capability 변경 + cross-cutting UX/comms 변경**만 모은 overlay. 충돌 시 SPEC·ports.py 우선.

## 0. 사용자 우선순위 (확정)
- **1순위 = 본사 운영총괄**, **1.5순위 = 개인 다매장 점주**. → 조직 구조(본사-매장-직원) 데이터 골격 위에 설계(기존 tenant/RLS 활용). 온보딩·문의하기·기록부 모두 본사 관점 우선.

## 1. EXE-01 사진 인증 재설계 (PLAN_03 변경)
**현재**: 체크리스트 완료 후 사진 인증이 한 번에. **변경**: 사진 인증을 **각 to-do 항목 안으로** 통합.
- `ChecklistItem{ requires_photo: bool, photos: list[ref], status }`
- 사진 필요 항목: **사진 인증 → 자동 체크** / 불필요 항목: 그냥 체크
- 점주가 업무 지시 시 **항목별 사진 필요 여부 선택**(체크박스) — "지시"와 "인증"이 짝
- **여러 장 업로드** 허용(홀·화장실·주방 등) — StoragePort append-only 다중키
- 영향: PLAN_03 도메인 모델·use case·E2E(test_exe01_loop) 갱신. StoragePort 다중 사진 계약.

## 2. 문의하기 (역할 escalation) — 👍👎 대체 (cross-cutting)
**변경**: Phase 1 피드백을 👍👎 위젯 → **역할 계층 문의 라인**으로 교체.
- 라우팅: **본사 운영총괄 → 개발자(우리)** / **점주 → 본사** / **직원 → 점주**
- UI 문구: "내 가게 매니저 개발자에게 문의하기" / "본사에 문의하기" / "점주에게 문의하기"
- 모델: `InquiryThread{ from_role, to_role, message, status, created_at }` + 역할 라우팅(조직 계층 위)
- 격리: RLS — 문의는 from/to 당사자만. 본사는 산하 매장 문의 수신.
- 영향: SPEC 피드백 섹션 갱신(👍👎 제거), 신규 `InquiryPort` 후보(ports.py 단일 PR) (`InquiryPort` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원), web에 문의 진입점.
- 메모리: `user-journey-draft`의 "Phase1 👍👎만" → "문의하기(역할 escalation)"로 갱신.

## 3. 카카오 알림 — 파일럿 부분 개방 (PLAN_02 NotifyPort 변경)
**변경**: 카카오를 Phase 2 전면 → **파일럿에서 일부 개방**.
- 개방 범위(확정): **근무 알림 · 출퇴근 알림 · 업무 지시 알림**만 카카오. 나머지는 인앱.
- internal in-app task 생성은 R2/A0, 직원에게 보내는 카카오 등 external notify는 별도 R3/A1 action이다. task 생성 결정을 발송 승인으로 재사용하지 않는다.
- NotifyPort에 카카오 채널 추가(채널 선택 = 알림 종류별 정책).
- ⚠️ 외부 의존: **카카오 비즈니스 채널 + 알림톡 템플릿 심사 + 비용** → 사람/외부 게이트. 템플릿 확정 전 인앱 fallback.
- 영향: PLAN_02 NotifyPort, 알림 종류별 채널 매핑 정책.

## 4. 온보딩 · 데이터 동의 (web/auth + PIPA W0.4)
- **온보딩이 메인 화면**(현재 상태 즉시 파악) — 방향 유지·강화.
- **데이터 동의 = 가입 시**, 단 **빠르게**(빠른 동의 → 바로 시작 버튼). 순서·UX 최적화.
- 영향: 매직링크 온보딩 흐름, PIPA W0.4 동의 항목/시점, 동의 기록(audit).

## 5. 반영 대상 문서 (체크리스트)
- [x] SPEC: §0.1.1 PLAN_37 overlay 블록(우선순위 1.5순위·문의하기·카카오 부분·EXE-01 사진·온보딩·PEO-02/LAB-01) — 2026-06-25
- [x] PLAN_03 (EXE-01) §0.1.1: 사진 항목별(`requires_photo` 기본 off)·다중·점주선택 모델 변경 — 2026-06-25
- [x] PLAN_02 (NotifyPort): 카카오 부분 채널(근무·출퇴근·업무지시 3종) — 2026-06-25
- [x] PLAN_23 §1.1: 온보딩 승격(FirstOutcomeVM)·문의하기 진입점(InquiryThreadVM)·데이터 동의·업종 템플릿 4종 — 2026-06-25
- [x] PLAN_25 WBS·마일스톤: 신규 작업 + 일정 영향 + LAB-01 W0.5 게이트
- [x] PLAN_00 레지스터: PLAN_35/36/37 등록
- [x] 메모리: user-journey(👍👎→문의하기 개정), 신규 capability(phase1-scope-expansion) — 반영됨
- [x] ports.py: **InquiryPort** 추가(문의하기, 단일 PR 동기화 — sentinel 포함). PEO-02는 기존 포트 재사용(신규 0), LAB-01은 LaborerOutsourcingPort로 충족 → AttendancePort/PayrollPort는 불요. (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)

> 잔여(팀/법무/공수 결정): 1.5순위 공식화·문의하기 Phase 구분·EXE-01 재설계 공수(민수)·온보딩 승격 공수(태환·민수)·PLAN_32 P0 착수 시점. 위 문서 반영은 "확정 가정"으로 기재했으며 팀 리뷰에서 조정한다.

## 6. 일정 영향 (정직 표기)
신규 capability 2개(PEO-02·LAB-01) + EXE-01 재설계 + 문의하기 + 카카오 → **M4(MVP 루프)·M6(파일럿) 일정 증가**. PLAN_25에 반영. LAB-01은 W0.5 통과 전 파일럿 비노출(코드는 진행).
