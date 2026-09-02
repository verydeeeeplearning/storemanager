# 남은 계획 전수 진단 (2026-08-17)

| 항목 | 내용 |
|---|---|
| 대상 | **구현되지 않았지만 계획된** 잔여 전부. Langfuse(`PLAN_51`·`PLAN_29` 잔여)는 병렬 세션 소유라 **제외** |
| 방법 | subagent 6갈래 독립 진단 → 본 문서 작성자가 주장별 재검증 |
| 성격 | 진단·계획 보강. **코드 수정은 이 문서의 범위가 아니다** |

> 🔒 이 문서의 모든 주장에는 `파일:줄` 근거가 붙는다. 근거 없이 옮겨 적은 것은 없다.
> 재검증하지 못한 것은 §6 에 따로 모았다 — **"확인함"과 "그럴 것이다"를 섞지 않는다.**

---

## 0. 한 줄 결론

남은 9장을 막는 것은 계획서가 적은 5가지가 아니라 **그보다 한 겹 아래에 있는 것**이었다.

**가입자에게 매장 범위 권한을 주는 production 코드가 아직 없다.** 2026-08-17 오전에 고친
것은 *테넌트* 범위 멤버십이고, 제품 화면 대부분이 요구하는 것은 *매장* 범위다. 둘은 같은
테이블의 다른 행이며 인가 코드가 그 둘을 구별한다. 그래서 **어제 ✅ 로 센 화면 일부가
실제로는 아직 아무도 못 쓴다.**

> ✅ **위 진단은 닫혔다** (2026-08-18). 원문은 기록으로 남긴다 — 무엇이 틀렸었는지가
> 이 문서의 값이므로 지우지 않는다.
>
> | 그때 | 지금 |
> |---|---|
> | 매장 범위 writer 0건 | 점주=`is_tenant_wide` 판정(`19dd58d`) · 직원=초대 수락이 매장 범위 행을 쓴다 |
> | 이음매 무검증 | `test_workspace_provisioning_pg.py:361`(점주→`/v1/finance/margins` 200) · `test_staff_invitations_pg.py`(초대→`clock-in` 201 **+ 역할 대조 판정** 201/403) |
> | "남은 9장" | 인벤토리 48장 중 **아직 안 만든 것 0장**(`SPEC_화면_배선` §4) |
>
> 🔒 남은 것은 화면도 아니고 대부분의 배선도 아니다 — **워커 entrypoint 하나**(§11 item 11,
> Cloud Run Job)와 **범위 판단 1건**(`C8a` 체험 데이터). 둘 다 아무것도 막고 있지 않다.
>
> ⚠️ 이 줄은 2026-08-18 에 한 번 틀렸었다 — *"업로드 표면은 범위 판단"* 이라고 적었는데,
> 계획서를 열어 보니 **이미 상세히 명세돼 있었다**(§3 step1 · §4). 결정이 아니라 구현이
> 남아 있던 것이다. 차단 사유를 적기 전에 계획서를 연다.

---

## 0.5 결정 기록 (2026-08-17 · 태환)

본 진단이 올린 질문에 대한 확정 답이다. **이 절이 아래 §1~§12 의 권고보다 우선한다.**

| # | 질문 | 결정 | 근거·대가 |
|---|---|---|---|
| D-A | 점주에게 매장 권한을 어떻게 주나 | **Owner = 테넌트 전 매장**(§1 B안). 매장 지정 행은 **매니저·직원용** | 태환 계층 모델 *"Account Owner가 매니저를 지정한다"* 이 그대로 답이다. Owner를 매장마다 적으면 **"매장은 등록됐는데 권한을 빠뜨림"** 이라는 새 결함면이 생긴다 |
| D-B | Group(브랜드) 층을 지금 만드나 | **보류** — Owner→매장→직원 **3단**으로 간다 | 자영업 1~3매장에 그룹은 과잉이고, 지금 넣으면 권한 검사 17곳 전부가 한 단계를 더 봐야 한다. ⚠️ **되돌릴 수 없는 선택이 아니다** — 설계·역할·컬럼이 이미 있다(아래) |
| D-C | 사고접수(`F09`)를 지금 켜나 | **켠다.** 문서 쪽을 고쳐 §2 모순을 없앤다 | 위험한 부분(런북 자동실행)은 이미 DB 권한으로 잠겨 있어 "신고→사람이 종결"까지만 돈다. 직원에게 빨리 필요한 기능 |
| D-D | 초대에 거절을 넣나 | **수락만.** 거절 버튼 미노출 | `41 §7`·`71 R3` 이 이미 권고한 완화 경로. `[R3]` 정책은 계속 열어 둔다 |
| D-E | 직원에게 초안 근무표를 보여주나 | **아니다 — 대신 "근무표 구성 중입니다" 를 보여준다.** 확정되면 **직원에게** 알림 | 🔑 제시된 A/B(확정만 vs 초안까지)보다 나은 **제3안**이다. 초안 내용(타인 `staff_id`·후보 순위)을 감추면서 *"언제 나와요?"* 를 푼다 |
| D-F | 가게 양도(`C7b`)가 필요한가 | **보류** — 지우지도, 짓지도 않는다 | `[R6]` 소멸은 확정이므로 **그 사유로는 더 이상 대기가 아니다.** 별개 시나리오(사업 양수도) 판단만 남긴다 |

### 2차 결정 (구현 중 드러난 것 · 같은 날)

| # | 질문 | 결정 | 근거·대가 |
|---|---|---|---|
| D-G | 직원 등록 때 **나이·입사일**을 받나 | **받는다** — 초대 수락 화면에서 **개인정보 동의서와 함께** | 🔒 안 받으면 "모름"이 아니라 **"성인으로 확정"** 이다(`is_minor: bool = False`). 근로기준법 제69·70조 연소자 근로시간 보호를 시스템이 강제할 줄 아는데 **판단 근거가 없어 조용히 꺼진다.** 도메인 주석은 이미 *"미상이면 추정 금지"* 라 적어 두었으나 기본값이 그 지시와 어긋나 있었다. 입사일은 연차·퇴직금 산정용이며 없으면 fail-closed(조용히 틀리지는 않는다) |
| D-H | 누가 직원을 **초대**하나 | **점주 + 매장 매니저**(매니저는 자기 매장만) | 매장이 여러 개면 점주 혼자 감당하지 못한다. 매니저에게 사람 추가 권한이 가지만 **매장 경계 안**이다 |
| D-I | 점주가 **테넌트 전역 자동화**를 만들 수 있나 | **Account Owner 가능 · `store_manager` 불가** | D-A(열람 범위)와 **별개 권한**이라 따로 물었다. 매장단위 매니저가 전역 자동화를 켜면 자기 매장 밖까지 영향이 간다 |

🔒 **D-I 를 `is_tenant_wide` 로 묶지 않았다.** 지금 두 집합이 우연히 같지만(둘 다
`owner`+`hq_admin`) 하나로 묶으면 **열람 범위를 넓힐 때 생성 권한이 조용히 따라 넓어진다.**
별도 상수 `_TENANT_AUTOMATION_ROLES` 로 두고 그 이유를 코드에 적었다.

**에이전트가 정하고 진행한 것**(뒤집으려면 말하면 된다): 초대 토큰 7일 만료·재발급 가능 ·
본인 동의는 초대 수락 화면에서 함께 캡처 · 거절 버튼 미노출(D-D).

### D-B 를 "보류" 로 적는 이유 — 삭제가 아니다

Group 층은 **설계에 이미 있고 실물만 없다.** 나중에 넣을 때 되돌릴 일이 없도록 지금 상태를
기록해 둔다:

| 있는 것 | 없는 것 |
|---|---|
| `tenant_memberships.brand_id text NULL`(`0015:66`) · `UNIQUE(tenant_id,user_id,brand_id,store_id)`(`:72`) | `brands` 테이블 **0건** |
| 역할 5종 `owner`·`hq_admin`·`store_manager`·`staff`·`auditor`(`0015:68`) — 태환 계층과 **정확히 일치** | `stores` 에 소속 컬럼 **없음**(`id`·`tenant_id`·`name`·`biz_type`·`region` 뿐) |
| `BrandMembership`+`BrandScope` 도메인(`phase2_operations.py:295`), `move_store`·`merge_brand`(`phase2_foundations.py:105,117`) | `BrandMembership` 을 만드는 production 코드 **0건**(test 2건) |
| | 실 인가 코드(`authz.py`)가 `brand_id` 를 **아예 안 본다** |

즉 `brand_id` 는 FK 도 없는 맨 문자열 열이고, 그룹 층은 **Phase 2(PLAN_08) 설계로 그려만 둔
상태**다. 3단으로 가는 결정은 그 설계를 버리는 것이 아니라 **켜지 않는 것**이다.

---

## 1. 🔴 매장 범위 멤버십을 만드는 production 코드가 없다

### 무엇이

`tenant_memberships` 에 **`store_id` 가 채워진** 행을 만드는 코드가 `src/` 에 0건이다.
유일한 writer 는 `store_id` 를 `NULL` 로 넣는다.

```
src/infrastructure/api/onboarding.py:867
  INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status)
  SELECT %s, %s, %s, NULL, %s, 'active' WHERE NOT EXISTS (...)
                    ^^^^
```

`src/` 전체에서 `INSERT INTO tenant_memberships` 는 **이 한 줄뿐이다.**

### 왜 그것이 막는가

인가 프리미티브가 `NULL` 행과 매장 행을 **명시적으로 구별한다**:

```
src/infrastructure/api/authz.py:44-50   active_membership_store_ids()
  → "store_id가 NULL(테넌트 전역 멤버십)인 행은 목록에서 제외되지만
     멤버십 존재로는 인정된다"
  → return tuple(... if row["store_id"] is not None)

src/infrastructure/api/authz.py:77-79   require_store_in_scope()
  → if identity.role not in tenant_wide_roles and store_id not in member_store_ids:
        raise PermissionDenied
```

`TENANT_WIDE_ROLES_DEFAULT = frozenset({"hq_admin"})` (`authz.py:20`) 이고 **`owner` 는 여기
없다.** 호출처 6곳 중 `owner` 를 tenant-wide 로 넘기는 곳은 `operation_sessions.py:414`
**한 곳뿐**이다.

두 번째 게이트는 더 좁다 — `_require_active_store_member` 는 `store_id=%s` 를 **직접** 건다:

```
src/infrastructure/api/operations.py:530-534
  SELECT 1 FROM tenant_memberships
   WHERE tenant_id=%s AND store_id=%s AND user_id=%s AND status='active' FOR SHARE
```
호출처 **11곳**(`operations.py` 552·576·647·740·793·995·1334·1372·1515·1602).

### 결과

| 역할 | 받는 행 | 테넌트 범위 게이트 | 매장 범위 게이트 |
|---|---|---|---|
| `owner` (신규 가입) | `store_id=NULL` 1행 | ✅ 통과 | 🔴 **거부** (`operation_sessions` 제외) |
| `staff` | **행 자체가 없다** | 🔴 거부 | 🔴 거부 |

`staff` 행을 만드는 코드는 아예 없다 — 유일한 writer 가 `_PROVISIONED_ROLE = "owner"` 로
하드코딩돼 있다(`onboarding.py:815`). `role='staff'` 가 나오는 다른 5곳은 전부 SELECT/JOIN 이다.
`scripts/seed/seed_local_dev.py:59` 조차 `'owner'` 하드코딩이라 dev 시드로도 직원을 못 만든다.

### 어떻게 안 보였나

**`test/` 가 141곳에서 이 행을 손으로 심는다** — 그리고 대부분 `store_id` 를 실어서 심는다.

```
test/integration/test_margin_api_pg.py:50-53
  INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status)
  VALUES (%s,%s,%s,%s,%s,'active')
                    ^^ store_id 를 넘긴다
test/integration/test_margin_case_projection_pg.py:31-34   ('owner', DB_STORE_A)
test/integration/test_schedule_api_pg.py:54-68             ('staff', ...) — pg_admin(superuser) 연결
```

