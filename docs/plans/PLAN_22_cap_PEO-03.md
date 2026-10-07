# 구현 계획 — PLAN_22 PEO-03 직원 관리 앱 (본격)

**Phase 2 capability** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·06 · **제공**: `StaffWorkspaceVM`/`ManagerViewVM` consumed by PLAN_23
**Status**: Partial · workspace VM guards + Next/Expo prototype GREEN · server-backed read models/push/native rollout pending · **SPEC**: §8.4 (workspace VM guard 코드 `build_staff_workspace`·`build_manager_view` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)

> 직원용(할일·인증·출퇴근) + 관리자용(실시간 알림·현황). 3-tier 권한, 통합 계정 멀티 브랜드. (Phase 1 모바일웹 → Phase 2 앱 본격화)

## 0. Success Criteria
- [ ] 직원용: 오늘 할일·사진 인증·출퇴근 (모바일 우선)
- [ ] 관리자용: 실시간 알림·현황, 본사 웹 전체 조망
- [ ] 직원·관리자·본사 3-tier 권한, 통합 계정 멀티 브랜드, cross-tenant 0
- [ ] 직원 모니터링 정책 준수(고지·목적제한·이의제기 — PLAN_06)

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `Task`·`Attendance`·`Membership`(멀티브랜드) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| Application | `TodayTasks`·`ClockInOut`·`ManagerView` 유스케이스 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| Infra | RN 앱/모바일웹 adapter, RBAC, notify, presentation view-model contract |

## 2. Phases
### Phase 1: 직원 워크스페이스
- RED: `test/integration/test_staff_app.py` — 할일·인증·출퇴근, 권한(본인 매장만), 모니터링 정책
- GREEN target: 직원 유스케이스 + 출퇴근
- Gate: 권한·PII 정책(PLAN_06)
### Phase 2: 관리자/본사 뷰 + 멀티브랜드
- RED: `test/integration/test_manager_view.py` — 실시간 현황·알림, 본사 전 지점 조망, 통합계정 멀티브랜드 격리
- GREEN target: 관리자/본사 뷰모델(`ManagerViewVM`, PLAN_23이 소비) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- Gate: 3-tier·멀티브랜드 cross-tenant 0

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 직원 모니터링 노동이슈 | 중 | 높음 | 고지·목적제한·이의제기·퇴직자 파기(PLAN_06) |
| 멀티브랜드 계정 누출 | 중 | 높음 | Membership RLS·격리 테스트 |
Rollback: 앱 미출시 시 모바일웹(Phase 1) 유지.

## 4. Progress: pure workspace/manager VM rules and UI prototype GREEN; P1~P2 production data APIs, realtime notification/push, native-device E2E and store rollout pending
## 5. Notes: Phase 1 모바일웹의 본격 앱화. 모니터링 정책은 PLAN_06에 정렬하며, Presentation은 view-model을 소비한다.

---
*PLAN_22 PEO-03 직원앱 · 2026-06-14*
