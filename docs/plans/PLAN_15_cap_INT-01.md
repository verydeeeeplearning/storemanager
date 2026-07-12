# 구현 계획 — PLAN_15 INT-01 지점 모니터링

**Phase 2 capability** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·02 · **제공**: `MonitorDashboardVM` consumed by PLAN_23
**Status**: Contract GREEN · monitor read-model rules unit-tested · persistence/API/source scheduling wiring pending · **SPEC**: §11.2 · 리서치 v2.0 §4(INT-01)

> 전 지점 이행률·매출·클레임 + 날씨(기상청) + 시즌(OKF) → 히트맵·비교·사전알림. 표시·제안만(L0~).

## 0. Success Criteria
- [ ] 전 지점 이행률·매출·클레임 집계(내부), 히트맵·지점 비교
- [ ] 날씨·시즌 사전 알림, cross-tenant 0, 실행 결정은 사람(L0)

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `StoreMetric`·`Heatmap`·`SeasonEvent`(OKF) |
| Application | `AggregateMetrics`·`AlertSeasonWeather` 유스케이스 |
| Infra | 내부 집계 repo(RLS), 기상청 어댑터(PLAN_02), OKF 시즌 캘린더, dashboard view-model contract |

## 2. Phases
### Phase 1: 지표 집계
- RED: `test/integration/test_monitor_agg.py` — 이행률/매출/클레임 집계(테넌트별), 히트맵 데이터, 지점 비교
- GREEN target: `monitor_query`, 집계기
- Gate: 집계 정확·cross-tenant 0
### Phase 2: 날씨·시즌 사전알림
- RED: `test/integration/test_season_alert.py` — 기상청+시즌 캘린더 → 사전 알림(L0 표시)
- GREEN target: `weather_fetch`+OKF 연계 알림
- Gate: 알림 트리거·표시만(실행 사람)

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 집계 성능(다지점) | 중 | 중 | 사전집계·인덱스 |
| 날씨 API 장애 | 저 | 저 | stale 캐시 |
Rollback: 알림 비활성 → 대시보드 표시만.

## 4. Progress: pure read-model/alert functions GREEN; P1~P2 production aggregation, persistence/API, weather source and scheduler wiring pending
## 5. Notes: L0 제안형. 대시보드는 `MonitorDashboardVM` 계약으로 연결하며 PLAN_23에 hard dependency를 만들지 않는다.

---
*PLAN_15 INT-01 모니터링 · 2026-06-14*