즉 소비자 테스트는 **production 이 만들지 않는 모양의 행**을 전제로 초록이다. 생산자 쪽엔
그 행을 만드는 코드가 없고 소비자 쪽엔 항상 있으니, 양쪽 다 자기 자리에서는 옳고
**이음매만 무검증**이다.

### 🔴 이것은 2026-08-17 오전 수정의 정정이다

오전에 `tenant_memberships` writer 0건을 고치고 **"제품이 열린다"** 고 보고했다. 그때 세운
RED 는 `provision()` 직후 `GET /v1/control/consents` 가 403→200 이 되는지였다 — 그 엔드포인트는
`_active_memberships`(테넌트 범위, `control_plane.py:137-147`)만 탄다. **매장 범위 엔드포인트는
그 RED 에 없었다.** 그래서 열린 것은 제품이 아니라 제품의 테넌트 범위 절반이다.

정확히 이 레포가 여러 번 이름 붙인 양식이다 — 앞 절이 참이라 검증자도 넘어간다.

### 🔴 1.1 규칙이 여덟 벌 복사돼 있다 (2026-08-17 구현 중 추가 발견)

`authz.py` 는 스스로 *"같은 의미의 멤버십 조회·스코프 판정 SQL이 api 모듈 12곳에 복붙되며
이미 변형이 발생했다"* 고 적으며 만들어진 **단일 정본**이다. 그런데 정본이 된 것은
`active_membership_store_ids`(조회)뿐이고, **"어떤 역할이 tenant-wide 인가" 라는 판정은
여전히 각 모듈이 로컬로 들고 있다:**

| 파일:줄 | 형태 | 성격 |
|---|---|---|
| `dashboard.py:47` | `tenant_wide = identity.role == "hq_admin"` | 매장 범위 — **점주 누락** |
| `grants.py:616` | `identity.role != "hq_admin"` | 매장 범위 — **점주 누락** |
| `growth.py:553` | `tenant_wide = identity.role == "hq_admin"` | 매장 범위 — **점주 누락** |
| `internal_operations.py:371` | `tenant_wide = identity.role == "hq_admin"` | 매장 범위 — **점주 누락** (`G3` 문의가 여기다) |
| `product_approvals.py:86` | `if identity.role == "hq_admin"` | 매장 범위 — **점주 누락** |
| `automation.py:325`·`:490` | `if identity.role == "hq_admin"` | 매장 범위 — **점주 누락** |
| `control_plane.py:335` | `if identity.role == "hq_admin"` | 🔴 **매장 목록** — 신규 점주에게 **빈 목록**(오류 아님) |
| `manager.py:758` | 존재 확인만(반환값 미사용) | 무해 — 고칠 것 없음 |
| `automation.py:303-306` | *"tenant-wide automations require hq_admin"* | ✅ **진짜 권한 규칙** — 매장 범위 판정이 아니다. **넓히지 않는다** |

**그래서 `TENANT_WIDE_ROLES_DEFAULT` 에 `owner` 를 넣는 것만으로는 부족했다** —
그 상수를 실제로 읽는 것은 `require_store_in_scope` 하나뿐이고, 위 여덟 곳은 그 상수를
쳐다보지도 않는다. 이것이 **"한 곳을 고쳤는데 절반만 열린다" 의 두 번째 층**이다.

⚠️ `control_plane.py:335` 는 특히 조용하다 — 403 이 아니라 **빈 목록**을 준다. 오늘 아침
동의 목록에서 고친 것과 같은 모양이다(*빈 목록은 오류가 아니라 무신호*).

**보강**: `authz.py` 에 `is_tenant_wide()` 를 두고 여덟 곳이 그것을 부르게 한다. 상수 하나가
아니라 **판정 하나**가 정본이어야 한다. `automation.py:303` 은 성격이 다르므로 건드리지
않는다 — 그 구분을 코드에 남긴다.

### 보강

- **RED 는 매장 범위 소비자에서 세운다**: `provision()` → 매장 등록 → `GET /v1/finance/margin`
  이 200 인가. 행이 생겼다는 단언으로는 이 이음매를 증명하지 못한다.
  ✅ **2026-08-17 실행으로 확정** — 진단 시점에는 정적 추론이었으나 RED 를 세워 실제
  `403 forbidden` 을 재현했고, 수정 후 200 을 확인했다(§12 의 유보 해소).
- **결정이 하나 필요하다**(사람): 점주에게 ① 매장 등록 시 매장 범위 행을 **추가로** 만들 것인가,
  아니면 ② `owner` 를 `tenant_wide_roles` 에 넣을 것인가. ②는 한 줄이지만 **다점포에서
  점주가 모든 매장을 무조건 본다**는 뜻이고, ①은 매장 등록·삭제와 멤버십 수명을 묶는다.
  `operation_sessions.py:414` 가 이미 ②를 **국소적으로** 택한 상태라 지금은 규칙이 두 개다.
- **센서 확장**: `test/harness/test_authorization_tables_have_writers.py` 는 "테이블에 writer 가
  있는가"만 센다. `store_id` 가 채워진 행의 writer 가 있는가는 못 본다 — 컬럼 단위로 좁힌다.

---

## 2. 🔴 사람 검토 전인 기능이 배포 예시에서 켜져 있고, 테스트가 그 자세를 고정한다

`PLAN_00_index.md:54` 는 `PLAN_43`(사고 라이프사이클)의 `gate_status` 를 **Blocking**,
`blocking_gate` 를 *"reviewed runbook + forbidden-action safety review (사람 검토 — 코드로
해제 불가)"* 로 적는다.

그런데:

```
deploy/gcp/production.env.example:25
  PLAN40_ENABLED_FEATURE_FLAGS='...,F08_CUSTOMER_CASES,F09_INCIDENTS,F10_...'
                                                        ^^^^^^^^^^^^^
파일 1행: "Copy to deploy/gcp/production.env and fill only reviewed non-secret values"
```

그리고 그 자세를 **테스트가 "reviewed" 라는 이름으로 고정한다**:

```
test/unit/deploy/test_plan40_flag_deploy_wiring.py:91-97
  def test_the_reviewed_production_posture_round_trips() -> None:
      """`.env.example` 이 문서화한 자세(제품 전부 on · 커넥터 전부 off)가 재현되는가."""
      block = render_plan40_runtime_env(products=",".join(sorted(PLAN40_FEATURE_FLAGS)), ...)
```

`PLAN40_FEATURE_FLAGS` **전체**를 reviewed 로 취급하므로, 사람 검토 대기 중인 플래그가
목록에 들어가도 이 테스트는 초록이다. **모순을 잡을 센서가 없다.**

**완화 요인은 있다** — runbook *실행*(ACTIVE)은 `REVOKE INSERT ON incident_runbook_versions
FROM app`(`migrations/0058_f09_incident_lifecycle.sql:308`)으로 별도로 막혀 있다. 즉 켜지더라도
"신고 → 사람이 직접 종결"까지만 돌고 자동화는 못 돈다. 그러나 `gate_status=Blocking` 이
약속하는 것("사람 검토 전 기능을 열지 않는다")과 실제 설정("열되 하위 경로 하나만 막는다")은
**다른 약속**이고, 그 차이가 어느 문서에도 화해돼 있지 않다.

**보강**: 셋 중 하나를 택해 명시한다 — (a) 레지스트리의 `Blocking` 플래그와 배포 예시를
대조하는 센서, (b) 예시에서 `F09_INCIDENTS` 제외 + 주석, (c) *"신고~종결 루프는 runbook 없이
안전하므로 지금 켠다"* 가 실제 의도라면 그 판단을 `blocking_gate` 문구에 적어 모순을 없앤다.

> ✅ **2026-08-18 해소 — (c) + 센서.** 태환이 D-C 로 (c) 를 택했고 `PLAN_00:54` 는 이미
> 그렇게 고쳐져 있었다. 남아 있던 것은 *"모순을 잡을 센서가 없다"* 쪽이다.
>
> 🔴 **다만 (a) 는 그대로 만들면 안 된다 — 전제가 틀렸다.** `gate_status=Blocking` 행은 15개인데
> 대부분(`PLAN_06`·`25`·`27`·`28`·`29`·`34`·`39`…)은 *"기능이 미검토"* 가 아니라
> **"아직 release 를 주장할 수 없다"** 는 rollout 게이트다. 이 필드를 "플래그를 끄라" 로 읽는
> 센서는 결함이 아닌 이유로 빨개진다. F09 가 특별했던 것은 `blocking_gate` **문구**가
> 기능검토 게이트였기 때문이지 `Blocking` 자체가 아니다.
>
> 그래서 대신 **진짜 원인**을 고쳤다. `test_the_reviewed_production_posture_round_trips` 가
> 자세를 *검사*하지 않고 **정의**하고 있었다 — `PLAN40_FEATURE_FLAGS` 전체를 재구성해 놓고
> 그것을 "reviewed" 라 불렀으므로, 배포 예시가 무엇을 켜든 초록이었다. 이제 **예시 파일을
> 읽는다.** 덧붙여 둘을 더 고정했다:
>
> | 센서 | 무엇을 막나 |
> |---|---|
> | `test_no_outbound_connector_is_open_in_the_reviewed_posture` | 커넥터가 열리면 실제 고객·직원에게 나간다. `CONNECTOR_KAKAO_EMPLOYEE_NOTIFY` 는 §5 정책이 지키는 바로 그 경로다 |
> | `test_f09_rides_in_the_posture_only_because_runbook_execution_is_db_locked` | **D-C 의 전제를 코드에 묶는다** — 런북 자동실행 잠금(`REVOKE INSERT`)이 풀리면 근거가 사라지는데 플래그는 켜진 채 남는다. 그 조합을 막는다 |
>
> 셋 다 뮤테이션으로 확인했다(커넥터 개방 · 플래그명 오타 · `REVOKE` 완화).
>
> 🔴 **그러다 §2 보다 넓은 것을 찾았다 — 배포 자세가 지배하는 범위가 API 의 절반이다.**
> 게이트 미들웨어는 `required_plan40_flag(...)` 가 `None` 이면 **그냥 통과시킨다**
> (`main.py:359-370`). 옳은 설계다(`/healthz`·`/v1/invitations` 를 제품 플래그 뒤에 두면
> 초대 수락도 로그인도 막힌다). 문제는 **그 관대함에 짝이 없었다**는 것이다 — 새 라우트를
> 만들며 매핑을 빠뜨리면 *"게이트를 통과"* 가 아니라 **"게이트가 없는"** 상태가 되고,
> 실패가 아니라 침묵이라 리뷰에서 안 보인다.
>
> 실측: **198 operation 중 103 만** 플래그를 요구한다. 나머지 95 는 대부분 정당한 기반
> 표면이지만 그 사실이 어디에도 없어 **96번째가 실수인지 의도인지 구별할 수 없었다.**
> `test_plan40_route_gate_coverage.py` 가 기반 표면을 **접두사 + 이유**로 선언하게 하고,
> 선언되지 않은 새 최상위 표면이 생기면 빨개진다(뮤테이션 확인 — 매핑 1건 제거 시 2건 RED).
>
> ✅ **그 과정에서 열린 질문 1건 — 같은 날 닫았다.** `/v1/automation-inbox` 만
> `AUTOMATION_GRAPH_RUNS` 매핑이 없었다. 처음엔 *"붙이면 그 플래그가 꺼진 환경에서 살아
> 있던 검토함이 503 이 되니 기능 결정"* 이라며 열어 뒀는데, **확인해 보니 그 위험이 없었다**
> — 이 라우트의 소비자가 `web/`·`e2e/` 어디에도 0건이다(생성된 라우트 목록 1건뿐).
>
> 원인도 판단이 아니라 **문자열 접두사**였다: `"/v1/automations"` 로는 `automation-inbox` 가
> 안 걸린다. 그 한 글자 차이로 플래그가 기능을 **절반만** 끄고 있었다 — 자동화를 꺼도 그것이
> 만든 검토함은 열려 있었다. 매핑을 더하고, 되돌릴 조건(*"끈 뒤에도 검토함은 비울 수 있어야
> 한다"* 가 제품 의도라면)을 테스트에 적어 뒀다. 뮤테이션 양방향 확인(되돌림 2건 RED ·
> 접두사 과확장 1건 RED).
>
> 🔴 **이 세션에서 확인 없이 세운 차단이 세 번째다**(브랜치 보호 · §9 재라벨 · 이것).
> 셋 다 한 번의 조회로 무너졌다. 남긴 교훈: *"위험하다"* 와 *"위험을 확인하지 못했다"* 는
> 다른 문장이고, 뒤엣것만이 다음 사람에게 할 일을 준다.

