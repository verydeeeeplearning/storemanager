# 청솔로9 데모 구현 SPEC

| 항목 | 내용 |
|---|---|
| 브랜치 | `demo/cheongsolro9` |
| 작성 | 2026-08-21 (미팅 D-1) |
| 지위 | 이 문서가 **구현의 정본**이다. `08_데모_기획` 은 브랜드·피칭·미팅 운영을 소유한다 |
| 방침 | **신규 기능 개발 최소화.** 이미 구현된 기능을 청솔로9 브랜드로 보여준다 |
| 전제 | 이 SPEC 의 모든 "된다/안 된다"는 **2026-08-21 로컬 실측**이다. 문서 인용이 아니다 |

---

## 1. 목표와 비목표

### 목표
1. 이미 동작하는 기능 5개를 **실 백엔드·실 DB 로** 시연한다
2. 화면이 청솔로9 브랜드로 보인다 (색·로고)
3. 본사(다점포) 관점에서 목록이 읽힌다

### 비목표 (명시적으로 안 한다)
- ❌ 신규 기능 개발 — 역제안 1·3 의 미구현 기능을 만들지 않는다
- ❌ 더미 화면 — 하드코딩 수치를 화면에 넣지 않는다
- ❌ 외부 배포 — 로컬에서만 돌린다 (호스팅 롤아웃은 사인오프 대기)
- ❌ `main` 머지 — 시드·브랜치는 데모 후 폐기 대상

---

## 2. 실측 근거 — 무엇이 실제로 도는가

로컬 `storeos_dev` + `scripts/dev/run_local_dev_api.py`(:8080) 로 직접 확인했다.

| 엔드포인트 | 응답 | 판정 |
|---|---|---|
| `GET /v1/stores` | `200` · 실 매장 5개 | ✅ 본사 계정이 테넌트 전 매장을 받는다 |
| `GET /v1/manager/briefings/today` | `200` · `store_scope` 5개 | ✅ 엔진이 계산. `normal_summary` 로 정상 접기 |
| `GET /v1/manager/cases` | `200` · `items: []` | ✅ 목록 + 처리 액션 9종 실재 |
| `GET /v1/manager/policies` | `200` · F01~F10 | ✅ 기능별 자율성 정책 실재 |
| `GET /v1/operations/daily-status` | `200` · `tasks: []` | ✅ 체크리스트 엔진 실재 |
| `GET /v1/attendance/exceptions` | `200` · `exceptions: []` | ✅ 근태 예외 판정 실재 |
| `GET /v1/dashboard/overview` | `200` · 실 데이터 | ✅ |

**총 179 라우트.** 인증(고정 dev 토큰)·RLS·테넌트 스코프 모두 작동.

🔴 **모든 목록이 비어 있다.** 결함이 아니라 시드가 4개 테이블만 채우기 때문이다
(`seed_local_dev.py` 107줄 — tenants·stores·memberships·consents). **이 SPEC 작업의
절반이 이 공백을 메우는 것이다.**

---

## 3. 데모 화면 5개

전부 실기능이다. 역제안 1·3 은 **화면 없이 말로만** 다룬다(실물이 없으므로).

| # | 경로 | 무엇을 보여주나 | 실기능 근거 |
|---|---|---|---|
| 1 | `/today` 또는 `/hq` | **오늘 확인할 운영** — 확인 필요만 뜨고 정상은 한 줄로 접힘 | `BriefingBoard` 에 *"정상 운영은 한 줄로 접었습니다"* 가 **이미 렌더된다** |
| 2 | `/cases/[caseId]` | 케이스 상세와 처리 | acknowledge·assign·takeover·stop·reopen·manual-result 등 9 액션 실재 |
| 3 | `/notifications/approvals` | 승인 → 실행 → 기록 | 경쟁 차별점 1번의 실물 |
| 4 | `/policies` | F01~F10 × 매장별 자율성 등급 | 🎯 경쟁 차별점 2번. `delegation_policy` 가 TENANT/STORE/FEATURE 4단 스코프를 deny-wins 로 합성 |
| 5 | `/onboarding` | 신규 가맹점 등록 | §E E2E 가 브라우저→실 Postgres 완주를 검증함. **실패 위험 최저** |

### 화면별 한 문장 (진행자용)

