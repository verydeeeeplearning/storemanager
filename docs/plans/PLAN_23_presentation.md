# 구현 계획 — PLAN_23 앱 + 웹 대시보드 (WS-6)

**Phase 1 최소 표면 + Phase 2 · Operator OS** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·06 + capability output DTO contracts; PLAN_15/22 panels are consumers, not prerequisites
**Status**: UI Prototype GREEN (Next.js + Expo + Playwright surface smoke) · capability read-model/runtime wiring and hosted/native rollout pending · **SPEC**: §5.2 Surfaces · 기획 §4.2 페르소나

> Presentation 레이어. Phase 1은 launch에 필요한 좁은 본사 웹/승인/HITL 표면만 제공한다. RN 앱, full AgentOps registry/quota/control-plane, canary UI, tenant onboarding UI, connector credential UI는 Phase 2 full scope다.

## 0. Success Criteria
- [ ] Phase 1 본사 웹 최소 대시보드: MVP 4개 카드(EXE-01/MON-02/MON-03/PEO-01)·승인 UI(HITL interrupt 처리)
- [ ] Phase 1 AgentOps 최소 패널: run inspector, approval queue, trace/cost/quality summary
- [ ] Phase 2 점주 모바일앱(RN): 확정·알림·현황
- [ ] 직원: 모바일웹(Phase 1) → 앱(Phase 2)
- [ ] 페르소나별 권한 뷰(Platform/Tenant/Store/Staff), cross-tenant 0

## 1. Architecture
| Layer | Components |
|---|---|
| Presentation | 뷰모델·매퍼(Use Case 출력 → UI), Next.js 웹·RN 앱 |
| View Models | Phase 1: `RunInspectorVM`·`ApprovalQueueVM`·`CapabilityCardVM`·`TraceCostVM`; Phase 2: `QualityReadinessVM`·`QuotaStatusVM`·mobile app VM |
| (의존) | PLAN_01 kernel/HITL, PLAN_06 권한/trace 정책, capability output DTO contracts |

**Key**: Presentation은 유스케이스 출력 DTO만 소비(도메인/인프라 직접접근 금지, Clean Arch).

## 1.1 PLAN_37 피드백 반영 (2026-06-25)
> 출처: 본사 운영총괄 + 현장 피드백([PLAN_37](./PLAN_37_phase1_feedback_amendments.md) §2·§4·결정1·2). web 표면 신규 요건.

- **온보딩 승격(결정1, A안)** — 온보딩을 **메인 화면**으로(현재 상태 즉시 파악, 첫 성과 빠른 달성 = 이탈 방지). 신규 `FirstOutcomeVM`(가입 직후 첫 aha 경로) 추가, 테스트 목록 등록·RED spec 작성. ⚠️ 팀 확인(태환·민수 추가 공수).
- **문의하기(결정2, §2-2 제3안)** — 👍👎 위젯 대신 **역할 계층 문의 진입점**. 라우팅: 본사 운영총괄→개발자 / 점주→본사 / 직원→점주. 신규 `InquiryThreadVM`(목록·작성·답신), 백엔드 `InquiryPort`(ports.py) 소비 (`InquiryPort` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원). ⚠️ 팀 확인(Phase 1 포함 vs Phase 2).
- **데이터 동의 흐름(§2-4, A안)** — 가입 시 **빠른 동의 → 바로 시작 버튼** 순서·UX. PIPA W0.4 동의 항목/시점·동의 기록(audit).
- **온보딩 문서 업로드 Phase 1 방향(§2-3)** — PLAN_32 완성 전까지: **업종별 템플릿 4종(카페·음식점·디저트·주점) + 샘플 보기 + 직접 입력 또는 사진 첨부**. Phase 2(PLAN_32 후): AI가 유사 매장 레퍼런스 2~4개 제시로 고도화.
- VM 추가: `FirstOutcomeVM`·`InquiryThreadVM`(§1 View Models 표에 합류).

## 2. Phases
### Phase 1: 본사 웹 최소 대시보드 + 승인 UI
- RED: `e2e/tests/hq-dashboard.spec.ts` / spec stub `e2e/specs/hq-dashboard.md` — MVP 4개 카드와 승인 UI가 HITL interrupt를 approve/edit/reject로 처리
- RED: `e2e/tests/agentops-panel.spec.ts` / spec stub `e2e/specs/agentops-panel.md` — run inspector(`run_id/trace_id/termination_reason`), approval queue, `ActionRiskTier` badge, trace/cost/quality 요약 표시
- GREEN target: Next.js 대시보드, 승인 흐름(Command resume 연계), AgentOps 최소 패널 DTO
- Gate: `pnpm run e2e:test`, HITL 왕복·권한 뷰·cross-tenant 0·approval queue 상태 정합. 권한/격리/룰엔진 불변식은 backend `pytest`에서 검증.
### Phase 2: 점주 앱 + 직원 앱
- RED: `e2e/tests/mobile-app.spec.ts` — 점주 확정·알림, 직원 할일·인증, 권한 격리
- GREEN target: RN 앱, 푸시(알림톡 연계 PLAN_09)
- Gate: 모바일 우선·권한·푸시
### Phase 3: 운영 제어판 확장
- RED: `e2e/tests/ops-control-plane.spec.ts` — tenant quota status, model/tool allowlist, canary/rollback 상태, trace retention policy 표시
- GREEN target: Phase 2 control plane read model(PLAN_08·11 연계)
- Gate: 운영자가 quota 초과·고비용·저eval·승인 큐 적체를 한 화면에서 진단 가능

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 승인 UI ↔ HITL 동기화 | 중 | 높음 | interrupt/resume 계약 테스트 |
| 멀티 surface 권한 일관성 | 중 | 높음 | 뷰모델 단일 권한 소스 |
| 운영 지표 오해 | 중 | 중 | raw trace 대신 redacted summary + source link, quality threshold 표시 |
Rollback: 앱 미출시 시 웹+모바일웹 유지.

## 4. Progress: responsive shells, DB-authorized store selection, non-effectful proposal/review routes and static fixture surfaces GREEN; real HITL execution approval is fail-closed until approval-linked outbox + run-resume atomicity is wired; P1~P3 capability output read models, live metrics/run inspector/control-plane data, push/native-device and hosted deployment pending
## 5. Notes
Presentation은 DTO만 소비(Clean Arch). HITL 승인 UI와 run inspector가 AgentOps 핵심 표면이다. Phase 1은 PLAN_25 W8A의 최소 launch surface만 소유하고, Phase 2 full dashboard/control-plane/app 확장은 PLAN_07 WS-6에서 진행한다.

---
*PLAN_23 대시보드 · 2026-06-14*