---

## 3. 🟠 `redacted:` 는 고객문의 쪽에서 형식조차 강제되지 않는다

`PLAN_50` §0 은 *"customer_cases 인입도 같은 모양이다"* 라고 적었다. **같은 모양이 아니라
한 단계 더 느슨하다.**

```
src/infrastructure/api/customer_cases.py:102
  redacted_body_ref: str = Field(alias="redactedBodyRef", min_length=1, max_length=500)
                                                          ^^ 패턴 없음

같은 파일 :103-106  raw_quarantine_ref → pattern=r"^quarantine:[A-Za-z0-9._:/-]{1,480}$"
src/infrastructure/api/incidents.py:99-101
  redacted_summary_ref → pattern=r"^redacted:[A-Za-z0-9._:/-]{1,480}$"
```

같은 파일의 **다른 필드**는 패턴을 강제하는데 이 필드만 없다. 도메인
(`customer_case.py:114-121` `_required()` = 비어있지 않음)·DB(`migrations/0055:58`
`btrim(...) <> ''`)도 마찬가지다. **임의의 원문이 그대로 실려도 막히지 않는다.**

그리고 `PLAN_50` 의 Phase 1~3 어디에도 `customer_cases` 항목이 없다(문서 120~206행에
`customer_case` 언급 0회). 계획서가 스스로 지목한 계통 결함의 절반이 **계획 범위 밖에**
있다.

**보강**: `PLAN_50` 에 Phase 4 를 추가하거나 Phase 1 을 확장해 F08 을 범위에 넣는다.
RED 는 *"`redacted:` 접두사 없는 `redactedBodyRef` 는 거부된다"* (지금은 통과하므로 이것이
RED 가 된다). GREEN 은 `customer_cases.py:102` 패턴 + 도메인 검사이며,
`incident.py:250-251` 의 선례를 그대로 재사용할 수 있다.

---

## 4. 🟠 사람이 채우도록 강제된 컬럼을 아무도 읽지 않는다

```
migrations/0058_f09_incident_lifecycle.sql:16
  forbidden_actions text[] NOT NULL CHECK (cardinality(forbidden_actions) > 0)
```

사람 리뷰어가 런북 등록 시 **반드시** 채워야 한다. 그런데

- 도메인 값 객체 `ReviewedRunbookBinding`(`incident.py:122-137`)에 이 필드가 **없다**
- 저장소 조회 SQL 이 이 컬럼을 **SELECT 하지 않는다**(`incident_repository.py:282-283`·`334-335`)

즉 성실하게 채워도 런타임 동작이 바뀌지 않는다. 실제 "금지 행동" 강제는
`test/security/test_incident_forbidden_actions.py:38-53` 이 `incidents.py` **소스 텍스트**에
특정 import 가 없음을 확인하는 방식뿐이고, 이는 유효하지만 컬럼 내용과 무관하며 파일 하나로
범위가 좁다.

**보강**: (a) 실제로 읽어 강제하거나, (b) **감사 기록 전용**임을 스키마 주석과 `PLAN_43` 에
명시해 "registry" 라는 기능적 기대를 걷어낸다. 지금은 이름과 실체가 어긋나 있다.

> 🔴 **2026-08-18 정정 — 위 소제목 "아무도 읽지 않는다" 는 과장이었다.**
> 조회 API 는 읽어서 돌려준다(`incidents.py` `ReviewedRunbookDTO.forbiddenActions` ←
> `SELECT *`). 정확한 사실은 **읽는 사람은 있는데 읽는 코드가 없다**이다 — 집행 경로
> (`incident_repository`)의 런북 조회만 `review_signature_ref`·`step_codes` 로 좁고,
> 도메인 `ReviewedRunbookBinding` 에도 필드가 없다.
>
> ⚠️ 이 구별이 중요한 이유: `grep forbidden_actions` 는 `src/` 에서 **25건**을 돌려주고
> 대부분은 **동명이인**(위임 정책 `delegation_policy.py` — 이쪽은 완전히 배선·집행된다)이다.
> 이름만 보면 "잘 배선돼 있다" 로 읽힌다.
>
> ✅ **결정됨 (b) — 감사 기록 전용**(사용자, 2026-08-18). 자동 실행이 DB 권한으로 잠겨
> 있어 (a)집행의 실익이 지금은 없고, **자동 실행을 여는 날** 승격하는 것이 순서다.
> 결정은 **DB 컬럼 주석**(`0082_forbidden_actions_is_an_audit_record.sql`)에 적었다 —
> 이 사실이 이 문서에 있었는데도 계속 registry 로 읽혔기 때문이다. 그리고 현 상태를
> `test_forbidden_actions_reaches_display_but_never_enforcement` 로 고정했다 — 집행 질의가
> 이 컬럼을 읽기 시작하면 빨개지며 계획서 문구를 함께 고치라고 말하고, **반대로** 조회
> API 가 이 값을 안 돌려주게 되면(=사람이 채운 값을 확인할 방법이 사라지면) 그것도 잡는다.

---

## 5. 🟠 사람 게이트 뒤에 있어야 할 코드 게이트가 비어 있다 (카카오)

`PLAN_37` 이 정한 파일럿 제한 — *"근무·출퇴근·업무지시 알림만 카카오 개방"* — 을 **코드로
표현한 곳이 0건이다.** 알림 종류 → 채널 매핑 정책 클래스가 `src/` 에 없다.

```
src/application/use_cases/notify_attendance.py:34   channel: str = "app"   (기본값)
src/application/use_cases/confirm_schedule.py:90    "app"                  (하드코딩)
src/infrastructure/drivers/notify.py:166-169        KakaoNotifyDriver.send → NotImplementedError
```

지금은 문제가 되지 않는다 — 채널 자체가 fail-closed 라 아무것도 못 나간다. **문제는
`send()` 를 구현하는 순간이다.** 심사·크레덴셜만 갖춰지면 어떤 알림 타입이든 카카오로 나갈
수 있는 상태로 설계돼 있고, 그것을 막을 코드가 없다.

**보강**: 심사 결과와 무관하게 **지금** 정책 계층을 RED→GREEN 으로 만든다. 그러면 심사 통과
시 `send()` 만 붙이면 된다. 사람 대기 항목 뒤에 코드 대기 항목이 숨어 있는 형태다.

> ✅ **2026-08-18 해소.** `src/domain/services/notification_channel_policy.py` 신설(순수 도메인).
> `KakaoNotifyDriver.send` 가 `NotImplementedError` **앞에서** `require_channel_allowed` 를
> 부른다 — 순서가 요점이라 뮤테이션으로 확인했다(게이트를 본문 뒤로 옮기면 3건이 빨개진다).
>
> 🔴 **감사가 못 본 것 하나** — 이 규칙을 실제 주제 어휘에 대보니 `incident_opened`(사고)가
> 파일럿 밖인데 `0081` 의 `channel CHECK` 는 주제와 무관하게 `kakao` 행을 허용하고,
> `E5e` 설정 화면도 사고 알림에 카카오 토글을 보여 준다. 즉 저장·화면은 *"사고 알림을
> 카카오로"* 를 **표현할 수 있었다.** 지금은 발신 게이트가 막는다(화면 쪽 반영은 UI 판단이라
> 열어 둔다).
>
> 🔒 **주제 어휘를 새로 만들지 않았다.** `NOTIFICATION_TOPICS` 정본을 도메인으로 옮기고
> `notification_preferences.py` 는 **같은 객체를 재수출**한다(복사본이면 한쪽만 늘어난 것을
> 아무도 못 본다). 도메인 ↔ DB `CHECK` ↔ API 재수출 3곳을 parity 테스트가 한 벌로 묶는다.
>
> ⚠️ **배선은 여전히 0건이다** — `KakaoNotifyDriver` 를 조립하는 production 코드가 없다.
> 그 상태를 `test_the_kakao_driver_still_has_no_production_wiring` 이 AST 로 등재해,
> 배선되는 순간 빨개지며 *발신 지점이 `message["topic"]` 을 싣는지* 확인을 요구한다 —
> 안 실으면 fail-closed 라 카카오 발신이 **전량 거부**된다.

### 같은 모양 — 알림 수신 설정(`E5e`)은 이중 공백이다

`InAppNotifyDriver.opt_out`(`notify.py:106`)이라는 메커니즘은 **있는데**, 그것을 채우는 코드가
없다 — `composition.py` 전체에서 `opt_out` 이 **0건**이라 항상 기본 빈 집합이다. 저장소
(`notification_preferences` 류)도 전역 0건이다.

즉 `E5e` 화면을 만들어도 ① 저장할 테이블이 없고 ② 저장돼도 발신 경로가 읽지 않는다.
계획서의 "알림 채널·수신 설정 저장소" 한 줄은 실제로는 **스키마 + 포트 + 저장소 + 발신 배선
+ 화면** 다섯 겹이다.

---

## 6. 📄 문서가 코드보다 낡거나 자기 자신과 모순인 곳

여기 모은 것은 **코드 결함이 아니라 판단을 흐리는 문서 결함**이다. 그대로 두면 이미 있는
것을 다시 만들거나, 없는 것을 있다고 믿고 계획을 세운다.

| # | 무엇 | 근거 | 실제 |
|---|---|---|---|
| 6.1 | `SPEC` 이 `G3` 문의 백엔드를 **"없음"** 으로 적음 | `SPEC_화면_배선.md:203,229,248` | **실재한다.** `POST/GET /v1/inquiries`(`internal_operations.py:2102,2115`), 테이블 `0015_phase2_platform.sql:291`, 통합테스트 GREEN(`test_internal_operations_api_pg.py:217-248`). 커밋 `b08fc71`(2026-07-13) — SPEC(`365e5ea`, 08-17)보다 **한 달 앞선다**. `PLAN_00:84` 는 이미 "문의하기 ✅" 로 정확 |
| 6.2 | `PLAN_00` 이 같은 파일에서 EXE-01 사진을 두 가지로 보고 | `PLAN_00_index.md:84`("도메인은 항목별·다중 지원") vs `:31`("잔여=redesign") | **:31 이 맞다.** `manual.py:14-19` `ChecklistItem(id, description, required)` — 사진 필드 0개. `requires_photo` 는 `src/`·`test/` 통틀어 **0건** |
| 6.3 | `SPEC` 이 `C7b` 를 `[R6]` 정책 대기로 적음 | `SPEC:115,230` | **같은 문서 `:605` 가 이미 "[R6] 소멸"이라 적는다.** `01:29`·`71:90`·`PLAN_48 §3.4` 도 2026-08-16 소멸 확정. 문서가 자기 자신과 모순 |
| 6.4 | `PLAN_00` 의 `PLAN_47` 행이 `PLAN_47` 본문보다 낡음 | `PLAN_00:59`(R5·D8-e·P1·P5·B2·B3) vs `PLAN_47:10`(같은 날 R5·D8-e·B2 **해소**로 자체 정정) | 레지스트리가 1단계 진입점인데(`AGENTS.md` 결정론적 4단계) 이미 끝난 3건을 다시 집게 한다 |
| 6.5 | `PLAN_48` 헤더와 내부 표가 어긋남 | `PLAN_48:3`("Phase 4·5 Pending") vs `:11`(Phase 4 = ✅ Complete) | 같은 문서가 두 상태를 동시 주장. Phase 5 는 `PLAN_47` Phase 1 로 **이관**됐고 대부분 완료(잔여=1.7 실어댑터, B1 대기) |
| 6.6 | `PLAN_40E` 가 레포에 없다 | `PLAN_42:16`·`PLAN_43:17` 이 "상세 계약은 PLAN_40E 를 따른다" | `docs/plans/PLAN_40E*` **0건**. 두 계획서가 18~22줄 포인터라 실질 행위 계약이 기록된 곳이 없다 — 사람 검토자가 무엇을 검토할지 볼 정본이 없다 |

