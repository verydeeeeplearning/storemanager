# 프로덕션 가동까지 남은 작업 · 전수 목록

> 🔴 **2026-09-04 정정 — GCP 계정을 바꾼다.** `retired-operator@example.invalid` 의 토큰이 죽어
> `retired-project` 에 접근할 수 없다. 사용자 결정으로 새 계정에 새 프로젝트를 세운다.
> 아래 표의 GCP 관련 항목은 **새 프로젝트 기준으로 다시 읽어야 한다.** 옮기는 절차와
> 다시 해야 하는 일의 정본은 `docs/operations/GCP_ENVIRONMENT_STATUS.md` 다.
>
> ⚠️ 계정과 무관한 항목(LAB-01 서명·Identity Toolkit 권한·웹 인증 교체)은 그대로 남는다.

**작성** 2026-09-03 · **근거** 전부 이 날짜에 실측한 값이다. 추정에는 그렇다고 적었다.

---

## 0. 한 줄 결론

**인프라는 거의 다 섰다. 앱이 뜨지 못하는 이유는 셋이고, 그중 둘은 코드가 아니라 결정이다.**

```
✅ 섰다        GCP 프로젝트 · 네트워크 · Cloud SQL · GCE · 레지스트리 · 이미지 3종
               Identity Platform · Secret 컨테이너 22 · Cloud Run 서비스 4 · Job 9
🔴 못 뜬다     env 7개 누락 · 시크릿 15개 비어 있음 · MCP/샌드박스 백엔드 부재
```

---

## 1. 차단 사슬 · 무엇이 무엇을 막는가

```
[A] env 7개가 Terraform 에 아예 없다
      └→ APP_ENV=prod 에서 조립이 거부된다. 시크릿을 다 채워도 뜨지 않는다.

[B] MCP_ENABLED=true 인데 MCP 서버 진입점이 SystemExit 를 던진다
      └→ 서버를 배포할 수 없다 (PLAN_45 Phase 5 배선 필요)

[C] SANDBOX_ENABLED=true 인데 실행 백엔드가 정해지지 않았다
      └→ 🔴 코드로 풀리지 않는다. 공급자 결정이 선행된다.

[D] 시크릿 15개에 값이 없다
      └→ 그중 5개는 진짜 자격증명이라 회전이 선행된다.

[E] Cloud SQL 이 사설 IP 전용이다
      └→ 데이터 이전을 로컬에서 못 돌린다. VPC 안에서 실행해야 한다.
```

**[A]가 가장 먼저다.** 나머지를 다 풀어도 [A]가 남으면 앱은 뜨지 않는다.

---

## 2. 작업 목록

### 그룹 1 · 앱이 뜨는 데 반드시 필요한 것

| # | 작업 | 담당 | 크기 |
|---|---|---|---|
| 1.1 | **누락 env 7개를 Terraform 에 더한다** | 나 | 반나절 |
| 1.2 | **시크릿 15개 처리** (아래 §3 참조) | 나 + 사용자 | — |
| 1.3 | **`MCP_ENABLED`·`SANDBOX_ENABLED` 를 어떻게 할지 정한다** | 사용자 결정 | — |
| 1.4 | Cloud Run 재적용 후 실기동 확인 | 나 | 1시간 |

**1.1 의 누락 목록** (`grep` 으로 Terraform 전체에서 0건 확인)

```
RUNTIME_CANARY_SALT_VERSION        canary 재조정에 필요
SANDBOX_EXECUTION_PROFILES_JSON    샌드박스 실행 프로필
TICK_OUTBOX_DISPATCHER=http        prod 는 http 를 요구한다
RUNTIME_ARTIFACT_MANIFEST_JSON     실행 아티팩트 매니페스트
SANDBOX_CONTROL_CREDENTIAL_REF     샌드박스 제어 자격증명 참조
SANDBOX_ALLOWED_SECRET_REFS_JSON   샌드박스가 쓸 수 있는 시크릿 목록
SERVICE_VERSION                    매니페스트 검증이 함께 읽는다
```

⚠️ 이 중 넷이 샌드박스 관련이다. 샌드박스를 끄기로 하면 그만큼 줄어든다.

---

### 그룹 2 · MCP (도구 확장)

| # | 작업 | 담당 | 크기 |
|---|---|---|---|
| 2.1 | MCP 서버 진입점을 composition root 위에 배선한다 | 나 | 1일 |
| 2.2 | MCP 서버를 Cloud Run 서비스로 세운다 | 나 | 반나절 |
| 2.3 | `mcp-manifest-json` 을 조립해 넣는다 | 나 | 1시간 |

**왜 막혀 있는가.** `src/infrastructure/agents/mcp/server.py:main()` 이 스스로 죽는다. (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)