1. "12개 매장 중 3곳만 떠 있습니다. 나머지 9곳은 정상이라 엔진이 접었습니다."
2. "담당자가 위에서부터 처리하면 목록에서 빠집니다."
3. "알림에서 끝나지 않습니다. 승인을 받아 실행하고, 그 전부가 기록으로 남습니다."
4. "기능마다, 매장마다 자율성을 다르게 둡니다. 신규 매장은 촘촘하게, 오래된 매장은 자동화를 올려서."
5. "신규 가맹점은 이렇게 붙습니다."

---

## 4. 🔴 진짜 간극은 색이 아니라 관점이다

기존 화면은 **점주(1매장)** 기준이고 청솔로9는 **본사(12매장)** 다.

`web/components/BriefingBoard.tsx` 의 `BriefingRows` 가 렌더하는 것:

```
F02 · exe01 · DECISION        ← 매장명이 없다. 그리고 내부 은어다
마감 체크 미제출
```

점주는 자기 매장 하나뿐이라 문제가 없다. **본사가 12개 매장 항목을 매장명 없이 보면
목록이 쓸모없다** — 데모의 핵심(화면 1)이 여기서 무너진다.

**그런데 이건 신규 개발이 아니다. 데이터가 이미 온다:**

```ts
// web/lib/manager-types.ts:15
store: { id: string; name: string } | null;
```

백엔드 계약(`manager_contracts.py`)에도 `store_id`/`store_name` 이 있다. **렌더러가 안 쓸
뿐이다.** 표시만 붙인다.

> ⚠️ 이걸 "신규 개발"로 셀지가 방침의 경계선이다. 이 SPEC 은 **아니라고 판단**한다 —
> 이미 오는 데이터를 화면에 표시하는 일이다. 판단이 다르면 이 항목만 빼면 되고,
> 그 경우 브리핑 목록이 매장 구분 없이 뜬다는 것을 알고 진행한다.

---

## 5. 변경 대상 파일 (전체)

| # | 파일 | 변경 | 규모 |
|---|---|---|---|
| 1 | `web/app/globals.css` | `--brand`·`--brand-dark`·`--brand-bg` 값 교체 | 3줄 |
| 2 | `web/lib/brand-tokens.test.ts` | 기대 hex 를 청솔로9 값으로 | 3줄 |
| 3 | `web/components/BrandSprite.tsx` | 소나무 심볼 추가 | 심볼 1개 |
| 4 | `web/components/BrandMark.tsx` | 락업을 소나무+워드마크로 | 참조 교체 |
| 5 | `web/components/BriefingBoard.tsx` | 행에 `item.store?.name` 표시 + 메타 라벨 한글화 | ~5줄 |
| 6 | `scripts/seed/seed_cheongsolro9_demo.py` | **신규** — §6 참조 | ~250줄 |
| 7 | 공용 배너 컴포넌트 | `예시 매장 데이터 · 기능은 실제 동작` | 신규 소 |

**백엔드 `src/` 는 건드리지 않는다.** 이 작업은 `web/` + `scripts/` 안에서 끝난다.

### 5.1 브랜드 토큰 (정확한 값)

```css
--brand:      #e44812;   /* 웹 KV 헤드라인 + 기본 pill CTA 픽셀 실측 */
--brand-dark: #c73f10;   /* 위 색의 저채도단 */
--brand-bg:   #fdf0e9;   /* 연오렌지 틴트 */
```

🔴 **이 값은 한 번 정정됐다(2026-08-21).** 처음 여기 적혀 있던
`#CD562B` · `#B7451F` · `#FDF1E8` 은 **브랜드색이 아니었다** — 제품컷의 **스튜디오 배경**
에서 뽑은 오추출이다. 같은 날 `10_UIUX_진단_개선계획.md` §1.2 가 재실측해 D1 으로
정정했고 `web/app/globals.css`·`brand-tokens.test.ts` 도 그때 바뀌었다.

⚠️ **그런데 이 문서만 두 달치 낡은 값을 "정확한 값" 이라고 계속 말하고 있었다**
(2026-08-21 검증에서 발견). 스스로 *"이 문서가 구현의 정본"* 이라 선언해 둔 문서라
더 나빴다. 색상 코드는 문서에서 멀쩡히 렌더되므로 **대조하지 않으면 영원히 안 드러난다.**
값의 정본은 언제나 `web/app/globals.css` 이고 `brand-tokens.test.ts` 가 그것을 고정한다.