### 6.7 `[D10]` 잔재는 실제로 깨끗하다 (반증 시도 결과)

의심하고 뒤졌으나 **재발 흔적이 없다.** `src/` 에서 `LegalHolder`·`BusinessVerification`·
`CanonicalStore`·`canonical_key` → 실 코드 0건(마이그레이션 주석 2건은 *왜 안 만들었는지*를
적은 방어 주석). `web/` 매치 7건은 전부 **금지어 회귀 센서**이거나 *왜 없앴는지* 설명 주석.
`mobile/` 0건. 재발 방지 센서가 3중으로 있고(`test_no_blocking_uniqueness.py`,
`consent-terms.test.ts`, `grace-copy.test.ts`) 마지막 것은 **양성 대조**까지 갖췄다.

---

## 7. "사람 대기" 라벨의 정확도

사람이 결정하려면 **선택지와 대가가 제시돼 있어야** 한다. 그것이 없으면 사람 대기가 아니라
우리 숙제다. 그 기준으로 다시 분류했다.

| 항목 | 라벨 | 판정 |
|---|---|---|
| `B1` 과금·PG 선정 | 🔴 사람 | ✅ **진짜 사람 결정.** 벤더 계약·가격은 조사로 못 만든다 |
| `B3` LAB-01 노무 서명 | 🔴 사람 | ✅ **진짜 외부 의존.** 우리 숙제는 끝났다 — §8 |
| `C6a`[R9] 지도 수동 검토 | 🟣 정책 | ✅ **정확.** 진짜 미결이고 안전한 기본값(도달 불가)이 이미 코드에 있어 **지금 아무것도 막지 않는다.** P7 PoC 실사용 데이터 뒤 결정 |
| `C7b`[R6] | 🟣 정책 | ❌ **오분류.** R6 은 이미 소멸 확정(6.3). 남은 것은 정책 판단이 아니라 문서 정정 |
| `R5`·`D8-e`·`B2` | 🔴 사람 | ❌ **이미 해소.** 레지스트리 드리프트일 뿐(6.4). 특히 `B2`(웹 배포 경로)는 **소멸이 아니라 격상** — 웹이 유일 표면이 되며 더 핵심이 됐다 |
| `P1`·`P5` | 🔴 사람 | 🟡 **형식상 맞고 실질은 이미 구현.** 권고 기본값이 `feature_gate.py:71` 에 코드화돼 가동 중. 남은 것은 확정 도장 |
| `F1a` 동기화 상태 | ⚠️ 존폐 | 🟡 **근거는 이미 있다.** 오프라인 큐를 포기했고(`PLAN_49 §0.2`), 그 역할은 `G2` 가 3분류로 이미 한다. 5분 확인이면 닫힌다 |

**즉 "사람 대기 6건" 중 진짜는 2건(B1·B3)이고, 1건(C6a[R9])은 정확하지만 아무것도 막지
않으며, 나머지는 문서 동기화다.**

---

## 8. LAB-01 사인오프 — fail-closed 는 3중으로 확인됐다

이것은 코딩 에이전트가 대신할 수 없는 항목이라 **진단만** 했다.

- `lab01_rules.py:231` `lab01_approval_results()` — 승인 로딩 중 **어떤 예외**든
  `{requirement: False}` 로 수렴한다. 파일 없음·서명 불일치·해시 불일치·스키마 오류가 전부
  차단으로 떨어진다.
- `_load_approval()`(`:184`)이 요구: 실제 승인 파일(현재 `.example` 만 존재) · 14개 대상 파일
  실재 · 스키마 일치 · **`review_target_sha256` 가 그 14개의 실제 해시와 정확히 일치**
  (코드 한 줄만 바뀌어도 깨진다) · 신뢰 키링의 Ed25519 서명 검증.
- `test/readiness/test_lab01_calc_accuracy_gate.py` — 테스트가 100% 통과해도 승인 근거가
  없으면 `readiness_gate()` 가 `ready: False`.

**전문가에게 줄 산출물은 이미 있다** — `docs/release/lab01/2026-review-package.json`
(2026 요율표 + 공휴일 달력 + 공식 출처 URL 9건 + golden vector 3종)과 검토 절차 4단계를
적은 `README.md`. **우리 몫은 끝났고 남은 것은 서명뿐이다.**

---

## 9. 🔴 release 를 막는 보안 게이트가 배포 위상을 검증하지 않는다

> ✅ **2026-08-18 — 둘 중 하나는 실검증으로 전환했다(라벨을 낮추는 대신).**
>
> `test_secret_runtime_injected_not_in_image` 이 손으로 쓴 dict(`runtime_user="app"`,
> 시크릿 2개)를 검사하고 있었다. 실물은 `USER 65532:65532` 에 시크릿 **13개**다 — 즉
> *"시크릿이 이미지에 굽히지 않았다"* 는 이름의 blocking 게이트가 **실제 이미지에 대해
> 아무것도 보지 않았다.**
>
> 이제 `deploy/api/Dockerfile`(USER·ENV·`uv sync --frozen`)과
> `bootstrap-production.sh`(`RUNTIME_SECRET_KEYS`)를 읽어 계약을 만든다. 계약 함수 셋
> (`secret_not_baked_in_image`·`image_runs_as_non_root`·`uv_lock_is_frozen`)이 실 데이터를
> 받으므로 게이트의 이름과 실체가 일치한다. 뮤테이션 3종으로 확인했다 — 시크릿을 이미지에
> 굽기 · `USER root` · `--frozen` 제거, 셋 다 게이트가 빨개진다.
>
> 🔒 **`blocking` 을 낮추지 않았다.** 감사는 "재라벨" 을 권했지만, 진짜 검증으로 바꾸면
> 낮출 이유가 없어진다 — 라벨을 실체에 맞추는 방법이 둘인데 **올리는 쪽**이 가능했다.
>
> ⏸️ **남은 것은 `service_role_path_isolated` 하나다.** 라우트→크레덴셜 매핑이 코드에서
> 기계적으로 유도되지 않아 실 데이터를 만들 수 없다(그 경로의 실검증은
> `test/security/test_tick_auth.py` 가 실 route introspection 으로 한다). 이건 그대로 둔다.

`test/readiness/readiness_manifest.json:423-429` 는 `test_service_role_path_isolated` 를
**`blocking: true`**(release 게이트)로 등재하고 `w12_requirement: "service_role_path_isolated"`
라고 적는다. 그런데 그 테스트는 **손으로 쓴 dict 하나**를 검사한다:

```python
test/security/test_deploy_surface.py:30-37
  assert service_role_path_isolated({
      "/api/stores": "anon_jwt", "/api/runs": "tenant_jwt",
      "/internal/outbox-relay": "service_role",
  })
  assert not service_role_path_isolated({"/api/stores": "service_role"})
```

`service_role_path_isolated`(`src/infrastructure/deploy/contracts.py:179`)는 범용 순수함수이고,
**실제 배포 토폴로지로 이 함수를 호출하는 곳이 0건이다**(호출부는 이 테스트뿐).

⚖️ **공정하게**: 테스트 자신은 정직하다 — 주석이 *"순수 계약 함수"* 라고 적고, 실 `/tick`
검증은 `test_tick_auth.py` 가 맡는다고 명시하며, 과거의 가짜 `/system/tick` 항목을
*"false-GREEN 이라 제거했다"* 고 기록한다. **과대주장은 테스트가 아니라 manifest 쪽이다.**

실제 배포는 이 불변식을 지키지 않는 것으로 **보인다** — `bootstrap-production.sh:475-479`
가 `SUPABASE_SERVICE_ROLE_KEY` 를 포함한 시크릿 13종 전부를 `api` 서비스 계정에 부여하고,
그 `api` 는 사용자 트리거 경로도 같은 프로세스에서 처리한다. 다만 **실제 라우트×자격증명
매핑을 만들어 함수에 넣어보지는 않았다** — 여기서 멈춘다(§12).

**보강**: (a) 실제 IAM 바인딩/시크릿 맵을 입력으로 받는 검증으로 교체하거나, (b) 당장
불가능하면 manifest 에서 이 항목의 `blocking` 의미를 **"로직 유닛테스트일 뿐 배포 검증
아님"** 으로 재라벨링해 과신을 막는다.

> 🔴 **2026-08-18 — 이 절이 찾은 것은 8건 중 1건이었다.**
> AST 로 세어 보니 `deploy/contracts.py` 의 **10개 함수 중 8개**가 production 호출자 0건이다
> (배선된 것은 `healthz`·`readyz` 둘뿐). 그리고 그 위에 선 `blocking: true` release 게이트는
> **하나가 아니라 둘**이다:
>
> | 게이트 | 검사 함수 | production 호출자 |
> |---|---|---|
> | `test_secret_runtime_injected_not_in_image` | `secret_not_baked_in_image` | **0** |
> | `test_service_role_path_isolated` | `service_role_path_isolated` | **0** |
>
> 즉 문제는 함수 하나가 아니라 **배포 계약 층 전체가 손으로 쓴 dict 만 본다**는 것이다.
>
> 🔒 **게이트는 건드리지 않았다** — 두 항목 모두 `owner: "minsuu"` 가 데이터에 박혀 있다.
> 대신 상태를 **센서로 고정**했다(`test/unit/deploy/test_deploy_contract_reach.py`):
> 미배선 목록이 줄면(=실배선되면) 빨개지며 **manifest 문구를 함께 고치라고** 말하고,
> 새 미배선 함수가 생겨도 빨개진다. 계수기가 죽으면 "0건" 이 공허해지므로 배선된 둘을
> 양성 대조로 함께 센다. 실제로 한 함수를 production 에서 부르게 하는 뮤테이션으로
> 두 단언이 발화하는 것을 확인했다.
>
> ⚠️ 문서로 남기는 것으로는 부족하다는 증거가 이것이다 — **이 사실은 이미 이 문서에
> 있었는데도** 8건 중 1건만 알려져 있었다.

### 9.1 운영 런북을 그대로 따르면 배포 첫 스텝에서 죽는다

```
docs/operations/AGENT_RUNTIME_PRODUCTION_ROLLOUT.md:108-113   (붙여넣기 가능한 코드블록)
  ... NVIDIA_API_KEY ... LANGSMITH_API_KEY ...

.github/workflows/backend-deploy.yml:269-271                  (실제 요구값)
  required=(... DEEPSEEK_API_KEY ... LANGFUSE_SECRET_KEY ...)
```

이름이 다르면 `GCP_RUNTIME_SECRET_MAP` 검증이 개수·존재 비교에서 어긋나 **"Validate
immutable production configuration"** 스텝에서 즉시 실패한다. `bootstrap-production.sh:25-39`
(코드)는 **정확하다** — 낡은 것은 `.md` 한 곳뿐이다. 스크립트를 돌리면 문제없지만, 문서의
"예시" 를 손으로 옮기면 실패한다. PLAN_44(NVIDIA→DeepSeek)와 Langfuse 전환이 코드에는
반영됐고 이 런북만 남았다.

> ⚠️ `LANGSMITH_API_KEY` → `LANGFUSE_SECRET_KEY` 부분은 병렬 세션의 관측 작업과 인접한다.
> **이름 정정만** 여기서 다루고 관측 스택 자체는 손대지 않는다.

> ✅ **2026-08-18 종료 — 다만 처방을 한 겹 늘렸다.**
> 런북 이름은 고쳐졌다. 그런데 *"문서를 고친다"* 는 **같은 일이 다시 일어나는 것을 막지
> 않는다** — 문서는 코드가 바뀌어도 조용하고, 이 항목이 발견된 경위가 정확히 그것이다.
> 기존 센서(`test_gcp_production_bootstrap.py:71`)는 ①bootstrap 만 붙잡고 ②workflow
> `required=(…)` 와 ③런북은 **아무도 안 보고 있었다.** 그래서
> `test/unit/deploy/test_runtime_secret_parity.py` 로 **셋의 합의**를 고정했다(13키).
> 런북에서 한 이름만 옛것으로 되돌리는 뮤테이션으로 실제로 빨개지는 것을 확인했다.
> 🔒 파서가 빗나가면 빈 집합끼리 비교해 조용히 통과하므로 앵커·개수 양성 대조를 함께 걸었다.

