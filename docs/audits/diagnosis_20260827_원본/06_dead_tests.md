> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# 죽은·공허한 테스트 실측 (2026-08-27)

STATUS: 완료.

## 0. 측정 방법과 한계

**방법:**
- `test/**/test_*.py` 721개 파일(4,435개 `test_*` 함수)을 `ast` 로 파싱하는 스크립트를 작성해 실행
  (스크립트: `scratchpad/ast_scan.py`, 원시 출력: `scratchpad/ast_scan_out.json`, 요약: `scratchpad/ast_summary.py`).
  - 함수별로 `assert` 문 개수, `assert_*`/`.assert_called*` 형태 mock 단언 호출 개수,
    `pytest.raises`/`pytest.warns` context manager 사용 여부, 자명 단언(`assert True`,
    리터럴==리터럴), "비어있음" 단언(`== []`/`len(...)==0`/`not x`), "비어있지 않음" 류
    양성 대조 패턴, `except: pass`, 레포 열거 호출(`rglob`/`glob`/`walk`/`iterdir`/`listdir`)을 셌다.
  - `pyproject.toml` 의 `[tool.pytest.ini_options]` 확인: `testpaths=["test"]`,
    `addopts="-q --strict-markers"` (그래서 명령줄에 `-q` 추가 금지 규칙을 지켰다),
    markers 목록에 `awaiting_impl`/`live`/`security`/`integration`/`readiness` 등 확인.
  - `test/conftest.py` 648줄 전문 확인: DB 필요 테스트는 `pg_migrated`/`kp_okf_adapter` 등
    fixture 가 **PG 미가용 시 skip, `STOREOS_REQUIRE_PG=1`이면 fail**로 fail-closed 설계돼
    있음을 확인. 로컬 PG는 실제로 `127.0.0.1:5433/storeos` 에서 연결 확인됨(가용).
    또한 2026-08-23부터 advisory lock(`pg_try_advisory_lock`)으로 동시 세션 충돌 시
    "데이터 파괴" 대신 "pytest.fail로 즉시 실패"하도록 하드닝돼 있어, 이 세션에서 짧고
    표적화된 pytest 실행을 하는 것이 상대적으로 안전하다고 판단했다(다른 활성 에이전트와
    겹치면 조용히 부수는 대신 시끄럽게 실패한다).
- **정적 스캔의 알려진 한계(직접 확인함)**:
  - `_assert_exact_fields(...)` 같은 **로컬 헬퍼 함수**(언더스코어 접두) 호출은 "단언 없음"으로
    오분류된다 — 실제로 3건이 이 패턴이었다(§2 참조). 스캐너는 이름이 정확히
    `assert_`로 시작하는 호출만 단언으로 인정했는데, `_assert_exact_fields`는 밑줄이 먼저라
    실패했다.
  - `try: ... except X: pass / else: raise AssertionError(...)` 패턴(pytest.raises의
    수기 대체재)도 "단언 없음" + "except:pass"로 이중 오탐된다 — 실제로 2건 확인.
  - "비어있음 단언 + 같은 파일에 양성대조 없음"(175개 파일)은 **매우 거친 휴리스틱**이다.
    `is not None`, mock 인자 검사, 커스텀 헬퍼를 통한 양성 확인 등은 놓친다. 이 목록은
    "전수 결함 목록"이 아니라 "표본 추출 대상"으로만 사용했다 — 175개를 전부 읽지 않았다.
  - **"doesn't raise" 패턴**(함수 호출만 하고 예외 없음을 곧 단언으로 삼는 것)은 이 레포에
    실제로 광범위하게 존재하는 **의도된 관용구**다(`validate_X(contract)  # no raise` 주석이
    여러 파일에 명시적으로 붙어 있다). 이것은 공허가 아니라 약한 형태의 유효한 검증이므로
    "단언 없음"과 "공허함"을 동일시하지 않고 개별적으로 읽어 판단했다.
- **T-2(실명 센서) 검증**: 정적 스캔이 찾은 64건의 "레포 열거" 테스트 함수 중 대표 표본을
  골라 (a) 소스를 전문 읽고 (b) 일부는 모듈을 직접 import해 내부 헬퍼를 호출, 실제
  매치 건수를 출력시켜 "0건이거나 비정상적으로 적은가"를 확인했다.
- **뮤테이션**: production 코드 한 줄을 일시적으로 깨고 **해당 테스트 파일 하나만** pytest로
  실행 → 결과 확인 → 원본 문자열로 즉시 복원 → `git diff --stat`으로 원복 확인. 표 7에 기록.
  10건 이내로 제한(지시사항).
- **못 한 것**:
  - 웹 vitest 163개 파일·Playwright 55개 spec은 TypeScript라 Python `ast` 스캔 대상이
    아니다 — grep 기반 휴리스틱으로만 얕게 훑었다(§3/§4에 별도 표기). 전수 AST 파싱은
    시간상 못 했다.
  - 175개 "empty+no positive control" 파일 전수 수동 검토는 못 했다(표본만).
  - 전체 `pytest` 풀런은 돌리지 않았다(HARNESS_PROTOCOL.md가 금지 — Phase마다 전체 스위트
    금지 원칙을 이 진단에도 적용). 대신 `--collect-only`와 표적 파일 실행만 사용했다.
  - T-4(중복) 전수 비교는 조합 폭발이라 표본만 다뤘다.

## 1. 요약 (유형별 건수)

| 유형 | 정적 스캔 건수 | 수동/뮤테이션 확인 후 판정 | 비고 |
|---|---|---|---|
| T-1 단언 0건 함수 | 17 | 스캐너 오탐 5건(커스텀 helper 3 + try/except/else 2) · "no raise" 관용구 12건(1건 뮤테이션으로 생존 확인, 대부분 의도적) | §2 |
| T-1 자명 단언(assert True 등) | **0건** | — | 이 레포엔 이 형태의 명시적 안티패턴 없음 |
| T-1 except:pass | 2 | 0건 실제 위험(둘 다 else:raise 짝이 있는 수기 pytest.raises 대체) | 스캐너 오탐 |
| T-1 "empty+no positive control" 파일(휴리스틱) | 175 | 표본만 확인 — 표본 다수가 오탐(harness 핵심 센서 다수 포함) | 전수 미검토, §2 |
| T-2 레포 열거 테스트 함수 | 64 | 표본 10건 정독 + 뮤테이션 3건 → **1건 확정 MISSED(보안 관련, 최우선)**, 나머지 CAUGHT/견고 | §3, 최대 발견 |
| T-3 시연 전용 후보 | pytest 6 + e2e ~16 | pytest 3/6이 순수 시연 전용(스크립트 1개에 결속), 나머지는 공유 인프라 또는 일반 UI 회귀 가드 | §4 |
| T-4 동명 함수 쌍(중복 후보) | 33쌍 | 표본 4쌍 확인 → 3쌍은 의도된 계층 분리(오판 방지), 1쌍은 진짜 손-복붙 중복(entrypoint 안전계약) | §5 |
| T-5 영원히 skip | 직접 skip 29건/24파일 | "결코 참이 안 되는" 영구 skip은 0건 발견. 플랫폼조건부 1건(symlink, CI에선 정상) + 문서화 안 된 CI-상시-skip 2건(vitest pg.integration) | §6 |

