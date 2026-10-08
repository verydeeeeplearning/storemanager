# Phase 2 후속 목록 (Phase 2 마무리 때 PLAN_70 Notes로 옮긴다)

## 웹 W1~W6
- `e2e/specs/mon-02-margin.md:4`가 삭제된 `test/e2e/test_mon02.py`를 인용한다(C2 후속).
- 소유자 확인: B9 `traceLabel`(/support '오류 참조' 줄 계획), A9 캠페인 계열 BFF(UI 부착 계획), D4 `margin-trend` BFF(PLAN_68B U09 재사용 계획, 계획서에 복원 각주 있음), `manager-bff.ts`의 `'campaign-manual-result'` 종류와 검증기(소비자 없어짐, PLAN68 인접).
- BFF 고아가 된 백엔드 route: `GET /v1/growth/campaigns/{id}/observations`, `POST .../manual-result-attestations`, `GET .../dispatch-preview`, `GET /v1/customer-cases/{id}`, `GET /v1/incidents/{id}`. routes 결정(P2-Q9)은 dispatch-preview만 지우고 나머지는 유지.
- W5의 `activeStaffTab` 삭제가 깊은 화면 센서를 우연히 통과시키던 문자열을 없앴다. `d6030fd7`에서 `_REACHED_OTHERWISE` 등재로 고침.

## 웹 GS
- `REMAINING_WORK_20260906.md`의 `[web-wire-7]` 체크박스: 소유자 확인 뒤 변경.
- 대응 시험이 사라진 보증: 구 동의 UI 흐름 4개(구 프로토타입 전용), `/schedule` 자동 실행 금지 문장, `/grants` 외부 제출 금지 e2e 단언. 새 셸 화면에 같은 경계 문구가 필요한지 확인.
- `web/app/api/incidents/route.ts`의 GET 핸들러: 호출처 없음(같은 파일에 POST가 있어 남김).
- `globals.css`의 RunInspector 계열 규칙 11개와 `.dossier-room`: 소스 사용 0건(선택 정리).
- `/settings/policy` 모델 비용 카드는 e2e mock에서 '집계 없음'으로 보임(서버측 mock 훅 없음).
- `TECH_SPEC.md`의 'web/, 106 파일' 수치는 낡음(범위 밖).
- 커밋 꼬리말: 웹 subagent는 `Claude Sonnet 5.5`로 서명(실제 작성 모델).
- GS-1~GS-4 중간 커밋은 GS-5 전까지 e2e spec과 맞지 않음. 되돌릴 때 GS-5까지 함께.
- AGENTS.md:98 갱신 완료(`649b8420`).

## Python PB (C7a, C1c, C3, C6, C7b)
- C7a 새 보안 시험은 변이 9종(M1~M9)에서 모두 실패를 확인함.
- `p2-manifest-routes.md:316`이 `fold_consent_events` 등을 '공유라서 지우지 않음'으로 적었으나 C1c가 지움(governance 3개 파일이 import하지 않음). 라우트 명세의 해당 문장은 낡음.

## Python PC (C8a~C13, B7b, B7c)
- C11 보안 시험 4개(역할 거부, 거절 시 쓰기 없음, 타 테넌트 거부, 점장 거부)가 재던 규칙은 운영 경로에서 `test/integration/test_hq_work_plan_authoring_pg.py:268`(staff·store_manager 403, 테넌트 경계)과 `:292`(중간 실패 시 전체 롤백)가 잰다. 다만 이 시험들에는 security 표시가 없다.
- 다음 작업으로 넘김: `RegionData`·`WeatherData`(B7h와 같이, SPEC 606-607행 개정), B7n과 `InFlightSessionPort`(같은 커밋), `DeclarationDistributionPort.record`·`known_targets`(소비자 사라짐), 고아 후보 `ReviewJob`·`ExecutorRequired`.
- 고칠 수 없는 기록: `0105_declaration_distribution.sql:8` 주석이 지운 시험 파일을 인용(migration은 고치지 않음).
- 이미 있던 문서 불일치: `TECH_SPEC.md` 포트 표 일부, PLAN_27이 인용하는 `test/unit/kernel/test_run_budgets.py` 없음, PLAN_28의 `VersionSnapshot` 없음.
- 도구 차이: 전역 `ruff` 0.15.0과 `uv run ruff` 0.15.20의 결과가 다름. 프로젝트 기준은 `uv run`.
- 센서 현재값: use case 38개(REG 하한 `>= 30`), 미배선 use case 3개, 어댑터 없는 포트 1개(`LaborerOutsourcingPort`).