### 9.2 BFF "무검증 26개" 는 과대추정이었다 — 안전한 방향으로

전수 확인 결과(프로덕션 라우트 57개), catch-all 10개는 **전부** 위치고정 세그먼트 비교나
정확 문자열 허용목록을 쓴다 — M6.4 가 고친 "조각 재조립" 패턴이 재현되지 않는다. 실제로
검증이 얕은 곳은 **4개**(`actions`·`inquiries`·`approvals`·`consents`)이고, 이들도 확인된
SSRF·경로주입은 **0건**이다(`approvals` 는 `encodeURIComponent` 로 감싼다). 남은 것은
형식·길이 검증 부재라는 **방어심도** 문제다.

오차 방향이 안전 쪽이라 사고로 이어지진 않지만, "26개 균등 위험" 을 그대로 다음 지시로
쓰면 **약한 4개에 자원이 늦게 간다.** PLAN_49 서술을 "4개 실질 잔여 + 나머지는 기존 패턴으로
안전" 으로 갱신한다.

> ✅ **2026-08-17 저녁 종료** — 그 4개(`actions`·`inquiries`·`approvals`·`consents`)에
> 형식·길이 검증을 넣었다(`web/lib/bff-input.ts`). ⚠️ **그중 하나는 방어심도가 아니라
> 실결함이었다**: `consents` 가 클라이언트 본문을 **통째로 업스트림에 전달**하고 있었다.
> 안전했던 이유는 우리가 막아서가 아니라 업스트림이 엄격해서였고, 그건 우리 쪽 보증이
> 아니다. 이 감사가 "형식·길이 검증 부재라는 **방어심도** 문제" 로 요약한 것은 셋에
> 대해서는 맞고 `consents` 에 대해서는 한 단계 낙관적이었다.

---

## 10. 🔴 OKF 지식플레인 — 라벨과 실체의 거리가 가장 먼 곳

`PLAN_00 §1.1` 은 PLAN_32 를 *"AGE adapter + ingest core GREEN, 잔여=A7·A10·전14법령·GCE"*
로 적는다. 실측은 다르다.

**① 제품 기능(업로드→검색)이 HTTP 에 양방향 모두 닿지 않는다.**
- `build_knowledge_ingestion`(`composition.py:3536`) **호출자 0건** — 정의뿐이다.
- `src/infrastructure/api/main.py` 에 `okf` 문자열 **0건** — 업로드 라우터가 mount 되지 않았다.
- 인입 워커(`ingest_processor.py`)를 상시 구동하는 배포 정의가 없다(`compose.yaml` 에 서비스
  없음, `deploy/gcp/` 에 관련 파일 없음). `deploy/local/ingest-worker/Dockerfile:3` 주석이
  *"운영은 Cloud Run Job(별도 컴포넌트)"* 라고 적는데 **그 Job 정의가 레포에 없다.**

**② 법령 코퍼스 적재 경로가 지금 돌지 않는다.**

2026-06-26 에 217개 조문을 실제로 적재했으나, PLAN_39(2026-07-13/14)가 임베딩에
ModelGateway 예산 회계를 강제하며 `run_context` 를 요구하게 됐고 배치 호출부는 갱신되지
않았다.

⚖️ **"조용히 깨졌다" 는 틀린 표현이다** — 테스트가 명시적으로 기록해 뒀다:

```
test/integration/test_law_ingest_live.py:29-35
  "⚠️ env 문제가 아닐 가능성이 높습니다 — `_build_okf_adapter`는 run_context/
   state_conn_factory가 없으면 조용히 None을 돌려줍니다 ... 그 run context를 만드는 것은
   **PLAN_32 A10 인입 워커**의 몫이고 아직 없습니다.
   즉 LAW_OC를 채워도 이 테스트는 A10 전까지 열리지 않습니다(실측 2026-08-16)."
```

**문제는 이 사실이 레지스트리에서 *"A10 인입 e2e 잔여"* 라는 순한 문구로 축약된 것이다.**
그 문구를 읽으면 "테스트 하나 더 쓰면 된다"로 들리는데, 실체는 **작동하던 적재 경로를
다시 돌게 만드는 일**이다. 그래서 "전14법령 대량적재" 도 스케일업이 아니다 — 순서상
**원상복구가 먼저**다. 매니페스트(`law_corpus.py:23-38`)와 순회 로직은 이미 전체 14개를
담고 있어, 경로만 살아나면 실행만 하면 된다.

> 🔴 **2026-08-18 정정 — 위 진단(“run context 공급자 부재”)은 맞지만 절반이었다.**
> 실제로 만들어 넣어 보니 **세 겹**이었고, 뒤의 둘은 이 감사에 없었다.
>
> | 겹 | 무엇 | 상태 |
> |---|---|---|
> | ① | `run_context` 공급자가 production에 0건 | ✅ `build_okf_ingest_run_context` 신설 |
> | ② | **전역 코퍼스는 임베딩 자체가 불가능했다** | ✅ 수정 |
> | ③ | 인입 capability가 canonical 카탈로그에 없다 | ✅ **결정 ⓑ**(§13) — capability 자체가 불필요해졌다 |
>
> **②가 이 감사가 놓친 것이다.** `_build_okf_adapter`는 `run_context.identity.tenant_id`가
> **truthy**여야 게이트웨이 임베더를 만들고 그 값을 `AgeOKFAdapter(embedding_tenant_id=…)`로
> 넘기는데, `_embed_vec`는 `tenant != embedding_tenant_id`면 `ValueError`를 던진다. 전역
> 법령은 `scope.tenant_id=''`라 `'' != <truthy>` — **첫 조문에서 죽는다.** 두 검사는 각각
> 옳고, 합쳐 놓으면 전역 적재라는 경로 하나만 통과 불가가 된다. 재현 로그:
> `ValueError: OKF embedding tenant mismatch`.
> 원인은 한 필드가 두 질문에 답한 것이다 — *누가 비용을 내는가*(예산·감사 신원)와
> *그 데이터가 누구 것인가*(쓰기 scope). 전역 코퍼스는 후자가 "아무도 아님"이라
> **쓰기 경로에서만** 예외를 열었다(검색 경로에서 `tenant=''`는 "테넌트를 모르는 호출자"
> 라는 다른 뜻이라 열지 않았다).
>
> **③이 남은 진짜 이유다 — 그리고 처음 생각보다 크다.** `PostgresPolicyProvider`는
> capability로 `definition.feature_ids[0]`의 **위임 정책을 컴파일**한다(`:157-164`). 즉
> capability는 라벨이 아니라 권위 입력이라 남의 것을 빌리면 그 기능의 위임 권한이 인입 잡에
> 얼어붙는다. 그런데 플랫폼 코퍼스 적재는 테넌트의 기능이 아니라 `feature_ids`·`sensor_key`·
> `projector_key`·`readiness_requirements`를 줄 것이 없다.
>
> 🔴 **그런데 카탈로그에 한 줄 더하는 것으로도 끝나지 않는다**(실측). 신원·정책·예산을 다
> 갖춘 `RunContext`로 실제 임베딩을 밀어 봤더니:
>
> ```
> RuntimeError: OKF embedding blocked: run budget ledger unavailable
> ```
>
> `PostgresModelBudgetLedger.reserve`(`budget_ledger.py:367-387`)가 `graph_runs`에서
> `tenant_id`+`run_id` 행을 **`FOR UPDATE`로 잡고**, `runtime_identity`·`policy_snapshot`이
> **바이트 단위로 일치**하며 **리스가 살아 있을**(`lease_expires_at > now()`) 것을 요구한다.
> 즉 인입은 *어댑터를 조립하는 일*이 아니라 **run이 되는 일**이다 — 행 생성·claim·리스
> 갱신·해제까지가 A10의 범위다. 이 문서가 그것을 *"인입 e2e 잔여"* 로 줄여 적었던 것이
> 두 번째 축소다.
>
> ⚠️ **그래서 ①의 성격도 정정한다.** `build_okf_ingest_run_context`는 신원·정책·예산
> 하이드레이션까지만 만든다 — **A10을 향한 발판이지 완성된 조각이 아니다.**
>
> 🔴 **최종 정정 — 이것은 "설계 결정 대기"가 아니라 "도메인 불변식이 금지한다"이다.**
> 실제로 카탈로그에 인입 종을 넣어 보고 확인했다:
>
> | 벽 | 근거 |
> |---|---|
> | `okf_ingest`는 **형식부터** 거부 | `capability_id`는 `mon03` 꼴 슬러그 |
> | 기능 없는 capability는 **생성 불가** | `__post_init__`: `feature_ids`는 비어 있을 수 없고 `F01~F10` |
> | run 생성은 **agent-run** 전용 | `run_factory.py:114` `require_agent_run_capability` |
> | agent-run이면 sensor·projector가 **import 시점 필수** | `capability_sensors.py:167` 단언 |
> | 그리고 `DEFAULT_REQUIRED_CAPABILITIES` → **배포 readiness 게이트** | `composition.py:77` |
>
> 즉 카탈로그는 *잡 종류* 레지스트리가 아니라 **제품 기능 레지스트리**이고, 플랫폼 코퍼스
> 적재는 F01~F10 중 무엇도 아니다. 아무거나 적으면(예 `F06`) MON-03의 **위임 정책이 인입
> 잡에 얼어붙는다** — 라벨이 아니라 권한을 빌리는 것이다.
>
> **선택지는 둘뿐이고 둘 다 소유자 판단이다**: (a) capability 불변식을 넓혀 비-기능 잡
> 종을 허용한다, (b) 코퍼스 인입만 durable ledger 밖에서 돌린다(= PLAN_39가 임베딩에
> 부과한 회계를 이 경로에 한해 되돌린다).
>
> ## 🔴 벽이 넷이 아니라 **하나**다 — A10의 첫 작업은 이것이다
>
> 우회로를 넷까지 따라가 봤고 전부 같은 곳에서 막혔다:
>
> | 경로 | 요구 |
> |---|---|
> | `run_factory.create` | agent-run capability |
> | `run_factory.create_automation_run` | agent-run capability + **테넌트 범위** `automation_registry` 행 |
> | `CapabilityDefinition` | **비어 있지 않은** `feature_ids` ∈ F01~F10 |
> | `RepositoryAuditSink.record` | **비어 있지 않은** `tenant_id` (없으면 `ValueError`) |
>
> 넷은 우연이 아니라 **한 사실의 네 얼굴**이다: **Store OS의 회계·권위 모델은 설계상
> 테넌트 범위인데, 플랫폼 전역 자산에는 테넌트가 없다.** 임베딩 비용을 낼 주체도, 감사
> 행을 달 주체도, 위임 정책을 얼릴 기능도 없다.
>
> 🔒 **그러므로 A10의 첫 작업은 "인입 워커를 짜는 것"이 아니라 *플랫폼을 회계 주체로
> 정의하는 것*이다** — 플랫폼 소유 테넌트 행을 만들 것인가, 아니면 전역 자산 경로를
> 회계에서 면제할 것인가. 그 답이 나오면 나머지(run 수명주기·Cloud Run Job)는 기계적이다.
> 답이 없는 채로 배선하면 어느 매장의 예산·감사에 플랫폼 지출이 섞인다.
>
> 공백은 `test/unit/okf/test_ingest_run_context.py`가 **센서 셋으로** 등재했다(카탈로그 종
> 부재 · 원장이 claimed run을 요구한다는 사실 · 기능 없는 capability 생성 불가 불변식).
>
> ### ✅ 답이 나왔다 — **ⓑ**(2026-08-18, §13)
>
> *"전역 자산 경로를 회계에서 면제"* 쪽이다. 단 면제가 아니라 **다른 계량기**다 —
> `PlatformCorpusBudgetLedger` 는 privacy·redaction·caps·identity·pricing·상한·누적측정을
> 전부 유지하고 **run 범위 예약 하나만** 면제한다. 네 얼굴 중 남은 셋(capability·automation
> 행·감사 테넌트)은 그 경로를 타지 않게 되어 함께 사라졌다.
>
> ⚠️ **"나머지는 기계적이다" 는 아직 사실이 아니다.** 벽이 사라진 것과 물건이 선 것은
> 다르다 — `ingest_text_job` 도 `build_knowledge_ingestion` 도 **production 호출자가 0건**이고
> Cloud Run Job 정의도 없다. 남은 것은 결정이 아니라 **범위**(§11 item 11).