⚠️ **일괄 치환 금지.** `#d97757` 은 과거 무관한 문자열 치환에 휩쓸린 전력이 있다
(`D9`→`D10` 이 `#D97757` 을 먹었다). **3줄만 손으로** 바꾼다.

### 5.2 메타 라벨 한글화 (화면 1)

| 지금 | 바꿀 것 |
|---|---|
| `F02 · exe01 · DECISION` | `수성점 · 마감 체크 · 확인 필요` |

`feature_id` → 한글 기능명, `user_attention` → 한글 상태명 매핑 테이블 하나.
**대표에게 `exe01` 은 은어다.**

---

## 6. 시드 설계 — `scripts/seed/seed_cheongsolro9_demo.py`

### 6.1 원칙

🔒 **케이스를 손으로 `INSERT` 하지 않는다.** 제품 자신의 writer 를 쓴다:

```python
PostgresFeatureCaseProjector(conn_factory).project(
    projection: FeatureCaseProjection,
    scope: GucTenantScope,
    actor_type="platform_service_account",
    actor_ref="seed:cheongsolro9-demo",
) -> ManagerCase
```

이유: 이 레포는 *"읽는 곳 16, 쓰는 곳 0"* 과 *"writer 가 reader 가 요구하는 모양을 하나만
만들었다"* 를 이미 겪었다. **직접 INSERT 하면 브리핑이 그 행을 조용히 무시할 수 있다.**
projector 를 쓰면 reader 가 요구하는 모양이 보장된다.

레시피는 `test/e2e/test_plan40_local_feature_loops.py`(825줄, F01~F10 각 1루프)에 있다.
그대로 따른다.

### 6.2 매장 12개

`stores` 컬럼: `id · tenant_id · name · biz_type · region · address · onboarding_state · map_state`
(`region` 컬럼이 있으므로 대구/부산을 여기 넣는다)

| 지역 | 매장 |
|---|---|
| 대구 (7) | 수성점 · 범어점 · 만촌점 · 칠곡점 · 상인점 · 월배점 · 동촌점 |
| 부산 (5) | 해운대점 · 서면점 · 광안점 · 남천점 · 대연점 |

전부 `onboarding_state='STORE_ACTIVE'`, `map_state='MATCH_CONFIRMED'`, `biz_type='카페'`.

🔒 **가상 매장명이다**(결정 08-21). 실명 매장에 부정적 신호를 붙이지 않는다.

### 6.3 케이스 3건 — 나머지 9곳은 만들지 않는다

**정상 9곳을 케이스 없이 두는 것이 연출의 핵심**이다. 엔진이 `normal_summary` 로 접는다.

| 매장 | feature | severity | user_attention | lifecycle 종착 | 화면에서 |
|---|---|---|---|---|---|
| 수성점 | F02 (운영 세션) | `attention` | `decision` | `AWAITING_APPROVAL` | 승인 버튼이 뜬다 → 화면 3 으로 연결 |
| 해운대점 | F02 | `attention` | `decision` | `ASSESSING` | 담당자 미확인 상태 |
| 칠곡점 | F05 (마진) | `attention` | `decision` | `PLANNED` | 계획 수립됨 |

lifecycle 전이는 `projector.transition(...)` 으로 단계별로 태운다
(`ASSESSING → PLANNED → AWAITING_APPROVAL`). F01 테스트의 전이 배열이 그대로 참고가 된다.

### 6.4 스크립트 요건

- **멱등**: 두 번 돌려도 매장이 24개가 되지 않는다 (`ON CONFLICT DO NOTHING` + 케이스는 존재 확인)
- **DB 가드**: `storeos_dev` 외 dbname 이면 **거부하고 종료**한다
  (`storeos` 는 pytest 공유 DB — 다른 세션이 `DROP SCHEMA public CASCADE` 를 돌린다)
- **되읽기 검증**: 끝에 `manager_cases` 행수와 `stores` 행수를 출력한다

---

## 7. 검증 절차

각 단계는 **직접 실행해서 확인한다.** "통과했을 것" 으로 넘기지 않는다.

```bash
pnpm --dir web test:unit && pnpm typecheck && node --test web/lib/e2e-mock.test.mjs
```

```bash
curl -s -H "Authorization: Bearer e2e-mock-access-token" http://127.0.0.1:8080/v1/manager/briefings/today
```

**합격 기준** (시드 후 위 curl 결과):

