# 구현 계획 — PLAN_03 EXE-01 매뉴얼 디지털화 + 사진 인증

**My Shop Manager · Capability 수직 슬라이스 (MVP)**

**Status**: In Progress · **Started**: 2026-06-14 · **Last Updated**: 2026-06-14
**상위**: [PLAN_00_index.md](./PLAN_00_index.md) · **종속**: PLAN_01(기반), PLAN_02(업로드+Vision·notify)
**SPEC**: §12.2 (EXE-01) · 운영루프 §6.2 · **MVP 1순위**(외부 의존 0, 가치 즉시)

---

## 0. 개요

### 0.1 Feature Description
직원이 **모바일웹 매직링크**로 마감/청소 등 사진을 업로드 → OKF 매뉴얼 정의(공간×시간 체크리스트) 대비 **이행 판정**(Vision) → 미완료 시 관리자 대시보드 알림 + 직원 링크 → 본사 커스텀 매뉴얼 배포. 운영 루프 Sense→Orient→Decide→Act→Learn의 첫 완결 capability.

**Phase 1 non-goal**: EXE-01은 발주/reorder proposal을 생성하지 않는다. `order_recommend`는 EXE-02 inventory/POS contract 뒤에서만 동작한다.

### 0.2 Success Criteria
- [ ] 타임스탬프 무결성: 서버 `captured_at` + `sha256` + append-only (수정 불가 보장) — SPEC §12.2, 진단 §D-3
- [ ] 이행 판정은 기록·검토·롤백 가능(audit 근거) — SPEC §12.2
- [ ] 사진 누락/흐림 → invalid + 재요청
- [ ] 미완료 알림 L3(자동) + 사후 검토, cross-tenant 사진 접근 0
- [ ] 운영 루프 1개 capability에서 닫힘(Learn: 반복 미이행 패턴 → skill 개선 제안) — SPEC §18.1
- [ ] EXE-01에서 `order_recommend`/reorder proposal 생성 0건. 발주 신호는 EXE-02로만 연결.

---

## 1. Architecture Decisions
| Layer | Components |
|---|---|
| Domain | `Manual`(공간×시간 체크리스트)·`ManualCheck`(photo·ts·status)·`ChecklistItem` 엔티티, 이행판정 규칙(VO), `ManualPolicy` |
| Application | `EvaluateManualCheck`·`DistributeManual`·`DetectRepeatMiss`(Learn) 유스케이스 (포트 의존) |
| Infrastructure | `manual_checks` repo(RLS), OKF Manual concept, web_upload/Vision/notify 어댑터(PLAN_02), cron 트리거 |

**Key**: 판정은 Vision LLM이지만 **결과는 draft/기록**이며 audit·롤백 가능(룰 위반 0 보장 아님 — 사람 검토 L3). 매뉴얼 정의는 OKF(테넌트), 사진 raw는 State Plane(이관 금지, SPEC §7.3).

---

## 2. Dependencies
- PLAN_01: `StateRepository`·`OKFPort`·`NotifyPort`·audit·RLS
- PLAN_02: `web_upload_fetch`·Vision·`notify_send`
- OKF: `Manual` type, 테넌트 매뉴얼 번들

## 3. Test Strategy
| Type | 대상 |
|---|---|
| Unit(domain) | 체크리스트 대비 이행판정 규칙, invalid 조건, 상태전이 |
| Integration | 업로드→판정→알림 경로, 무결성(해시·서버시각·append-only), RLS |
| E2E | 매직링크 업로드 → 대시보드 반영 → 미완료 알림 → 사후검토 |
| Security | cross-tenant 사진/판정 접근 차단 |

## 4. Implementation Phases

### Phase 1: 매뉴얼 정의 도메인 + OKF Manual
#### RED
- [ ] `test/unit/exe/test_manual_domain.py`: `Manual`(space×slot×checklist), `ChecklistItem`, 이행판정 규칙(완료/미완료/invalid)
#### GREEN
- [ ] `src/domain/entities/manual.py`·`manual_check.py`, OKF `Manual` concept 로딩(`okf_view`)
#### Quality Gate
- [ ] 단위 통과 ≥90%, 도메인 외부 import 0

### Phase 2: 사진 업로드 수신 + 무결성
#### RED
- [ ] `test/integration/test_manual_capture.py`: 매직링크 업로드 → `manual_checks` insert(tenant_id·store_id), 서버 `captured_at`·`sha256`·append-only, 변경 시도 거부
#### GREEN
- [ ] `src/application/use_cases/receive_manual_photo.py`(web_upload_fetch 사용)
#### Quality Gate
- [ ] 무결성·RLS 테스트 통과(진단 §D-3)

### Phase 3: 이행 판정 (Vision, L3)
#### RED
- [ ] `test/integration/test_manual_eval.py`: 사진+체크리스트 → 판정 status+confidence, 흐림/누락 → invalid, 결과 audit
#### GREEN
- [ ] `src/application/use_cases/evaluate_manual_check.py`(`manual_check_eval`, Vision), autonomy L3 게이트(부족 시 강등)
#### Quality Gate
- [ ] 판정 기록·검토·롤백 가능, 오판 재요청 경로

### Phase 4: 미완료 알림 + 매뉴얼 배포
#### RED
- [ ] `test/integration/test_manual_notify.py`: 마감 cron + 미수신 → 관리자 대시보드 알림 + 직원 모바일웹 링크(notify_send), opt-out
- [ ] `test/integration/test_manual_distribute.py`: 본사 커스텀 매뉴얼 버전 배포(L2)
#### GREEN
- [ ] `src/application/use_cases/notify_missing.py`·`distribute_manual.py`
#### Quality Gate
- [ ] 알림 경로·배포 버전관리 통과 ([Phase 2: 카카오 알림톡])

### Phase 5: Learn 루프 + E2E
#### RED
- [ ] `test/e2e/test_exe01_loop.py`: 업로드→판정→알림→사후검토 전체, 반복 미이행 → "사전 알림 30분 전" skill 개선 **제안**(propose, admin 승인) — SPEC §6.2
#### GREEN
- [ ] `src/application/use_cases/detect_repeat_miss.py`(telemetry → propose_skill)
#### Quality Gate
- [ ] 운영 루프 닫힘(SPEC §18.1), 개선은 propose→approve(직접 쓰기 금지, 진단 §E-6)

---

## 5. Risk / Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| Vision 오판 | 중 | 중 | confidence 임계·invalid 재요청·L3 사람검토 |
| 사진 무결성 위변조 | 저 | 높음 | 서버시각+sha256+append-only |
| 직원 미설치(접근성) | 중 | 중 | 매직링크(앱 0) — 채널 결정으로 해소 |

Rollback: 판정 자동화 비활성 → 사람 수동 체크(L1)로 강등, 알림은 대시보드 표시만.

## 6. Progress Tracking
- P1 도메인:0% P2 캡처:0% P3 판정:0% P4 알림/배포:0% P5 Learn/E2E:0% · **Overall 0%**

## 7. Notes
- MVP 1순위 — 외부 API 의존 0(자체 업로드+Vision), PMF 즉시 체감.
- 사진=State Plane, 매뉴얼정의=OKF 경계 유지.

---
*내 가게 매니저 · PLAN_03 EXE-01 · 2026-06-14*