**③ A7 임베딩 dim 은 "미결" 보다 "이미 커밋된 기본값" 이 정확하다.**
`kp_migrations/0001_okf.sql:17` 이 `embedding vector(1536)` 로 박아 뒀다. 바꾸려면
마이그레이션 + 전체 재임베딩이 필요하다. 결정 프로세스가 미완인 것은 맞지만, "결정이 없다"
가 아니라 **"기본값이 있고 바꾸는 데 비용이 든다"** 로 적어야 판단이 정확해진다.

### 10.1 정산(PLAN_41)·Phase 2 는 자기신고가 정확했다

반증을 시도했으나 **결함을 찾지 못했다.** `PLAN_41` 의 `Not Started` 는 사실이고(도메인
코드 0개), 기다리는 것(POS 벤더 계약 → 정산 명세)은 진짜 사람 대기다. 그리고 그 공백을
제품이 **타입으로 막는다**:

```
src/infrastructure/api/finance.py:131   settlement_status: Literal["unavailable"] = "unavailable"
src/infrastructure/api/finance.py:499   forbidden_claims ∋ "settlement_complete", "cash_reconciled"
src/infrastructure/api/finance.py:74    settlement_adjustments ∈ _EXCLUDED_COSTS
web/lib/surfaces.ts:99                  "...정산 차이는 포함하지 않습니다."
```

빈 화면도 잘못된 값도 아니고 **"이 값은 없다"를 스키마 레벨에서 선언한** 좋은 사례다.
Phase 2(08~23)가 Phase 1 을 막는 곳도 표본 2건(POS·멀티테넌트)에서 찾지 못했다 — POS 부재는
`quality_score` 강등으로 degrade 되지 API 를 막지 않는다(`margin.py:55`).

---

## 11. 착수 순서 (제안)

문서 정정을 먼저 두는 이유는 그 정정이 아래 작업의 **크기 추정을 바꾸기 때문**이다.
`G3` 은 백엔드 신설이 아니라 화면 배선이고, EXE-01 사진은 UX 마무리가 아니라 도메인부터다.

| # | 무엇 | 성격 | 여는 것 |
|---|---|---|---|
| 0 | ✅ **문서 정정 8건** (§6 6건 + §9.1 런북 + §10 OKF 서술) | 문서 | 아래 전부의 **추정 정확도** |
| 1 | ✅ **§1 매장 범위 멤버십** — 점주(`19dd58d`) + 직원 초대(`F0`). RED 는 둘 다 소비자 쪽 | 🔴 코드 + 결정 1건 | 점주 매장 화면 + 직원 표면 전체의 **공통 선결** |
| 2 | 🟡 §9 — **§9.1 종료**(런북 정정 + 3출처 parity 센서) · 본체는 **8건으로 확대**되어 reach 센서로 고정, `blocking` 재라벨은 **owner=minsuu** | 🔴 판단 + 코드 | 배포 안전성에 대한 **정확한 신뢰** |
| 3 | ✅ §2 배포 자세 ↔ 게이트 모순 — D-C(문구) + 센서 3종. ⚠️ 제안 (a) 는 **전제가 틀려** 만들지 않았다 | 코드/문서 | 배포 신뢰성 |
| 4 | ✅ `G3` 화면 배선 (백엔드 이미 GREEN) | 화면 | `G3` — **가장 빠른 승리** |
| 5 | ✅ §3 `redacted:` F08 강제 (`PLAN_50` Phase 4) | 코드 | 계통 결함의 나머지 절반 |
| 6 | ✅ §10 OKF 적재 — 3겹 전부 해소. 마지막 1겹(회계 주체)은 **결정 ⓑ**(§13)가 닫았다 | 코드 | 지식플레인 **회귀 해소** |
| 7 | ✅ `PLAN_50` Phase 2·3 | 코드 + 화면 | `F4` |
| 8 | ✅ 직원 초대 백엔드 — ⚠️ **"3종 세트" 는 부분적으로 틀렸다**: `register_staff` HTTP 배선은 하지 **않았다**(같은 테이블에 보증이 다른 writer 를 둘 만들지 않으려고) | 코드 | `F0` → 그 뒤 `F3` |
| 9 | ✅ §5 카카오 **정책 계층 완료**(2026-08-18) — 남은 것은 채널·템플릿 심사(사람)와 배선 | 코드 | 심사 통과 시 `send()` 본문만 붙이면 된다 |
| 10 | ✅ §9.2 BFF 4개 — ⚠️ 그중 `consents` 는 방어심도가 아니라 **실결함**이었다 | 코드 | 방어심도 |
| 11 | 🟡 §10① OKF 업로드 API + 워커 배포 정의 — **셋 중 둘 완료**(2026-08-18). 남은 것은 워커 entrypoint | 코드 + 배포 | 지식플레인 **제품 기능화** |

> 🔴 **2026-08-18 — 11번을 밀어 보고 분해했다.** 계획서는 *"업로드 API + 워커 배포"* 를 한
> 항목으로 적지만 성질이 다른 셋이다:
>
> | 조각 | 상태 |
> |---|---|
> | enqueue (`build_knowledge_ingestion` → `okf_ingest_jobs`) | ✅ **배선 완료**(2026-08-18) — `composition.build_knowledge_upload_service` 가 조립한다 |
> | 워커 (`ingest_text_job`) | ⬜ **호출자 0건.** 막는 것은 GCP 가 아니라 **회계 갈래**다 — 아래 |
> | 라우트 노출 | ⏸️ **범위 판단** — 새 제품 표면을 지을 것인가. 🔴 **2026-08-18 정정**: 앞서 *"OKF 는 F01~F10 중 무엇도 아니라 플래그를 못 만든다"* 고 적었으나 **두 어휘를 섞은 것**이다 — `feature_ids` 는 F01~F10 엄격이지만 `PLAN40_FEATURE_FLAGS` 는 16개 중 5개가 F-번호가 아니다(`AUTOMATION_GRAPH_RUNS`·`MANAGER_*` 등). 새 플래그를 더하는 것은 어휘와 어긋나지 않는다 |
>
> ✅ **셋째(라우트 노출)를 2026-08-18 에 만들었다.** 막고 있던 것은 벽이 아니라 *"업로드
> 표면을 지을 것인가"* 였고, 계획서(§3 step1 · §4 · v2.1)가 **이미 상세히 정해 두고 있었다** —
> 업로드 주체 store_mgr+ · staff 거부 · MIME/크기/중복 검증 · `uploader_context`(D12).
> 즉 결정이 남은 것이 아니라 구현이 남아 있었다. `POST /v1/knowledge/documents` +
> `GET /v1/knowledge/documents/{trackId}`, 플래그 `KNOWLEDGE_CORPUS_UPLOAD` 뒤.
>
> 🔴 **계획서의 처방 하나는 그대로 쓸 수 없었다.** §3 step1 은
> `authorize_tool_for_role(actor.role, "commit")` 를 지시하지만, 그 `Role` 어휘
> (`platform·tenant·store_mgr`)와 HTTP 신원 어휘(`owner·hq_admin·store_manager`)의 교집합이
> **`staff` 하나뿐**이라 그대로 쓰면 *올려야 할 사람 전원이 500, 막아야 할 사람만 정상 거부*
> 가 된다(실측). 의도를 이 층 어휘로 옮겼고 `test_knowledge_upload_authz` 가 고정한다.
>
> ⚠️ **악성/매크로 스캔은 만들지 않았다** — 스캐너가 레포에 없다. 없는 것을 있는 척하지
> 않고 공백을 센서로 등재했다.
>
> 🔴 **정정 — 이 문단은 원래 *"그래서 운영 자세에서는 이 플래그를 켜지 않았다"* 로 끝났다.**
> 사용자 결정 ③ 이 뒤집었다: *"일단 운영에서 키자, 추가 기능은 나중에 하더라도."*
> `production.env.example:25` 가 `KNOWLEDGE_CORPUS_UPLOAD` 를 싣는다.
>
> **스캐너 없이 켜도 되는 근거는 업로드 주체가 좁다는 것 하나다** — `_UPLOAD_ROLES` 는
> `owner`·`hq_admin`·`store_manager` 뿐이고 익명 경로가 없다. 최악이 *"테넌트 관리자가 자기
> 테넌트 코퍼스에 나쁜 파일을 넣는다"* 라서 감수한 것이지, 위험이 없어서가 아니다 —
> **외부 사용자에게 여는 날 그 근거는 사라진다.** 그 전제는
> `test_knowledge_upload_authz.py:53` 이 이미 고정한다(역할이 넓어지면 거기서 빨개진다).
> 같은 사실을 배포 센서에 한 번 더 적지는 않았다 — 사실 하나에 센서 둘이면 갱신이 갈린다.
>
> ✅ **매크로 절반은 만들었다 (2026-08-18)** — `_has_vba_macros`. 확장자 화이트리스트가
> 이것을 못 막는다는 것이 핵심이다: `.docm` 을 `.docx` 로 **개명하면** 확장자·MIME·매직
> 바이트가 **셋 다 통과한다**(전부 zip 을 본다). VBA 프로젝트의 존재로 잡는다.
> `namelist()` 는 압축을 풀지 않아 zip bomb 이 여기서 터지지 않는다.
>
> ⬜ **악성코드 엔진은 사용자 결정으로 보류**(2026-08-18, "지금은 매크로까지만"). 어느
> 계획서도 엔진을 지목하지 않아 선택 자체가 결정이었다 — ClamAV 워커 내장(무료·로컬,
> 이미지 수백MB + 시그니처 갱신 잡) vs 클라우드 API(즉시 거부 가능하나 **원문이 외부로
> 나가 egress-0·국외이전 원칙과 정면 충돌**). 재결정 조건은 `_UPLOAD_ROLES` 단언의 실패
> 메시지에 실었다.

> 🔴 **인가 결함 하나를 같은 날 만들고 고쳤다 — `storeId` 를 *생략*하면 검사가 안 돌았다.**
>
> 계획서 §3 step1 은 *"다매장 테넌트면 store_mgr 는 **자기 매장 한정** 업로드"* 라고
> 못박는데, 내 구현은 `if store_id is not None: _require_store(...)` 였다. 즉 매장 매니저가
> `storeId` 를 **빼고** 올리면 `_require_store` 에 **도달조차 하지 않고** 테넌트 전역 문서가
> 만들어졌다 — 그 문서는 그 테넌트 **모든 매장**의 에이전트 근거가 된다.
>
> 🔒 **검사를 통과한 것이 아니라 검사에 도달하지 않은 것**이라, 인가 테스트가 전부 초록인
> 채로 권한이 샜다. 기존 테스트는 store_mgr 가 *다른 매장*을 지정한 경우만 봤다 —
> **없는 값은 검사를 부르지 않는다**([[readers-without-a-writer]] 의 조건부 형태).
>
> 같은 논리를 파기(`_PURGE_ROLES`)에는 이미 적용해 두고 여기서 놓쳤다. 전역 *쓰기*가 전역
> *삭제*보다 덜 위험해 보였기 때문인데, 지식 주입은 삭제만큼 넓다.
> 고침: `_TENANT_WIDE_UPLOAD_ROLES = {owner, hq_admin}`. 뮤테이션으로 발화 확인.
>
> 셋을 한 항목으로 세지 않도록 `test_the_upload_half_is_two_problems_not_one` 이 고정한다 —
> 이제 그 센서는 방향이 **뒤집혀** enqueue 배선이 사라지면 빨개진다.