```python
raise SystemExit("MCP 서버 진입점은 아직 배선되지 않았습니다(PLAN_45 Phase 5)...")
```

미완성이 아니라 **의도적 거부**다. 도너 코드의 자체 DSN 경로에 `tenant_id` 개념이 없어서
DB RLS 를 지나지 않고, 체크포인터 규약(`{tenant_id}:{run_id}`)도 다르다. 조립 가능한
표면(`create_server(store=...)`·`register_tools`)은 그대로 두고 진입점만 막아 뒀으므로,
테넌시를 아는 store 를 넘기는 배선을 쓰면 열린다.

🔒 **MCP 를 꺼도 도구 호출은 된다.** 주 경로는 인프로세스 도구다
(`container.online_tools` = 조회 + 신호 + 커널 도구, LangChain `bind_tools`).
MCP 는 도구를 **늘리는** 수단이고 두 경로 모두 `ToolPolicyGateway` 를 지난다.

---

### 그룹 3 · 샌드박스 (코드 실행)

**2026-09-03 결정 · D63-05 · 산정 불가가 해소됐다.** 종전에 *"공급자 결정이 선행된다"* 고
적었으나, 규약을 전수로 읽어 보니 **선택할 공급자가 애초에 없었다.**

🔴 **`/v1/*` 다섯 엔드포인트는 업체 규약이 아니라 우리 규약이다.** 근거가 셋이다. 첫째,
요청과 응답마다 `request_digest` 를 대조하고 불일치를 계약 위반으로 던진다. 둘째,
`artifact_ref` 형식이 테넌트·실행 식별자에 묶인 자체 형식이다. 셋째, 복구 상태기계가
`not_found`·`created`·`executing`·`executed`·`torn_down` 다섯이다. 어느 상용 서비스도 이것을
말하지 않으므로, **업체를 고르든 말든 제어 서비스는 우리가 쓴다.** 따라서 결정 항목은
"공급자" 가 아니라 "격리를 무엇으로 얻는가" 였다.

⚠️ 한 조항이 선택지를 좁힌다. `_execution` 이 `stdout`·`stderr`·`output`·`content` 키를
응답에서 발견하면 `sandbox_inline_output_forbidden` 을 던진다. 즉 **출력을 응답에 실을 수
없고 참조만 돌려줘야 하므로** 오브젝트 스토리지가 전제다. 그 스토리지는 MCP 가 요구하는
것과 같으므로 GCS 어댑터 하나가 둘을 함께 푼다.

**채택: Cloud Run Job 을 실행 엔진으로 쓴다.** 작업공간 수명주기가 Job 실행 1건에 그대로
대응하고, 놀 때 비용이 0 이며, 실행 시점 argv 재정의를 공식 문서가 보증한다. 대안은
GKE Sandbox 와 GCE + Firecracker 자체 운영인데 둘 다 상시 비용과 운영 부담이 크다.

```
store-os-sandbox-control   (Cloud Run 서비스)
  POST   /v1/workspaces                원장에 created 기록, workspace_id 발급
  POST   /v1/workspaces/{id}/execute   Job 실행(argv 재정의) → 완료 대기
                                       → 출력을 GCS 에 쓰고 참조만 반환
  DELETE /v1/workspaces/{id}           torn_down 기록
  GET    /v1/executions/by-request/{r} 원장 조회 (복구 경로)

store-os-sandbox-runner    (Cloud Run Job)
  실행마다 새 컨테이너. 실행 간 상태를 공유하지 않는다.
```

| # | 작업 | 담당 | 크기 |
|---|---|---|---|
| 3.1 | GCS 산출물 쓰기 | 나 | 그룹 5 의 GCS 어댑터와 **공유** |
| 3.2 | 제어 서비스 5개 엔드포인트 + 요청 원장 | 나 | 2일 |
| 3.3 | Job 트리거·완료 대기·출력 수집 | 나 | 1일 |
| 3.4 | Terraform 배선 + 계약 테스트 | 나 | 반나절~1일 |

🔴 **핵심 난이도는 멱등성이다.** 어댑터가 `Idempotency-Key: {request_id}:{operation}` 을
보내는데 **Job 실행은 멱등이 아니다.** 재시도가 코드를 두 번 실행하면 안 되므로, 원장이
"이 요청은 실행을 이미 제출했다" 를 먼저 기록하고 그 다음에 Job 을 띄우는 순서를 지켜야
한다. 순서를 뒤집으면 기록 전에 죽은 실행이 재시도 때 다시 돈다.

⚠️ 아직 재지 못한 것이 셋이다. Job 콜드 스타트가 `timeout_ms`(기본 120초) 안에 드는가,
동시 실행 상한이 테넌트 수를 감당하는가, 그리고 위 멱등성 순서가 실제 장애 주입에서
버티는가. 셋 다 실행 없이는 답이 나오지 않는다.

