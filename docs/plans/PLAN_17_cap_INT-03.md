# 구현 계획 — PLAN_17 INT-03 상권 분석 + 로드맵

**Phase 2 capability** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·02
**Status**: Contract GREEN · read-only research/scenario guards unit-tested · source adapters/subagent/API wiring pending · **SPEC**: §11.4 · 리서치 v2.0 §4(INT-03)

> 소진공 상권 API + MOLIT 실거래 + OKF 해석 → 입지 브리핑·예상매출 시뮬·전환 로드맵. 조사형은 deepagents subagent 위임.

## 0. Success Criteria
- [ ] 입지 브리핑(밀도·경쟁점·배후수요·유동인구), 예상매출 시뮬, cross-tenant 0
- [ ] 소진공·MOLIT 공개 API 자체 연동, 해석은 OKF
- [ ] 조사형 작업 subagent 위임(leaf=읽기전용)

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `Location`·`LocationBrief`·`MarketEstimate` |
| Application | `BriefLocation`·`SimulateRevenue` 유스케이스 |
| Infra | 소진공(`region_api_fetch`)·MOLIT 어댑터(PLAN_02), OKF 상권해석, deepagents subagent |

## 2. Phases
### Phase 1: 상권 데이터 수집
- RED: `test/integration/test_region_brief.py` — 소진공 상가/업종/좌표 + MOLIT 실거래 → 입지 데이터
- GREEN target: `location_brief`+`region_api_fetch`, MOLIT 어댑터
- Gate: 데이터 정합, 유동인구 보조소스 표시
### Phase 2: 브리핑·시뮬 (subagent)
- RED: `test/integration/test_location_sim.py` — 밀도·경쟁·배후 분석 + 예상매출 시뮬, subagent 위임(write tool 미노출)
- GREEN target: 조사 subagent + 시뮬레이션
- Gate: subagent 격리, 브리핑 품질(L2)

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 유동인구 데이터 공백 | 중 | 중 | 보조소스(서울 생활인구 등)·명시적 한계 |
| 예상매출 과신 | 중 | 중 | 가정·신뢰구간 명시(L2) |
Rollback: 시뮬 비활성 → 원자료 브리핑만.

## 4. Progress: pure research callback/scenario contracts GREEN; P1~P2 MOLIT/소진공 adapters, deepagents runtime, persistence/API and live source activation pending
## 5. Notes: EXE-03 로드맵과 상권 소스 공유. 조사형 subagent 패턴 활용.

---
*PLAN_17 INT-03 상권 · 2026-06-14*