> 🔴 **워커의 차단 사유를 처음에 *"Cloud Run Job 이라 GCP 자원 없이는 검증 불가"* 라고
> 적었다. 틀렸다** — `deploy/local/ingest-worker/Dockerfile` 이 이미 있고(로컬 CPU 스택,
> ⚠️ **`ENTRYPOINT` 가 없다**), entrypoint 스크립트는 평범한 파이썬이라 실 DB 로 테스트할 수
> 있다. 배포 *정의* 와 *코드* 를 섞은 문장이었다.
>
> **진짜로 막는 것은 회계 갈래다.** 업로드가 만드는 잡은 `scope="tenant"` 이고, 계획서
> §7 R5·#18 이 *"테넌트 인입 예산 상한 초과 시 차단/큐잉"* 이라고 **테넌트를 회계 주체로**
> 정해 뒀다. 그러려면 durable 원장이 요구하는 `graph_runs` → capability → 비어 있지 않은
> `feature_ids` 가 필요한데 **카탈로그 12종에 인입이 없다**(실측: `exe01`·`exe02`·`gro01`·
> `gro03`·`inc01`·`int01`·`int02`·`lab01`·`mon02`·`mon03`·`peo01`·`peo02`).
>
> ⚠️ **플랫폼 원장(ⓑ)으로 우회하면 안 된다** — 그것은 전역 코퍼스 전용이고, 테넌트 문서를
> 태우면 계획서가 정한 테넌트 예산 상한이 통째로 무력해진다(남의 매장 비용이 한 상한에 섞인다).
>
> ✅ **결정됨 (c) — 회사가 내고, 남용은 보유량으로 막는다**(사용자 2026-08-18).
>
> 제시한 갈래는 (a) 인입 capability + feature_id 신설 · (b) 다른 예산 메커니즘이었는데,
> 사용자가 **제3안**을 골랐다: **가공비는 플랫폼이 부담**(= ⓑ 의 원장을 테넌트 문서까지
> 확장)하고, 한 매장이 독차지하는 것은 **문서 수·용량 상한**으로 막는다.
>
> | 축 | 장치 |
> |---|---|
> | 한 매장이 독차지 | `knowledge_quota` — 기본 200건·500MB(env 조정), 저장 **전에** 판정 |
> | 전체 폭주 | `PlatformCorpusBudgetLedger` 의 지출 상한(`OKF_INGEST_CEILING_KRW`) |
>
> 🔒 **총 보유량이지 월 단위가 아니다** — 매장의 매뉴얼은 흐름이 아니라 재고다. 월 창을
> 두면 시계·시간대·월 경계 버그를 사는 대신 얻는 것이 없다.
> 🔒 재업로드와 **파기 대기** 행은 상한에서 뺀다 — 안 그러면 상한에 걸친 매장이 이미 가진
> 문서를 다시 못 올리고, 지우고 올리려는 정상 흐름이 잠긴다.
>
> ✅ **워커를 배선했다 (2026-08-18)** — 루프·handler·진입점 셋 다.
>
> | 조각 | 무엇 | 어떻게 검증했나 |
> |---|---|---|
> | `drain_ingest_jobs` | claim → handler → 상태 전이(실패 2갈래) | 실 PG 통합테스트 4건 |
> | `ingest_handler` | 바이트 회수 → MIME 분기 → LightRAG | 대역으로 배선 6건 |
> | `run_okf_ingest_worker.py` | 전제 확인 **후** claim | — |
>
> 🔴 **루프에서만 결함 둘이 나왔다 — 코드를 읽어서는 안 보이는 종류다.**
> `_CLAIM_SQL` 의 RETURNING 에 `attempts` 가 없어 **재시도 예산이 죽은 분기**였고(종단 실패가
> 영원히 오지 않는다), 실패 때 리스를 놓자 **같은 drain 이 즉시 다시 집어** 예산 3회를 한
> 실행에서 태웠다(1건 넣었는데 `claimed=3`).
>
> 🔴 **"검증할 수 없다" 는 절반 틀린 문장이었다.** 나는 `lightrag`·`mineru` 가 로컬 venv 에
> 없다는 이유로 handler 를 비워 두고 공백 센서만 세웠다. 그런데 **Docker 는 3일째 돌고
> 있었고 `storeos-kp-db` 도 healthy** 였다 — 벽은 *"검증 불가"* 가 아니라 *"pytest 안에서
> 검증 불가"* 였다. 이 레포에서 여덟 번째 같은 형태다(§10 참조).
>
> ✅ **그래서 컨테이너에서 실제로 돌렸다**(`lightrag-hku==1.5.4` 프로브 + 실 kp-db):
> 인입이 `lightrag_doc_chunks`·`doc_full`·`doc_status`·`vdb_chunks` 에 각 1행을 남기고,
> 파기가 그 넷을 0으로 되돌리며 **모델 호출 0회**(터지는 스텁이 안 터졌다)를 확인했다.
> 파기 handler 역시 그때까지 production 실행 0회였다.
>
> 🔒 **읽어서 확인한 계약 셋** — 짐작했다면 전부 런타임에 터졌을 것들이다:
> (1) `EmbeddingFunc.__call__` 이 `result.size` 를 읽는다 → **numpy 배열** 필수
> (`list[list[float]]` 는 `AttributeError`), (2) `func` 는 **async**,
> (3) 시그니처에 `max_token_size` 를 선언하면 LightRAG 가 **주입**한다.
> 그리고 잡 행의 `content_type` 은 **MIME 문자열**이다 — 도메인 내부의 짧은 이름(`text`)으로
> 분기했으면 전 텍스트 문서가 MinerU 로 갔다.

> ✅ **페이지/엔티티 상한도 만들었다 (2026-08-19)** — `DEFAULT_MAX_INDEXED_BLOCKS = 3000`.
>
> 업로드 시점에는 PDF 페이지 수를 **셀 수 없다**(레포에 PDF 파서가 없고 `uv.lock` 은 frozen,
> 현대 PDF 는 객체 스트림이 압축돼 바이트 훑기로도 못 센다). 그런데 **파싱과 색인 사이가
> 더 나은 자리**다 — 파싱(MinerU, 로컬 CPU)은 공짜에 가깝고 돈이 드는 것은 그 뒤의
> 임베딩·엔티티 추출이다. 거기서 끊으면 비용이 한 푼도 안 든다.
> 🔒 furniture 를 **뺀 뒤** 센다(머리말·쪽번호로 상한을 채우면 콘텐츠가 적은 문서가 거부된다).
> 🔒 handler 가 `max_blocks` 를 **명시적으로 넘긴다** — 기본값에만 맡기면 테스트가 파서를
> 대역으로 갈기 때문에 그 이음매가 무검증으로 남는다([[hard-fail-default-needs-a-supplier]]).
>
> ✅ **실 워커 이미지(2.99GB)를 빌드해 확인했다** — 프로브가 아니라 `deploy/local/ingest-worker`
> 그 자체다:
>
> | 확인 | 결과 |
> |---|---|
> | `lightrag 1.5.4`·`raganything`·`mineru`·`psycopg` | 전부 존재 |
> | 우리 모듈 4종(handler·bridge·worker·raganything_ingest) | 전부 import |
> | `RAGAnything` + 우리 콜백 3종 조립 | 성공 |
> | 블록 상한이 **색인 전** 발화 | 5/3 거부, `insert_content_list` 미실행 |
> | 진입점 fail-close(`STOREOS_SERVICE_DSN` 미설정) | exit 2 + 정확한 사유 |
>
> 🔴 **2026-08-19 정정 — 위 ✅ 들은 전부 사실이지만 "인입이 열렸다" 는 거짓이었다.**
>
> 로컬에서 `scripts/workers/run_law_ingest.py` 를 실제로 돌리자 한 줄로 드러났다:
> *"코퍼스 인입 capability `okf_ingest` 가 canonical 카탈로그에 없습니다."*
> 같은 벽이 내가 만든 워커에도 걸린다 — `build_okf_ingest_callbacks` 가 `None` 이다(실측).
>
> **ⓑ·(c) 가 푼 것은 예산과 회계 주체이고, 여기서 막는 것은 *정책 스냅샷* 이다**(위임 정책을
> capability 로 컴파일한다). 셋이 다른 질문이라 둘을 풀어도 하나가 남는다.
>
> 🔒 **왜 못 봤는지가 핵심이다 — 임베딩을 부르지 않는 조각만 검증했다.** 업로드·큐·drain·
> handler 는 전부 실제로 돈다. 그런데 그것들은 모델을 부르지 않는다. handler 테스트는 파서를
> 대역으로 갈았고, 컨테이너 검증은 **비용을 안 쓰려고** 결정적 가짜 임베더를 썼다 — 그 절약이
> 정확히 이 벽만 비켜 갔다. 그리고 조립 테스트는 run context 를 monkeypatch 해서 실 빌더를
> 한 번도 타지 않았다.
>
> ⇒ 센서 둘을 추가했다(`test_the_real_builder_still_stops_at_the_policy_snapshot_wall` ·
> `test_the_worker_callbacks_hit_the_same_wall...`). 둘 다 **monkeypatch 없이** 진짜 경로를
> 타고, 벽이 사라지는 날 발화하며 *"조립이 되는 것과 적재가 되는 것은 다르다"* 고 말한다.

> ⬜ **아직 검증 안 된 것 하나**: MinerU 가 실제 PDF 를 파싱하는 것. HuggingFace 모델
> 다운로드(GB 단위)가 런타임에 필요하고, 그것은 우리 코드가 아니라 서드파티 동작이다.
> *"검증 불가"* 가 아니라 **"안 했다"** 로 적는다 — 층을 명시해야 다음 사람이 시도한다.
| 12 | ✅ `E5e` 저장소 5겹 | 코드 + 화면 | `E5e` |

**6번이 3종 세트인 이유**: `_self_access`(`schedules.py:860-866`)는 `tenant_memberships`
**와** `staff`(`employment_status='employed'`)를 **둘 다** 요구한다. 그런데
`register_staff` use case(`src/application/use_cases/register_staff.py:24`)는 **HTTP 호출자가
0건**이고, `AuthDirectoryPort.assign_tenant`(`ports/onboarding.py:123`)에는 **`store_id`
파라미터가 없다.** 셋 중 하나만 하면 조용히 반쪽만 도는 상태가 된다.

---

## 11.1 🟠 같은 형태가 CI 에 세 번 있었다 — 셋째는 고치지 않았다 (2026-08-18)

푸시하면서 드러난 것이라 감사 원문에는 없다. **"실패해도 아무것도 안 막는 검사"가 아니라
"무관한 검사가 진짜 검증 앞을 막는" 형태**다. 앞선 것은 실패가 보이기라도 하지만, 이쪽은
막힌 뒤의 단계가 **실행된 적 없음**이 되고 잡 결과에서 *"깨졌다"* 와 구별되지 않는다.

| # | 워크플로 | 막던 것 | 가려진 것 | 조치 |
|---|---|---|---|---|
| ① | `live-adapter-checks.yml` | 7개 시크릿 단일 게이트(`LAW_OC` 미설정) | provider 스모크 — DEEPSEEK/OPENAI 키만 필요한데 매일 실행 0회 | 🟡 게이트는 분리했으나 **아직도 안 돈다**(아래) |
| ② | `e2e.yml` | 정적 소스 가드(`e2e-mock.test.mjs`) | **Playwright 90건이 6번의 push 동안 실행 0회**, 그 사이 실패 3건 축적 | ✅ 가드를 `web-quality` 로 이동 + 순서 센서 |
| ③ | `backend-tests.yml` | Lint · Format · Type check | pytest 4227건 + security 게이트 | ✅ **잡 분리**(아래 — 미루려던 사유가 틀렸다) |