---

### 그룹 4 · 시크릿과 키 회전

| # | 작업 | 담당 | 크기 |
|---|---|---|---|
| 4.1 | 🔴 **노출된 자격증명 회전** | **사용자** | 1~2시간 |
| 4.2 | 회전된 값을 Secret Manager 에 넣는다 | 사용자 | 30분 |
| 4.3 | DSN 3종 조립 (IAM 인증 형식) | 나 | 반나절 |
| 4.4 | `.env.bak.20260815` 추적 해제 | 나 (회전 뒤) | 10분 |

정본은 `docs/runbooks/key-rotation-20260815-leak.md` 다. 실제 회전 대상은 16건이고,
공개 설계된 값 다섯 묶음은 대상이 아니다.

---

### 그룹 5 · 인증 (PLAN_63)

| # | 작업 | 담당 | 크기 |
|---|---|---|---|
| 5.1 | Identity Platform 콘솔에서 OIDC 공급자 둘을 **code flow** 로 바꾸고 시크릿 입력 | 사용자 | 15분 |
| 5.2 | 구글·애플 공급자 추가 | 사용자 | 15분 |
| 5.3 | 공급자 5종 실로그인 확인 (`Q63-01` 닫음) | 나 | 1시간 |
| 5.4 | ✅ 백엔드 인증 어댑터 교체 (Phase B) | 나 | 완료 2026-09-04 |
| 5.4a | 🔴 Identity Toolkit 쓰기 권한을 api·worker 에 붙인다 | 나 | 30분 (아래 주의) |
| 5.5 | 웹 인증 교체 (Phase C) | 나 | 2일 |
| 5.6 | ✅ 스토리지를 GCS 로 (Phase D) — 실버킷 왕복 1회만 남았다 | 나 | 대부분 완료 |
| 5.7 | Supabase 잔재 제거·프로젝트 폐기 (Phase E) | 나 + 사용자 | 1일 |

🔴 **5.4a 는 5.5 보다 먼저다.** Identity Toolkit `accounts:update` 는
`firebaseauth.users.update` 권한을 요구하는데(2026-09-04 공식 문서 확인) 서비스 계정
어디에도 붙어 있지 않다. 없으면 **가입은 성공한 것처럼 보이고** 다음 토큰부터 소속이 비어,
사용자는 로그인은 되는데 모든 요청에서 막힌다. 그 실패는 인가로 보이므로 IAM 을 의심하기까지
오래 걸린다.

⚠️ 그 권한을 담은 **사전 정의 역할 id 는 확인하지 못했다.** 이 기계의 gcloud 자격증명이
만료돼 라이브 조회를 못 했고, 틀린 역할 id 는 `terraform apply` 전체를 거부시키므로 추측해
넣지 않았다. 자격증명이 있는 자리에서 확인한 뒤 `modules/identity` 에 넣는다. 그때
`test_the_membership_write_still_lacks_its_iam_grant` 가 빨개지고, 그 센서를 지우면 된다.

⚠️ **5.5 는 예상보다 크다.** 웹 이미지가 빌드 시점에 `NEXT_PUBLIC_SUPABASE_URL` 을
요구한다(Next.js 가 번들에 굽는다). 지금은 자리표시자로 넘겼고, Phase C 가 이 결합을
끊어야 한다.

⚠️ **`Q63-04` 가 5.5 를 더 늘린다.** 카카오는 이메일 필수 동의에 비즈 앱 심사를 요구하고
사용자가 보류했으므로, 이메일 없이 들어온 사용자를 잇는 경로를 따로 만들어야 한다.

---

### 그룹 6 · 데이터 이전 (PLAN_62 Phase 7)

| # | 작업 | 담당 | 크기 |
|---|---|---|---|
| 6.1 | Cloud SQL 에 마이그레이션 106개 + 계약 2개 적용 | 나 | 1시간 |
| 6.2 | 🔴 **RLS 우회 가능 여부를 실측한다** | 나 | 30분 |
| 6.3 | `--dry-run` 으로 사전 점검 | 나 | 30분 |
| 6.4 | 실제 이전 실행 | 나 | 1~2시간 |

**6.2 가 왜 위험한가.** 이 스키마는 표 173개가 **전부** `FORCE ROW LEVEL SECURITY` 다.
우회하지 못하는 역할로 읽으면 정책이 행을 걸러 내고, 그 결과는 오류가 아니라 **빈 결과**다.
즉 이전이 성공을 보고하면서 데이터가 사라진다.