## 인프라 PD1 (B1~B6h, 14커밋)
- 종합: 7,649 passed, 3 failed(기준선), mypy 704 files 이슈 없음. kp-db가 없어 임시 컨테이너(127.0.0.1:55470)로 AGE·at-rest 시험을 실행하고 지웠다.
- B6b (b)부 `decrypt_at_rest`, `read_source_document`: 감사 열람 경로 가능성 때문에 남김(사용자 확인 필요).
- B5 `PolicyProviderPort`: 운영 구현 `PostgresPolicyProvider.snapshot_for(identity, *, capability)`가 포트 시그니처와 달라 `_PORTS_WITHOUT_AN_ADAPTER`에 측정한 사유로 등재. 포트를 고칠지 지울지는 계약 결정(Phase 4 후보).
- B4: 운영 dossier 취소 경로(`api/grants.py::cancel_dossier`)의 '취소 후 예약 거절', '취소 대 완료 경쟁' 시험 공백. Phase 3에서 운영 경로 시험을 쓴다(D-52 후보).
- B6c: `src`에서 게이트웨이를 우회하는 `init_chat_model` 직접 호출을 막던 센서가 사라짐(현재 호출 0건). Phase 4에서 `src` 전체 금지 센서를 둔다(D-53 후보).
- 고아 후보: `BillingPeriodChargeInput.to_recurring_charge_kwargs`, `ActorScopeViolationError`, `StoreOsContext.actor`.
- P-a: `_injection_policy`는 비해시 값에서 `TypeError`(운영에서 닿지 않음).
- MCP: B7a는 인바운드 서버만 지웠고, reviewed MCP 실행 경로(`mcp/secure_runtime.py`, `langchain_mcp_adapters`)는 남음. `pyproject.toml`의 `mcp` 직접 의존은 이 경로가 간접으로 쓰므로 B9에서 지우지 않는다.

## 인프라 PD2 (P-b~B7p, 고아 정리, 13커밋)
- 종합: 7,551 passed, 3 failed(기준선), mypy 699 files 이슈 없음.
- SPEC `law_ref_fetch` 개정 문단 누락은 별도 커밋으로 보완.
- `.env.example`에서 `DATA_GO_KR_API_KEY`, `TOSSPLACE_ACCESS_TOKEN`, `CODEF_ACCESS_TOKEN`, `NTS_SERVICE_KEY` 삭제(B7e~B7g). `e2e/qa/harness.ts`의 `BLOCKED_ENV`는 방어 목록이라 남김.
- 남은 연쇄 후보: `ActorRole`, `Autonomy`, `AutonomyDecision`, `ExecutionKind`, `ActorId`(`domain/agents/value_objects/`, `src` 소비자 0, 자기 시험만). `DriverRequest.exact_json_numbers`와 POST 옵션(범용 전송 옵션이라 남김), `require_channel_allowed`·`KAKAO_CHANNEL`(명세가 남기라 함), `BusinessRegistrationCheck`(PLAN_48 D5 존치).
- B7m: 운영 구현 `spans_for_documents`의 tenant 조건(다른 테넌트가 같은 문서·쪽을 인용해도 재승인 대기로 올라오지 않음)을 직접 재는 시험 공백. Phase 3에서 PG 보안 시험을 쓴다(D-54 후보).
- `DeclarationDistributionPort.record`는 `src` 호출자 0, PG 시험 5곳만 부름(남김).

## 플래그·scripts DG (10커밋)
- 종합: 7,527 passed, 3 failed(기준선). `PROACTIVE_ALLOW_TENANT_WIDE` 읽기 삭제는 워커 기본값 False 그대로라 동작 변화 없음.
- `test_env_key_parity`의 `_DEAD_DOCUMENTED_KEYS_AWAITING_HUMAN_DECISION`을 빈 집합으로 비움.

## DB (395fad3c, a04550a4)
- 0177이 표 6개(`messages`, `sessions`, `break_glass_grants`, `tax_review_packages`, `sales_snapshots`, `payment_obligations`)와 sandbox v1 함수 5개를 DROP. 행 수 가드(`row_security = off`, 행이 있으면 55000).
- 로컬 dev DB(`storeos_dev`) 행 수: 6개 표 모두 0.
- 사람이 할 일: hosted DB 적용 전 superuser 또는 BYPASSRLS 역할로 6개 표 행 수 확인. 가드가 hosted migration 역할에서 동작하는지 미확인.
- 보존 브랜치의 `0177_manager_round_head_runtime_repin.sql`과 번호가 겹침. 그 브랜치를 합치면 번호 정리 필요.
- 남긴 것: `rendered_results`(B6f), `heartbeat_sandbox_execution_v2`, inner model replay, `pos_connections`·`review_connections`·`telemetry`, `labor_calcs`.