| 필드 | 기대 | 실측 (2026-08-21) |
|---|---|---|
| `store_scope` | 길이 **12** | ✅ 12 |
| `decision_items` | 길이 **3** | ✅ 3 |
| `decision_items[].store.name` | `수성점`·`해운대점`·`칠곡점` | ✅ 셋 다 |
| `source_freshness` | `fresh` | ✅ (시드 전에는 `unavailable`) |
| `normal_summary.store_count` | ~~**9**~~ → **12** | ✅ 12 |
| `in_progress_items` | **0** | ✅ 0 |

🔴 **초판의 기대값 2개가 틀렸다** (2026-08-21 실측으로 교정):

- `normal_summary.store_count` 는 *"접힌 매장 수"* 가 아니라 **접근 가능한 전체 매장 수**다
  (`manager.py`: `store_count=len(access.selected_store_ids)`). 9 를 기대한 것은 내 추정이었다.
  화면 문구("정상 운영은 한 줄로 접었습니다 · 매장 12곳")는 그대로 성립한다.
- `in_progress_items` 는 manager case 가 아니라 **에이전트 `runs`** 에서 온다
  (`manager.py`: `for row in run_rows`). 케이스를 `EXECUTING` 으로 만들어도 여기 안 들어간다.
  가짜 run 을 심는 것은 최소개발 방침 밖이라 **비워 둔다** — "지금 Agent 가 진행 중인 일은
  없고 확인 필요 3건만 있습니다" 가 정직하고 서사에도 맞는다.

🔴 **`decision_items` 가 비면 시드가 실패한 것이다.** 행이 들어갔는지가 아니라
**브리핑이 그 행을 읽는지**를 본다 — 이게 §6.1 이 경계한 실패 모드다.

그다음 브라우저로 화면 5개를 **실제로 눌러본다.** 렌더만 되는 것과 눌러서 도는 것은 다르다.

---

## 8. 부딪힐 센서

| 센서 | 왜 | 대응 |
|---|---|---|
| `web/lib/brand-tokens.test.ts` | 기대 hex 3개를 리터럴로 고정 | 브랜치에서 기대값 교체. **센서를 지우지 않는다** — 지우면 색 유출을 막는 장치가 사라진다 |
| `e2e/tests/owner-briefing.spec.ts` (5건) | `BriefingBoard` DOM 을 셀렉터로 붙잡음 | 매장명은 **추가**만 한다. 기존 요소·클래스를 바꾸지 않는다. 바꾸면 웹 E2E 를 돌려 확인 |
| `web/lib/surfaces.test.ts` | 표면 키와 동명 정적 라우트 금지 | 새 정적 라우트를 만들지 않는다 |

---

## 9. 롤백과 미팅 후 처리

| 상황 | 처리 |
|---|---|
| 시드가 잘못 들어감 | `storeos_dev` 만 영향. 재마이그레이션 + 재시드로 복구 |
| 데모 중 화면이 죽음 | 스크린샷 백업으로 진행 (§10) |
| 미팅 후 | **시드·브랜치를 `main` 에 머지하지 않는다.** 시드 데이터가 제품에 남으면 다음 사람이 실적으로 읽는다 |
| 파일럿 합의 시 | 역제안 1·3 을 제품 기능으로 만든다. 이 브랜치는 폐기 |

---

## 10. 남은 위험

| 위험 | 대응 |
|---|---|
| **데모가 현장에서 죽는다** | ✅ **`백업화면/백업화면.pdf`** (2026-08-21) — 시연 6단계 + 보조 2장을 대사와 함께 담은 9쪽. 레포에 커밋돼 있어 이 노트북이 아니어도 열린다. 만드는 법은 `11` §0.1<br>🔴 그전까지 백업은 `test-results-demo/`(gitignore 대상)에 있어 **그 노트북 안에만** 존재했다 — 노트북이 안 켜지면 백업도 같이 안 켜지는 상태였다 |
| `source_freshness: "unavailable"` 이 화면에 뜬다 | 연결 자료(POS)가 없어서다. 정직한 표시이므로 **가리지 않는다.** 물으면 "POS 연동 전이라 그렇습니다"로 답한다 |
| 브리핑이 5분 캐시(`next_refresh_at`)라 시드 직후 안 보임 | 시드 후 리허설까지 시간을 둔다 |
| 역제안 1·3 을 화면으로 요구받음 | "그 두 개는 오늘 화면이 없습니다. 파일럿에서 만들 항목이고, 오늘은 요구사항을 듣고 싶습니다"로 답한다 |