⚠️ Cloud SQL 은 진짜 superuser 를 주지 않고, 공식 문서가 `cloudsqlsuperuser` 의
`BYPASSRLS` 보유 여부를 **명시하지 않는다.** 그래서 스크립트가 대상 쪽 경로를 **측정해서**
고른다(2026-09-03 수정). 우회 역할이면 그대로 쓰고, 아니면 표 전부의 소유자인지 확인한 뒤
`FORCE ROW LEVEL SECURITY` 를 풀고 쓴다. 풀기·되돌리기·다시 세기가 한 트랜잭션 안에 있어
커밋하지 않으면 부분 복원이 남을 수 없다(`data_migration.relaxed_force_rls`).

🔴 **손으로 `NO FORCE` 를 걸지 마라.** 종전 문서는 그것을 대안으로 적었는데, 그 대안을
택해도 당시의 단언(`assert_can_bypass_rls`)이 대상을 거부했고, 그 단언을 끄면 원본 쪽
방어가 함께 사라졌다(감사 치명적 #9). 지금은 스크립트가 그 경로를 스스로 탄다.

**실행 경로.** Cloud SQL 이 사설 IP 전용이라 로컬에서 못 붙는다. `store-os-migrate`
Cloud Run Job 이 이미 만들어져 있으므로 그것을 쓴다(VPC 안이고 NAT 로 Supabase 에도
닿는다).

---

## 3. 시크릿 22개 현황

| 상태 | 항목 | 조치 |
|---|---|---|
| ✅ 채움 | `at-rest-key` · `storeos-phone-hash-pepper` · `outbox-dispatch-hmac-key` · `tool-receipt-hmac-key` · `naver-client-id` | 완료 |
| 🔒 사용자 | `openai-api-key` · `deepseek-api-key` · `naver-client-secret` · `bizinfo-crtfc-key` · `langfuse-secret-key` | 회전 또는 발급 |
| 🔧 내가 조립 | `storeos-app-dsn` · `storeos-migration-dsn` · `kp-app-database-url` · `kp-database-url` | IAM 인증 형식 확정 후 |
| 📋 곧 제거 | `supabase-url` · `supabase-publishable-key` · `supabase-service-role-key` | PLAN_63 Phase E |
| ⚠️ 대상 부재 | `mcp-manifest-json` · `sandbox-control-endpoint` · `storeos-scoped-credentials-json` | 그룹 2·3 결정 후 |
| 🙋 사용자 (09-04 추가) | `payment-gateway-api-key` | 토스페이먼츠 API 개별 연동 **시크릿 키**(`live_sk_…`). 벤더 결정 09-04, 전송 구현 완료 |
| ⛔ 건드리지 않음 | `lab01-trusted-reviewer-keys` | 외부 Ed25519 서명 |
| 낮은 우선순위 | `ops-issue-tracker-token` | 부팅을 막지만 ops 릴레이 전용 |

⚠️ `langfuse-secret-key` 는 **앱이 읽지 않는다.** OTLP 목적지가 Langfuse 일 때만 인증
헤더를 파생하는데 `OTEL_EXPORTER_OTLP_ENDPOINT` 가 설정돼 있지 않다. 마운트 목록에서 빼면
값을 넣을 이유가 사라진다. 같은 검토가 다른 항목에도 적용될 수 있다.

---

## 4. 권장 순서

```
1단계 · 사용자 결정 3건        ① MCP·샌드박스를 켤 것인가 ② 샌드박스 공급자 ③ 키 회전 착수
2단계 · 앱을 띄운다            그룹 1 (env 7개 + 시크릿) → Cloud Run 실기동
3단계 · 데이터를 옮긴다        그룹 6
4단계 · 인증을 옮긴다          그룹 5
5단계 · 도구를 넓힌다          그룹 2 (MCP) → 그룹 3 (샌드박스)
```

**2단계까지 가면 "떴다"고 말할 수 있다.** 3단계까지 가면 실데이터가 GCP 에 있다.
4단계까지 가면 Supabase 의존이 0 이다. 5단계는 기능 확장이지 가동 조건이 아니다.

---

## 5. 지금 당장 정해 주셔야 하는 것

1. **`MCP_ENABLED`·`SANDBOX_ENABLED` 를 끄고 먼저 띄울 것인가.** 끄면 그룹 1 의 env 7개 중
   넷이 불필요해지고, 그룹 2·3 이 통째로 뒤로 밀린다. 대신 prod 강제 단정을 완화해야 하는데,
   그 단정의 근거를 먼저 읽고 **끄는 것을 명시적 결정으로 기록**하는 방식을 제안한다.
2. **샌드박스 실행 백엔드를 무엇으로 할 것인가.** 직접 운영인가 외부 서비스인가.
3. **키 회전을 언제 하실 것인가.** 이것이 그룹 4 와 그룹 6 을 함께 막고 있다.

나머지는 제가 결정을 기다리지 않고 진행할 수 있다.
