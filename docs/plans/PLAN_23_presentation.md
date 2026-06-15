# 구현 계획 — PLAN_23 앱 + 웹 대시보드 (WS-6)

**Phase 2 · Operator OS** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01~22
**Status**: Planned · **SPEC**: §5.2 Surfaces · 기획 §4.2 페르소나

> Presentation 레이어. 본사 웹 전체 조망·승인(HITL), 점주 모바일앱, 직원 모바일웹/앱. 같은 에이전트 코어를 여러 surface가 공유.

## 0. Success Criteria
- [ ] 본사 웹 대시보드: 전 지점 모니터링(히트맵·비교·클레임)·승인 UI(HITL interrupt 처리)
- [ ] 점주 모바일앱(RN): 확정·알림·현황
- [ ] 직원: 모바일웹(Phase 1) → 앱(Phase 2)
- [ ] 페르소나별 권한 뷰(Platform/Tenant/Store/Staff), cross-tenant 0

## 1. Architecture
| Layer | Components |
|---|---|
| Presentation | 뷰모델·매퍼(Use Case 출력 → UI), Next.js 웹·RN 앱 |
| (의존) | PLAN_01 kernel/HITL, 전 capability 유스케이스 출력 |

**Key**: Presentation은 유스케이스 출력 DTO만 소비(도메인/인프라 직접접근 금지, Clean Arch).

## 2. Phases
### Phase 1: 본사 웹 대시보드 + 승인 UI
- RED: `test/e2e/test_hq_dashboard.py` — 전 지점 조망, 승인 UI가 HITL interrupt를 approve/edit/reject로 처리
- GREEN: Next.js 대시보드, 승인 흐름(Command resume 연계)
- Gate: HITL 왕복·권한 뷰·cross-tenant 0
### Phase 2: 점주 앱 + 직원 앱
- RED: `test/e2e/test_mobile_app.py` — 점주 확정·알림, 직원 할일·인증, 권한 격리
- GREEN: RN 앱, 푸시(알림톡 연계 PLAN_09)
- Gate: 모바일 우선·권한·푸시

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 승인 UI ↔ HITL 동기화 | 중 | 높음 | interrupt/resume 계약 테스트 |
| 멀티 surface 권한 일관성 | 중 | 높음 | 뷰모델 단일 권한 소스 |
Rollback: 앱 미출시 시 웹+모바일웹 유지.

## 4. Progress: P1~P2 0% · Overall 0%
## 5. Notes: Presentation은 DTO만 소비(Clean Arch). HITL 승인 UI가 거버넌스 핵심 표면.

---
*PLAN_23 대시보드 · 2026-06-14*
