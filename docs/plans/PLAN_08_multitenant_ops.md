# 구현 계획 — PLAN_08 멀티테넌트 본격화 & RBAC (WS-1)

**Phase 2 · Operator OS** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01
**Status**: Planned · **SPEC**: §1.4·§5·§16 · **C5 확정 반영**

> Phase 1의 `TenantScope` 포트·RLS를 **다테넌트 운영 수준**으로 강화. C5 확정(GUC 트랜잭션 로컬 + service_role 금지 + JWT 병행).

## 0. Success Criteria
- [ ] 다테넌트 동시 운영, cross-tenant 침투 0 (전 표면: DB·체크포인터·OKF repo·검색·Storage)
- [ ] 테넌트 온보딩(생성·플랜·관리자 초대) + 매장 이동·브랜드 통합 운영 이벤트
- [ ] service_role 미사용(테넌트 데이터), worker는 명시 scope + break-glass audit
- [ ] RBAC 5-role 매트릭스(Platform/Tenant/Store/Staff/Agent) 본격 강제

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `TenantOnboarding`·`Membership`·`BreakGlassGrant` 엔티티, RBAC 규칙 |
| Application | `OnboardTenant`·`MoveStore`·`MergeBrand`·`GrantBreakGlass` 유스케이스 |
| Infra | JWT 클레임 RLS(`auth.jwt()->>'tenant_id'`), 체크포인터/OKF/검색 테넌트 격리, audit |

## 2. Phases
### Phase 1: C5 JWT 경로 강화
- RED: `test/security/test_jwt_rls.py` — 사용자 직접접근(PostREST) JWT 클레임 격리, GUC 백엔드 경로 병행 일관
- GREEN: Supabase Auth `tenant_id` 커스텀 클레임, RLS `coalesce(current_setting, auth.jwt())`
- Gate: 두 경로 모두 cross-tenant 0
### Phase 2: 테넌트 온보딩 & 운영 이벤트
- RED: `test/integration/test_onboarding.py` — 테넌트 생성·관리자 초대·플랜; 매장 이동 시 (tenant_id,store_id) 재배치 정합
- GREEN: 온보딩/이동/통합 유스케이스
- Gate: 운영 이벤트 후에도 복합 FK·RLS 정합
### Phase 3: RLS 밖 격리 강화
- RED: `test/security/test_isolation_surfaces.py` — 체크포인터·OKF repo·검색 인덱스·Storage 모두 cross-tenant 0
- GREEN: thread_id 테넌트 인코딩, OKF 테넌트별 repo, 검색 tenant 필터, Storage prefix 정책
- Gate: 전 표면 침투 테스트 통과(진단 §D-4)
### Phase 4: RBAC 본격 & break-glass
- RED: `test/security/test_rbac_full.py` — 5-role 매트릭스, service_role 차단, break-glass는 audit 필수
- GREEN: RBAC 서비스 확장, break-glass 워크플로
- Gate: 매트릭스·break-glass audit 통과

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 격리 표면 누락 | 중 | 높음 | 표면별 침투 테스트 체크리스트 |
| JWT/GUC 이중경로 불일치 | 중 | 높음 | coalesce 정책 + 양경로 테스트 |
Rollback: JWT 경로 실패 시 GUC 단일 경로로 운영.

## 4. Progress: P1~P4 0% · Overall 0%
## 5. Notes: C5 확정 구현체. 격리 표면은 진단 §D-4 체크리스트 기준.

---
*PLAN_08 멀티테넌트 본격화 · 2026-06-14*