**뮤테이션 4건 실행 — 3 CAUGHT, 1 MISSED(§7).** MISSED 1건이 이번 조사의 핵심 발견이다:
`test_app_hardening.py::test_no_debug_or_test_routes_mounted`가 최신 FastAPI의
`_IncludedRouter`(`.path` 속성 없음)를 못 읽어, 실제 앱 라우트 195개 중 188개(전체
기능 라우터 거의 전부)에 대해 "디버그/테스트 라우트 노출 금지" 보안 검사가 **원천
실명 상태**다. 뮤테이션으로 실제 살아있는 `/api/test/leak-check-MUTATION` 라우트를
심었더니 4/4 그린이었다(§3.1, §7 #2).

## 2. T-1 공허한 단언

**단언 0건(assert·raises·mock-assert 전무) 17건 — 전수 수동 확인:**

| # | 파일:함수 | 실제 패턴 | 판정 |
|---|---|---|---|
| 1 | test/integration/agents/test_ledger_repo.py:test_is_json_serializable | `json.dumps(...)` 호출만, no assert | 약하지만 유효 — "직렬화 불가 필드가 섞이면 TypeError로 잡힌다"는 실질 회귀 방지. 값 내용은 검증 안 함 |
| 2 | test/integration/test_composite_fk.py:test_composite_fk_allows_matching_store | INSERT 실행만, no assert | 약하지만 유효 — 복합 FK가 매칭 store를 거부하면 IntegrityError로 실패한다 |
| 3 | test/unit/agents/test_interrupt_becomes_an_approval_row.py:test_a_failing_bridge_does_not_kill_the_tick | `_stage_pending(...)` 호출만, 반환값 미사용, no assert | ⚠️ **의심** — docstring이 "run은 waiting_approval로 남는다"를 명시하는데 코드는 그 상태를 전혀 확인 안 함. "예외가 안 난다"만 검증. 뮤테이션 대상으로 선정(§7 #1) |
| 4 | test/unit/agents/test_observation_freshness.py:test_probe_error_does_not_escape | `_notices(_repo(...))` 호출만, no assert | 약하지만 docstring과 일치("판정 전체를 죽이지 않는다"=예외 미전파) |
| 5 | test/unit/api/test_authz_membership_scope.py:test_the_owner_is_tenant_wide_by_default | `require_store_in_scope(...)` 호출, no assert | "raise 안 하면 통과"인 authz 함수의 happy-path. 같은 파일에 반대(거부) 케이스 존재 확인 필요 |
| 6 | test/unit/api/test_authz_membership_scope.py:test_custom_tenant_wide_roles_extend_scope | 상동 | docstring이 **과거에 이 테스트가 아무것도 검증 못 했던 사건**을 직접 기록(예시 값이 기본값과 겹쳐 무의미해졌던 사고) — 자기인식 있는 회귀 테스트 |
| 7 | test/unit/domain/test_automation.py:test_schedule_automation_passes | `validate_automation(...)  # 기본 SCHEDULE + enabled` | "no raise" 관용구 — 이 레포에 반복되는 패턴(아래 8,9,10,16도 동일 계열) |
| 8 | test/unit/domain/test_gate_placement.py:test_l0_l1_with_deterministic_code_gate_passes | `validate_gate_placement(contract)  # no raise` | 상동 |
| 9 | test/unit/domain/test_gate_placement.py:test_contract_without_inner_levels_is_allowed | 상동 | 상동 |
| 10 | test/unit/domain/test_knowledge_quota.py:test_the_last_slot_is_usable | `check_within_quota(...)` off-by-one 경계 | docstring: "여기서 막으면 상한이 실제로는 N-1" — 의도된 경계 테스트 |
| 11 | test/unit/domain/test_runtime_contracts.py:test_policy_snapshot_matches_phase_1_static_registry_contract | `_assert_exact_fields(ports.X, {...})` | **스캐너 오탐** — `_assert_exact_fields`는 언더스코어 접두 커스텀 헬퍼라 "assert_"로 시작 검사에 안 걸림. 실제로는 필드 집합을 정확히 대조하는 강한 단언 |
| 12 | test/unit/domain/test_runtime_contracts.py:test_async_jobs_and_privacy_decision_are_typed_contracts | 상동(3회 호출) | 스캐너 오탐 |
| 13 | test/unit/domain/test_runtime_contracts.py:test_token_budget_soft_cap_field | 상동 | 스캐너 오탐 |
| 14 | test/unit/lab01/test_run_payroll_rate_set.py:test_load_rate_set_rejects_unapproved_rows | `try/except InsufficientInputError: pass else: raise AssertionError(...)` | **스캐너 오탐** — pytest.raises의 수기 대체. 실제로는 "반드시 예외 발생"을 강제하는 강한 단언 |
| 15 | test/unit/model/test_audit_sink.py:test_repository_audit_sink_requires_tenant_and_request_binding | 상동 패턴(ValueError) | 스캐너 오탐 |
| 16 | test/unit/runtime/test_tick_maintenance.py:test_sweep_failure_never_propagates | `_run(...)  # 예외가 새어나오면 이 테스트가 실패한다` | "no raise" 관용구, 명시적 |
| 17 | test/unit/test_live_e2e_harness_contract.py:test_reset_accepts_the_dev_database | `reset.guard_dsn(...)` no assert | docstring: "양성 대조 — 위 거부가 전부 거부가 아님을 보인다" — **의도된 양성 대조 테스트**(바로 위 거부 테스트의 짝) |

**결론**: 17건 중 5건은 **스캐너 오탐**(커스텀 assert 헬퍼 3 + try/except/else raise 패턴 2).
나머지 12건은 이 레포의 "함수 호출 후 예외 없음 = 통과" 관용구이며, 이 자체는 안티패턴이
아니라(양성/음성 경계 테스트로 반복 사용됨) 그 중 **#3(interrupt_becomes_an_approval_row)이
docstring 대비 실제로 약하다** — 상태 전이 자체를 확인하지 않는다. 뮤테이션으로 검증함(§7).

**"empty + no positive control" 175개 파일**은 표본만 확인(§3에서 겹치는 파일 다수 다룸).
전수 목록은 방법론상 위양성이 매우 높다(예: `test_clean_arch_boundaries.py`, `test_harness_selfcheck.py`
같은 핵심 센서도 이 목록에 있으나 실제로는 살아있는 강한 센서임 — §3에서 실측).

## 3. T-2 실명한 센서

**표본 방법**: 정적 스캔이 찾은 64건의 "레포 열거"(rglob/glob/walk/iterdir) 테스트 함수 중,
`test/harness/`·`test/security/`의 대표 파일 10개를 전문 읽었고, 그중 2건은 실제 pytest
뮤테이션으로, 나머지는 소스 코드 검토 + (필요 시) 직접 import 해 내부 헬퍼를 호출하는
방식으로 검증했다.

### 3.1 확정 발견 — `test_app_hardening.py::test_no_debug_or_test_routes_mounted` (실명, 확인됨)

이것이 이번 조사에서 찾은 **가장 심각한 단일 결함**이다. 보안 관련 회귀가드인데 앱 표면의
**약 85%에 대해 실명 상태**다.

**코드** (`test/unit/api/test_app_hardening.py:46-53`):
```python
def test_no_debug_or_test_routes_mounted():
    app = create_app(readiness_probe=lambda: [])
    forbidden = ("/api/test", "/system", "/debug", "/internal/test")
    leaked = [path for r in app.routes if (path := getattr(r, "path", "")).startswith(forbidden)]
    assert leaked == [], f"디버그/테스트 라우트가 표면에 노출됨: {leaked}"
```

**실측** (직접 import해 확인, `create_app()` 그대로):
```
len(app.routes)        = 32   (Route: 4, APIRoute: 7, _IncludedRouter: 21)
len(openapi()['paths']) = 195
openapi 에만 있는 경로 수 = 188
```
`_IncludedRouter`(`fastapi.routing`, 최신 FastAPI/Starlette가 `include_router()`로 넣은
서브라우터를 감싸는 실제 프레임워크 클래스)는 **`.path` 속성이 없다**
(`hasattr(r, 'path') == False`). 그래서 `getattr(r, "path", "")` 는 `""`를 반환하고
`"".startswith(forbidden)` 는 항상 `False` — **21개 서브라우터에 실린 진짜 라우트 188개
전부가 이 검사에서 안 보인다.** `src/infrastructure/api/main.py` 를 보면 실제 기능 라우터
거의 전부(operations·automation·control-plane·finance·grant·pos-webhook·dashboard·
schedule·operation-session 등 21개)가 `app.include_router(create_X_router(...))` 로
등록된다 — 즉 이 테스트가 못 보는 21개가 **거의 모든 실제 기능 표면**이다.

**뮤테이션(§7 #2)**: `main.py`의 `return app` 직전에 `app.include_router(...)` 로
`/api/test/leak-check-MUTATION` 경로를 실제로 등록 → `TestClient` 로 `GET` 해서 **200
{"ok":true}** 확인(진짜로 살아있는 라우트) → `pytest test/unit/api/test_app_hardening.py`
실행 → **4 passed** (문제의 테스트 포함 전부 초록). 원복 후 diff 확인 완료.

**왜 "실수"가 아니라 "실명"인가**: 이 정확히 같은 문제(`app.routes`가 이 레포에서
"157→11"로 보인다)가 **이미 다른 4개 파일에 문서화돼 있다**:
- `test/harness/test_bff_backend_path_parity.py:221` — "`app.routes`를 직접 훑지 마라.
  이 FastAPI 버전은 include된 라우터를 경로가 없는 ..."
- `test/harness/test_list_detail_links_land.py:70` — 동일 경고
- `test/integration/test_onboarding_api_pg.py:401` — "`app.routes` 가 아니라 `openapi()` 를
  본다"
- `test/unit/api/test_plan40_route_gate_coverage.py:76` — "양성 대조 — `app.routes` 는 이
  레포에서 157→11 로 보인 적이 있다. 정본은 `openapi()` 다. 열거가 비면 아래 단언들이
  전부 공허하게 통과한다." (+ `assert len(ops) >= 150` 양성 대조까지 갖춤)

즉 이 교훈은 PLAN_40 감사(2026-08-18) 때 얻어져 **그 이후에 쓰인 파일들에는 전파됐지만**,
`test_app_hardening.py`(PLAN_38 R7, PLAN_40보다 이전)는 **한 번도 되돌아가 고쳐지지
않았다.** "레포 어딘가에 정답이 있다"와 "그 정답이 관련된 모든 소비자에 반영됐다"는
별개라는 것을 다시 보여주는 사례([[sync-list-cannot-count-itself]] 계열).

**영향 범위**: 같은 파일의 다른 3개 테스트(500 안전화·서버측 로깅·접근로그 비밀노출 방지)는
`app.routes` 를 안 쓰므로 문제 없음 — **이 파일 안의 이 함수 하나만** 실명이다.

### 3.2 표본 확인 — 살아있음(양성 대조 있음, 잘 설계됨)

아래는 모두 "레포 열거" 패턴이지만 **직접 읽어 확인한 결과 견고했다** — 대부분
`assert len(...) >= N`/`assert screens, "...비었다..."` 형태의 명시적 반-공허 가드를
갖고 있었다(이 레포가 `register-gaps-as-sensors`/`grep-shaped-conclusions` 교훈을
반복적으로 코드에 새겨 둔 정황):

| 파일 | 무엇을 세나 | 반-공허 가드 |
|---|---|---|
| `test/harness/test_domain_import_order.py::test_ports_does_not_import_entities_at_runtime` | ports→entities 런타임 import 0건 | `assert upward`(entities→ports 실재) + `assert typing_only`(TYPE_CHECKING 예외 실재) 양성대조 2종 |
| `test/harness/test_security_skip_guard.py` | `test/security/*.py` 77개 파일의 skip/marker | `test_the_directory_walk_is_not_vacuous`: `assert len(found) >= 30` 전용 테스트 + `_NOT_IN_SECURITY_GATE` 허용목록 자체의 staleness까지 검사(`test_the_uncollected_list_does_not_outlive_its_files`) |
| `test/harness/test_connection_factory_contract.py` | `src/**/*.py` 커넥션 팩토리 오용 | `assert scanned > 100` + 합성 양성/음성 테스트 2개(`test_the_sensor_actually_detects_the_shape`, `test_builder_calls_are_not_flagged`) |
| `test/harness/test_e2e_kit_liveness_guard.py` | e2e specs/tests 존재 | `assert specs,` + 4개 spec 파일명이 실제 집합의 부분집합인지 검사 |
| `test/harness/test_write_envelope_parity.py` (5개 함수) | 웹 컴포넌트가 공용 훅/판정기를 쓰는지 | 모든 열거에 `assert len(...) >= N, "...공허하다"` 패턴 — 예: `>=2`, `>=10`, `>=100` |
| `test/harness/test_harness_selfcheck.py` (mirror parity) | `.claude` vs `.codex/prompts` 파일 집합 | 실측: claude 19개=codex 19개(파일시스템과 일치 확인). ⚠️ 단, `len>0`류 반-공허 가드는 **없음**(§3.3) |
| `test/security/test_kakao_channel_policy.py::test_the_kakao_driver_still_has_no_production_wiring` | `KakaoNotifyDriver` 참조 0건(의도된 공백 등재) | 공백을 **의도적으로 등재**하는 패턴 — "0건"이 정답인 케이스. `red-gate-hides-defects` 메모리와 정확히 같은 사례 |
| `test/security/test_mcp_sandbox_production_boundary.py::test_sandbox_migration_*` (SQL 내용 검사 3종) | 마이그레이션 SQL 파일 내용 | 파일 자체가 존재해야 `.read_text()`가 성공하므로 구조적으로 반-공허(파일 없으면 FileNotFoundError로 즉시 실패) |
| `test/harness/test_clean_arch_boundaries.py` | domain(159개 .py)·application(65개 .py) 종속규칙 | **뮤테이션으로 CAUGHT 확인(§7 #1)** — 현재는 건강하지만 `scanned > 0`류 가드가 없어 구조적으로 취약(§3.3) |

### 3.3 구조적 취약점(현재는 안 죽었지만 가드가 없음)

두 파일이 "지금은 정상"이지만, 미래에 경로가 바뀌어 대상이 0건이 되어도 **아무 신호 없이
계속 통과**할 수 있는 구조다(이웃 파일들은 이미 이 가드를 갖고 있는데 이 둘만 없음):

- `test/harness/test_clean_arch_boundaries.py` — `_violations()` 가 스캔한 파일 수를
  단언하지 않는다. 자매 파일 `test_connection_factory_contract.py`는 `assert scanned > 100`
  을 갖고 있어 대비된다. **뮤테이션으로 검사력 자체는 확인됨**(§7 #1) — 지금 당장 죽은
  것은 아니고, "한 번의 무해해 보이는 리팩터(예: `_SRC` 경로 상수 오타)로 영원히 공허해질
  수 있다"는 잠재 리스크.
- `test/security/test_mcp_sandbox_production_boundary.py::test_api_and_runtime_do_not_import_host_execution_backends`
  — `src/infrastructure/api`·`src/infrastructure/runtime` 두 디렉터리를 스캔하지만 파일
  수를 단언하지 않는다. 실측: 두 디렉터리 모두 파일이 존재함(구체적 개수는 미측정) —
  당장 위험하진 않으나 같은 패턴.

### 3.4 결론

T-2 표본에서 이 레포의 harness/security 센서는 **전반적으로 이례적으로 성숙**하다 — 열거가
0건이면 위험하다는 교훈이 여러 파일에 코드로 반복 각인돼 있다. 그런데 **바로 그 성숙한
교훈 자체가 전파 실패의 증거를 남긴다**: `test_plan40_route_gate_coverage.py`가 명시적으로
인용하는 "app.routes는 157→11로 보인다"는 교훈이 **같은 레포의 더 오래된 보안 테스트
파일(`test_app_hardening.py`)에는 반영되지 않았다.** 이것이 이번 조사의 핵심 발견이다 —
"센서가 성숙해 보인다"는 "모든 센서가 성숙하다"를 뜻하지 않는다.

## 4. T-3 시연 전용

**대상**: `test/unit/test_demo_*.py` 6개 파일 전문 읽음, `e2e/demo/**`·`e2e/qa/**` 목록화 +
`playwright.{demo,qa,rehearsal,capture}.config.ts` 확인.

### 4.1 `test/unit/test_demo_*.py` 6개 — 전문 읽음

전부 `[[register-gaps-as-sensors]]`·`[[grep-shaped-conclusions]]`류 자기 인용을 코드에
직접 새겨 둔, 이 레포에서 가장 성숙한 축에 속하는 테스트들이었다. 각각 양성 대조를
자체적으로 갖고 있어 "지우라"가 아니라 "분류하라"가 맞는 사례들이다.

| 파일 | 무엇을 지키나 | 시연이 끝나면 무의미해지는가 |
|---|---|---|
| `test_demo_capture_freshness.py` | `제거된 고객 자료` PNG가 현재 UI 셸보다 새로운가 + 중복 스크린샷 탐지 | **부분적**. 대상 디렉터리가 없으면 `pytest.skip`(스스로 은퇴하도록 설계됨, 97-98행) — 다음 데모가 새 날짜 폴더를 쓰면 이 파일은 조용히 무해해진다(영구 실패가 아니라 skip으로 수렴) |
| `test_demo_env_contract.py` | ①`enable_local_run_producer`(공유 로컬-dev 스크립트, 데모 전용 아님) ②`playwright.demo.config.ts`가 `.env` 오염 키를 못박는지 ③DEEPSEEK 모델 별칭 검사 | **혼재**. ①은 제품/로컬-dev 공유 코드라 진짜 회귀도 막음. ②③은 `playwright.demo.config.ts` 파일이 존재하는 한 유효(이 설정 파일 자체가 일회성이 아니라 재사용되는 하네스로 보임 — §D/E에 준하는 위치) |
| `test_demo_seed_business_date.py` | `scripts/seed/seed_franchise_demo.py`의 `seoul_date()` — UTC/KST 타임존 버그 재발 방지 | **예 — 순수 시연 전용**. 파일명 자체가 `retired-customer` 스크립트에 고정. 단, 인코딩된 교훈(타임존 버그가 낮에는 안 보인다)은 일반적이라 재사용 가치 있음 |
| `test_demo_seed_failure_is_loud.py` | 시드 스크립트가 실패를 exit code까지 전파하는가 | **예 — 순수 시연 전용**(같은 스크립트 대상) |
| `test_demo_seed_uses_the_product_path.py` | 시드가 raw INSERT 대신 제품 use case(`submit_manual_check` 등)를 호출하는가 | **예 — 시연 전용이지만 검사 대상(제품 use case 존재 여부)은 실재 제품 코드** — 시드가 삭제돼도 여기서 참조하는 `PostgresOperationsService` 메서드가 존재하는 한 회귀 없음 |
| `test_demo_menu_cleanup.py` | e2e spec들이 심는 메뉴 코드가 리셋 접두사로 전부 걷히는가 | **아니오 — 실질적으로 제품/하네스 회귀 방지**. 대상이 `e2e/**/*.spec.ts` 전체(라이브 제외)라 새 spec이 추가될 때마다 유효하게 재평가됨 |

**결론**: 6개 중 순수하게 "시연이 끝나면 무의미"한 것은 3개(`seed_business_date`,
`seed_failure_is_loud`, 부분적으로 `capture_freshness`) — 전부 `scripts/seed/seed_franchise_demo.py`
1개 파일에 묶여 있다. 이 스크립트가 다음 데모를 위해 새 이름으로 복제되면(예:
`seed_retired-customerro10_demo.py`) 이 3개 테스트는 옛 파일을 계속 가리키며 **점점 무관해지는데
계속 초록**일 것이다(파일이 여전히 존재하므로 skip도 안 됨) — 이것이 유일하게 실질적인
정리 후보다. 나머지 3개는 공유 인프라(`enable_local_run_producer`)나 일반화된 검사
로직(전 e2e spec 스캔)이라 회귀 방지 가치가 지속된다.

### 4.2 `e2e/demo/**` (Playwright, TypeScript — 얕게만 확인)

```
e2e/demo/capture/screens.spec.ts       ← 시연 문서용 스크린샷 30장 캡처
e2e/demo/rehearsal/relay.spec.ts        ← 시연 리허설 쓰기 플로우
e2e/demo/tests/00-preflight.spec.ts .. 13-distinct-labels.spec.ts (14개)
```

`00`~`13` 14개는 이름만 보면 "시연 화면 목록"이지만 내용은 **일반 UI 품질 회귀
가드**다 — `05-no-jargon`·`06-no-contradiction`·`08-legibility`·`10-narrow-widths`·
`11-reachable-and-touch`·`13-distinct-labels` 는 이 레포가 실제로 겪은 결함들
(대비 1.34:1 · SVG `<title>` 잔존 은어 · 잘린 레이아웃 · 터치 타겟)을 잡으려고 만든
**제품 회귀 테스트**다 — 데모 시나리오(`storeos_dev` 실 DB)를 매개로 실행될 뿐, 검사
내용 자체는 시연과 무관하게 유효하다. `capture/screens.spec.ts`는 순수 문서 자산 생성이라
시연 종료 후 가치가 사라진다(§4.1의 `capture_freshness`와 쌍을 이룸).

🔒 **메타 발견 — 내가 거의 오판할 뻔한 자리**: `screens.spec.ts:585-586`에서
`.catch(() => false)`/`.catch(() => undefined)` 스웰로우 패턴을 grep으로 찾아 "아직 안
고쳐진 결함"이라고 결론 낼 뻔했다. **직접 열어 보니 그 두 줄은 실행되는 코드가 아니라
`/* ... */` 주석 블록 안에서 과거 버그를 인용하는 문서였다** — 실제 코드(598행
이후)는 이미 `await expect(feature).toBeVisible()` 로 엄격하게 고쳐져 있었다. grep은
설명과 실행을 구별 못한다는 것을 이 레포가 여러 번 문서화했는데, 내가 똑같은 실수를
할 뻔했다 — §9에 기록.

### 4.3 `e2e/qa/**` — 시연 전용 아님

```
e2e/qa/a11y/axe.spec.ts        ← 접근성(axe-core) 자동 스캔
e2e/qa/api/00-preflight.spec.ts ← QA DB 배선 확인 + 운영 Supabase 미접속 증명 + LLM 스텁 배선
e2e/qa/api/01-idor.spec.ts      ← IDOR(불안전 직접 객체 참조) 보안 테스트
e2e/qa/frontend/smoke.spec.ts   ← 프론트 스모크
```

이름의 "qa"는 "quality assurance"이지 "이 데모용"이 아니다 — `01-idor.spec.ts`는 명백히
일반 보안 회귀 테스트다. **T-3 분류 대상이 아니다**로 판단(제외).

### 4.4 결론

정리 후보로 제안할 만한 것은 `scripts/seed/seed_franchise_demo.py`에 결속된 3개 pytest
파일뿐이다(§4.1). 나머지는 디렉터리 이름("demo"·"qa")이 시사하는 것과 달리 대부분
**제품 회귀 방지 가치가 있는 일반 테스트**였다 — "demo/qa 디렉터리에 있다"와 "시연이
끝나면 쓸모없다"는 이 레포에서 거의 상관관계가 없었다.

## 5. T-4 중복

**방법**: `test/**/test_*.py` 전체에서 **다른 파일에 걸쳐 동일한 함수 이름**을 가진
테스트를 AST로 찾았다(스크립트: 위 ast_scan과 별도 소스, dup_names_out.txt). 33개
이름이 2개 이상 파일에 등장했다. 표본으로 4쌍을 실제로 열어 비교했다.

### 5.1 "같은 이름 = 중복"이 아니었던 사례 (확인함)

| 이름 쌍 | 처음 든 의심 | 실제로 읽어 본 결과 |
|---|---|---|
| `test_business_date_single_source.py` / `test_korea_timezone_single_source.py` (2개 함수 공유) | 이름이 거의 같아 서로 중복 아닐까 | **아니다** — 전자는 웹(TS) 단일출처(`web/lib/business-date.ts`), 후자는 백엔드(Python) 단일출처(`src/domain/services/korea_time.py`)를 검사. 언어 경계 때문에 **하나의 AST 센서가 둘 다 커버할 수 없다**([[sensor-cannot-reach-across-the-boundary]]) — 의도된 분리 |
| `test_grace_period.py::test_a_notice_outside_the_period_is_refused`/`test_a_zero_day_period_is_refused` vs `test_onboarding_config.py`의 동명 함수 | 유예정책을 두 파일이 각자 검사 — 중복 아닐까 | **아니다** — 전자는 도메인 생성자(`GracePolicy(...)`, `InvalidValue` 기대)를 직접 검사하고, 후자는 env 파싱 래퍼(`grace_policy_from_env(...)`)를 검사한다. 특히 `test_a_zero_day_period_is_refused`는 **서로 다른 예외 타입**을 기대한다 — 도메인 쪽은 `InvalidValue`, env 래퍼 쪽은 `RuntimeError`(하한 강제가 `env_int(minimum=1)`에서 먼저 걸리기 때문 — 실제로 `onboarding_config.py:39` 확인함). 각자 다른 실패 지점을 지킨다 — Clean Architecture의 "계층별 독립 테스트" 원칙대로 설계됨 |
| `test_grants_ingest_entrypoint.py` / `test_source_watch_entrypoint.py` (3개 함수 공유: DSN 폴백 금지·service DSN 없으면 거부·entrypoint 파일 존재) | 이름 쌍 나열 후 의심 | **부분적으로 진짜 중복**. `diff`로 대조한 결과 두 파일이 검사하는 안전 속성(service-role DSN 필수·app DSN 폴백 금지·상류 예외 시 비정상 종료)이 **거의 동일한 코드 형태로 각자 손으로 복붙**돼 있었다(§5.2에서 이어짐) |

### 5.2 진짜 중복에 가까운 사례 — entrypoint 안전 계약의 손 복붙

`scripts/` 아래 유사한 배치 진입점 스크립트가 최소 4개 있다: `run_grants_ingest.py`·
`run_law_ingest.py`·`run_okf_ingest_worker.py`·`run_source_watch.py`. 이 중 **2개만**
(`grants_ingest`·`source_watch`) "service DSN 필수 + app DSN 폴백 금지" 계약을 전용
테스트 파일로 갖고 있고, 그 계약 코드는 **공유 헬퍼가 아니라 각 테스트 파일에 독립적으로
재구현**돼 있다(`_DSN_ENV` 튜플부터 시작해 거의 동일한 구조).

**리스크**: (a) 이 안전 계약이 바뀌면(예: DSN 우선순위 규칙 변경) 두 파일을 **둘 다** 고쳐야
하는데 그것을 강제하는 장치가 없다 — 하나만 고치면 다른 하나는 낡은 계약을 계속 통과시킨다.
(b) `run_law_ingest.py`·`run_okf_ingest_worker.py`는 이 패턴의 전용 entrypoint 테스트가
**없어 보인다**(`test/unit/deploy/`에 `test_grants_ingest_entrypoint.py`·
`test_source_watch_entrypoint.py`와 나란한 `test_law_ingest_entrypoint.py`류 파일 부재 확인 —
`ls test/unit/deploy/*.py` 결과에 없음). `test_production_script_entrypoints.py`는 이름이
비슷하지만 **완전히 다른 것**(모듈 import 격리 확인, 2개의 무관한 스크립트 대상)을 검사한다.

⚠️ **미확인**: `run_law_ingest.py`/`run_okf_ingest_worker.py`가 이 안전 속성을 다른 이름의
테스트(예: `test/unit/okf/test_ingest_run_context.py`, `test/unit/deploy/test_backend_deploy_workflow.py`
— 이 두 파일이 해당 스크립트를 참조하는 것은 grep으로 확인)에서 이미 커버하는지는 **깊이
읽지 않았다**. 실제 공백일 수도, 다른 이름으로 이미 커버돼 있을 수도 있다 — 확정 짓지 않음.

### 5.3 `test_the_inventory_is_not_empty` / `test_the_route_inventory_is_not_empty` 류 — 의도된 관용구

7개 파일에 반복되는 `test_the_inventory_is_not_empty`와 2개 파일의
`test_the_route_inventory_is_not_empty`는 **각 파일이 자기 자신의 열거가 공허하지
않은지 검사하는 자기-양성-대조 이름 관용구**다. 내용은 파일마다 다른 대상(스크립트
목록·API 라우트·env 키 등)을 센다 — 이름만 같을 뿐 중복이 아니다. 오히려 이 관용구가
반복된다는 사실 자체가 이 레포의 harness 저자들이 "열거는 반드시 반-공허 가드를 갖는다"는
규율을 **의도적으로 표준화**했다는 증거로 읽힌다.

### 5.4 결론

이름 매칭으로 찾은 33쌍 중 표본 4개를 깊이 읽었고, **3개는 의도된 계층 분리**(중복 아님),
**1개(entrypoint 안전 계약)는 손 복붙에 가까운 진짜 중복 후보**였다. 이 레포에서
"같은 이름 = 같은 것을 두 번 검사"라는 가정은 **적중률이 낮다**(4개 중 1개) — 이름
매칭만으로 중복을 단정하면 안 된다는 것이 이번 조사의 결론이다. 나머지 29쌍은
미검토로 남긴다(§9).

## 6. T-5 영원히 skip

**측정**: `pytest --collect-only`(전체) → **5,265개 수집**(태스크가 제시한 수치와 일치,
증거: 실행 확인). `pytest -m awaiting_impl --collect-only` → **0개**(AGENTS.md의 "2026-08-15
기준 0개" 주장과 일치, 재확인 완료). `pytest -m live --collect-only` → **14개**(항상
`STORE_OS_LIVE_TESTS=1` 없이는 skip — 의도된 opt-in, `test/conftest.py:602-614`의
`pytest_collection_modifyitems`가 명시적으로 처리).

이 환경은 로컬 Postgres(`127.0.0.1:5433/storeos`)와 kp-db(AGE, `127.0.0.1:5432/kp`)
**둘 다 연결 가능**했다(직접 접속 확인) — 따라서 이 세션에서는 PG/KP 관련 skip은
발생하지 않는다. 이는 "이 기계에서" 라는 조건부 진술이다.

### 6.1 확인된 skip 패턴 전수 (conftest 제외, `test/**/*.py` 직접 skip 29건, 파일 24개)

대부분(`*_live.py` 파일 + `test_bizinfo_*`·`test_datagokr_*`·`test_corpus_ingest_live`·
`test_law_ingest_live`·`test_source_watch_live`·`test_supabase_storage`·`test_tavily_searcher`
등)은 외부 API 크레덴셜/서비스 부재 시 우아하게 skip하는, **의도되고 문서화된** 패턴이다.
아래는 그 중 이 기계에서 직접 확인된 것 3건:

| 파일 | skip 조건 | 이 기계에서 | 평가 |
|---|---|---|---|
| `test/unit/runtime/test_executable_digest.py::test_allowlist_rejects_symlinked_source_entries` | `os.symlink()`가 `OSError`를 던지면 skip | **실측: 1개 skip 발생**(증거: `pytest test/unit/runtime/test_executable_digest.py -v` → `2 passed, 1 skipped`) — Windows에서 symlink 생성은 관리자 권한/개발자 모드 필요 | CI(`.github/workflows/backend-tests.yml` 등 전부 `runs-on: ubuntu-latest`, 증거: grep 확인)에서는 symlink가 정상 동작해 이 테스트가 **실제로 실행된다**. 즉 "영원히 skip"이 아니라 "이 플랫폼(Windows 로컬)에서만 skip" — 이 레포 전체가 Windows에서 개발되는 점을 고려하면, **로컬에서는 개발자 전원이 이 보안 관련 검사(심볼릭링크 통한 번들 탈출 차단)의 통과/실패를 한 번도 직접 못 본다**는 것은 사실이나, CI가 유일한 검증 창구로서 실제로 작동한다 |
| `test/unit/test_demo_capture_freshness.py` (전체) | `제거된 고객 자료` 디렉터리 없으면 module-scope skip | 이 세션에선 실행 안 함(§4.1에서 정적으로만 확인) | 의도된 자기-은퇴 설계(§4.1) |
| `test/harness/test_workflow_env_parity.py::test_run_blocks_only_reference_defined_env` | YAML이 dict로 안 읽히면 skip | **실측: 0개 skip**(9 passed, 0 skipped) — 현재 모든 대상 워크플로 YAML이 정상 파싱됨 | 방어적 skip, 현재 미발동 — 문제 없음 |

### 6.2 웹(vitest) 쪽 — CI에서 항상 skip되는 2개 발견

```
web/test-support/manager-briefing.pg.integration.test.ts
  describe.skipIf(process.env.STOREOS_BFF_PG_INTEGRATION !== '1')
web/test-support/manager-degraded.pg.integration.test.ts
  describe.skipIf(process.env.STOREOS_BFF_DEGRADED_INTEGRATION !== '1')
```

`web/package.json`의 `test:unit` 스크립트는 `vitest run`(env 미설정) — 그리고
`STOREOS_BFF_PG_INTEGRATION`/`STOREOS_BFF_DEGRADED_INTEGRATION`는 `.github/` 어디에도
등장하지 않는다(grep 확인, 매치 0건). **즉 이 두 파일의 본문은 CI를 포함한 모든 자동
실행에서 항상 skip된다** — Next BFF → FastAPI HTTP → PostgreSQL 관통 경로를 검사하는
정확히 그 테스트가.

⚠️ 이것은 "몰랐던 결함"이 아니라 **AGENTS.md §C가 이미 명시적으로 문서화한 상태다** —
"A(E2E)도 B(pytest)도 BFF의 업스트림 호출을 실행하지 않는다"고 정확히 이 문제를 적어
두었고, 수동 관통 스모크 절차(§C의 curl/uvicorn 수동 시퀀스)로 메꾸고 있다(2026-08-16에
한 번 실제로 돌려 결함을 잡은 기록 있음). 이 두 vitest 파일은 그 수동 절차를 **자동화된
형태로 준비해 둔 것**으로 보이나, 자동 트리거가 없다는 점에서 Python `live` 마커와
같은 처지다 — 다만 `live`는 AGENTS.md/conftest에 그 존재와 opt-in 방법이 명시돼 있고
이 두 vitest 파일의 opt-in 방법은 코드에만 있고 AGENTS.md 산문에는 언급되지 않는다는
차이가 있다.

### 6.3 결론

"조건이 결코 참이 되지 않는 영구 skip"은 **못 찾았다** — symlink 케이스는 플랫폼
조건부(로컬 Windows만, CI는 통과), workflow-env 케이스는 현재 미발동이지만 논리적으로
가능한 방어적 skip이다. 대신 찾은 것은 **"조건이 사실상 결코 자동으로 참이 되지 않는"
opt-in 게이트 2종류**(Python `live` 14건 — 문서화됨, 웹 `pg.integration` 2건 — 코드에만
게이트가 있고 산문 문서에는 없음)다. 후자를 AGENTS.md §C 근처에 한 줄 추가해 존재를
알리는 것을 제안한다(§8).

## 7. 뮤테이션 결과표

4건 수행(지시된 상한 10건 이내). 전부 `git diff --stat`으로 원복 확인 완료 — 현재 이
4개 파일 모두 diff 없음(재확인, 증거: `git status --porcelain -- <4paths>` → 빈 출력).

⚠️ **왜 4건에서 멈췄나**: 조사 중 이 저장소가 **다른 세션에 의해 활발히 동시 편집되고
있음**을 발견했다(`git status --porcelain -- src/ test/ scripts/` → 30개 이상 파일이
이미 unstaged 상태로 수정돼 있었고, 그중 하나가 하필 다음 뮤테이션 대상으로 고르려던
`src/infrastructure/agents/tick_driver.py`였다 — 백업까지만 뜨고 **편집은 하지 않고
철회**했다, 증거: 아래 표의 "철회" 행). 이후 뮤테이션 대상은 **`git status --porcelain`으로
클린 확인된 파일만** 선택했다. 이 레포 메모리의 "작업 트리는 내 것만이 아니다" 교훈을
실제로 마주친 사례다.

| # | 대상 테스트 | 무엇을 망가뜨렸나 | 결과 | 원복 확인 |
|---|---|---|---|---|
| 1 | `test/harness/test_clean_arch_boundaries.py::test_domain_has_no_outward_or_external_imports` | `src/domain/entities/core.py`에 `import fastapi` 삽입 | **CAUGHT** — `1 failed, 1 passed`, 정확한 위반 경로를 지목하는 메시지 | `git diff --stat` 빈 결과 + byte-diff IDENTICAL |
| 2 | `test/unit/api/test_app_hardening.py::test_no_debug_or_test_routes_mounted` | `src/infrastructure/api/main.py`의 `return app` 직전에 `/api/test/leak-check-MUTATION` 라우트를 실제로 `include_router`로 등록(TestClient로 200 응답 확인 — 진짜로 살아있는 라우트) | **MISSED** — `4 passed`(해당 테스트 포함). `app.routes`가 `_IncludedRouter`(21개, `.path` 속성 없음)를 못 읽어 188/195 경로가 이 검사에서 원천 실명 | `git diff --stat` 빈 결과 + byte-diff IDENTICAL |
| 3 | `test/harness/test_domain_import_order.py` (2개 함수) | `src/domain/interfaces/ports/common.py`에 `from src.domain.entities.core import Tenant` 삽입 | **CAUGHT(2/2)** — `test_every_domain_entry_point_imports_first_without_a_cycle`가 서브프로세스에서 실제 `ImportError`(순환) 재현, `test_ports_does_not_import_entities_at_runtime`가 `common.py`를 정확히 지목 | `git diff --stat` 빈 결과 + byte-diff IDENTICAL |
| 4 | `test/unit/domain/test_automation.py::test_schedule_automation_passes` (+ 부수적으로 `test_schedule_trigger_requires_cron`도 같이 빨개짐) | `src/domain/services/automation.py`의 `validate_trigger_spec`에서 SCHEDULE 분기를 `and not trigger.cron_expr` 없이 무조건 거부하도록 변경 | **CAUGHT(2/2)** — `validate_automation(make_automation())  # no raise` 관용구가 실제로 예외 발생 여부를 검증하고 있음을 확인 | `git diff --stat` 빈 결과 + byte-diff IDENTICAL |
| 철회 | `test/unit/agents/test_interrupt_becomes_an_approval_row.py::test_a_failing_bridge_does_not_kill_the_tick` | (백업만 뜨고 편집 안 함 — 대상 `tick_driver.py`가 다른 세션에 의해 이미 92줄 수정된 상태임을 발견해 안전상 중단) | N/A — 코드 읽기로 대체 검증(§2 재평가: 호출부 구조상 "안 던지면 곧 waiting_approval 유지"가 성립함을 확인, `_stage_pending`의 `except Exception: _log.exception(...)`이 정확히 그 지점) | 편집 자체가 없었으므로 원복 불필요, `git diff --stat` 재확인 |

**총평**: 4/4 실제 뮤테이션 중 **3개 CAUGHT, 1개 MISSED**. MISSED 1건(#2)이 이번 조사
전체에서 가장 심각한 단일 발견이다 — §3.1 참조.

## 8. 처분 제안

| 항목 | 제안 | 왜 |
|---|---|---|
| `test/unit/api/test_app_hardening.py::test_no_debug_or_test_routes_mounted` | **고쳐야 함(실명한 센서) — 최우선** | `app.routes`가 `_IncludedRouter`(21개, 앱 라우트의 대다수)를 못 읽는다. `path := getattr(r, "path", "")`를 `create_app(...).openapi()["paths"]` 순회로 교체하면 즉시 해결된다 — 같은 레포의 `test_plan40_route_gate_coverage.py`가 이미 정확한 패턴(`assert len(ops) >= 150` 양성 대조 포함)을 갖고 있으니 그대로 참고 가능 |
| `test/security/test_mcp_sandbox_production_boundary.py::test_api_and_runtime_do_not_import_host_execution_backends` | **고치면 좋음(예방적 하드닝)** | 스캔 파일 수(`src/infrastructure/api`·`src/infrastructure/runtime`)에 대한 `scanned > 0`류 양성 대조가 없다. 지금은 안 죽어 있으나(§3.3), 이웃 파일(`test_connection_factory_contract.py`)의 `assert scanned > 100` 패턴을 그대로 복사해 넣는 것으로 5분 내 해소 가능 |
| `test/harness/test_clean_arch_boundaries.py` | **고치면 좋음(예방적 하드닝)** | 뮤테이션으로 CAUGHT 확인했으나(§7 #1) 반-공허 가드가 없다. `assert len(list((_SRC/layer).rglob("*.py"))) > 50` 류 한 줄 추가 제안 |
| `scripts/seed/seed_franchise_demo.py`에 결속된 3개 테스트(`test_demo_seed_business_date.py`·`test_demo_seed_failure_is_loud.py`·`test_demo_capture_freshness.py`의 캡처 대상 디렉터리) | **시연 후 정리 검토** | 다음 데모가 새 스크립트/디렉터리 이름을 쓰면 이 파일들은 "실패하며 정리를 요구"하는 대신 "조용히 무관해지며 계속 초록"일 수 있다(스크립트 파일 자체가 존재하는 한 skip되지 않음). 다음 데모 착수 시 이 3개 파일이 여전히 `retired-customer`를 가리키는지 재확인 제안. **단, 삭제 시점은 사용자/PM 판단**(청춘로 커피 등 파일럿이 진행 중이면 이 스크립트가 계속 쓰일 수도 있음 — `docs/plans/PLAN_25` W8/W13 파일럿 현장 확인과 연동) |
| `test/unit/deploy/test_grants_ingest_entrypoint.py` / `test_source_watch_entrypoint.py`의 "service DSN 필수 + app DSN 폴백 금지" 계약 | **리팩터 검토(중복 제거)** | 거의 동일한 안전 계약이 손 복붙돼 있다. 공유 `pytest.fixture`나 파라미터화된 공통 테스트로 뽑아 `run_law_ingest.py`·`run_okf_ingest_worker.py`까지 같은 계약으로 확장하는 것을 제안 — 단, 두 스크립트가 이미 다른 이름으로 커버돼 있을 수 있어(§5.2 미확인) **먼저 확인 필요** |
| `web/test-support/manager-briefing.pg.integration.test.ts` / `manager-degraded.pg.integration.test.ts` | **유지 + 문서 갱신** | 삭제 대상 아님 — BFF 관통 검증의 유일한 자동화 형태다. `AGENTS.md` §C(수동 스모크 절차) 근처에 "이 두 vitest 파일로도 같은 것을 자동화된 형태로 opt-in 가능하다"는 한 줄 추가를 제안(현재는 코드에만 있고 산문 문서에 없음) |
| `test/unit/runtime/test_executable_digest.py::test_allowlist_rejects_symlinked_source_entries` | **유지** | CI(ubuntu-latest)에서 정상 실행·통과함을 확인. 로컬 Windows에서만 skip — 플랫폼 한계이지 결함이 아님. 조치 불필요(선택: WSL/개발자모드 안내를 skip 메시지에 추가하면 친절하지만 필수는 아님) |
| T-1의 "no raise" 관용구 테스트 12건(§2) | **유지** | 뮤테이션(#4)으로 이 관용구 자체가 살아있음을 확인했다. 개별 정독 결과 대부분 docstring이 "무엇을 왜 안 던져야 하는가"를 명시하고 있어 유지 권장. 다만 신규로 이 관용구를 쓸 때는 `test_authz_membership_scope.py`가 이미 자기 실수를 문서화한 것처럼(예시 값이 기본값과 겹치지 않는지) 주의 필요 |
| T-1의 `_assert_exact_fields`/try-except-else 스캐너 오탐 5건 | **조치 불필요(내 스캐너 한계)** | 실제로는 강한 단언이다 — §0/§9 참조. 다만 이 레포가 원한다면 커스텀 assert 헬퍼 이름 관용구를 `assert_`가 아니라 `_assert_`로 통일해 온 것 자체는 문제 없음(내 도구의 인식 문제였을 뿐) |
| 나머지 T-4 후보 29쌍(§5) | **미착수 — 표시만** | 표본 4개 중 3개가 오판이었던 점을 고려하면 나머지도 개별 확인 없이 중복으로 단정하면 안 된다. 후속 조사 필요 시 §5.2와 같은 방식(diff 대조)을 권장 |

🔒 위 표 중 **어느 것도 이 세션에서 실제로 고치지 않았다** — 지시(진단만, 파일 영구
수정 금지)에 따름. `test_app_hardening.py` 건은 보안 관련이라 우선순위가 가장 높다고
판단해 별도로 사용자에게 강조한다.

## 9. 내가 틀렸을 수 있는 자리

1. **표본 편향 — 내가 읽은 것은 "이름이 흥미로운" 파일들이다.** T-2의 64건 중 10건,
   T-1의 175개 파일 중 극소수만 실제로 읽었다. 나머지 대다수는 harness/security의
   전반적 성숙도로 미루어 "아마 건강할 것"이라고 **추정**했을 뿐 개별 확인은 못 했다.
   `test_app_hardening.py` 사례처럼 "오래됐고 한 번도 안 갱신된" 파일이 더 있을 수
   있다 — 특히 이번에 못 본 `test/unit/api/` 나머지 파일들, `test/integration/`의
   PG 테스트 다수(시간 예산상 스킵).

2. **T-4(중복) 결론이 표본 4개에 강하게 의존한다.** "이름이 같아도 대개 중복이 아니다"는
   결론은 29쌍 중 4쌍만 읽고 낸 것이다. 4개 중 1개(entrypoint 쌍)가 진짜에 가까웠다는
   것은 **25%가 진짜일 수 있다**는 뜻도 된다 — 표본이 작아 이 레포 전체에 대한 비율로
   일반화하면 안 된다.

3. **`test_mcp_sandbox_production_boundary.py`·`test_clean_arch_boundaries.py`의
   "구조적 취약점" 판정은 뮤테이션 없이 코드만 읽고 내렸다**(clean_arch는 뮤테이션했지만
   "가드가 없다"는 관찰 자체는 정독 기반). "현재는 안 죽었다"는 실측(파일 개수 확인)이지만,
   "미래에 죽을 수 있다"는 추론이지 재현이 아니다.

4. **grace_period 예외 타입 차이(`InvalidValue` vs `RuntimeError`)에 대한 내 설명**
   (`env_int(minimum=1)`이 먼저 걸린다)은 `onboarding_config.py` 소스를 읽고 추론한
   것이지 **직접 실행해 확인하지 않았다.** 논리적으로는 맞지만 실증하지 않았다.

5. **동시 편집 중인 레포에서 조사했다.** `git status`에 30개 이상 파일이 unstaged로
   잡혀 있었다 — 이는 다른 세션(또는 사용자)이 지금 활발히 작업 중이라는 뜻이다.
   내가 읽은 파일 중 일부(`test/unit/domain/test_runtime_contracts.py`,
   `test/unit/test_demo_capture_freshness.py`, `test/unit/test_demo_seed_failure_is_loud.py`,
   `test/harness/test_business_date_single_source.py`, `test/harness/test_contract_enum_label_parity.py`
   등)는 **이 순간 diff가 있는 상태**였다 — 내가 읽은 버전이 곧 커밋될 최종본과 다를 수
   있고, 그 diff 내용 자체를 내가 검토하지는 않았다(무엇이 바뀌는 중인지는 안 봄).
   T-1/T-3 섹션의 판정은 "내가 읽은 시점의 스냅샷"에 대한 것이지, 이 대화가 끝난 뒤의
   최종 상태를 보증하지 않는다.

6. **T-5의 "웹 pg.integration 2건이 CI에서 항상 skip된다"는 결론은 `.github/` grep
   0건에 의존한다.** 이 레포가 이미 문서화한 `[[grep-shaped-conclusions]]` 교훈을
   내가 여기서 완전히 피했다고 장담할 수 없다 — 예를 들어 이 env 변수가 워크플로
   파일이 아니라 GitHub 저장소의 **Environment/Secret 설정**(콘솔에만 있는)으로
   주입될 가능성은 grep으로는 안 보인다. 다만 `test:unit` 스크립트 자체가 env를
   안 넘기므로 CI가 그 스크립트를 그대로 부르는 한 이 가능성은 낮다고 판단했다 — CI
   워크플로 YAML의 실제 실행 커맨드까지는 확인했으나(`web-quality`류 job), env 주입을
   콘솔 secret 목록까지 뒤져 확인하지는 못했다(권한 밖).

7. **"의도된 관용구"라는 판정에 내 자의가 섞여 있다.** T-1의 12개 "no raise" 패턴을
   "의도적"이라고 분류한 근거는 주로 **docstring/주석의 존재**였다 — 이 레포 저자가
   실제로 그렇게 의도했는지, 아니면 나중에 정당화하는 주석을 붙인 것인지는 코드
   고고학(git blame)으로 확인하지 않았다. 4번 뮤테이션(automation.py)으로 이 관용구
   "군(群)" 중 1개 사례가 살아있음을 실증했을 뿐, 12개 전부를 실증한 것은 아니다.

8. **웹(vitest 163개)·Playwright(55개) 전체에 대해서는 AST급 정밀도로 보지 못했다.**
   grep 기반 얕은 훑기만 했고(§4.2의 근접 오판 사례가 그 위험성을 보여준다), TypeScript
   전용 정적 분석 도구(예: ts-morph)를 쓰지 않았다. T-1/T-2에 해당하는 웹 버전 결함이
   더 있을 수 있으나 이번 조사 범위 밖으로 남긴다.

9. **`red-gate-hides-defects`급 "뒤에 있어서 실행된 적 없는" 케이스를 능동적으로
   찾지는 않았다.** 즉 "이 테스트 앞의 fixture/셋업이 매번 조용히 죽어서 본문이
   collection 이후 한 번도 진짜로 실행되지 않는" 유형은 이번 스캔 방법(assert 개수
   세기, skip 카탈로그)으로는 원천적으로 못 잡는다 — 그 유형은 실제 실행 로그(각
   테스트의 setup/teardown 타이밍)를 대조해야 하는데, 전체 스위트를 돌리지 않기로
   한 결정(HARNESS_PROTOCOL 준수)과 상충해 이번에는 다루지 않았다.