---

## 11. 작업 순서

| # | 작업 | 예산 | 선행 |
|---|---|---|---|
| 1 | 브랜드 토큰 + 센서 기대값 (§5.1) | 20분 | — |
| 2 | 소나무 심볼·락업 (§5 #3·#4) | 40분 | 1 |
| 3 | 브리핑 매장명 + 라벨 한글화 (§4·§5.2) | 40분 | — |
| 4 | 시드 스크립트 (§6) | 2시간 | — |
| 5 | 검증 (§7) | 30분 | 1~4 |
| 6 | 리허설 + 스크린샷 백업 (§10) | 1시간 | 5 |

합계 **약 4.5시간**. 3·4 는 서로 독립이라 순서를 바꿔도 된다.

---

## 12. 실행 결과 (2026-08-21)

계획과 실제를 나눠 남긴다. **계획이 틀렸던 곳이 다음 사람에게 가장 쓸모 있다.**

### 12.1 검증 게이트 — 전부 통과

⚠️ **아래는 그 시점의 실측 기록이다 — 지금 돌리면 숫자가 다르다.** 그 뒤로 센서가
계속 늘었기 때문이다(2026-08-21 기준 웹 유닛 **675 passed** · 5 skipped). 숫자를
덮어쓰지 않는 이유는, 덮어쓰면 *"그때 이만큼 통과했다"* 라는 기록이 사라지고 **없던
측정을 지어낸 셈**이 되어서다. **지금 기대해야 할 값의 정본은 `13_테스트_가이드.md` §7** 이다.

| 게이트 | 결과 |
|---|---|
| `pnpm --dir web test:unit` | **632 passed** · 5 skipped |
| `pnpm typecheck` | 통과 |
| `node --test web/lib/e2e-mock.test.mjs` | 통과 |
| 웹 E2E (`--project=setup --project=chromium`) | **89 passed** · `PLAYWRIGHT_EXIT=0` |
| 브랜드 스프라이트 drift (`--check`) | 일치 |
| 브리핑 합격 기준 (§7) | `store_scope 12` · `decision_items 3` · 매장명 3종 · `fresh` |

⚠️ **E2E 를 두 번 잘못 읽었다.**
① `pytest`/`playwright` 를 `| tail` 로 받아 **파이프가 exit code 를 먹었다** — `1 failed` 인데
`exited with code 0` 이 찍혔다. 파일로 받고 `PLAYWRIGHT_EXIT=$?` 를 따로 찍어 고쳤다.
② 그다음엔 **내가 띄운 dev 서버를 Playwright 가 재사용**해(`reuseExistingServer: !CI`)
`web/.env.local` 의 `STOREOS_API_URL` 이 살아 fixture 가 꺼졌고, 무관한 스펙들이 무더기로
실패했다. AGENTS.md §A 가 경고한 바로 그 시나리오다 — **dev 서버를 내리고 다시 돌려야
E2E 결과가 의미를 갖는다.**

### 12.2 계획이 틀렸던 것

| # | 계획 | 실제 |
|---|---|---|
| 1 | `BrandSprite.tsx` 에 심볼 추가 | **생성물이다.** `web/scripts/build-brand-sprite.mjs` 가 `design/캐릭터/svg/` 에서 만들고 drift 센서가 감시한다. 원본 SVG 를 추가하고 **매니페스트만** 갈아끼웠다 — 심볼 id 를 유지해 `BrandMark` 호출처를 한 곳도 안 건드렸다 |
| 2 | 케이스를 `AWAITING_APPROVAL`/`PLANNED` 로 | **projector 가 지원하지 않는 목표다.** 지원 목록 = `ASSESSING`·`EXECUTING`·`NEEDS_TAKEOVER`·`RESOLVED`·`CANCELLED`. 셋을 각각 다른 지원 상태로 바꿨다 |
| 3 | 승인 액션(`APPROVE`)으로 화면 1→3 연결 | 도메인이 두 번 막았다 — A1/A2 계약+preview_hash, 그리고 `approval_refs`. 후자는 **transition 이 싣는 값**이라 projector 경로로는 만들 수 없다. **우회하지 않고 `REVIEW` 로 두었다** |
| 4 | `normal_summary.store_count` = 9 | **12** (접근 가능 전체 매장 수) |
| 5 | `in_progress_items` 에 진행 중 건이 뜬다 | 그 목록은 **에이전트 `runs`** 에서 온다. 케이스로는 채워지지 않는다 |
| 6 | 백엔드는 안 건드린다 | 지켰다. 단 `one_line_impact`·`agent_work_summary` 가 **백엔드 하드코딩**이라(`manager.py:349,352`) 화면에서 처리했다 |

### 12.3 실제 변경 파일

| 파일 | 변경 |
|---|---|
| `web/app/globals.css` | 브랜드 토큰 3줄 |
| `web/lib/brand-tokens.test.ts` | 기대 hex 3줄 (센서는 유지) |
| `design/캐릭터/svg/H-mascot-logo/CS9-pine-{mark,lockup}.svg` | **신규** — BI 실측 기반 |
| `web/scripts/build-brand-sprite.mjs` | 매니페스트 2줄 |
| `web/components/BrandSprite.tsx` | 재생성물 |
| `web/components/BriefingBoard.tsx` | 매장명 + 라벨 4종(lifecycle·execution·basis·attention) + 개발자 문자열 억제 |
| `web/app/layout.tsx` · `AppNav.tsx` · `AppShell.tsx` · `login/page.tsx` | 제품명 → 청솔로9 |
| `e2e/tests/owner-briefing.spec.ts` | 라벨 변경에 맞춰 단언 2건 |
| `scripts/seed/seed_cheongsolro9_demo.py` | **신규** |

### 12.4 🔴 남은 문제 — 미팅 전에 판단이 필요하다

| # | 문제 | 상태 |
|---|---|---|
| A | **승인 검토함(`/notifications/approvals`)이 500** | `GET /v1/approvals` 가 `invalid input syntax for type uuid: "local-dev-owner"` 로 죽는다. 로컬 dev actor id 가 UUID 가 아니라서다 — **내가 만든 결함이 아니라 로컬 하네스의 기존 한계**다. 고쳐도 승인 행이 없어 빈 함이 된다. **데모 화면에서 빼는 것을 권한다** |
| B | **위임 정책 화면의 은어** | `revocation epoch`·`sha256 digest`·`soft memory`·영문 정책 문구가 그대로 노출된다. 기능은 진짜지만 대표에게는 읽히지 않는다. 넣을지 뺄지는 범위 판단 |
| C | **케이스 상세의 원시 enum** | `needs_takeover`·`failed_takeover`·`INTERNAL_STATE`·`durable ManagerCase snapshot v3` 가 그대로 뜬다. 브리핑에 만든 라벨 맵을 재사용하면 되지만 `ManagerCaseDetailSurface` 는 SPEC §5 파일 목록 밖이다 |
| D | 사이드바 하단이 `ADMIN · 점주` | 본사 데모인데 "점주"로 표기된다. `run_local_dev_api.py` 의 role 은 `owner` 로 고정돼 있고 guard 테스트가 붙어 있다 |

---

## 13. A~D 해소 (2026-08-21, 사용자 지시)

§12.4 의 남은 문제 4건을 전부 처리했다.

### A — 승인 검토함 500 → **실제 항목 2건**

| | |
|---|---|
| 진짜 원인 | `product_approvals.py` 의 `WHERE approval.requester_actor_id <> %s`. 이 컬럼은 **uuid** 인데 로컬 dev actor 가 `"local-dev-owner"` 문자열이라 Postgres 가 캐스팅하다 죽었다 |
| 왜 아무도 못 잡았나 | 운영에서는 actor_id 가 Supabase 사용자 **UUID** 라 이 경로가 멀쩡하다. **로컬 상수만 운영과 모양이 달라서** 생긴 결함이라 pytest·CI 어디에도 안 걸렸다 |
| 고친 것 | `DEV_ACTOR_ID` → `00000000-0000-4000-8000-0000000000a1` (guard 테스트는 `tenant_id`·`role` 만 고정하므로 자유롭다) |
| 빈 함 문제 | **제품 자신의 API 로** 제안을 만들었다 — `POST /v1/actions` 에 `orders`·`campaigns`(R3) → `proposal_pending`. 화면에 "제안 채택(실행 없음)"·"제안 반려(실행 없음)" 2건이 뜬다 |

🎯 이 화면이 경쟁 차별점 1번의 실물이다 — 버튼에 **"(실행 없음)"** 이 박혀 있고
`external_effect: false · execution_performed: false` 가 응답에 그대로 있다.

### B — 위임 정책 화면의 은어 → 한글 + **실제 override**

18곳을 한글로 바꿨다: `source`→근거 정책 · `허용 A0`→승인 없이 실행 허용 ·
`hard deny`→절대 금지 · `revocation epoch`→권한 회수 차수 · `digest`→정책 지문 ·
`Append-only version 이력`→변경 이력 — 덮어쓰지 않고 쌓입니다 · `override 새 version`→정책 새로 저장 ·
`soft memory…deny…allow`→자동 학습…금지…허용 · diff 필드명 9종 · 기능 select 는 `F01` 대신 한글명.

그리고 **서버 기본값이 영어**(`Ask before acting; report only verified exceptions.`)라
한글 운영 문장으로 덮었다 — 테넌트 기본 1건 + **F02(체크리스트) 기능 override 1건**.
후자가 핵심이다: 그래야 "상속 기본값과 달라진 항목"과 "변경 이력"이 비어 있지 않고,
*"기능마다 자율성을 다르게 둔다"* 가 말이 아니라 화면이 된다.

🎬 **데모 팁: 위임 정책 화면에서 기능을 `체크리스트`로 바꿔야 override 가 보인다.**
기본 선택(`오늘 브리핑`)은 테넌트 기본값만 보여준다.

### C — 케이스 상세 원시 enum → 한글

라벨 맵을 **공용 모듈 `web/lib/case-labels.ts`** 로 뺐다. 브리핑에만 두면 브리핑에서
"실패 · 사람 개입 필요" 를 보고 눌러 들어간 상세에서 `failed_takeover` 를 만난다 —
**같은 값이 화면마다 다른 말을 하는 것이 원시 enum 노출보다 나쁘다.**

`F02 · EXE01`→체크리스트 · `needs_takeover`→사람이 이어받아야 함 ·
`failed_takeover`→실패 · 사람 개입 필요 · `not_satisfied`→아직 충족되지 않음 ·
`INTERNAL_STATE`→내부 상태. `durable ManagerCase snapshot version 3` 은 **뺐다**
(지어내지 않고 제거 — 백엔드가 실제 요약을 채우면 다시 뜬다).

### D — `ADMIN · 점주` → `ADMIN · 본사`

`shell-identity.ts` 의 `owner` 라벨을 바꿨다. 청솔로9 테넌트의 주인은 가맹 본사이고
그 계정이 테넌트 전 매장을 본다(`authz.TENANT_WIDE_ROLES_DEFAULT` 에 `owner` 가 있는 이유).
"점주"로 표기하면 12개 매장을 보는 화면과 라벨이 어긋난다.

구 셸(`[surface]`)의 상단도 `identity.role` 을 **원문 그대로** 그리고 있었다(`owner`) —
새 셸은 이미 `loadShellIdentity` 를 쓰는데 그 자리만 빠져 있었다. 같이 고쳤다.

### 게이트 (A~D 반영 후)

| 게이트 | 결과 |
|---|---|
| `pnpm --dir web test:unit` | **632 passed** |
| `pnpm typecheck` | 통과 |
| `node --test web/lib/e2e-mock.test.mjs` | **7 pass · 0 fail** |
| `ruff check scripts src` · `format --check` | 통과 |
| `pytest test/unit/…guard, …harness_contract, test/harness/` | **188 passed** |
| 웹 E2E | **89 passed · `PLAYWRIGHT_EXIT=0`** |

⚠️ E2E 가 한 번 `1 failed` 로 나왔는데 `apiRequestContext.post: read ECONNRESET` —
단언 실패가 아니라 연결 끊김이었다. 재실행 89 passed 로 플레이크 확인.
**세 번째로 같은 교훈이다: 빨간 것을 원인으로 읽기 전에 그것이 무슨 종류의 실패인지 먼저 본다.**

### 남은 것 (의도적으로 두었다)

- `목표: goal:daily-store-operations` (케이스 상세) — ref 형식이라 억지로 바꾸면 계약이 흔들린다
- `delegation-policy:<uuid>:v1` (근거 정책) — 추적 가능성의 증거라 오히려 보여줄 만하다
- `in_progress_items` 는 여전히 0 — 에이전트 `runs` 가 채우는 자리이고 가짜 run 은 심지 않았다
