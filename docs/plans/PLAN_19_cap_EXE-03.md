# 구현 계획 — PLAN_19 EXE-03 프랜차이즈 로드맵

**Phase 2 capability** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·17
**Status**: Contract GREEN · roadmap/checklist builder unit-tested · OKF/location input persistence/API wiring pending · **SPEC**: §12.4 · 리서치 v2.0 §5(EXE-03)

> 단계별 전환 로드맵 + 입지 체크리스트 자동화. OKF 로드맵 + INT-03 상권 소스 재사용.

## 0. Success Criteria
- [ ] 단계별 프랜차이즈 전환 로드맵, 입지 체크리스트 자동화(L2)
- [ ] OKF 로드맵·체크리스트 기반, cross-tenant 0

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `Roadmap`·`Stage`·`LocationChecklist` |
| Application | `BuildRoadmap`·`CheckLocation` 유스케이스 |
| Infra | OKF(로드맵·체크리스트), INT-03 상권 소스 재사용 |

## 2. Phases
### Phase 1: 로드맵 도메인 + OKF
- RED: `test/unit/exe/test_roadmap.py` — 단계 정의·전환 조건, 입지 체크리스트 규칙
- GREEN target: 도메인 + OKF `Runbook`/체크리스트 로딩
- Gate: 단위 ≥90%
### Phase 2: 로드맵 생성 + 입지 체크 (L2)
- RED: `test/integration/test_roadmap_gen.py` — 단계별 로드맵, 입지 체크리스트 + INT-03 브리핑 연계
- GREEN target: `location_brief`+`okf_view` 연계
- Gate: 로드맵·체크리스트 산출(L2)

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 로드맵 일반화 한계 | 중 | 저 | OKF 테넌트 커스텀, 사람 검토 |
Rollback: 자동 생성 비활성 → OKF 템플릿 표시.

## 4. Progress: pure roadmap/checklist rules GREEN; P1~P2 production OKF/PLAN_17 input adapter, persistence/API and user workflow pending
## 5. Notes: INT-03(PLAN_17) 상권 소스 공유.

---
*PLAN_19 EXE-03 로드맵 · 2026-06-14*