> 🔴 **정정 (같은 날, 몇 시간 뒤) — ③ 도 고쳤다. 내가 적은 차단 사유가 틀렸다.**
>
> 위 문단은 원래 *"잡을 나누면 브랜치 보호 required checks 가 깨지므로 소유자 판단"* 이라고
> 적혀 있었다. **확인해 보지 않고 쓴 문장이다.** 실측하니 이 레포는 private + 무료 플랜이라
> `branches/main/protection` 도 `rulesets` 도 **403**(`Upgrade to GitHub Pro or make this
> repository public`)이다 — 브랜치 보호를 **구성할 수 없으므로 깨질 required check 이 없다.**
>
> 즉 막고 있던 것은 위험이 아니라 **확인하지 않은 추측**이었다. 이 문서가 §10 에서 이미
> *"막혔다를 코드를 읽어서 결론내지 마라"* 고 적어 둔 것과 같은 실패다.
>
> ✅ `quality`(lock·lint·format·typecheck) ∥ `pytest`(kp-db + 스위트 + security·readiness)

> 🔴 **정정 (2026-08-19) — ① 의 ✅ 는 한 칸 미끄러진 참이었다.**
>
> *"게이트를 단계별로 분리했다"* 는 사실이다. 그런데 거기서 **"그래서 provider 스모크가
> 매일 돈다"** 로 읽히는데, 실측하면 **여전히 실행 0회**다. 예약 실행 3일치
> (08-16·17·18)가 전부 같은 모양이다:
>
> | 스텝 | 결과 |
> |---|---|
> | 4 `Install dependencies` | success |
> | 5 `Require model provider secrets` | **failure** |
> | 6 `Verify live DeepSeek/OpenAI providers` | skipped |
> | 7 `Require live data-plane secrets` | skipped |
> | 8 `Run env-gated live adapter checks` | skipped |
>
> 즉 막던 것이 `LAW_OC` 하나가 아니었다 — `DEEPSEEK_API_KEY`·`OPENAI_API_KEY` 도
> **애초에 설정된 적이 없다**. 순서를 고쳤으니 이제 가려진 것이 없다는 점은 개선이지만,
> 검증 자체는 그대로 0회다. [[self-reported-progress-slips-one-step]] 의 교과서적 사례이며,
> **내가 그 메모를 쓰고 나서 같은 형태를 다시 적었다.**
>
> ⬜ **남은 것은 사람 작업이다** — GitHub `live-adapter-checks` environment 에 시크릿 등록.
> 코딩 에이전트가 API 키를 대신 넣을 수 없고 넣어서도 안 된다.
>
> 🔴 **곁가지로 진짜 결함 하나를 찾았다 — 그 워크플로가 `pytest ... -q` 를 부르고 있었다.**
> `pyproject.toml` 의 `addopts` 가 이미 `-q` 라 합쳐지면 **`-qq`** 가 되고, pytest 는 그때
> 마지막 `N passed` 줄을 지운다. 지워진 테스트는 실패하지 않으므로 exit 0 은 삭제에 대해
> 아무 말도 하지 않는다. 하필 이 라이브 테스트들은 **시크릿 게이트 뒤라 아무도 로컬에서
> 돌려 보지 않는다** — 조용히 줄어들어도 볼 사람이 없는 자리다.
> 제거했고 `test_ci_gate_placement.py::test_no_workflow_adds_its_own_quiet_flag_to_pytest`
> 가 재발을 막는다(양성 대조 + `addopts` 전제 단언 + 뮤테이션 확인).
> 로 나눴다. `backend-deploy.yml` 은 **워크플로 전체**를 `uses:` 로 부르므로 배포 게이트
> 계약은 무변경이고, 그 사실도 센서(`test_ci_gate_placement.py`)가 고정한다.
>
> ⚠️ **덤으로 나온 것**: 이 워크플로 끝 주석이 *"브랜치 보호 필수 체크로 지정"* 이라고
> 단언하고 있었다. 이 플랜에서는 지정할 수 없다 — **이 워크플로가 빨개도 머지는 막히지
> 않는다.** 플랜을 올리거나 public 으로 바꿀 때 `quality` 와 `pytest` **둘 다** 넣어야 한다.

---

## 12. 확인하지 못한 것

- ✅ **§1 — 해소됨**(2026-08-18 확인). 실행으로 확정됐다:
  `test_workspace_provisioning_pg.py:361` 이 **production 가입 경로**로 워크스페이스를 만든 뒤
  `GET /v1/finance/margins` 에서 **200** 을 받는다(실 PG). 교차테넌트 음성대조도 바로 아래
  (`:399`)에 있다. 이 항목은 "실행해 보지 않았다" 가 아니라 **실행된다**.
- `pytest` 를 돌리지 않았다(공유 DB 위험 — 다른 세션 실행 중). 모든 판정은 정적 대조다.
- ✅ **해소됨**(2026-08-18 확인). `test_incident_pg.py:91` 이 `staff` 신원으로
  `POST /v1/incidents` → **201** 을 실 PG 로 왕복한다.
  ⚠️ **다만 그 테스트의 멤버십 행은 손으로 심은 것**이라 *생산자* 는 증명하지 않았다.
  그래서 이음매를 따로 걸었다 — `test_staff_invitations_pg.py` 의
  `test_the_invited_staff_also_passes_the_role_matched_reader`. 이유: 읽는 쪽 판정이 **둘**이고
  서로 다른 열을 본다 — 출퇴근(`_require_active_store_member`)은 **역할을 안 보고**,
  사고(`active_membership_store_ids`)는 **`role` 까지 대조**한다. 초대가 적는 role 문자열이
  토큰과 어긋나면 *출퇴근은 되는데 사고 접수만 403* 이 되고, 기존 이음매 테스트(clock-in)는
  그것을 통과시킨다.
- **`C7b` 의 "별개 시나리오"** — 사업 양수도 같은, `[R6]` 과 무관한 정당한 소유권 이전
  시나리오를 SPEC 저자가 염두에 뒀을 가능성을 배제하지 못했다. 그런 문서를 찾지 못했다는
  사실 자체가 근거지만, 최종 판단은 저자 확인이 필요하다.
- **§9 의 결론은 "가능성이 높다" 에서 멈춘다.** 실제 FastAPI 라우트 목록(`app.openapi()`)
  과 실제 IAM 바인딩을 조합해 `service_role_path_isolated()` 에 넣어보지 않았다. 확정하려면
  그 조합을 실제로 만들어야 한다.
- **GitHub `production` environment 의 현재 변수·시크릿 상태를 조회하지 못했다**(클라우드
  CLI 실행 금지). §9.1 의 "첫 스텝에서 죽는다" 는 PLAN_39 가 기록한 2026-07-13 스냅샷이
  아직 유효하다는 **전제** 위에 있다 — 그 사이 `bootstrap-production.sh` 가 실행됐다면
  실패 지점은 실 API 키·사전 온보딩 데이터 쪽으로 옮겨간다.
- **배포 워크플로를 실행하지 않았다.** 워크플로 자신이 주석으로 *"한 번도 실행된 적 없다"*
  고 적은 이력이 있으므로(2026-08-16 `unbound variable` 즉사, 지금은 수정됨) 정적 검토가
  놓친 결함이 더 있을 수 있다.
- **BFF 4개 라우트가 백엔드에서 실제로 안전하게 처리되는지** 는 `src/` 인가 코드까지
  대조하지 않았다. "BFF 계층은 무방비" 까지만 확정하고 **"백엔드도 뚫린다" 는 주장하지
  않는다.**
- **OKF `okf_search` 실행 경로** — `ToolExecutionRegistry`(`tool_execution.py:254`)를
  production 에서 인스턴스화하는 곳을 찾지 못했으나, 도너 엔진(PLAN_45/46)이 LangChain
  `bind_tools`/ReAct 로 별도 처리할 가능성을 배제하지 못했다. **그 영역은 이번 범위 밖**이라
  "검색조차 안 될 수 있다" 는 가능성만 남긴다.
- **kp-db 실 데이터 상태** — 2026-06-26 에 적재된 217개 조문이 지금도 남아 있는지는 DB
  접근 없이 확인 불가.
- **Phase 2(PLAN_09·11~23) 전수 코드 대조를 하지 않았다.** §10.1 은 표본 2건이다.
- **Langfuse/OTel 관측 스택 자체는 지시대로 조사하지 않았다.** §9.1 의 시크릿 *이름* 정정과
  §9 의 배포 워크플로 스텝 목록만 다뤘다.

## 13. ✅ 결정 ⓐ/ⓑ 와 화면 3장 — 2026-08-18 (사용자)

§10 이 남긴 단 하나의 질문("플랫폼 코퍼스의 회계 주체")과 화면 잔여가 함께 닫혔다.

| # | 질문 | 결정 | 근거·대가 |
|---|---|---|---|
| ⓑ | 플랫폼 코퍼스 회계 | **전역 자산 경로를 run 범위 예약에서만 면제**한다. 면제가 아니라 **다른 계량기** | ⓐ(플랫폼 소유 테넌트 행)는 `tenants` 를 읽는 모든 곳(RLS·과금·리포팅)이 *"이건 진짜 고객인가"* 를 새로 묻게 만든다 — **한 행이 두 가지를 뜻하는** 실패를 테이블 수준에서 반복한다. 그리고 인입 비용 정책이 이미 *"상한 = runaway backstop 만"*(2026-06-26)이다 |
| S1 | `C6a` 지도 매칭 수동 검토 | **삭제** | 온보딩 `StoreRegistrationBoard` 가 같은 일을 한다. 되살릴 조건 = 파일럿에서 운영자 수동 교정 필요가 드러날 때 |
| S2 | `F1a` 동기화 상태 | **삭제** | 오프라인 큐가 웹에 없다(`PLAN_49` 로 포기). 없는 것의 상태를 그리지 않는다 |
| S3 | `C8a` 체험 데이터 복원 | **보류** | 백엔드 0건의 이유가 곧 질문이다 — *데이터가 쌓이는 체험을 할 것인가*. 아무것도 막지 않는다 |

### ⓑ 가 실제로 무엇을 면제했나

`PlatformCorpusBudgetLedger` 는 `InMemoryModelBudgetLedger`(caps·identity·pricing 검증을 전부
하되 `graph_runs` 를 보지 않는다) 위에 **목적·경로·상한** 세 가드를 얹은 것이다.

| 유지 | 면제 |
|---|---|
| privacy 판정 · redaction · provider allowlist | **run 범위 예약** 하나뿐 |
| 모델 호출 감사 · caps·identity·pricing 검증 | |
| 지출 상한(runaway backstop) · 누적 측정(`spent_krw`) | |

🔒 **가장 위험한 실패는 이 원장이 일반 경로로 새는 것**이라 `purpose == "okf_ingest"` 와
`model_route == "embedding"` 을 동시에 요구한다. 그리고 **탈출구가 기본값이 되지 않는지**를
따로 못박았다 — 주입 없는 모든 경로는 여전히 durable 원장을 받는다.

🔒 **0 은 무제한이 아니라 닫힘**이고, **env 미설정은 닫힘이 아니라 기본 상한**이다. 방향이
반대인 이유: 전자는 설정 실수가 청구서에서 처음 드러나는 것을 막고, 후자는 인입 잡이 조용히
아무것도 안 하고 초록으로 끝나는 **은폐**를 막는다.

### 실증

게이트웨이까지 실물로 밀었다(가짜 provider, 실 원장·실 게이트웨이):

```
BEFORE: durable ledger  -> DB 연결을 찾다 죽는다 (실 환경에선 graph_runs 부재)
AFTER : platform ledger -> OK  dim=8  cost=1원   /  spent_krw=1
```

뮤테이션 7종이 각각 대응 테스트를 죽인다 — 목적·경로·상한·0 가드 넷, 배선 2홉
(인입→어댑터, 어댑터→게이트웨이), 기본값 보존 1.

⚠️ **capability gap 센서는 지우지 않고 뒤집었다.** ⓑ 로 capability 가 불필요해졌지만, 누가
카탈로그에 인입 종을 넣으려 하면 그건 ⓑ 를 뒤집는 변경이므로 멈춰서 확인하게 한다.

---
